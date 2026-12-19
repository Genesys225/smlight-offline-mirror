# Running the `smlight` tests

These tests mirror `tests/components/smlight/` in `home-assistant/core` at tag `2026.12.2` and use Home Assistant's `pytest-homeassistant` harness, fixtures (`hass`, `MockConfigEntry`, `aioclient_mock`), `probatio`, and `syrupy`. They are not a standalone pytest project.

To run them against the patched integration:

```sh
git clone --depth 1 --branch 2026.12.2 https://github.com/home-assistant/core.git
cd core
uv venv
uv pip install -e . -e packages/hassfest -e packages/pytest-homeassistant -r requirements_test.txt -r requirements_test_pre_commit.txt
uv pip install -c homeassistant/package_constraints.txt \
  pysmlight==0.6.3 bleak-smlight==1.1.0 \
  aiohasupervisor==0.11.0 aiousbwatcher==1.1.2 infrared-protocols==10.9.0 serialx==1.15.1 \
  home-assistant-frontend==20261125.5 av==19.0.2 ha-ffmpeg==3.2.2 mutagen==1.48.1 \
  matter-python-client==1.6.1 matter-ble-proxy==0.7.1
python3 -m script.translations develop --all

# Overlay the patched integration and tests
cp -r /path/to/smlight-offline-mirror/custom_components/smlight homeassistant/components/smlight
# Keep Core's manifest versionless when running hassfest, or skip manifest version check for the override:
cp -r /path/to/smlight-offline-mirror/tests/components/smlight tests/components/smlight

pytest tests/components/smlight/ --cov=homeassistant.components.smlight
ruff check homeassistant/components/smlight tests/components/smlight
ruff format --check homeassistant/components/smlight tests/components/smlight
mypy --num-workers=4 homeassistant/components/smlight
pylint homeassistant/components/smlight
python -m script.hassfest --integration-path homeassistant/components/smlight
```

Note: upstream Core manifests omit `"version"` (hassfest rejects `"version"` in built-in Core manifests), whereas `custom_components/smlight/manifest.json` requires `"version": "2026.12.2-mirror.1"`. For hassfest inside a Core checkout, validate the pristine upstream `manifest.json` or run hassfest with the Core copy of `manifest.json`.
