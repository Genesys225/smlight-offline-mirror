# Upgrading and rebasing the `smlight` override

`custom_components/smlight` shadows Home Assistant Core's built-in `smlight` integration. Each build is pinned to an exact Core tag (`<core_version>-mirror.N`).

## 1. Prepare a clean Core checkout

```sh
git clone --depth 1 --branch <NEW_CORE_TAG> https://github.com/home-assistant/core.git core-<NEW_CORE_TAG>
cd core-<NEW_CORE_TAG>
uv venv
uv pip install -e . -e packages/hassfest -e packages/pytest-homeassistant -r requirements_test.txt -r requirements_test_pre_commit.txt
uv pip install -c homeassistant/package_constraints.txt \
  pysmlight==<PINNED_VERSION> bleak-smlight==<PINNED_VERSION> \
  aiohasupervisor aiousbwatcher infrared-protocols serialx \
  home-assistant-frontend av ha-ffmpeg mutagen matter-python-client matter-ble-proxy
python3 -m script.translations develop --all
```

Use the exact dependency versions listed in `homeassistant/components/smlight/manifest.json` and `requirements_all.txt` for `<NEW_CORE_TAG>`.

## 2. Diff upstream before copying

```sh
diff -ru \
  ../smlight-offline-mirror-upstream-base/homeassistant/components/smlight \
  homeassistant/components/smlight || true
```

Review changes to `__init__.py` (`async_setup_entry`), `config_flow.py` (`async_step_reconfigure`, `async_step_auth`), `const.py`, `coordinator.py`, `update.py`, `manifest.json`, and `strings.json`.

## 3. Apply the minimal patch

1. Copy `homeassistant/components/smlight/` from the new Core tag over `custom_components/smlight/`.
2. Re-apply only these changes:
   - `const.py`: `CONF_CATALOG_URL = "catalog_url"`.
   - `__init__.py`: construct `session = async_get_clientsession(hass)`, `client = Api2(host=entry.data[CONF_HOST], session=session)`, and inject:
     ```python
     client.catalog = FirmwareCatalog(
         session=session,
         base_url=entry.data.get(CONF_CATALOG_URL) or FW_URL,
     )
     ```
     Import `FirmwareCatalog` from `pysmlight`, `FW_URL` from `pysmlight.const`, and `CONF_CATALOG_URL` from `.const`. Never import from `homeassistant.components.smlight` inside `custom_components/smlight`.
   - `config_flow.py`: add `STEP_RECONFIGURE_SCHEMA`, `_normalize_catalog_url`, `catalog_url` validation/prefill in `async_step_reconfigure`, and `CONF_CATALOG_URL: self._catalog_url` in the `SOURCE_RECONFIGURE` branch of `async_step_auth`. Leave `STEP_USER_DATA_SCHEMA`, discovery steps, and `OptionsFlowHandler` unchanged.
   - `strings.json`: add `config.step.reconfigure.data.catalog_url`, `config.step.reconfigure.data_description.catalog_url`, and `config.error.invalid_catalog_url`, then regenerate English translations:
     ```sh
     python3 -m script.translations develop --integration smlight
     ```
   - `manifest.json`: set `"version": "<NEW_CORE_TAG>-mirror.1"` and keep the new tag's exact `requirements` pins and `"issue_tracker"`.

## 4. Copy tests and run the full validation gate

Copy `tests/components/smlight/` into the Core checkout's `tests/components/smlight/` and run every check from the Core repository root:

```sh
pytest tests/components/smlight/ --cov=homeassistant.components.smlight
ruff check homeassistant/components/smlight tests/components/smlight
ruff format --check homeassistant/components/smlight tests/components/smlight
mypy --num-workers=4 homeassistant/components/smlight
pylint homeassistant/components/smlight
python -m script.hassfest --integration-path homeassistant/components/smlight
```

All checks must pass with zero errors before tagging or publishing a new release.
