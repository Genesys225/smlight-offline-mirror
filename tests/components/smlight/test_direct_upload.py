"""Tests for direct core firmware uploads to SMLIGHT devices.

The end-to-end tests use a real HTTP server for both the vendor download and the
device, so the bytes compared here have crossed a socket twice.
"""

from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
from dataclasses import dataclass, field
import hashlib
import struct
from unittest.mock import MagicMock, patch

from aiohttp import ClientError, web
from aiohttp.test_utils import TestServer
from pysmlight.models import Firmware, Info, Radio
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.components.smlight import direct_upload
from homeassistant.components.smlight.const import DOMAIN
from homeassistant.components.smlight.direct_upload import (
    FirmwareDownloadError,
    FirmwareImage,
    FirmwareImageError,
    FirmwareUploadError,
    async_download_firmware,
    supports_direct_upload,
    validate_image,
)
from homeassistant.components.update import (
    ATTR_IN_PROGRESS,
    ATTR_INSTALLED_VERSION,
    ATTR_UPDATE_PERCENTAGE,
    DOMAIN as UPDATE_DOMAIN,
    UpdateService,
)
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import STATE_OFF, Platform, TargetKey
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .conftest import setup_integration

ENTITY_ID = "update.mock_title_core_firmware"
VENDOR_URL = "https://updates.smlight.tech/firmware/slzb06x/core/slzb-os-v2.7.5-ota.bin"
OLD_VERSION = "v2.3.6"
NEW_VERSION = "v2.7.5"


def make_image(chip_id: int = 0, *, app: bool = True, size: int = 300_000) -> bytes:
    """Build an ESP application image with a valid embedded SHA-256."""
    descriptor = struct.pack("<I", 0xABCD5432 if app else 0x50)
    segment = descriptor + bytes(i * 7 % 256 for i in range(size))
    segment += b"\0" * (-len(segment) % 4)
    header = bytes([0xE9, 1, 2, 0x20]) + struct.pack("<I", 0x40080000)
    header += bytes(4) + struct.pack("<H", chip_id) + bytes(9) + b"\x01"
    body = header + struct.pack("<II", 0x3C000020, len(segment)) + segment
    # The checksum byte ends a 16-byte block, the digest follows it.
    body += b"\0" * (15 - len(body) % 16) + b"\xef"
    return body + hashlib.sha256(body).digest()


def make_info(version: str, *, radio_type: int = 0, **kwargs: object) -> Info:
    """Return device info for a non-U device."""
    return Info(
        **{
            "MAC": "AA:BB:CC:DD:EE:FF",
            "model": "SLZB-06p7",
            "sw_version": version,
            "fw_channel": "release",
            "radios": [Radio(chip_index=0, zb_type=radio_type, zb_version="20240314")],
            **kwargs,
        }
    )


@dataclass
class DeviceFixture:
    """A vendor server and an SLZB-OS device on one local HTTP server."""

    host: str = ""
    image: bytes = field(default_factory=make_image)
    upload_status: int = 200
    drop_connection: bool = False
    download_handler: Callable[[web.Request], Awaitable[web.StreamResponse]] | None = (
        None
    )
    uploads: list[bytes] = field(default_factory=list)
    requests: list[dict[str, object]] = field(default_factory=list)
    on_uploaded: Callable[[], None] = lambda: None

    async def download(self, request: web.Request) -> web.StreamResponse:
        """Serve the vendor image."""
        if self.download_handler:
            return await self.download_handler(request)
        return web.Response(body=self.image, content_type="application/octet-stream")

    async def upload(self, request: web.Request) -> web.StreamResponse:
        """Accept the documented multipart upload."""
        record: dict[str, object] = {
            "authorization": request.headers.get("Authorization"),
            "content_length": request.content_length,
            "transfer_encoding": request.headers.get("Transfer-Encoding"),
        }
        self.requests.append(record)
        if self.upload_status == 401:
            return web.Response(status=401)
        reader = await request.multipart()
        part = await reader.next()
        record["field"] = part.name
        record["filename"] = part.filename
        self.uploads.append(bytes(await part.read()))
        record["extra_part"] = await reader.next()
        if self.upload_status == 200:
            self.on_uploaded()
        if self.drop_connection:
            request.transport.abort()
        return web.Response(status=self.upload_status)


@pytest.fixture
def platforms() -> list[Platform]:
    """Platforms, which should be loaded during the test."""
    return [Platform.UPDATE]


@pytest.fixture
async def device(
    hass: HomeAssistant, socket_enabled: None, mock_smlight_client: MagicMock
) -> AsyncGenerator[DeviceFixture]:
    """Run the fixture server and point the client and catalog at it."""
    fixture = DeviceFixture()
    app = web.Application(client_max_size=direct_upload.MAX_IMAGE_SIZE * 2)
    app.router.add_get("/slzb-os-v2.7.5-ota.bin", fixture.download)
    app.router.add_post("/esp32update", fixture.upload)
    server = TestServer(app)
    await server.start_server()
    fixture.host = f"{server.host}:{server.port}"

    mock_smlight_client.session = async_get_clientsession(hass)
    mock_smlight_client.host = fixture.host
    mock_smlight_client.auth = "Basic dXNlcjpwYXNz"
    mock_smlight_client.get_info.side_effect = None
    mock_smlight_client.get_info.return_value = make_info(OLD_VERSION)

    def rebooted() -> None:
        mock_smlight_client.get_info.return_value = make_info(NEW_VERSION)

    fixture.on_uploaded = rebooted
    mock_smlight_client.get_firmware_version.side_effect = None
    mock_smlight_client.get_firmware_version.return_value = [
        Firmware(
            mode="ESP",
            ver=NEW_VERSION,
            link=f"http://{fixture.host}/slzb-os-v2.7.5-ota.bin",
        )
    ]
    # Only the scheme and host rules are lifted; they have their own tests below.
    with patch.object(direct_upload, "is_vendor_url", return_value=True):
        yield fixture
    await server.close()


@pytest.fixture(autouse=True)
def fast_polling() -> Generator[None]:
    """Poll for the reboot without waiting."""
    with patch("homeassistant.components.smlight.update.DIRECT_POLL_INTERVAL", 0):
        yield


async def install(hass: HomeAssistant) -> None:
    """Run the install action of the core firmware entity."""
    await hass.services.async_call(
        UPDATE_DOMAIN,
        UpdateService.INSTALL,
        {TargetKey.ENTITY_ID: ENTITY_ID},
        blocking=True,
    )


async def test_direct_upload_end_to_end(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    device: DeviceFixture,
) -> None:
    """The device receives exactly the vendor bytes and never downloads itself."""
    await setup_integration(hass, mock_config_entry)
    percentages: set[int | None] = set()
    hass.bus.async_listen(
        "state_changed",
        lambda event: percentages.add(
            event.data["new_state"].attributes.get(ATTR_UPDATE_PERCENTAGE)
        ),
    )

    await install(hass)
    await hass.async_block_till_done()

    assert len(device.uploads) == 1
    assert device.uploads[0] == device.image
    assert device.requests == [
        {
            "authorization": "Basic dXNlcjpwYXNz",
            "content_length": device.requests[0]["content_length"],
            "transfer_encoding": None,
            "field": "update",
            "filename": "slzb-os-v2.7.5-ota.bin",
            "extra_part": None,
        }
    ]
    assert device.requests[0]["content_length"] > len(device.image)
    assert 100 in percentages
    mock_smlight_client.fw_update.assert_not_called()
    mock_smlight_client.sse.register_callback.assert_not_called()

    state = hass.states.get(ENTITY_ID)
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_INSTALLED_VERSION] == NEW_VERSION
    assert state.attributes[ATTR_IN_PROGRESS] is False
    assert state.attributes[ATTR_UPDATE_PERCENTAGE] is None


async def test_connection_dropped_by_reboot(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, device: DeviceFixture
) -> None:
    """A device that restarts before answering is judged by its new version."""
    device.drop_connection = True
    await setup_integration(hass, mock_config_entry)

    await install(hass)

    assert device.uploads == [device.image]
    assert hass.states.get(ENTITY_ID).state == STATE_OFF


async def test_upload_rejected(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, device: DeviceFixture
) -> None:
    """A rejected image fails the action and leaves the entity ready to retry."""
    device.upload_status = 500
    await setup_integration(hass, mock_config_entry)

    with pytest.raises(HomeAssistantError, match="rejected the firmware.*500"):
        await install(hass)

    state = hass.states.get(ENTITY_ID)
    assert state.attributes[ATTR_IN_PROGRESS] is False
    assert mock_config_entry.runtime_data.firmware.in_progress is False

    device.upload_status = 200
    await install(hass)
    assert hass.states.get(ENTITY_ID).state == STATE_OFF


async def test_upload_authentication_error(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, device: DeviceFixture
) -> None:
    """Changed credentials start a reauthentication flow."""
    device.upload_status = 401
    await setup_integration(hass, mock_config_entry)

    with pytest.raises(ConfigEntryAuthFailed):
        await install(hass)

    assert hass.config_entries.flow.async_progress_by_handler(
        DOMAIN, match_context={"source": SOURCE_REAUTH}
    )


async def test_device_unreachable(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    device: DeviceFixture,
    unused_tcp_port: int,
) -> None:
    """A connection that fails before all bytes are sent is an error."""
    await setup_integration(hass, mock_config_entry)
    mock_smlight_client.host = f"127.0.0.1:{unused_tcp_port}"

    with pytest.raises(HomeAssistantError, match="An error occurred while connecting"):
        await install(hass)
    assert device.uploads == []


async def _not_found(request: web.Request) -> web.StreamResponse:
    return web.Response(status=404)


async def _redirect(request: web.Request) -> web.StreamResponse:
    return web.Response(status=302, headers={"Location": "/elsewhere.bin"})


async def _truncated(request: web.Request) -> web.StreamResponse:
    response = web.StreamResponse()
    response.content_length = 300_000
    await response.prepare(request)
    await response.write(make_image()[:1000])
    request.transport.close()
    return response


async def _oversized(request: web.Request) -> web.StreamResponse:
    response = web.StreamResponse()
    response.enable_chunked_encoding()
    await response.prepare(request)
    for _ in range(direct_upload.MAX_IMAGE_SIZE // 1_000_000 + 2):
        await response.write(bytes(1_000_000))
    return response


@pytest.mark.parametrize("handler", [_not_found, _redirect, _truncated, _oversized])
async def test_download_failures_never_reach_the_device(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device: DeviceFixture,
    handler: Callable[[web.Request], Awaitable[web.StreamResponse]],
) -> None:
    """Nothing is uploaded unless the complete file arrived without a redirect."""
    device.download_handler = handler
    await setup_integration(hass, mock_config_entry)

    with pytest.raises(HomeAssistantError, match="Could not download"):
        await install(hass)
    assert device.requests == []


@pytest.mark.parametrize(
    "image",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"<html>not firmware</html>", id="html"),
        pytest.param(make_image(9), id="u-model"),
        pytest.param(make_image(app=False), id="full-image"),
        pytest.param(make_image()[:-1], id="truncated"),
        pytest.param(make_image() + b"\0", id="trailing-data"),
        pytest.param(
            make_image()[:5000] + b"\xff\xff" + make_image()[5002:], id="corrupt"
        ),
    ],
)
async def test_invalid_images_never_reach_the_device(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device: DeviceFixture,
    image: bytes,
) -> None:
    """Wrong, damaged and USB-only images are refused before the upload."""
    device.image = image
    await setup_integration(hass, mock_config_entry)

    with pytest.raises(HomeAssistantError, match="is not valid for"):
        await install(hass)
    assert device.requests == []


async def test_reboot_timeout(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, device: DeviceFixture
) -> None:
    """A device that keeps its old version is reported."""
    device.on_uploaded = lambda: None
    await setup_integration(hass, mock_config_entry)

    with (
        patch("homeassistant.components.smlight.update.DIRECT_REBOOT_TIMEOUT", 0.1),
        patch("homeassistant.components.smlight.update.DIRECT_POLL_INTERVAL", 0.01),
        pytest.raises(HomeAssistantError, match="to reboot after update"),
    ):
        await install(hass)
    assert mock_config_entry.runtime_data.firmware.in_progress is False


@pytest.mark.parametrize(
    "after",
    [
        pytest.param({"radio_type": -1}, id="radio-missing"),
        pytest.param({"radios": []}, id="no-radio"),
        pytest.param({"MAC": "00:00:00:00:00:01"}, id="other-device"),
        pytest.param({"model": "SLZB-06"}, id="other-model"),
    ],
)
async def test_unhealthy_after_update(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    device: DeviceFixture,
    after: dict[str, object],
) -> None:
    """The new version alone is not success, the device and radios must be back."""

    def rebooted() -> None:
        mock_smlight_client.get_info.return_value = make_info(NEW_VERSION, **after)

    device.on_uploaded = rebooted
    await setup_integration(hass, mock_config_entry)

    with (
        patch("homeassistant.components.smlight.update.DIRECT_REBOOT_TIMEOUT", 0.1),
        patch("homeassistant.components.smlight.update.DIRECT_POLL_INTERVAL", 0.01),
        pytest.raises(HomeAssistantError, match="not all of its radios"),
    ):
        await install(hass)


async def test_unsupported_device_uses_its_own_download(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_smlight_client: MagicMock,
    device: DeviceFixture,
) -> None:
    """Versions without the upload endpoint keep the behavior of Home Assistant."""
    mock_smlight_client.get_info.return_value = make_info("v3.5.0")
    mock_smlight_client.fw_update.return_value = False
    await setup_integration(hass, mock_config_entry)

    with pytest.raises(HomeAssistantError, match="Firmware update failed"):
        await install(hass)
    mock_smlight_client.fw_update.assert_awaited_once()
    assert device.requests == []


@pytest.mark.parametrize(
    ("version", "legacy_api", "supported"),
    [
        ("v2.3.6", 0, True),
        ("v3.3.1", 0, True),
        ("v3.4.8", 0, True),
        ("v3.5.0.dev1", 0, False),
        ("v3.5.0", 0, False),
        ("v4.0.0", 0, False),
        ("v0.9.9", 2, False),
        ("v2.0.20", 1, False),
        ("unknown", 0, False),
        (None, 0, False),
    ],
)
def test_supports_direct_upload(
    version: str | None, legacy_api: int, supported: bool
) -> None:
    """The multipart endpoint was replaced in SLZB-OS 3.5.0."""
    assert supports_direct_upload(version, legacy_api) is supported


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "http://updates.smlight.tech/a-ota.bin",
        "https://updates.smlight.tech.example.com/a-ota.bin",
        "https://evilsmlight.tech/a-ota.bin",
        "https://user:pass@updates.smlight.tech/a-ota.bin",
        "https://updates.smlight.tech:8443/a-ota.bin",
        "https://updates.smlight.tech:bad/a-ota.bin",
        "ftp://updates.smlight.tech/a-ota.bin",
    ],
)
async def test_download_refuses_other_sources(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, url: str | None
) -> None:
    """Only HTTPS downloads from the vendor are allowed."""
    with pytest.raises(FirmwareDownloadError):
        await async_download_firmware(
            async_get_clientsession(hass), url, u_device=False
        )
    assert aioclient_mock.call_count == 0


async def test_download_from_vendor(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The vendor URL is accepted and the image is described by its digest."""
    data = make_image()
    aioclient_mock.get(VENDOR_URL, content=data)

    image = await async_download_firmware(
        async_get_clientsession(hass), VENDOR_URL, u_device=False
    )

    assert image.data == data
    assert image.sha256 == hashlib.sha256(data).hexdigest()
    assert image.name == "slzb-os-v2.7.5-ota.bin"


async def test_download_connection_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Network errors are reported as download failures."""
    aioclient_mock.get(VENDOR_URL, exc=ClientError("offline"))
    with pytest.raises(FirmwareDownloadError, match="offline"):
        await async_download_firmware(
            async_get_clientsession(hass), VENDOR_URL, u_device=False
        )


def test_validate_image_accepts_both_families() -> None:
    """U and non-U images are matched to their chip."""
    validate_image(make_image(9), u_device=True)
    validate_image(make_image(0), u_device=False)
    with pytest.raises(FirmwareImageError, match="another model"):
        validate_image(make_image(0), u_device=True)


def test_validate_image_rejects_missing_segments() -> None:
    """A segment count beyond the end of the file is not followed."""
    data = bytearray(make_image())
    data[1] = 200
    with pytest.raises(FirmwareImageError, match="incomplete"):
        validate_image(bytes(data), u_device=False)


def test_validate_image_requires_an_embedded_digest() -> None:
    """An image without its own digest can not be verified."""
    data = bytearray(make_image())
    data[23] = 0
    with pytest.raises(FirmwareImageError, match="digest"):
        validate_image(bytes(data), u_device=False)


async def test_upload_detects_changed_bytes(
    hass: HomeAssistant, device: DeviceFixture, mock_smlight_client: MagicMock
) -> None:
    """Bytes that differ from the verified download are an error."""
    image = FirmwareImage(data=device.image, sha256="0" * 64, name="a-ota.bin")
    with pytest.raises(FirmwareUploadError, match="differ"):
        await direct_upload.async_upload_firmware(
            mock_smlight_client, image, lambda percentage: None
        )


def test_payload_is_not_text() -> None:
    """The image is binary and is never turned into text."""
    payload = direct_upload._FirmwarePayload(b"\xe9", lambda percentage: None)
    with pytest.raises(TypeError):
        payload.decode()
