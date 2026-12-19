# SMLIGHT Offline Mirror for Home Assistant

Offline-capable SLZB-OS firmware updates for SMLIGHT SLZB Zigbee/Thread coordinators in Home Assistant.

This repository contains two separate deployables that work together:

1. **`custom_components/smlight`** — a shadowing custom integration vendored from Home Assistant Core **`2026.12.2`** with a minimal patch that adds a per-device **Firmware catalog URL** (`catalog_url`) option in the Reconfigure flow. Every config entry defaults to the stock SMLIGHT catalog (`pysmlight.const.FW_URL`, `https://updates.smlight.tech/services/api/slzb-06x-ota.php`); only entries you explicitly point at a mirror use that mirror.
2. **`slzb_mirror/`** — a sandboxed, read-only Home Assistant OS Supervisor app running pinned `nginx:1.30.9-alpine`. It caches the SMLIGHT OTA catalog and SLZB-OS firmware images and rewrites catalog download links to your local HTTPS mirror origin (optionally under a path prefix such as `https://ha.example.com/slzb-mirror`) so coordinators on an isolated IoT VLAN can download firmware without internet egress.

The mirror server never runs inside Home Assistant Core's Python process: it has its own lifecycle, disk cache, TLS verification, and rollback boundary.

## Features

- **Stock behavior by default:** entries without `catalog_url` (or with an empty value) use `https://updates.smlight.tech/services/api/slzb-06x-ota.php`. Adding the override does not change existing devices until you edit them.
- **Per-entry Reconfigure field:** pre-fills the stock URL when unset and the saved URL when set; validates HTTPS scheme, host, port, path (`/services/api/slzb-06x-ota.php`, optionally under a safe path prefix), and rejects embedded credentials, query strings, fragments, duplicate separators, and dot/encoded traversal segments.
- **Credential preservation:** saving Reconfigure merges `{host, catalog_url}` into the existing entry data, preserving stored `username`/`password` and carrying the catalog URL across the re-authentication step if prompted.
- **Multi-entry isolation:** each config entry gets its own `FirmwareCatalog` instance sharing Home Assistant's managed `aiohttp` session; editing one SLZB device never changes another.
- **Normal update-entity UX:** `update.install`, release notes, progress events (`ZB_FW_prgs`), and specific-version install (`version: "vX.Y.Z"`) work unchanged, with `fwUrl` pointing at the mirror for mirror-configured entries.
- **Read-only caching mirror:** serves only `GET`/`HEAD` on `/healthz`, `/services/api/slzb-06x-ota.php`, and `/firmware/slzb06x/`. `POST` returns `403`, unknown paths return `404` with zero upstream calls, and plain HTTP without `X-Forwarded-Proto: https` returns `308`.
- **Offline-ready cache:** 60-second catalog TTL with synchronous revalidation and `STALE`-on-error; immutable firmware binaries cached for 365 days (`max_size=2g`, `inactive=180d`) with `Range` (`206`) support and per-host cache keys. Pre-stage both the target and previous firmware versions for offline updates and rollbacks.
- **Verified upstream TLS & HA OS sandbox:** Nginx verifies `updates.smlight.tech`'s certificate chain; the Supervisor app runs with AppArmor, no host networking, no mapped host folders, and no Home Assistant/Supervisor/Auth/Docker API access.
- **Production HTTPS reverse-proxy examples:** ready-to-adapt [raw Nginx, Nginx Proxy Manager, and Caddy configs](slzb_mirror/examples/README.md) for either a dedicated hostname (`https://slzb-mirror.example.com`) or a shared Home Assistant hostname with path prefix (`https://ha.example.com/slzb-mirror`), including LAN-only ACLs, certificate/SNI/Host handling, WebSocket headers, and exact prefix stripping.

## Scope and limitations

- **Pinned to Home Assistant Core `2026.12.2`:** manifest version `2026.12.2-mirror.2` (mirror app `1.1.3`), with upstream pins `pysmlight==0.6.3` and `bleak-smlight==1.1.0`. Shadowing `smlight` in `custom_components/` stops Home Assistant from updating this integration automatically; follow the [upgrade/rebase policy](docs/rebasing.md) before upgrading Core.
- **SLZB-OS core OTA catalog only:** covers `/services/api/slzb-06x-ota.php` and `/firmware/slzb06x/` for models supported by `pysmlight` (SLZB-06x / MRx / MRxU / Ultima). Zigbee/Thread/Z-Wave radio updates read the same catalog when configured, but radio flashing is outside the validated scope of this project.
- **Not covered:** SMHUB OTA (`manifest.json`, `.raucb`), GitHub-hosted `slzb-os-apps`, SMLIGHT telemetry, USB web-flasher recovery, and the SLZB Web UI's built-in "Check for updates" button (which hardcodes `updates.smlight.tech` on the device). Trigger updates from Home Assistant's `update` entity or upload a downloaded `.bin` manually in the SLZB Web UI.
- **Publisher authenticity:** SMLIGHT publishes no signed catalog or checksums. The mirror guarantees byte-for-byte fidelity to upstream over verified TLS; verify SHA-256 hashes of pre-staged images yourself (see [reference hashes](docs/validation.md)).
- **Validation boundary:** the integration test suite (196 tests), linters, type checks, hassfest, and ephemeral Docker HTTPS reverse-proxy checks (raw Nginx and Caddy, origin-only and path-prefixed) against the real vendor feed have passed. See [`docs/validation.md`](docs/validation.md) for what has and has not been exercised on physical hardware.

## Requirements

- **Home Assistant Core `2026.12.2`** (Python `>=3.14.2` on the host/container).
- For the packaged mirror app: **Home Assistant OS** with a healthy Supervisor (`amd64` or `aarch64`).
- A local HTTPS reverse proxy (for example Nginx, Nginx Proxy Manager, or Caddy) with a certificate **trusted by both Home Assistant and your SLZB coordinator** — either for a dedicated mirror hostname (`slzb-mirror.example.com`) or your existing Home Assistant hostname (`ha.example.com`, reusing its certificate via an optional `/slzb-mirror` path prefix) — plus local DNS and firewall rules if the SLZB device sits on an isolated IoT VLAN. Home Assistant Core itself does not route `/slzb-mirror/`; the external proxy does.
- For development/rebasing: `git`, `uv==0.13.8`, and Docker (for mirror checks).

## Installation

Both deployables are installed and managed entirely through the Home Assistant UI (HACS and the App store). No SSH access, `scp`, or manual file copying is required.

### 1. Install the `smlight` custom integration (HACS)

1. In Home Assistant, open **HACS → ⋮ → Custom repositories**.
2. Add `https://github.com/Genesys225/smlight-offline-mirror` with category **Integration** and close the dialog.
3. Find **SMLIGHT Offline Mirror** in HACS, open it, and click **Download** (**Install** in older HACS versions).
4. Restart Home Assistant via **Settings → System → ⋮ → Restart Home Assistant** so the custom integration loads.

#### Verify stock defaults first

After restarting, open **Settings → Devices & services → SMLIGHT SLZB** and confirm all existing devices load normally without re-authentication prompts. Until you edit an entry, none has `catalog_url` stored, so every device still reads the official SMLIGHT catalog.

### 2. Install the SLZB Offline Mirror app (App store repository)

1. In Home Assistant, open **Settings → Apps → App store → ⋮ → Repositories**.
2. Add `https://github.com/Genesys225/smlight-offline-mirror` and close the dialog. Supervisor reads the root `repository.yaml` and discovers the app manifest at `slzb_mirror/config.yaml`.
3. Open **Settings → Apps → App store**, select **SLZB Offline Mirror**, and click **Install**. Supervisor clones the repository and builds the image locally from `slzb_mirror/Dockerfile`.
4. On the app's **Configuration** tab, set `mirror_public_origin` to your mirror's HTTPS origin (for example `https://slzb-mirror.example.com`, or `https://ha.example.com/slzb-mirror` when sharing Home Assistant's hostname; no trailing slash), save, and click **Start** on the **Info** tab.
5. Verify the backend responds from an allowed LAN host:
   ```sh
   curl -fsS http://<HA_HOST_IP>:8099/healthz   # -> ok
   ```

For HTTPS reverse-proxy configurations (raw Nginx, Nginx Proxy Manager, Caddy), certificate trust requirements, LAN-only access lists, local DNS overrides (no `AAAA` / type-65 ECH leaks), isolated-VLAN firewall rules, and SHA-256 pre-staging commands, see [`slzb_mirror/DOCS.md`](slzb_mirror/DOCS.md) and [`slzb_mirror/examples/`](slzb_mirror/examples/README.md).

### 3. Point one SLZB device at the mirror

1. Open **Settings → Devices & services → SMLIGHT SLZB**, select the coordinator you want to update through the mirror, and click **Configure** (Reconfigure).
2. Leave **Host** unchanged. Set **Firmware catalog URL** from the pre-filled stock URL to your mirror's catalog endpoint:
   ```text
   https://slzb-mirror.example.com/services/api/slzb-06x-ota.php
   ```
   Or, when using the shared Home Assistant hostname with the `/slzb-mirror` prefix:
   ```text
   https://ha.example.com/slzb-mirror/services/api/slzb-06x-ota.php
   ```
3. Submit. Only that config entry reloads; stored device credentials are preserved. Leave every other SLZB entry on the default stock URL unless you also want it to use the mirror. Note that updates must be triggered from Home Assistant's `update` entity: the SLZB Web UI's built-in "Check for updates" button hardcodes `updates.smlight.tech` on the device and bypasses the mirror.
4. Confirm the device's **Core firmware** update entity shows the expected installed and latest versions, and that the mirror app's **Log** tab records `GET /services/api/slzb-06x-ota.php?...` with `cache=MISS` followed by `cache=HIT`.
5. Before clicking **Install** on an isolated-VLAN coordinator, pre-stage both the target and previous firmware binaries through the mirror and verify their SHA-256 hashes ([`slzb_mirror/DOCS.md`](slzb_mirror/DOCS.md#verify-and-pre-stage-artifacts)), export a device backup, and disable automatic radio updates.

#### Troubleshooting: Reconfigure shows only "Host"

If **Configure** (Reconfigure) shows only **Host** with no **Firmware catalog URL** field, Home Assistant is still running the built-in `smlight` integration because the custom integration is not installed or has not been loaded:

1. Open **HACS** and search for **SMLIGHT Offline Mirror**. Confirm it is installed (its page shows **Update** / **Uninstall** rather than **Download**). If it is not installed, add `https://github.com/Genesys225/smlight-offline-mirror` under **HACS → ⋮ → Custom repositories** (category **Integration**) and click **Download**.
2. Restart Home Assistant via **Settings → System → ⋮ → Restart Home Assistant**. Refreshing the browser alone does not load a newly installed custom integration.
3. Re-open **Settings → Devices & services → SMLIGHT SLZB**, select the coordinator, and click **Configure**. Confirm **Firmware catalog URL** appears below **Host**, pre-filled with `https://updates.smlight.tech/services/api/slzb-06x-ota.php` (or your saved mirror URL). If it is still missing, check **Settings → System → Logs** for `smlight` setup errors.

## Upgrade and rebase policy

Each release is pinned to an exact Home Assistant Core tag and numbered `<core_version>-mirror.N` (initial release: `2026.12.2-mirror.1`; current release: `2026.12.2-mirror.6`, mirror app `1.1.3`; integration unchanged from `2026.12.2-mirror.2`).

- **Before upgrading Home Assistant Core:** check whether `homeassistant/components/smlight/` or its `pysmlight` pin changed between your current Core tag and the target tag. Rebase the patch onto the new tag, run the full test/lint suite, publish a new `-mirror.N` release, and update **SMLIGHT Offline Mirror** in HACS alongside or immediately after the Core upgrade, then restart Home Assistant.
- **If Core must be upgraded before the override is rebased:** uninstall **SMLIGHT Offline Mirror** in HACS (**HACS → SMLIGHT Offline Mirror → ⋮ → Uninstall**) and restart Home Assistant so the built-in integration loads. Stored `catalog_url` keys in config entries are ignored safely by the stock integration.
- **Upstream tracking:** re-check Home Assistant Core and `pysmlight` on each rebase; if native catalog-URL support lands upstream, retire this override.

Full step-by-step commands are in [`docs/rebasing.md`](docs/rebasing.md).

## Rollback

- **Stop using the mirror for one device:** open **Configure** (Reconfigure) on that device and set **Firmware catalog URL** back to `https://updates.smlight.tech/services/api/slzb-06x-ota.php`.
- **Remove the integration override:** in **HACS**, open **SMLIGHT Offline Mirror**, click **⋮ → Uninstall**, and restart Home Assistant. Existing config entries (including any saved `catalog_url` key) load cleanly on the built-in `smlight` integration.
- **Stop or remove the mirror app:** **Settings → Apps → SLZB Offline Mirror → Stop** (or **Uninstall**; deleting app data removes only the rebuildable cache). To remove the repository entry afterward, open **Settings → Apps → App store → ⋮ → Repositories** and delete `https://github.com/Genesys225/smlight-offline-mirror`. Revert the reverse-proxy host, local DNS override, and firewall exception when no longer needed.
- **Roll back device firmware:** because the previous SLZB-OS image was pre-staged and SHA-256-verified in the mirror cache, call `update.install` on the device's core firmware update entity with `version: "vX.Y.Z"` (the previous version), or download the `.bin` from the mirror and use **Settings and Tools → Firmware update → SLZB OS update (OTA) → Flash the custom firmware** in the SLZB Web UI.

## Development and testing

The test suite in [`tests/components/smlight/`](tests/components/smlight/) follows upstream Home Assistant Core conventions (`pytest-homeassistant`, `probatio`, `syrupy`). See [`tests/README.md`](tests/README.md) for running it inside a `home-assistant/core` `2026.12.2` checkout.

## License

Apache-2.0 — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE) for Home Assistant (`smlight`), `pysmlight` (Apache-2.0), `bleak-smlight` (MIT), and Nginx (BSD-2-Clause) attributions.
