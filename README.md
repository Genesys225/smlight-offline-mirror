# SMLIGHT Direct Upload for Home Assistant

Updates SMLIGHT SLZB coordinators that have no Internet access, from the normal Home Assistant update dialog.

SLZB-OS downloads its own updates, so a coordinator on an isolated network cannot be updated from Home Assistant. This custom integration lets Home Assistant do that work: it downloads the firmware from SMLIGHT, verifies it, and uploads it to the device over the connection it already has.

You need no mirror, proxy, DNS override, firewall rule or extra app. Home Assistant needs Internet access; the coordinator only needs to be reachable from Home Assistant.

> Releases up to `2026.12.2-mirror.6` used a firmware mirror instead. See [Coming from the mirror releases](#coming-from-the-mirror-releases).

## Install

1. In Home Assistant, open the Marketplace (HACS in older versions), then **⋮ → Custom repositories**.
2. Add `https://github.com/Genesys225/smlight-offline-mirror` as an **Integration**.
3. Download **SMLIGHT Direct Upload** and restart Home Assistant.

Existing SMLIGHT devices keep their settings and credentials. The integration replaces the built-in `smlight` integration while it is installed. To go back, remove `custom_components/smlight` and restart.

## Update a device

Open the **Core firmware** update entity and choose **Install**, as before. To install another version, use the `update.install` action with `version`.

Home Assistant then:

1. Downloads the image over HTTPS, from `smlight.tech` or its subdomains only, without following redirects.
2. Verifies the image. It must be a complete OTA image for the chip of your model, and its embedded SHA-256 must match.
3. Uploads it to the device's own "update from a file" address, with the stored login. The progress bar shows the upload.
4. Checks that the uploaded bytes have the same SHA-256 as the download.
5. Waits up to five minutes for the device to return with the new version, the same identity, and all of its radios.

If any step fails, the action reports why. Nothing is sent to the device before step 2 has passed.

## Firmware channel

Updates follow the channel selected on the device, under **Firmware update options** in its web interface: **Release**, **Dev**, or **Release + Dev**. The **Firmware channel** sensor shows that selection as Stable, Development, or Stable and development. Firmware that does not report a selection uses the channel of the installed version.

**Release + Dev** also offers development builds, for the core and the radios. SLZB-OS can have it selected after an update from a version without this setting. Select **Release** to get stable versions only.

## What it does not do

- **Radio firmware.** Zigbee, Thread and Z-Wave updates still use the device's own download, exactly as in Home Assistant.
- **SLZB-OS 3.5.0 and later.** That version replaces the upload address and its login. Devices on it use their own download, so an isolated device on 3.5.0 or later cannot be updated by this release. An update *to* 3.5.0 still works.
- **Signed firmware.** SMLIGHT publishes no signatures or checksums. The checks prove that the file is undamaged and came from SMLIGHT's server over HTTPS, not who built it.

## Compatibility

| | |
|---|---|
| Home Assistant Core | `2026.12.3` |
| Devices | SLZB models supported by Home Assistant, on SLZB-OS before 3.5.0 |
| Tested on hardware | SLZB-MR5U with SLZB-OS 3.4.8 |

The integration is a copy of the one in Core `2026.12.3`, so Home Assistant no longer updates it for you. Check for a matching release before you upgrade Core. See [Rebasing](docs/rebasing.md) and [Validation](docs/validation.md).

## Coming from the mirror releases

1. Update to this release and restart Home Assistant.
2. The **Firmware catalog URL** field is gone. A saved URL is ignored, and every device uses the SMLIGHT catalog.
3. Uninstall the **SLZB Offline Mirror** app and remove its app repository.
4. Remove the proxy route, DNS override and firewall rule you made for the mirror.

The mirror releases stay available under their tags.

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). This project is not affiliated with SMLIGHT.
