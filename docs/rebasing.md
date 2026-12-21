# Rebasing on a new Core release

The integration is a copy of `homeassistant/components/smlight` from one Core tag, plus a small patch. Versions are named `<core_version>-direct.N`.

1. Check out the new Core tag and set up its test environment as described in [tests/README.md](../tests/README.md).
2. Copy the new `homeassistant/components/smlight/` over `custom_components/smlight/`, and the new `tests/components/smlight/` over the tests here. Keep `direct_upload.py` and `test_direct_upload.py`.
3. Apply the patch again:
   - `update.py`: `_use_direct_upload`, `_upload_progress`, `_healthy_after_update`, `_direct_upload_error`, `_async_install_direct`, the two `DIRECT_*` constants, and the branch at the start of the `try` block in `async_install`.
   - `coordinator.py`: `update_channel`, used for the firmware lookup.
   - `sensor.py`: the `any` option and `update_channel` for the firmware channel sensor. Drop both if Core fixes [core#177394](https://github.com/home-assistant/core/issues/177394).
   - `strings.json`: the `any` state of `firmware_channel`, and the exceptions `firmware_download_failed`, `firmware_image_invalid`, `firmware_update_unhealthy` and `firmware_upload_rejected`.
   - `manifest.json`: `version` and `issue_tracker`.
   - `test_update.py`: the `device_downloads_firmware` fixture, so the Core tests cover the download by the device.
   - `test_sensor.py`: `test_firmware_channel_matches_updates`, and its snapshot.
4. Generate `translations/en.json` with `python3 -m script.translations develop --integration smlight`.
5. Run every check in [tests/README.md](../tests/README.md), then update the Core version in `README.md`, `NOTICE`, `hacs.json` and [validation.md](validation.md).

Drop this project if Core gains the same feature.

When SLZB-OS 3.5.0 is released, add its upload address before you raise `FIRST_VERSION_WITHOUT_UPLOAD`, and check it on hardware.
