# Validation and test evidence

This document summarizes what was validated for the `2026.12.2-mirror.3` release (2026-12-19), which preserves the `2026.12.2-mirror.2` and `2026.12.2-mirror.1` baselines below, and what remains operator-verified during rollout.

## `2026.12.2-mirror.3` — `/data` startup permission fix (mirror app `1.1.1`, 2026-12-19)

Release `2026.12.2-mirror.3` changes only the `slzb_mirror` Supervisor app (`1.1.0` → `1.1.1`). The `smlight` custom integration is unchanged from `2026.12.2-mirror.2` (`manifest.json` remains `2026.12.2-mirror.2`); its full test/lint gate was re-run on the release tree.

### Root cause and exact reproduction

Owner-reported startup failure after setting `MIRROR_PUBLIC_ORIGIN=https://assistant.lan/slzb-mirror`:

```text
18-slzb-options.sh: using MIRROR_PUBLIC_ORIGIN=https://assistant.lan/slzb-mirror
chmod: /data: Permission denied
```

- **Exact failing operation:** `chmod 0755 /data` at `slzb_mirror/rootfs/etc/nginx/docker-entrypoint.d/18-slzb-options.sh:58` (pre-fix).
- **Why it fails on Home Assistant OS:** Supervisor bind-mounts the app's host data directory (`root:root`, `0755`) at `/data` (`supervisor/docker/app.py`, `PATH_PRIVATE_DATA`) and loads `slzb_mirror/apparmor.txt` (`security_opt: apparmor=slzb_mirror`) while running the container as root (`User` unset). The AppArmor profile grants `/data/ r,` (read-only on the directory itself) and `/data/cache/ rw,` + `/data/cache/** rwkl,`. AppArmor mediates `chmod(2)` by requiring **`w` on the target inode itself**, so `chmod("/data", 0755)` is denied with **`EACCES` (`Permission denied`)** even for UID 0 with `CAP_CHOWN`/`CAP_DAC_OVERRIDE`. Under `set -eu`, the entrypoint aborts before creating the cache symlink or starting Nginx.
- **Why plain Docker did not catch it in `-mirror.2`:** without AppArmor, UID 0 on a `root:root` `0755` `/data` succeeds at `chmod 0755 /data` (silently overriding Supervisor directory modes such as `0700`). Non-root execution (`--user 101:101`) on a root-owned `0755` `/data` fails the same `chmod` with `EPERM` (`Operation not permitted`), and a read-only `/data` mount fails it with `EROFS` (`Read-only file system`).
- **Ephemeral reproduction (pre-fix image, root-owned `/data` with `options.json` + existing `cache/slzb`):**
  - AppArmor denial model via `strace -f -e trace=chmod,fchmodat -e inject=chmod:error=EACCES:when=1`: produced `chmod("/data", 0755) = -1 EACCES (Permission denied)` → `chmod: /data: Permission denied`, exit code `1`, matching the owner's log byte-for-byte.
  - Non-root (`--user 101:101`) on `root:root` `0755` `/data`: `chmod: /data: Operation not permitted`, exit code `1`.
  - Root on read-only `/data` mount (`:ro`): `chmod: /data: Read-only file system`, exit code `1`.
  - Kernel AppArmor policy loading on a live host was intentionally not performed; enforcement compatibility was verified via the policy audit, `apparmor_parser -Q -K` compilation, and syscall tracing below.

### Entrypoint fix (`18-slzb-options.sh`, app `1.1.1`)

- Removed `chmod 0755 /data` entirely; `/data` and `/data/options.json` are never `chmod`ed or `chown`ed.
- Reject non-directory existing paths at `/data/cache` or `/data/cache/slzb` with an explicit `18-slzb-options.sh: ERROR:` before `mkdir -p`.
- Only when running as UID 0 (the published image's actual user model: root master + `nginx` workers, matching Supervisor): `chmod 0755 /data/cache /data/cache/slzb` and, after the unchanged `/var/cache/nginx/slzb` symlink/migration block, `chown -R nginx:nginx /data/cache/slzb` (never `/data` or the `/data/cache` parent).
- When running as non-root (for example `--user 101:101`), skip `chmod`/`chown` and verify `[ -w /data/cache/slzb ]`, failing with an actionable error if the pre-provisioned cache is not writable.
- `apparmor.txt`, `default.conf.template` (SHA-256 `2654433edf01fb46c363a65a9b7990f478de5f4f52a6cae3eace82977c1da423`), `config.yaml` sandbox flags, and all HTTPS-only / path-prefix validation rules are unchanged.

### Ephemeral startup & permission regression matrix — passed

Environment: Docker Engine `29.9.2` on Linux `7.0.0`, real `slzb_mirror/Dockerfile` image (`slzb-mirror:test`), HA-style `/data` fixtures (`root:root` `0755` or `0700`, `options.json` with `https://assistant.lan/slzb-mirror`, existing cache entries).

| Scenario | Result |
|----------|--------|
| First start as root (`0755 root:root` `/data`, `options.json` only) | **PASS** — `nginx -t` OK; `Configuration complete; ready for start up`; `/data` stays `0755 0:0`; `/data/cache` `0755`; `/data/cache/slzb` `0755 101:101`; `/var/cache/nginx/slzb → /data/cache/slzb`; rendered `default.conf` contains `https://assistant.lan/slzb-mirror/firmware/` |
| `/data` mode preservation (`0700 root:root`) | **PASS** — `/data` remains `0700 0:0` after entrypoint (`nginx -t` OK); operator note added that `/data` must stay traversable (`0755`, the Supervisor default) for `nginx` workers |
| Restart / existing root-owned cache (`0600 root:root` file under `/data/cache/slzb`) | **PASS** — cached bytes preserved; `/data/cache/slzb` tree chowned to `101:101`; `/data` unchanged |
| Legacy container-local `/var/cache/nginx/slzb` directory | **PASS** — logged migration into `/data/cache/slzb`, contents preserved and chowned to `nginx:nginx`, replaced with symlink |
| Non-root (`--user 101:101`) with `root:root` `0755` `/data` and `/data/cache`, `nginx`-owned `/data/cache/slzb`, writable `/var/cache/nginx`, `/etc/nginx/conf.d`, `/run` | **PASS** — `/data` and `/data/cache` remain `root:root`; symlink + `envsubst` rendered; `nginx -t` OK |
| Non-root (`--user 101:101`) with non-writable `root:root` `/data/cache/slzb` | **PASS** — fails fast with `18-slzb-options.sh: ERROR: /data/cache/slzb is not writable by uid 101; pre-create it writable by nginx or run as root` |
| Read-only `/data` parent (`:ro`, existing `cache/` mountpoint) + separate writable `/data/cache` mount | **PASS** — starts cleanly without touching `/data`; `/data/cache/slzb` created as `0755 nginx:nginx` |
| Regular file at `/data/cache` or `/data/cache/slzb` | **PASS** — fails closed with `18-slzb-options.sh: ERROR: … exists and is not a directory` |
| `strace -f` audit of mutating syscalls (`chmod`, `chown`, `mkdir`, `unlink`, `symlink`, `rename`) on first start and restart | **PASS** — zero effective mutating syscalls on `/data` or `/data/options.json` (only non-mutating `mkdir("/data/", …) = EEXIST` probes from `mkdir -p`); all `/data` mutations confined to `/data/cache` |
| Origin validation matrix | **PASS** — all **29** invalid origins rejected at startup via both `/data/options.json` and `MIRROR_PUBLIC_ORIGIN` env (empty string in `options.json` fails closed on the `https://` scheme check); exact `${origin}/firmware/` prefixes rendered for **5** valid forms including `https://assistant.lan/slzb-mirror` |

### Schemas, AppArmor, shell, and layout — passed

- `slzb_mirror/config.yaml` (app `1.1.1`) validated against Supervisor `SCHEMA_APP_CONFIG` and `SCHEMA_APP_CONFIG_QUIET`; `repository.yaml` against `SCHEMA_REPOSITORY_CONFIG`; slug length and `docker_image` checks; `privileged: []`, `map: []`, `apparmor: true`, and all API/`full_access` flags `false` verified unchanged.
- `apparmor.txt` audited to confirm `/data/ r,` (no `w` on `/data/`, no `/data/**` rule), `/data/options.json r,`, `/data/cache/ rw,`, `/data/cache/** rwkl,`, and `capability chown,`; `apparmor_parser -Q -K -I /etc/apparmor.d slzb_mirror/apparmor.txt` compiles cleanly.
- Static hook audit confirms no `chmod`/`chown` targets `/data` or recursively `chown`s `/data/cache`; `0755` executable bits preserved; `sh -n` and `shellcheck -x -P slzb_mirror/rootfs` pass for `18-slzb-options.sh` and `slzb-entrypoint`.
- `hacs.json` and `custom_components/smlight/manifest.json` (`2026.12.2-mirror.2`) pass `HACS_MANIFEST_JSON_SCHEMA`, `INTEGRATION_MANIFEST_JSON_SCHEMA`, and `INTEGRATION_MANIFEST_CATEGORIES_SCHEMA`.
- Supervisor store discovery matches only `slzb_mirror/config.yaml`; all **12 JSON** and **4 YAML** files parse; all **30 relative Markdown links and anchors** across **7 Markdown files** resolve.

### Live ephemeral Docker HTTPS reverse-proxy checks (against live SMLIGHT feed) — passed

Topology: isolated Docker bridge (`172.31.255.0/24`), ephemeral test CA + SAN certificate (`slzb-mirror.example.com`, `ha.example.com`, `assistant.lan`), mirror containers using HA-style `root:root` `0755` `/data` volumes, mock HA host (`:8123` HTTP/WebSocket + `:8099` TCP forwarder), and client containers resolving test hostnames to the edge proxy IP. All test containers, networks, and temporary fixtures were removed afterward.

| Check | Result |
|-------|--------|
| Dedicated raw Nginx (`examples/nginx/dedicated-host.conf`, `https://slzb-mirror.example.com`) | **PASS** — backend `nginx -t`, symlink, `/healthz`, plain HTTP `→ 308`; edge `nginx -t`, HTTP `→ 308`; HTTPS catalog `MISS → HIT` with 16 links under `https://slzb-mirror.example.com/firmware/slzb06x/`; follow-link `slzb-os-u-v3.4.8-ota.bin` exact 4,354,144 bytes, SHA-256 `d6ca6dac…42c6828`; `HEAD HIT`; `Range 206` (1,024 bytes, byte-identical); `POST 403`; `/manifest.json 404` |
| Container replacement on existing `/data` | **PASS** — fresh container on the same `root:root` `0755` `/data` volume serves both catalog and firmware from persistent cache (`HIT`); `/data` unchanged |
| Shared HA raw Nginx (`examples/nginx/shared-ha-prefix.conf`, `https://ha.example.com/slzb-mirror`) | **PASS** — catalog `MISS → HIT`, 16 prefixed links, follow-link SHA-256, `HEAD`/`Range 206`/`403`/`404`, `/ → HA :8123`, WebSocket `101`, prefix stripping verified in `slzb_cache` access log |
| Owner origin on shared HA raw Nginx (`https://assistant.lan/slzb-mirror`) | **PASS** — catalog `MISS → HIT`, all 16 links under `https://assistant.lan/slzb-mirror/firmware/slzb06x/`, follow-link SHA-256 + 4,354,144 bytes, `HEAD HIT`, `Range 206`, `POST 403`, `404`, `/ → HA`, WebSocket `101`, backend log confirms `/slzb-mirror/` stripped |
| Per-host cache-key isolation (`assistant.lan` backend) | **PASS** — `Host: first.example.com` and `Host: second.example.com` each `MISS` then `HIT`, both rewriting to `https://assistant.lan/slzb-mirror/firmware/` |
| Nginx Proxy Manager Advanced snippet (`shared-ha-prefix-advanced.conf` for `assistant.lan`) | **PASS** — `nginx -t` OK in NPM-equivalent `server {}` context alongside `location / → HA`; prefixed catalog `HIT → HIT`, links, SHA-256, `Range 206`, `/ → HA`, WebSocket `101` |
| Caddy (`dedicated-host.Caddyfile` for `slzb-mirror.example.com`, `shared-ha-prefix.Caddyfile` for `assistant.lan`) | **PASS** — dedicated backend `MISS → HIT` and shared backend `HIT → HIT`, all link/SHA-256/`HEAD`/`Range`/`403`/`404`/HA/WebSocket checks passed |
| LAN-only ACL | **PASS** — disallowed source subnet → `403` |

### Integration baseline re-verified (unchanged from `2026.12.2-mirror.2`)

Overlay diff confirmed `custom_components/smlight/` and `tests/components/smlight/` are identical to `-mirror.2`. Re-run against `home-assistant/core` `2026.12.2` (`9bb855bb1b7c3ac0427c71e3f6a77af9b6a27dcd`), CPython `3.14.10`:

- `pytest tests/components/smlight/ --cov=homeassistant.components.smlight`: **196 passed**, **44 snapshots passed**, **100% line coverage** (998 statements, 0 missed).
- `ruff check` and `ruff format --check`: **passed** (29 files already formatted).
- `mypy --num-workers=4`: **0 issues** in 15 source files.
- `pylint --score=y`: **10.00/10**.
- `python -m script.hassfest --integration-path homeassistant/components/smlight`: **0 invalid integrations**.

## Prior `2026.12.2-mirror.2` baseline (2026-12-19)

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
