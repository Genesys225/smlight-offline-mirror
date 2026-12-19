# Validation and test evidence

This document summarizes what was validated for the `2026.12.2-mirror.2` release (2026-12-19), which preserves the `2026.12.2-mirror.1` baseline below, and what remains operator-verified during rollout.

## Automated checks — passed (`2026.12.2-mirror.2`)

### `smlight` integration (against `home-assistant/core` tag `2026.12.2`, commit `9bb855bb1b7c3ac0427c71e3f6a77af9b6a27dcd`)

Environment: CPython `3.14.10`, `uv==0.13.8`, `pytest==9.2.0`, `ruff==0.17.5`, `mypy==2.4.1`, `pylint==4.1.4`, `pysmlight==0.6.3`, `bleak-smlight==1.1.0`.

| Check | Result |
|-------|--------|
| `pytest tests/components/smlight/ --cov=homeassistant.components.smlight` | **196 passed** (up from 186 in `-mirror.1` and 158 on the unmodified tag), 44 snapshots passed, **100% line coverage** across all 15 integration modules (998 statements) |
| `ruff check homeassistant/components/smlight tests/components/smlight` | **All checks passed** |
| `ruff format --check homeassistant/components/smlight tests/components/smlight` | **29 files already formatted** |
| `mypy --num-workers=4 homeassistant/components/smlight` | **Success: no issues found in 15 source files** |
| `pylint homeassistant/components/smlight --score=y` | **10.00/10**, zero warnings/errors |
| `python -m script.hassfest --integration-path homeassistant/components/smlight` | **Invalid integrations: 0** |
| Runtime loader check (`enable_custom_integrations` + `hass_config_dir` on exported `custom_components/smlight`) | Resolves `custom_components.smlight` (`overwrites_built_in=True`, version `2026.12.2-mirror.2`), sets up all platforms, and injects `FirmwareCatalog` with the prefixed `base_url` |

New tests added in `-mirror.2` (all `-mirror.1` tests retained):

- Reconfigure pre-fill, persistence, and trailing-slash normalization for prefixed mirror catalog URLs (`https://ha.example.com/slzb-mirror/services/api/slzb-06x-ota.php`) in `test_config_flow.py`.
- Rejection of prefixed path traversal (`/slzb/../mirror`), `.` segments, percent-encoded traversal (`%2e%2e`), encoded slashes (`%2f`), and duplicate separators (`//`) before probing the device in `test_config_flow.py`.
- End-to-end `Api2` + `FirmwareCatalog` + `aioclient_mock` `update.install` with a prefixed catalog URL in `test_update.py`: verifies Home Assistant requests `/slzb-mirror/services/api/slzb-06x-ota.php` and sends `fwUrl=https://ha.example.com/slzb-mirror/firmware/slzb06x/core/slzb-06-v2.7.5-ota.bin` to `/api2`.

### Mirror app, schemas, and layout

- `slzb_mirror/default.conf.template` is **unchanged** from the PoC-validated template: SHA-256 `2654433edf01fb46c363a65a9b7990f478de5f4f52a6cae3eace82977c1da423`. Prefix stripping is performed by the edge reverse proxy, so validated backend root routing is untouched.
- `slzb_mirror/config.yaml` (app `1.1.0`) validated against Home Assistant Supervisor's `SCHEMA_APP_CONFIG` and `SCHEMA_APP_CONFIG_QUIET`, including the extended `match(...)` regex for optional path prefixes; `repository.yaml` validated against `SCHEMA_REPOSITORY_CONFIG`; generated git-repository app slug and image name validated (`SLUG_MAX_LENGTH`, `docker_image`).
- `hacs.json` and `custom_components/smlight/manifest.json` (`2026.12.2-mirror.2`) validated against HACS's `HACS_MANIFEST_JSON_SCHEMA`, `INTEGRATION_MANIFEST_JSON_SCHEMA`, and `INTEGRATION_MANIFEST_CATEGORIES_SCHEMA`.
- POSIX shell syntax (`sh -n`) and `shellcheck` pass for `18-slzb-options.sh` and `slzb-entrypoint` (`shellcheck -x -P slzb_mirror/rootfs`).
- Supervisor repository discovery (`StoreData._find_app_configs` pattern `**/config.*`, excluding dot-directories and `rootfs`) matches only `slzb_mirror/config.yaml`; the added `slzb_mirror/examples/` files do not match `config.*`.
- All 12 JSON and 4 YAML files parse cleanly, and all 30 relative Markdown links and anchors across 7 Markdown files resolve.

### Ephemeral Docker HTTPS reverse-proxy & path-prefix checks (against live SMLIGHT feed)

Topology: isolated Docker bridge (`172.31.255.0/24`), ephemeral test CA + SAN certificate (`slzb-mirror.example.com`, `ha.example.com`), the real `slzb_mirror/Dockerfile` image (`slzb_mirror/config.yaml` env injected as Supervisor does), a single mock HA host IP (`:8123` mock HA/WebSocket server + `:8099` TCP forwarder to the mirror container's `:80`), and client containers resolving the example hostnames to the edge proxy IP (simulating split-horizon DNS). All test containers, networks, and images were removed afterward.

| Check | Result |
|-------|--------|
| Origin-only regression (`mirror_public_origin: "https://slzb-mirror.example.com"`) | `nginx -t` OK; `/var/cache/nginx/slzb → /data/cache/slzb`; `/healthz → 200 ok`; direct plain HTTP without `X-Forwarded-Proto` → `308 https://slzb-mirror.example.com/services/api/slzb-06x-ota.php?type=ESPs3` |
| Dedicated raw Nginx HTTPS proxy (`examples/nginx/dedicated-host.conf`) | `nginx -t` OK; port 80 → `308 https://…`; HTTPS `?type=ESPs3` `200 MISS → 200 HIT` with all 16 links under `https://slzb-mirror.example.com/firmware/slzb06x/` (`v3.4.8` & `v3.3.1` present); follow-link `GET` of `slzb-os-u-v3.4.8-ota.bin` → exact 4,354,144 bytes, SHA-256 `d6ca6dac…42c6828`; `HEAD → HIT`; `Range: bytes=0-1023 → 206` (1,024 bytes, byte-identical prefix); `POST → 403`; `/manifest.json → 404` |
| Shared HA raw Nginx HTTPS proxy (`examples/nginx/shared-ha-prefix.conf`) | `nginx -t` OK; `/ → mock HA :8123` (`200`, `X-Mock-Backend: homeassistant`); HTTP/1.1 WebSocket upgrade `/api/websocket → 101 Switching Protocols`; `/slzb-mirror/healthz → 200 ok`; `/slzb-mirror/services/api/slzb-06x-ota.php?type=ESPs3` `200 MISS → 200 HIT` with all 16 links under `https://ha.example.com/slzb-mirror/firmware/slzb06x/`; follow-link `GET` stripped `/slzb-mirror/` to `/firmware/slzb06x/core/slzb-os-u-v3.4.8-ota.bin` on the backend (verified in `slzb_cache` access log) with exact SHA-256; `HEAD HIT`; `Range 206`; `POST 403`; `/slzb-mirror/manifest.json → 404` |
| Nginx Proxy Manager snippet (`examples/nginx-proxy-manager/shared-ha-prefix-advanced.conf`) | Validated in an NPM-equivalent `server {}` context alongside NPM's default `location /` (`proxy.conf` headers): `nginx -t` OK, `/slzb-mirror/` prefix stripped and links rewritten, `/` still routed to HA |
| Caddy HTTPS proxies (`examples/caddy/dedicated-host.Caddyfile`, `shared-ha-prefix.Caddyfile`) | `caddy validate` OK for both; live HTTPS checks passed for dedicated (`MISS → HIT`, follow-link SHA-256, `HEAD HIT`, `Range 206`, `POST 403`, `404`) and shared prefix (`HIT` from warm backend cache → `HIT`, `/ → HA`, WebSocket `101`, prefixed follow-link SHA-256, `HEAD`/`Range`/`403`/`404`) |
| Cache correctness & isolation | Per-host cache keys (`$host$request_uri`) verified on one backend: `Host: first.example.com` and `Host: second.example.com` each produced an independent `MISS` (both rewritten to `${MIRROR_PUBLIC_ORIGIN}/firmware/`), then `HIT` on repeat. Caddy shared reused the cache populated via Nginx (`HIT`). |
| LAN-only ACL | Disallowed source subnet (`allow 192.0.2.0/24; deny all;` vs. Docker client subnet) → `403` |
| Invalid `mirror_public_origin` rejection | All **28** invalid values failed closed at startup with `18-slzb-options.sh: ERROR:` (tested via both `/data/options.json` and `MIRROR_PUBLIC_ORIGIN` env): `http://`, `ftp://`, embedded credentials (`user:pass@`, `user@`), query (`?`), fragment (`#`), trailing slash on origin or prefix, duplicate separators (`//`), `.` / `..` segments, hidden (`.well-known`) segment, percent-encoded traversal (`%2e%2e`) or slash (`%2f`), leading/trailing hyphen segments, space/tab/newline/backslash, ports `0` / `65536` / `99999`, empty value |
| Valid origin/prefix forms | Rendered exact `${origin}/firmware/` link prefixes for `https://slzb-mirror.example.com`, `https://slzb-mirror.example.com:8443`, `https://ha.example.com/slzb-mirror`, and `https://ha.example.com:8443/iot/slzb_mirror.v1` |

## Prior `2026.12.2-mirror.1` baseline (2026-12-19)

The initial release passed **186 tests** (44 snapshots, 100% line coverage), ruff/format/mypy/pylint/hassfest, pristine Core `2026.12.2` overlay tests, and ephemeral Docker Nginx checks covering `?type=ESPs3` `MISS → HIT`, 16 rewritten links, `slzb-os-u-v3.4.8-ota.bin` SHA-256 and `Range 206`, cache persistence across container restart, `POST → 403`, `/manifest.json → 404`, plain HTTP → `308`, and fail-closed startup on `http://…`, path suffix, and embedded credentials. In `-mirror.1`, `mirror_public_origin` accepted origin-only values; `-mirror.2` keeps those values working unchanged and adds the optional safe path prefix.

## Real-feed proof-of-concept evidence (2026-12-19)

The Nginx mirror configuration was exercised against the live `updates.smlight.tech` feed and artifacts through a TLS logging relay:

- All 8 catalog query shapes (`type=ESP`, `type=ESPs3`, `type=ZB&format=slzb&device=28|23&idx=0|1`, `ch=0|1`) returned valid JSON with `MISS → HIT` caching and zero repeat upstream calls.
- Real-feed `304` revalidation (`REVALIDATED`, 0 body bytes) after the 60s TTL, immediate `EXPIRED` refresh on upstream mutation, and `STALE` catalog serving during upstream `503`.
- Link rewriting per `Host` without cache collision; plain HTTP `→ 308`; `POST → 403`; non-curated `/manifest.json` `→ 404` with zero upstream calls; fail-closed `504` on uncached binaries during upstream outage; negative CA control `→ 502`.

Reference SHA-256 hashes verified on both `MISS` and `HIT` (SMLIGHT publishes no signed manifests or hashes; re-verify against direct upstream TLS before relying on them):

| Artifact | Size (bytes) | SHA-256 |
|----------|-------------:|---------|
| `slzb-os-u-v3.4.8-ota.bin` | 4,354,144 | `d6ca6dac15674d8da9881d292c57c48fe41c42a8c88dc671046fa51fa42c6828` |
| `slzb-os-u-v3.3.1-ota.bin` | 3,802,448 | `e89924b0799c516ce86b8684d79b489e464718e40c2544aaa457cf2c745f7312` |
| `slzb07Mg24_zigbee_ncp_9.1.2.0_115200.gbl` | 242,008 | `07c78606b075e52fa82323760652e8483c62064091c9420a2fd75e1d91ae59ce` |
| `slzb07Mg24_openthread_rcp_2.7.2.0_460800.gbl` | 122,564 | `74146c2f4e48ab3ef5f6dfa4cfaa1263563020930060c8941e3414cb756d9f06` |

## Not performed by automated validation

- Installing the app or override on a live Home Assistant OS system, adding the repository through the Home Assistant App Store UI, or clicking through the Nginx Proxy Manager web UI (the NPM Advanced snippet was validated in an equivalent Nginx `server` context).
- A full firmware flash/reboot of a physical SLZB coordinator from the HA update entity using a prefixed HTTPS `fwUrl` (a bounded non-flashing HTTPS `fwUrl` probe on SLZB-MR5U `v3.3.1` confirmed TLS download start without flashing in `-mirror.1`).
- Installing a private root CA certificate on physical SLZB hardware; the Docker HTTPS checks used an ephemeral test CA trusted by the test client.
- Zigbee/Thread/Z-Wave radio flashing, SMHUB updates, or Mode C transparent `updates.smlight.tech` TLS interception.

Operators should perform the pre-staging, SHA-256 verification, device backup, and health checks in [`slzb_mirror/DOCS.md`](../slzb_mirror/DOCS.md) on a non-production coordinator first.
