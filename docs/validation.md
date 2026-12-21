# Validation of 2026.12.3-direct.2

Validated on 2026-12-21 against Home Assistant Core `2026.12.3` (`88cf139e2cae5a6b00e7c4ee747b0cf28178b572`) with `pysmlight==0.6.3`.

## Automated checks

| Check | Result |
|---|---|
| `pytest tests/components/smlight` | 213 passed, 44 snapshots, 100% line coverage |
| `ruff check`, `ruff format --check` | Passed |
| `mypy` | No issues in 16 files |
| `pylint` | Passed |
| `hassfest` | 0 invalid integrations |

`test_direct_upload.py` runs the install action against a real local HTTP server that acts as both the vendor and the device, and compares the bytes received with the vendor file. It covers:

- **Refused before the upload:** other hosts, plain HTTP, redirects, HTTP errors, cut-off and oversized downloads, corrupted images, images for another chip, and USB-only images.
- **Failures during the upload:** a rejected image, changed credentials, and an unreachable device.
- **After the upload:** a restart that cuts off the answer, a device that keeps its old version, and a device that returns without its radios.

`test_sensor.py` checks that the firmware channel sensor shows the channel used for the core and radio lookups, for each selection and for firmware that reports none.

The stock Core tests also run, against the unchanged download by the device.

## Hardware check

The download and upload code, unchanged since `2026.12.3-direct.1`, reinstalled SLZB-OS 3.4.8 on an SLZB-MR5U that was already running 3.4.8.

| | |
|---|---|
| Image | `slzb-os-u-v3.4.8-ota.bin`, 4,354,144 bytes |
| Downloaded SHA-256 | `d6ca6dac15674d8da9881d292c57c48fe41c42a8c88dc671046fa51fa42c6828` |
| Uploaded SHA-256 | Identical |
| Device answer | HTTP 200 |
| Upload | 43 seconds, download not included |
| Back and healthy | 64 seconds after the upload started |

Version, identity, both radio firmware versions and the complete device configuration were unchanged. The Thread border router returned to the same Thread partition.

The channel fix of `2026.12.3-direct.2` has not run in a live Home Assistant. With `2026.12.3-direct.1` installed, changing an SLZB-MR5U from **Release + Dev** to **Release** removed the offer of a development radio build.

## Not checked on hardware

- The install action inside a running Home Assistant. The hardware check called the same functions directly, because the action refuses to reinstall the current version. The action itself is covered by the tests above.
- An update that changes the version.
- Devices with a login, and models other than the SLZB-MR5U.

## Sources for the upload

- The vendor manual documents installing an `-ota.bin` file, the file for each model, and that `-full.bin` files are for USB only: [Firmware update](https://smlight.tech/support/manuals/books/slzb-os/).
- The web interface of SLZB-OS 3.4.8 posts that file to `/esp32update` as the multipart field `update`.
- The vendor manual lists `POST /api/v3/ota/upload` as the replacement since 3.5.0: [API v3](https://smlight.tech/support/manuals/books/slzb-os/page/api-v3-rest-and-websocket).
