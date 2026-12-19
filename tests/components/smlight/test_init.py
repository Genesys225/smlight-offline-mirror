"Test SMLIGHT SLZB device integration initialization."

import asyncio
from datetime import timedelta
from unittest.mock import MagicMock, call, create_autospec, patch

from aiohttp import ClientResponseError, RequestInfo
from freezegun.api import FrozenDateTimeFactory
from pysmlight import Api2, Firmware, FirmwareCatalog, Info
from pysmlight.const import FW_URL
from pysmlight.exceptions import SmlightAuthError, SmlightConnectionError, SmlightError
from pysmlight.sse import sseClient
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from syrupy.assertion import SnapshotAssertion

from homeassistant.components.smlight.const import (
    CONF_CATALOG_URL,
    DOMAIN,
    SCAN_FIRMWARE_INTERVAL,
    SCAN_INTERVAL,
)
from homeassistant.components.update import ATTR_INSTALLED_VERSION
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_USERNAME,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.issue_registry import IssueRegistry

from .conftest import (
    MIRROR_CATALOG_URL,
    MOCK_PASSWORD,
    MOCK_USERNAME,
    setup_integration,
)

pytestmark = [
    pytest.mark.usefixtures(
        "mock_smlight_client",
    )
]


async def test_async_setup_entry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
) -> None:
    """Test async_setup_entry."""
    entry = await setup_integration(hass, mock_config_entry)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.unique_id == "aa:bb:cc:dd:ee:ff"
    mock_smlight_client.check_auth_needed.assert_not_awaited()
    assert (
        mock_smlight_client.authenticate.await_args_list
        == [
            call(
                mock_config_entry.data[CONF_USERNAME],
                mock_config_entry.data[CONF_PASSWORD],
            ),
        ]
        * 2
    )

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize("platforms", [[Platform.UPDATE]])
@pytest.mark.parametrize(
    ("catalog_url", "expected_base_url"),
    [
        pytest.param(None, FW_URL, id="default_stock"),
        pytest.param("", FW_URL, id="empty_stock_fallback"),
        pytest.param(FW_URL, FW_URL, id="explicit_stock"),
        pytest.param(MIRROR_CATALOG_URL, MIRROR_CATALOG_URL, id="custom_mirror"),
    ],
)
async def test_async_setup_entry_catalog_url(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    catalog_url: str | None,
    expected_base_url: str,
) -> None:
    """Test FirmwareCatalog injection defaults to stock FW_URL or uses override."""
    mock_config_entry.add_to_hass(hass)
    if catalog_url is not None:
        hass.config_entries.async_update_entry(
            mock_config_entry,
            data={**mock_config_entry.data, CONF_CATALOG_URL: catalog_url},
        )

    entry = await setup_integration(hass, mock_config_entry)

    assert entry.state is ConfigEntryState.LOADED
    assert isinstance(mock_smlight_client.catalog, FirmwareCatalog)
    assert mock_smlight_client.catalog.base_url == expected_base_url
    assert mock_smlight_client.catalog.session is async_get_clientsession(hass)


@pytest.mark.parametrize("platforms", [[Platform.UPDATE]])
async def test_async_setup_entry_catalog_multi_entry_isolation(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
) -> None:
    """Test each config entry gets its own catalog without leaking overrides or auth."""
    mirror_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Mirror SLZB",
        data={CONF_HOST: "192.168.1.162", CONF_CATALOG_URL: MIRROR_CATALOG_URL},
        unique_id="aa:bb:cc:dd:ee:01",
    )
    stock_client = create_autospec(Api2, instance=True)
    stock_client.get_info.side_effect = mock_smlight_client.get_info.side_effect
    stock_client.get_sensors.return_value = mock_smlight_client.get_sensors.return_value
    stock_client.check_auth_needed.return_value = False
    stock_client.authenticate.return_value = True
    stock_client.sse = MagicMock(spec_set=sseClient)

    with patch(
        "homeassistant.components.smlight.Api2",
        side_effect=[mock_smlight_client, stock_client],
    ) as api_cls:
        await setup_integration(hass, mirror_entry)
        await setup_integration(hass, mock_config_entry)

    assert mirror_entry.state is ConfigEntryState.LOADED
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert api_cls.call_count == 2

    mirror_catalog = mock_smlight_client.catalog
    stock_catalog = stock_client.catalog
    assert isinstance(mirror_catalog, FirmwareCatalog)
    assert isinstance(stock_catalog, FirmwareCatalog)
    assert mirror_catalog is not stock_catalog
    assert mirror_catalog.base_url == MIRROR_CATALOG_URL
    assert stock_catalog.base_url == FW_URL
    assert mirror_catalog.session is api_cls.call_args_list[0].kwargs["session"]
    assert stock_catalog.session is api_cls.call_args_list[1].kwargs["session"]

    mock_smlight_client.authenticate.assert_not_awaited()
    assert stock_client.authenticate.await_args_list == [
        call(MOCK_USERNAME, MOCK_PASSWORD),
        call(MOCK_USERNAME, MOCK_PASSWORD),
    ]
    assert CONF_CATALOG_URL not in mock_config_entry.data
    assert mirror_entry.data[CONF_CATALOG_URL] == MIRROR_CATALOG_URL


@pytest.mark.parametrize(
    "successful_authentications",
    [pytest.param(0, id="data"), pytest.param(1, id="firmware")],
)
async def test_async_setup_auth_failed(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    successful_authentications: int,
) -> None:
    """Test rejected credentials from either coordinator trigger reauthentication."""
    mock_smlight_client.authenticate.side_effect = [
        *([True] * successful_authentications),
        SmlightAuthError,
    ]
    entry = await setup_integration(hass, mock_config_entry)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert (
        mock_smlight_client.authenticate.await_count == successful_authentications + 1
    )
    mock_smlight_client.check_auth_needed.assert_not_awaited()
    assert len(list(entry.async_get_active_flows(hass, {"reauth"}))) == 1


async def test_async_setup_info_auth_failed(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
) -> None:
    """Test initial device information rejecting authentication triggers reauth."""
    mock_smlight_client.get_info.side_effect = SmlightAuthError

    entry = await setup_integration(hass, mock_config_entry)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    mock_smlight_client.authenticate.assert_awaited_once_with(
        mock_config_entry.data[CONF_USERNAME],
        mock_config_entry.data[CONF_PASSWORD],
    )
    assert len(list(entry.async_get_active_flows(hass, {"reauth"}))) == 1


async def test_async_setup_without_credentials(
    hass: HomeAssistant,
    mock_config_entry_host: MockConfigEntry,
    mock_smlight_client: MagicMock,
) -> None:
    """Test an open device still loads without credentials."""
    entry = await setup_integration(hass, mock_config_entry_host)

    assert entry.state is ConfigEntryState.LOADED
    assert mock_smlight_client.check_auth_needed.await_count == 2
    mock_smlight_client.authenticate.assert_not_awaited()


@pytest.mark.parametrize(
    "successful_authentications",
    [pytest.param(0, id="data"), pytest.param(1, id="firmware")],
)
async def test_async_setup_authentication_connection_error(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    freezer: FrozenDateTimeFactory,
    successful_authentications: int,
) -> None:
    """Test HTTP framing errors during authentication recover on automatic retry."""
    mock_smlight_client.authenticate.side_effect = [
        *([True] * successful_authentications),
        ClientResponseError(
            request_info=MagicMock(spec=RequestInfo),
            history=(),
            status=400,
            message="Data after `Connection: close`",
        ),
    ]

    entry = await setup_integration(hass, mock_config_entry)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert (
        mock_smlight_client.authenticate.await_count == successful_authentications + 1
    )
    assert not any(entry.async_get_active_flows(hass, {"reauth"}))
    mock_smlight_client.check_auth_needed.assert_not_awaited()
    mock_smlight_client.authenticate.side_effect = None

    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert entry.state is ConfigEntryState.LOADED
    assert (
        mock_smlight_client.authenticate.await_count == successful_authentications + 3
    )
    mock_smlight_client.check_auth_needed.assert_not_awaited()


async def test_async_setup_missing_credentials(
    hass: HomeAssistant,
    mock_config_entry_host: MockConfigEntry,
    mock_smlight_client: MagicMock,
) -> None:
    """Test we trigger reauth when credentials are missing."""
    mock_smlight_client.check_auth_needed.return_value = True

    await setup_integration(hass, mock_config_entry_host)

    progress = [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["handler"] == DOMAIN and flow["context"].get("source") == "reauth"
    ]
    assert len(progress) == 1
    assert progress[0]["step_id"] == "reauth_confirm"
    assert progress[0]["context"]["unique_id"] == "aa:bb:cc:dd:ee:ff"


async def test_async_setup_no_internet(
    hass: HomeAssistant,
    mock_config_entry_host: MockConfigEntry,
    mock_smlight_client: MagicMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test we still load integration when no internet is available."""
    side_effect = mock_smlight_client.get_firmware_version.side_effect
    mock_smlight_client.get_firmware_version.side_effect = SmlightConnectionError

    await setup_integration(hass, mock_config_entry_host)

    entity = hass.states.get("update.mock_title_core_firmware")
    assert entity is not None
    assert entity.state == STATE_UNKNOWN

    freezer.tick(SCAN_FIRMWARE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    entity = hass.states.get("update.mock_title_core_firmware")
    assert entity is not None
    assert entity.state == STATE_UNKNOWN

    mock_smlight_client.get_firmware_version.side_effect = side_effect

    freezer.tick(SCAN_FIRMWARE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    entity = hass.states.get("update.mock_title_core_firmware")
    assert entity is not None
    assert entity.state == STATE_ON
    assert entity.attributes[ATTR_INSTALLED_VERSION] == "v2.3.6"


async def test_slow_firmware_catalog_does_not_block_setup(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
) -> None:
    """Test local entities load while the firmware catalog is pending."""
    catalog_ready = asyncio.Event()
    get_firmware = mock_smlight_client.get_firmware_version.side_effect

    async def slow_catalog(*args: object, **kwargs: object) -> list[Firmware]:
        await catalog_ready.wait()
        return get_firmware(*args, **kwargs)

    mock_smlight_client.get_firmware_version.side_effect = slow_catalog
    entry = await setup_integration(hass, mock_config_entry, wait_for_background=False)

    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get("sensor.mock_title_core_chip_temp")
    assert state is not None
    assert state.state != STATE_UNAVAILABLE
    state = hass.states.get("update.mock_title_core_firmware")
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_INSTALLED_VERSION] == "v2.3.6"

    catalog_ready.set()
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("update.mock_title_core_firmware")
    assert state is not None
    assert state.state == STATE_ON


async def test_unload_cancels_firmware_catalog(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
) -> None:
    """Test unloading cancels a pending background firmware refresh."""
    catalog_started = asyncio.Event()
    catalog_cancelled = asyncio.Event()

    async def pending_catalog(*args: object, **kwargs: object) -> list[Firmware]:
        catalog_started.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            catalog_cancelled.set()
            raise
        return []

    mock_smlight_client.get_firmware_version.side_effect = pending_catalog
    entry = await setup_integration(hass, mock_config_entry, wait_for_background=False)
    await catalog_started.wait()

    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    assert catalog_cancelled.is_set()
    mock_smlight_client.get_firmware_version.assert_awaited_once()


@pytest.mark.parametrize("error", [SmlightConnectionError, SmlightAuthError])
async def test_update_failed(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    freezer: FrozenDateTimeFactory,
    error: SmlightError,
) -> None:
    """Test update failed due to error."""

    await setup_integration(hass, mock_config_entry)
    entity = hass.states.get("sensor.mock_title_core_chip_temp")
    assert entity.state is not STATE_UNAVAILABLE

    mock_smlight_client.get_info.side_effect = error

    freezer.tick(SCAN_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    entity = hass.states.get("sensor.mock_title_core_chip_temp")
    assert entity is not None
    assert entity.state == STATE_UNAVAILABLE


async def test_device_info(
    hass: HomeAssistant,
    snapshot: SnapshotAssertion,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test device registry information."""
    entry = await setup_integration(hass, mock_config_entry)

    device_entry = device_registry.async_get_device_by_connection(
        (dr.CONNECTION_NETWORK_MAC, entry.unique_id), entry.entry_id
    )
    assert device_entry is not None
    assert device_entry == snapshot


async def test_device_legacy_firmware(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    device_registry: dr.DeviceRegistry,
    issue_registry: IssueRegistry,
) -> None:
    """Test device setup for old firmware version that dont support required API."""
    LEGACY_VERSION = "v0.9.9"
    mock_smlight_client.get_sensors.side_effect = SmlightError
    mock_smlight_client.get_info.side_effect = None
    mock_smlight_client.get_info.return_value = Info(
        legacy_api=2, sw_version=LEGACY_VERSION, MAC="AA:BB:CC:DD:EE:FF"
    )
    entry = await setup_integration(hass, mock_config_entry)

    assert entry.unique_id == "aa:bb:cc:dd:ee:ff"

    device_entry = device_registry.async_get_device_by_connection(
        (dr.CONNECTION_NETWORK_MAC, entry.unique_id), entry.entry_id
    )
    assert LEGACY_VERSION in device_entry.sw_version

    issue = issue_registry.async_get_issue(
        domain=DOMAIN, issue_id=f"unsupported_firmware_{entry.entry_id}"
    )
    assert issue is not None
    assert issue.domain == DOMAIN
    assert issue.translation_key == "unsupported_firmware"
    assert issue.config_entry_id == entry.entry_id
    assert issue.translation_placeholders == {"name": entry.title}


async def test_legacy_firmware_issue_per_entry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    issue_registry: IssueRegistry,
) -> None:
    """Test each entry gets its own legacy firmware issue, removed with the entry."""
    mock_smlight_client.get_info.side_effect = None
    mock_smlight_client.get_info.return_value = Info(
        legacy_api=2, sw_version="v0.9.9", MAC="AA:BB:CC:DD:EE:FF"
    )
    other_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Other SLZB",
        data=mock_config_entry.data,
        unique_id="aa:bb:cc:dd:ee:00",
    )
    other_entry.add_to_hass(hass)
    await setup_integration(hass, mock_config_entry)

    for entry in (mock_config_entry, other_entry):
        issue = issue_registry.async_get_issue(
            DOMAIN, f"unsupported_firmware_{entry.entry_id}"
        )
        assert issue is not None
        assert issue.config_entry_id == entry.entry_id
        assert issue.translation_placeholders == {"name": entry.title}

    await hass.config_entries.async_remove(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert {
        issue_id for domain, issue_id in issue_registry.issues if domain == DOMAIN
    } == {f"unsupported_firmware_{other_entry.entry_id}"}


async def test_legacy_firmware_issue_deleted_after_update(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    issue_registry: IssueRegistry,
) -> None:
    """Test the legacy firmware issue is deleted once the firmware is updated."""
    default_get_info = mock_smlight_client.get_info.side_effect
    mock_smlight_client.get_info.side_effect = None
    mock_smlight_client.get_info.return_value = Info(
        legacy_api=2, sw_version="v0.9.9", MAC="AA:BB:CC:DD:EE:FF"
    )
    await setup_integration(hass, mock_config_entry)
    issue_id = f"unsupported_firmware_{mock_config_entry.entry_id}"
    assert (DOMAIN, issue_id) in issue_registry.issues

    mock_smlight_client.get_info.side_effect = default_get_info
    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert (DOMAIN, issue_id) not in issue_registry.issues


async def test_async_execute_command_auth_failed(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_ultima_client: MagicMock,
) -> None:
    """Test action handles authentication error."""
    mock_ultima_client.actions.ambilight.side_effect = SmlightAuthError

    await setup_integration(hass, mock_config_entry)

    entity_id = "light.mock_title_ambilight"

    with pytest.raises(ConfigEntryAuthFailed):
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": entity_id},
            blocking=True,
        )

    progress = [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["handler"] == DOMAIN and flow["context"].get("source") == "reauth"
    ]
    assert len(progress) == 1
    assert progress[0]["step_id"] == "reauth_confirm"
    assert progress[0]["context"]["unique_id"] == "aa:bb:cc:dd:ee:ff"
