# Validation and test evidence

This document summarizes what was validated for the `2026.12.2-mirror.6` release (2026-12-20), which preserves the `2026.12.2-mirror.5`, `2026.12.2-mirror.4`, `2026.12.2-mirror.3`, `2026.12.2-mirror.2`, and `2026.12.2-mirror.1` baselines below, and what remains operator-verified during rollout.

## `2026.12.2-mirror.6` — UI-only installation documentation correction (mirror app `1.1.3`, 2026-12-20)

Release `2026.12.2-mirror.6` corrects the published installation and operator documentation to match the owner's UI-managed deployment requirement. Neither the `smlight` custom integration (`manifest.json` remains `2026.12.2-mirror.2`) nor the `slzb_mirror` Supervisor app (`1.1.3`) changed code, configuration schema, or image contents from `2026.12.2-mirror.5`.

### Documentation changes

- **UI-only installation paths:** removed all `scp`, `/local_apps/`, and manual-copy installation/deployment instructions (including the former "Option B — Manual copy" and "recommended `/local_apps`" wording) from `README.md`, `slzb_mirror/README.md`, and `slzb_mirror/DOCS.md`. The integration is installed solely via **HACS → ⋮ → Custom repositories**; the mirror app is installed solely via **Settings → Apps → App store → ⋮ → Repositories**.
- **UI-only upgrade and rollback:** upgrade, Core-upgrade fallback, and override-removal steps now use HACS (**Download** / **Update** / **⋮ → Uninstall**) and the App store (**Reload** / **Update** / **Uninstall**) rather than deleting `/config/custom_components/smlight/` or copying bundles.
- **Reconfigure troubleshooting:** documented the observed case where **Configure** (Reconfigure) shows only **Host** because the custom integration is not installed or loaded, with UI-only steps to verify the HACS installation, restart Home Assistant (**Settings → System → ⋮ → Restart Home Assistant**), and confirm the **Firmware catalog URL** field appears.
- **HTTPS dedicated/shared-host examples:** preserved all raw Nginx, Nginx Proxy Manager, and Caddy examples unchanged; clarified that `mirror_public_origin` is set on the app's **Configuration** tab and the catalog URL on the device's **Configure** (Reconfigure) dialog.

### Schemas and repository layout — passed

- `slzb_mirror/config.yaml` (app `1.1.3`) validated against Supervisor `SCHEMA_APP_CONFIG` and `SCHEMA_APP_CONFIG_QUIET`; `repository.yaml` validated against `SCHEMA_REPOSITORY_CONFIG`; slug/image checks passed (`51a25c0e_slzb_mirror` for `https://github.com/Genesys225/smlight-offline-mirror`). Because `config.yaml` has no `image` key, Supervisor's `need_build` path builds `slzb_mirror/Dockerfile` locally on install, and `apparmor.txt` / `DOCS.md` are read from the cloned repository (`App.path_apparmor` / `App.path_documentation`).
- `hacs.json` and `custom_components/smlight/manifest.json` (`2026.12.2-mirror.2`) pass HACS's `HACS_MANIFEST_JSON_SCHEMA`, `INTEGRATION_MANIFEST_JSON_SCHEMA`, and `INTEGRATION_MANIFEST_CATEGORIES_SCHEMA`; `custom_components/smlight/` layout matches HACS `content_in_root: false` integration discovery.
- Supervisor store discovery matches only `slzb_mirror/config.yaml`; all **12 JSON** and **4 YAML** files parse; all relative Markdown links and anchors across **7 Markdown files** resolve; an automated audit confirms zero `scp`, `/local_apps`, or manual-copy deployment instructions remain in the published README and operator docs.

### Validation boundary for `2026.12.2-mirror.6`

- **Schema/layout validation only:** both published UI installation flows were validated against the Supervisor (`fb11748`) and HACS manifest schemas and repository-discovery source code, plus Markdown link/layout checks. **No live Home Assistant OS App Store UI or HACS UI installation was performed for this documentation-only release.**
- Runtime, AppArmor, and HTTPS reverse-proxy evidence for the unchanged artifacts remains exactly as recorded in the `2026.12.2-mirror.5` and prior baselines below; no containers, live systems, or physical coordinators were touched for `-mirror.6`.

## Prior `2026.12.2-mirror.5` baseline — `CAP_FOWNER`-free cache permission fix (mirror app `1.1.3`, 2026-12-20)

Release `2026.12.2-mirror.5` changes only the `slzb_mirror` Supervisor app (`1.1.2` → `1.1.3`), keeping the `-mirror.4` Nginx template-rendering fix intact. The `smlight` custom integration is unchanged from `2026.12.2-mirror.2` (`manifest.json` remains `2026.12.2-mirror.2`).

### Root cause and exact reproduction

Owner-reported repeated startup failure under the real Supervisor `slzb_mirror` AppArmor profile:

```text
18-slzb-options.sh: using MIRROR_PUBLIC_ORIGIN=https://assistant.lan/slzb-mirror
chmod: /data/cache/slzb: Operation not permitted
```

- **Why `EPERM` (`Operation not permitted`) instead of `EACCES`:** in `1.1.1`/`1.1.2`, `18-slzb-options.sh` ran `chmod 0755 /data/cache /data/cache/slzb` unconditionally as UID 0, followed by `chown -R nginx:nginx /data/cache/slzb`. On the **first** start `/data/cache/slzb` is created `root:root`, so `chmod` succeeds without `CAP_FOWNER`, and `chown` (allowed by `capability chown,`) makes `/data/cache/slzb` owned by `nginx` (`101:101`). On **every subsequent start**, `/data/cache/slzb` is already owned by `101:101`. In Linux `notify_change()`, `chmod` on an inode not owned by `current_fsuid()` requires `inode_owner_or_capable(..., CAP_FOWNER)`, which calls `security_capable(CAP_FOWNER)`. The `slzb_mirror` AppArmor profile intentionally grants only `net_bind_service`, `setuid`, `setgid`, `chown`, and `dac_override` — **not `fowner`** — so `security_capable` denies `CAP_FOWNER` and `chmod(2)` returns **`EPERM`**, aborting startup under `set -eu`.
- **Why `-mirror.3`/`-mirror.4` ephemeral validation missed it:** plain Docker's default capability set includes `CAP_FOWNER` and no AppArmor profile mediates `capable(CAP_FOWNER)`, so `chmod` on the `nginx`-owned directory succeeded as root.
- **Exact ephemeral reproduction:** pre-fix `v2026.12.2-mirror.4` image (`slzb-mirror:mirror4-repro`) with `/data/cache/slzb` already owned by `101:101` and `--cap-drop=FOWNER` (modeling AppArmor's `CAP_FOWNER` denial): prints `18-slzb-options.sh: using MIRROR_PUBLIC_ORIGIN=https://assistant.lan/slzb-mirror` then `chmod: /data/cache/slzb: Operation not permitted`, exit code `1`. The `-mirror.3` stock-HTML `/healthz` 404 reproduction (`slzb-mirror:mirror3-repro`) also still passes.
- **Bonus runtime bug caught by effective-permission checks:** previously, `/data` set to `0700 root:root` passed `nginx -t` (run as root with `CAP_DAC_OVERRIDE`) but caused every `nginx` worker cache write to fail at runtime with HTTP `500`. The entrypoint now checks `/data` traversability as `nginx` up front and fails with an explicit message naming `/data`'s mode/owner.

### Fix (`18-slzb-options.sh`, app `1.1.3`) — no `CAP_FOWNER` required

- Creates missing `/data/cache` and `/data/cache/slzb` with `mkdir -m 0755` (atomic mode at creation, no `chmod` syscall).
- When running as root, verifies effective permissions **as the `nginx` user** (`su -s /bin/sh nginx -c '[ -x … ]'` / `'[ -w … ] && [ -x … ]'`):
  - `/data` must be searchable by `nginx` (Supervisor default `0755 root:root`); if not, fails fast with an explicit `/data` mode/owner error rather than modifying `/data`.
  - `/data/cache` is `chmod 0755` **only if** `nginx` cannot search it **and** it is still owned by UID 0 (owner `chmod` never needs `CAP_FOWNER`). Non-root-owned unsearchable `/data/cache` fails with an explicit host-permission error.
  - `/data/cache/slzb`: if `nginx` cannot write/search it, `chmod 0755` runs **only if** it is still owned by UID 0 and not already `0755`, followed by `chown -R nginx:nginx` (`CAP_CHOWN`, granted). If `nginx` can already write/search it, `chown -R` runs **only if** `find /data/cache/slzb ! -user nginx` finds non-`nginx`-owned entries (for example legacy or migrated root-owned cache files).
  - If `nginx` still cannot write `/data/cache/slzb` afterward (for example a manually tightened `0555 nginx:nginx` directory or read-only mount), startup fails with an explicit `18-slzb-options.sh: ERROR:` telling the operator to restore `0755 nginx:nginx`, instead of an unhandled `chmod: … Operation not permitted`.
- **Normal restarts execute zero `chmod` and zero `chown` syscalls on `/data/cache`** (verified via `strace -f` with `--cap-drop=FOWNER`).
- `apparmor.txt` is unchanged from `-mirror.4` (`/data/` strictly read-only, `CAP_FOWNER` remains ungranted); `default.conf.template`, `slzb-entrypoint`, `25-slzb-verify-config.sh`, and all HTTPS/proxy behavior are unchanged.

### Runtime assertions and startup/permission regression matrix — passed

Environment: Docker Engine `29.9.2` on Linux `7.0.0`, real `slzb_mirror/Dockerfile` image (`slzb-mirror:test`, app `1.1.3`), HA-style `root:root` `0755` `/data` fixtures. **Every root container start in this matrix (including all live HTTPS stacks, `docker restart`, and container replacement) ran with `--cap-drop=FOWNER`** to model the AppArmor `CAP_FOWNER` denial.

| Scenario | Result |
|----------|--------|
| Pre-fix `mirror.4` restart with `nginx`-owned cache + `--cap-drop=FOWNER` | **REPRODUCED** — `chmod: /data/cache/slzb: Operation not permitted` (`EPERM`), exit `1` |
| Pre-fix `mirror.3` unrendered `default.conf` → stock Nginx `/healthz` | **REPRODUCED** — `GET /healthz` `HTTP/1.1 404 Not Found` from `/usr/share/nginx/html` |
| First start as root (`0755 root:root` `/data`, `options.json` only) + `--cap-drop=FOWNER` | **PASS** — `/data` untouched (`0755 0:0`); `/data/cache` `0755`; `/data/cache/slzb` `0755 101:101`; symlink + rendered mirror config + `25-slzb-verify-config.sh` + `nginx -t` OK |
| In-place `docker restart` and container replacement + `--cap-drop=FOWNER` | **PASS** — rendered mirror config verified; `/healthz` `200 ok`; catalog and firmware mirror `200` responses; cached entries served `HIT` |
| Existing root-owned `0600` cache file + `--cap-drop=FOWNER` | **PASS** — cached bytes preserved; `/data/cache/slzb` tree chowned to `101:101` via `CAP_CHOWN`; `/data` unchanged |
| Root-owned `/data/cache` `0700` + `--cap-drop=FOWNER` | **PASS** — repaired to `0755` (owner `chmod`, no `CAP_FOWNER`); `/data/cache/slzb` `nginx:nginx` |
| `/data` `0700 root:root` + `--cap-drop=FOWNER` | **PASS** — `/data` left untouched; fails fast with explicit `18-slzb-options.sh: ERROR: /data is not searchable by nginx (mode 700, uid 0)…` |
| Non-writable `0555 nginx:nginx` `/data/cache/slzb` + `--cap-drop=FOWNER` | **PASS** — no `chmod` attempted; fails with explicit `18-slzb-options.sh: ERROR: /data/cache/slzb is not writable by nginx… (CAP_FOWNER is not granted under AppArmor)` |
| Legacy container-local `/var/cache/nginx/slzb` migration + `--cap-drop=FOWNER` | **PASS** — migrated into `/data/cache/slzb`, contents preserved and chowned to `nginx:nginx`, replaced with symlink |
| Non-root (`--user 101:101`) with writable `/data/cache/slzb`, `/var/cache/nginx`, `/etc/nginx/conf.d`, `/run` | **PASS** — root-owned `/data` and `/data/cache` untouched; symlink + `envsubst` + `25-slzb-verify-config.sh` + `nginx -t` OK |
| Non-root (`--user 101:101`) with non-writable `root:root` `/data/cache/slzb` | **PASS** — fails fast with `18-slzb-options.sh: ERROR: /data/cache/slzb is not writable by uid 101…` |
| Read-only `/data` parent (`:ro`) + separate writable `/data/cache` mount + `--cap-drop=FOWNER` | **PASS** — starts cleanly without touching `/data` |
| Regular file at `/data/cache` or `/data/cache/slzb` | **PASS** — fails closed with `18-slzb-options.sh: ERROR: … exists and is not a directory` |
| `strace -f` audit on first start + restart + `--cap-drop=FOWNER` | **PASS** — zero mutating syscalls on `/data` or `/data/options.json`; **zero `chmod` and zero `chown` on `/data/cache` during restart** |
| Origin validation matrix | **PASS** — all **29** invalid origins rejected; exact `${origin}/firmware/` prefixes rendered for **5** valid forms |
| Fail-closed rendering guards | **PASS** — unwritable `/etc/nginx/conf.d`, non-executable envsubst hook, empty rendered config, and stock HTML config all rejected before Nginx starts |

### Schemas, AppArmor, shell, and integration gate — passed

- `slzb_mirror/config.yaml` (app `1.1.3`) validated against Supervisor `SCHEMA_APP_CONFIG` and `SCHEMA_APP_CONFIG_QUIET`; `repository.yaml` against `SCHEMA_REPOSITORY_CONFIG`; slug/image and all sandbox flags unchanged (`privileged: []`, `map: []`, `apparmor: true`, all API/`full_access` flags `false`).
- `apparmor.txt` audited with `apparmor.aare.AARE` (`/docker-entrypoint.d/` → `r`, `/etc/nginx/conf.d/` → `rw`, `/data/` → `r` only, no `capability fowner,`); `apparmor_parser -Q -K -I /etc/apparmor.d slzb_mirror/apparmor.txt` compiles cleanly.
- Static hook audit confirms no `CAP_FOWNER` requirement, `chmod` guarded by root ownership, no `chmod`/`chown` on `/data` or `/data/options.json`, and no recursive `chown` on `/data/cache`; `0755` modes on all 3 scripts; `sh -n` and `shellcheck -x -P slzb_mirror/rootfs` pass.
- `hacs.json` and `custom_components/smlight/manifest.json` (`2026.12.2-mirror.2`) pass HACS manifest schemas; all **12 JSON** and **4 YAML** files parse; all **30 relative Markdown links and anchors** across **7 Markdown files** resolve.
- **Live ephemeral Docker HTTPS reverse-proxy checks against the real SMLIGHT feed:** all `-mirror.4` checks re-run and passed with `--cap-drop=FOWNER` on the mirror containers — dedicated raw Nginx (`slzb-mirror.example.com`), shared HA raw Nginx (`ha.example.com/slzb-mirror` and `assistant.lan/slzb-mirror`), NPM Advanced snippet (`assistant.lan/slzb-mirror`), Caddy dedicated (`MISS → HIT`) + shared (`REVALIDATED → HIT` after crossing the 60s catalog TTL during a slower upstream run), LAN ACL `403`, per-host cache-key isolation, 16 rewritten links, `slzb-os-u-v3.4.8-ota.bin` SHA-256 (`d6ca6dac…42c6828`, 4,354,144 bytes), persistent-cache `HIT` across restart/replacement, `HEAD`, `Range 206`, `POST 403`, unknown-path `404`, plain HTTP `308`, and WebSocket `101`.
- **Integration baseline (unchanged from `-mirror.2`):** overlay diff identical; `pytest` **196 passed** / **44 snapshots passed** / **100% line coverage** (998 statements), `ruff check` + `ruff format --check` passed, `mypy` 0 issues, `pylint` **10.00/10**, `hassfest` **0 invalid integrations**.

## Prior `2026.12.2-mirror.4` baseline — Nginx template-rendering / `/healthz` 404 fix (mirror app `1.1.2`, 2026-12-20)

Release `2026.12.2-mirror.4` changes only the `slzb_mirror` Supervisor app (`1.1.1` → `1.1.2`). The `smlight` custom integration is unchanged from `2026.12.2-mirror.2` (`manifest.json` remains `2026.12.2-mirror.2`); its full test/lint gate was re-run on the release tree.

### Root cause and exact reproduction

Owner-reported runtime failure after `2026.12.2-mirror.3` (`1.1.1`):

```text
GET /healthz → 404 Not Found
open() "/usr/share/nginx/html/healthz" failed (2: No such file or directory)
```

- **What the 404 proves:** Nginx loaded the base image's stock `/etc/nginx/conf.d/default.conf` (`location / { root /usr/share/nginx/html; }`) instead of the rendered mirror configuration (`location = /healthz { return 200 "ok\n"; }`).
- **Complete official Nginx entrypoint sequence (`nginx:1.30.9-alpine`):** `/usr/local/sbin/slzb-entrypoint` sources `/etc/nginx/docker-entrypoint.d/18-slzb-options.sh` (exporting `MIRROR_PUBLIC_ORIGIN`) and execs `/docker-entrypoint.sh "$@"`. For `nginx`/`nginx-debug`, `/docker-entrypoint.sh` first probes `/docker-entrypoint.d/` via `/usr/bin/find "/docker-entrypoint.d/" -mindepth 1 -maxdepth 1 -type f -print -quit 2>/dev/null | read v`. Only if that probe prints a file does it run `10-listen-on-ipv6-by-default.sh`, `15-local-resolvers.envsh` (exports `NGINX_LOCAL_RESOLVERS`), `20-envsubst-on-templates.sh` (renders `/etc/nginx/templates/default.conf.template` → `/etc/nginx/conf.d/default.conf`), and `30-tune-worker-processes.sh`, then `exec nginx -g 'daemon off;'`.
- **Why the intended template was inactive under AppArmor:** `slzb_mirror/apparmor.txt` granted `/docker-entrypoint.d/** r,` and `/docker-entrypoint.d/*.sh rix,`, but **not `r` on `/docker-entrypoint.d/` itself**. In AppArmor AARE, `*`/`**` immediately after `/` requires at least one character (`apparmor.aare.convert_regexp`: `(?<=/)[^\x00]+`), so `/docker-entrypoint.d/**` matches entries *inside* the directory but never `/docker-entrypoint.d/` itself. `open("/docker-entrypoint.d/", O_RDONLY|O_DIRECTORY)` was therefore denied with `EACCES`. Because `/docker-entrypoint.sh` suppresses `find`'s stderr (`2>/dev/null`) in a pipeline to `read`, the denial was silent: `/docker-entrypoint.sh` treated the hook directory as empty (`No files found in /docker-entrypoint.d/, skipping configuration`), **skipped `20-envsubst-on-templates.sh`**, and exec'd stock Nginx.
- **Second directory-level gap (`/etc/nginx/conf.d/`):** `/etc/nginx/conf.d/** rw,` likewise matches files *underneath* `conf.d/` but not `/etc/nginx/conf.d/` itself (which only matched `/etc/nginx/** r,`). Once hook discovery runs, `10-listen-on-ipv6-by-default.sh` (`sed -i` temp file + rename) and config creation/writability checks in `20-envsubst-on-templates.sh` need `rw` on `/etc/nginx/conf.d/` itself. Stock `20-envsubst-on-templates.sh` also returns `0` without failing when `[ ! -w /etc/nginx/conf.d ]`, silently leaving the stock HTML config active.
- **Why plain Docker did not catch it in `-mirror.3` validation:** without AppArmor, UID 0 lists `/docker-entrypoint.d/` and writes `/etc/nginx/conf.d/default.conf` under normal DAC (`0755 root:root`), so `envsubst` rendered the mirror config.
- **Ephemeral reproduction:**
  - Pre-fix `mirror.3` image with unrendered `/etc/nginx/conf.d/default.conf` (unwritable `conf.d` causing stock `20-envsubst-on-templates.sh` to return `0` early): logs `20-envsubst-on-templates.sh: ERROR: /etc/nginx/templates exists, but /etc/nginx/conf.d is not writable` then `Configuration complete; ready for start up`; `GET /healthz` → **`HTTP/1.1 404 Not Found`** from stock `/usr/share/nginx/html`.
  - Kernel AppArmor policy loading on a live host was intentionally not performed; directory matching was verified with AppArmor's own `apparmor.aare.AARE` compiler, `apparmor_parser -Q -K`, and `strace` syscall tracing.

### Fix (app `1.1.2`) — minimal entrypoint/config changes

- **`slzb_mirror/apparmor.txt`:** added `/docker-entrypoint.d/ r,` (so `/docker-entrypoint.sh` can list and run the official hooks) and `/etc/nginx/conf.d/ rw,` (so rendered config and temporary files can be written). `/data/ r,` remains strictly read-only (no `w` on `/data/`, no `/data/**` rule); `/data/options.json r,`, `/data/cache/ rw,`, `/data/cache/** rwkl,`, and all sandbox flags are unchanged.
- **`slzb_mirror/rootfs/usr/local/sbin/slzb-entrypoint`:** after sourcing `18-slzb-options.sh` (unchanged `/data` permission fix and `MIRROR_PUBLIC_ORIGIN` validation/export), fails closed before delegating to `/docker-entrypoint.sh` if `/etc/nginx/templates/default.conf.template` is unreadable, `/docker-entrypoint.d/` cannot be listed, `20-envsubst-on-templates.sh` is missing/not executable, or `/etc/nginx/conf.d` is not writable.
- **`slzb_mirror/rootfs/docker-entrypoint.d/25-slzb-verify-config.sh` (new, `0755`):** runs in the official hook sequence immediately after `20-envsubst-on-templates.sh` and aborts startup if `/etc/nginx/conf.d/default.conf` is empty, still contains `/usr/share/nginx/html`, lacks `location = /healthz` / catalog / firmware / `proxy_cache_path` directives, contains unexpanded `${MIRROR_PUBLIC_ORIGIN}` or `${NGINX_LOCAL_RESOLVERS}`, or does not contain the exact `"${MIRROR_PUBLIC_ORIGIN}/firmware/";` prefix.
- **`slzb_mirror/Dockerfile`:** enforces `0755` on `25-slzb-verify-config.sh` alongside the existing scripts. `default.conf.template` is unchanged (SHA-256 `2654433edf01fb46c363a65a9b7990f478de5f4f52a6cae3eace82977c1da423`); no static `healthz` file was added.

### Runtime assertions and startup/permission regression matrix — passed

Environment: Docker Engine `29.9.2` on Linux `7.0.0`, real `slzb_mirror/Dockerfile` image (`slzb-mirror:test`, app `1.1.2`), HA-style `root:root` `0755` `/data` fixtures, Supervisor `NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1` and `NGINX_ENVSUBST_FILTER=MIRROR_PUBLIC_ORIGIN|NGINX_LOCAL_RESOLVERS`.

| Scenario | Result |
|----------|--------|
| Rendered `/etc/nginx/conf.d/default.conf` on first start (dedicated and prefixed origins) | **PASS** — contains `proxy_cache_path`, `location = /healthz`, catalog and firmware locations, exact `"<origin>/firmware/";` prefix, no `/usr/share/nginx/html`, no unexpanded `${…}`, valid `resolver <ip> valid=300s ipv6=off;`; `25-slzb-verify-config.sh` runs in sequence |
| First start + in-place `docker restart` + container replacement on same `/data` | **PASS** — `/healthz` returns `200` `ok`; backend catalog (`?type=ZB&format=slzb&device=28&idx=0`) and firmware (`slzb-os-u-v3.3.1-ota.bin`) return mirror `200` responses (no stock 404) on every start |
| Fail-closed guards (fixed image) | **PASS** — unwritable `/etc/nginx/conf.d`, non-executable `20-envsubst-on-templates.sh`, empty rendered `default.conf`, and stock HTML `default.conf` all abort startup with explicit `slzb-entrypoint: ERROR:` / `25-slzb-verify-config.sh: ERROR:` instead of serving stock Nginx |
| First start as root (`0755 root:root` `/data`, `options.json` only) | **PASS** — `nginx -t` OK; `/data` stays `0755 0:0`; `/data/cache` `0755`; `/data/cache/slzb` `0755 101:101`; `/var/cache/nginx/slzb → /data/cache/slzb` |
| `/data` mode preservation (`0700 root:root`) | **PASS** — `/data` remains `0700 0:0` after entrypoint |
| Restart / existing root-owned cache (`0600 root:root` file under `/data/cache/slzb`) | **PASS** — cached bytes preserved; `/data/cache/slzb` tree chowned to `101:101`; `/data` unchanged |
| Legacy container-local `/var/cache/nginx/slzb` directory | **PASS** — migrated into `/data/cache/slzb`, contents preserved and chowned to `nginx:nginx`, replaced with symlink |
| Non-root (`--user 101:101`) with writable `/data/cache/slzb`, `/var/cache/nginx`, `/etc/nginx/conf.d`, `/run` | **PASS** — root-owned `/data` and `/data/cache` untouched; symlink + `envsubst` + `25-slzb-verify-config.sh` + `nginx -t` OK |
| Non-root (`--user 101:101`) with non-writable `root:root` `/data/cache/slzb` | **PASS** — fails fast with `18-slzb-options.sh: ERROR: /data/cache/slzb is not writable by uid 101…` |
| Read-only `/data` parent (`:ro`, existing `cache/`) + separate writable `/data/cache` mount | **PASS** — starts cleanly without touching `/data` |
| Regular file at `/data/cache` or `/data/cache/slzb` | **PASS** — fails closed with `18-slzb-options.sh: ERROR: … exists and is not a directory` |
| `strace -f` audit of mutating syscalls on first start + restart | **PASS** — zero effective mutating syscalls on `/data` or `/data/options.json`; all `/data` mutations confined to `/data/cache` |
| Origin validation matrix | **PASS** — all **29** invalid origins rejected via both `/data/options.json` and `MIRROR_PUBLIC_ORIGIN` env; exact `${origin}/firmware/` prefixes rendered for **5** valid forms |

### Schemas, AppArmor, shell, and layout — passed

- `slzb_mirror/config.yaml` (app `1.1.2`) validated against Supervisor `SCHEMA_APP_CONFIG` and `SCHEMA_APP_CONFIG_QUIET`; `repository.yaml` against `SCHEMA_REPOSITORY_CONFIG`; slug length and `docker_image` checks; `privileged: []`, `map: []`, `apparmor: true`, and all API/`full_access` flags `false` verified unchanged.
- `apparmor.txt` audited with `apparmor.aare.AARE`: `/docker-entrypoint.d/` resolves to `r`, `/etc/nginx/conf.d/` resolves to `rw`, and `/data/` resolves strictly to `r`; `apparmor_parser -Q -K -I /etc/apparmor.d slzb_mirror/apparmor.txt` compiles cleanly.
- Static hook audit confirms no `chmod`/`chown` targets `/data` or recursively `chown`s `/data/cache`; `0755` executable bits preserved on all 3 scripts; `sh -n` and `shellcheck -x -P slzb_mirror/rootfs` pass for `18-slzb-options.sh`, `slzb-entrypoint`, and `25-slzb-verify-config.sh`.
- `hacs.json` and `custom_components/smlight/manifest.json` (`2026.12.2-mirror.2`) pass `HACS_MANIFEST_JSON_SCHEMA`, `INTEGRATION_MANIFEST_JSON_SCHEMA`, and `INTEGRATION_MANIFEST_CATEGORIES_SCHEMA`.
- Supervisor store discovery matches only `slzb_mirror/config.yaml`; all **12 JSON** and **4 YAML** files parse; all **30 relative Markdown links and anchors** across **7 Markdown files** resolve.

### Live ephemeral Docker HTTPS reverse-proxy checks (against live SMLIGHT feed) — passed

Topology: isolated Docker bridge (`172.31.255.0/24`), ephemeral test CA + SAN certificate (`slzb-mirror.example.com`, `ha.example.com`, `assistant.lan`), mirror containers using HA-style `root:root` `0755` `/data` volumes, mock HA host (`:8123` HTTP/WebSocket + `:8099` TCP forwarder), and client containers resolving test hostnames to the edge proxy IP. All test containers, networks, and temporary fixtures were removed afterward.

| Check | Result |
|-------|--------|
| Dedicated raw Nginx (`examples/nginx/dedicated-host.conf`, `https://slzb-mirror.example.com`) | **PASS** — backend `nginx -t`, symlink, `/healthz` `200 ok`, plain HTTP `→ 308`; edge `nginx -t`, HTTP `→ 308`; HTTPS catalog `MISS → HIT` with 16 links under `https://slzb-mirror.example.com/firmware/slzb06x/`; follow-link `slzb-os-u-v3.4.8-ota.bin` exact 4,354,144 bytes, SHA-256 `d6ca6dac…42c6828`; `HEAD HIT`; `Range 206` (1,024 bytes, byte-identical); `POST 403`; `/manifest.json 404` |
| In-place restart and container replacement on existing `/data` | **PASS** — rendered mirror config re-verified after `docker restart` and fresh container on the same `root:root` `0755` `/data` volume; catalog and firmware served from persistent cache (`HIT`); `/data` unchanged |
| Shared HA raw Nginx (`examples/nginx/shared-ha-prefix.conf`, `https://ha.example.com/slzb-mirror`) | **PASS** — catalog `MISS → HIT`, 16 prefixed links, follow-link SHA-256, `HEAD`/`Range 206`/`403`/`404`, `/ → HA :8123`, WebSocket `101`, prefixed `/healthz` `ok`, prefix stripping verified in `slzb_cache` access log |
| Shared HA raw Nginx (`https://assistant.lan/slzb-mirror`) | **PASS** — catalog `MISS → HIT`, all 16 links under `https://assistant.lan/slzb-mirror/firmware/slzb06x/`, follow-link SHA-256 + 4,354,144 bytes, `HEAD HIT`, `Range 206`, `POST 403`, `404`, `/ → HA`, WebSocket `101`, backend log confirms `/slzb-mirror/` stripped |
| Per-host cache-key isolation (`assistant.lan` backend) | **PASS** — `Host: first.example.com` and `Host: second.example.com` each `MISS` then `HIT`, both rewriting to `https://assistant.lan/slzb-mirror/firmware/` |
| Nginx Proxy Manager Advanced snippet (`shared-ha-prefix-advanced.conf` for `assistant.lan`) | **PASS** — `nginx -t` OK in NPM-equivalent `server {}` context alongside `location / → HA`; prefixed catalog `HIT → HIT`, links, SHA-256, `Range 206`, `/ → HA`, WebSocket `101` |
| Caddy (`dedicated-host.Caddyfile` for `slzb-mirror.example.com`, `shared-ha-prefix.Caddyfile` for `assistant.lan`) | **PASS** — dedicated backend `MISS → HIT` and shared backend `HIT → HIT`, all link/SHA-256/`HEAD`/`Range`/`403`/`404`/HA/WebSocket checks passed |
| LAN-only ACL | **PASS** — disallowed source subnet → `403` |

### Integration baseline re-verified (unchanged from `2026.12.2-mirror.2`)

Overlay diff confirmed `custom_components/smlight/` and `tests/components/smlight/` are identical to `-mirror.2` (only `version` and `issue_tracker` in `manifest.json` differ from Core's built-in manifest). Re-run against `home-assistant/core` `2026.12.2` (`9bb855bb1b7c3ac0427c71e3f6a77af9b6a27dcd`), CPython `3.14.10`:

- `pytest tests/components/smlight/ --cov=homeassistant.components.smlight`: **196 passed**, **44 snapshots passed**, **100% line coverage** (998 statements, 0 missed).
- `ruff check` and `ruff format --check`: **passed** (29 files already formatted).
- `mypy --num-workers=4`: **0 issues** in 15 source files.
- `pylint --score=y`: **10.00/10**.
- `python -m script.hassfest --integration-path homeassistant/components/smlight`: **0 invalid integrations**.

## Prior `2026.12.2-mirror.3` baseline — `/data` startup permission fix (mirror app `1.1.1`, 2026-12-19)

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

- Installing the app or override on a live Home Assistant OS system, adding the repositories through the Home Assistant App Store UI or HACS UI, or clicking through the Nginx Proxy Manager web UI (the NPM Advanced snippet was validated in an equivalent Nginx `server` context; both UI repository flows were schema/layout validated only).
- A full firmware flash/reboot of a physical SLZB coordinator from the HA update entity using a prefixed HTTPS `fwUrl` (a bounded non-flashing HTTPS `fwUrl` probe on SLZB-MR5U `v3.3.1` confirmed TLS download start without flashing in `-mirror.1`).
- Installing a private root CA certificate on physical SLZB hardware; the Docker HTTPS checks used an ephemeral test CA trusted by the test client.
- Zigbee/Thread/Z-Wave radio flashing, SMHUB updates, or Mode C transparent `updates.smlight.tech` TLS interception.

Operators should perform the pre-staging, SHA-256 verification, device backup, and health checks in [`slzb_mirror/DOCS.md`](../slzb_mirror/DOCS.md) on a non-production coordinator first.
