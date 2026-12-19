# SLZB Offline Mirror

Read-only caching mirror for the SMLIGHT SLZB-OS OTA catalog and firmware images, packaged as a Home Assistant OS Supervisor app installed from this repository's App store entry (`slzb_mirror/config.yaml`, Supervisor slug `51a25c0e_slzb_mirror`).

- Publishes container port `80/tcp` on host port **`8099`** (`http://<HA_HOST_IP>:8099`) for your local HTTPS reverse proxy.
- Rewrites catalog `link` values to **`https://slzb-mirror.example.com/firmware/…`** or **`https://ha.example.com/slzb-mirror/firmware/…`**, configured via `mirror_public_origin` (HTTPS origin with an optional safe path prefix).
- Caches catalogs for `60s` (with synchronous revalidation and `STALE`-on-error) and versioned `/firmware/slzb06x/` binaries for `365d` (`max_size=2g`, `inactive=180d`, `Range` supported).
- Serves only `GET`/`HEAD` on `/healthz`, `/services/api/slzb-06x-ota.php`, and `/firmware/slzb06x/`. `POST` returns `403`; all other paths return `404` with zero upstream calls; backend requests without `X-Forwarded-Proto: https` return `308`.

## Role in offline updates

Home Assistant's `custom_components/smlight` override fetches catalog metadata from this mirror for each
config entry whose **Firmware catalog URL** points here. Because the mirror rewrites every firmware `link`
to `mirror_public_origin`, Home Assistant passes a local `fwUrl` to the SLZB coordinator during
`update.install` (and specific-version installs such as `version: "vX.Y.Z"`), so the coordinator downloads
its firmware image from the local mirror instead of the public internet. Entries left on the default
catalog URL continue to use SMLIGHT's official server.

**HA-triggered updates vs. the SLZB built-in update button:** this mirror only serves updates triggered
through Home Assistant's `update` entities (or manual downloads you upload in the SLZB Web UI). The SLZB
coordinator's own Web UI **"Check for updates"** button hardcodes `updates.smlight.tech` on the device and
bypasses Home Assistant and this mirror entirely. On an isolated IoT VLAN without internet egress, that
built-in button will fail; always trigger updates from Home Assistant or flash a pre-staged `.bin` manually.

## Certificate trust requirements

TLS is terminated at your HTTPS reverse proxy; the mirror app itself listens on plain HTTP on host port `8099` and must not be exposed directly to coordinators.

- **Both Home Assistant and the SLZB coordinator must trust the certificate** presented by the reverse proxy:
  - Home Assistant fetches the catalog JSON from the **Firmware catalog URL** (`https://…/services/api/slzb-06x-ota.php`).
  - The SLZB coordinator downloads the firmware binary from the rewritten `fwUrl` (`https://…/firmware/slzb06x/…`).
- **Public CA certificates** (for example Let's Encrypt for `slzb-mirror.example.com` or `ha.example.com`) are trusted out of the box by both Home Assistant and SLZB-OS. Use a **DNS-01** ACME challenge if the hostname resolves only on your LAN, so you do not need inbound WAN `443` access.
- **Private CA / self-signed certificates** work only if you install the issuing root CA certificate into the SLZB coordinator's trusted CA store (and into Home Assistant's trust store if Home Assistant also uses a private CA to reach the mirror). A certificate the SLZB device does not trust causes firmware downloads to fail TLS verification. Do not disable TLS verification.
- **Accurate device time:** SLZB-OS validates certificate expiry against its clock. Allow NTP (UDP `123`) from the IoT VLAN to your local NTP source so offline coordinators do not reject valid certificates.

## Prerequisites (network / edge setup)

1. **Local DNS:** resolve `slzb-mirror.example.com` (dedicated hostname) or `ha.example.com` (shared Home Assistant hostname) to your TLS reverse proxy's LAN address (for example `192.0.2.20`, an RFC 5737 documentation address — replace with your own). Use an authoritative local override (split-horizon DNS) so `A`/`AAAA`/`HTTPS` (type 65) queries do not leak to a public wildcard or return unreachable IPv6/ECH records.
2. **HTTPS reverse proxy:** configure one of the modes below with a valid certificate, a LAN/VLAN-only access list, and the required upstream headers.
3. **Firewall rules (isolated IoT VLANs):**
   - Allow the SLZB coordinator (`<SLZB_DEVICE_IP>`) to reach `<REVERSE_PROXY_IP>` on **TCP `443`**, your local DNS resolver on **TCP/UDP `53`**, and your NTP source on **UDP `123`**.
   - Block direct access from the IoT VLAN to `<HA_HOST_IP>:8099` and block all WAN egress from the coordinator.
   - **Shared-hostname caveat:** if you reuse `ha.example.com`, any coordinator allowed to reach `ha.example.com:443` can also request `/` (Home Assistant's login page and API) unless you restrict `location /` to trusted admin VLANs at the proxy (as the shared-hostname examples do). Use a dedicated mirror hostname if you prefer hostname-level firewall separation without path-based ACLs.
   - **Hairpinning:** if the proxy runs on the same host as Home Assistant or behind a router NAT, local DNS should point the hostname directly at the proxy's LAN interface reachable from the IoT VLAN rather than relying on WAN hairpin NAT.

## HTTPS reverse-proxy configurations

Home Assistant Core does **not** provide generic reverse-proxy routing: it will not forward `/slzb-mirror/` to port `8099`. An external reverse proxy in front of Home Assistant Core and the mirror app terminates TLS and performs routing and prefix stripping.

Ready-to-adapt config files are in [`examples/`](examples/README.md). Replace `<HA_HOST_IP>` with your Home Assistant host's LAN IP and the RFC 5737 documentation CIDR `192.0.2.0/24` with your LAN / IoT VLAN CIDRs.

### Required upstream behavior

Every mirror location must:

- Send **`Host: $host`** (the public mirror or HA hostname). The mirror uses `$host` to decide whether to rewrite catalog links and as part of its cache key; do not send `Host: updates.smlight.tech`.
- Send **`X-Forwarded-Proto: https`**, overwriting any client-supplied value. Without it the mirror returns `308`.
- Send **`Accept-Encoding: ""`** and enable **`proxy_buffering on`** so catalog `sub_filter` rewriting and firmware `Range` (`206`) requests work reliably.
- Use timeouts of **`5s` connect / `60s` read / `60s` send** (matching the mirror's upstream firmware read timeout).
- Restrict access to your LAN / IoT VLANs (`allow …; deny all;` or proxy equivalent).
- For plain HTTP on port `80`, **redirect (`308`) to HTTPS** rather than proxying.

### Option A — Dedicated mirror hostname (`https://slzb-mirror.example.com`)

Set the app's `mirror_public_origin` under **Settings → Apps → SLZB Offline Mirror → Configuration** to `https://slzb-mirror.example.com` (no trailing slash) and the device's **Firmware catalog URL** under **Settings → Devices & services → SMLIGHT SLZB → Configure** to `https://slzb-mirror.example.com/services/api/slzb-06x-ota.php`.

- **Raw Nginx:** use [`examples/nginx/dedicated-host.conf`](examples/nginx/dedicated-host.conf). It redirects port `80` to HTTPS, enforces a LAN-only ACL on `443`, and proxies `location /` to `http://<HA_HOST_IP>:8099` with no URI rewrite (path forwarded unchanged).
- **Nginx Proxy Manager (NPM):**
  1. **Proxy Hosts → Add Proxy Host → Details:** Domain Names `slzb-mirror.example.com`, Scheme `http`, Forward Hostname/IP `<HA_HOST_IP>`, Forward Port `8099`, **Cache Assets OFF**, **Websockets Support OFF**.
  2. **SSL:** request or upload a certificate for `slzb-mirror.example.com`; enable **Force SSL** and **HTTP/2**.
  3. **Access Lists:** attach a list allowing your LAN / IoT VLAN CIDRs and denying all other sources.
  4. **Advanced:** paste [`examples/nginx-proxy-manager/dedicated-host-advanced.conf`](examples/nginx-proxy-manager/dedicated-host-advanced.conf) (`client_max_body_size 1m`, `proxy_buffering on`, and `5s`/`60s`/`60s` timeouts). NPM's generated `location /` already forwards the URI unchanged and sends `Host` and `X-Forwarded-Proto` (`https` on the TLS listener). Do not add `proxy_set_header` lines at the server level expecting them to override `location /` — Nginx ignores server-level `proxy_set_header` when `location /` defines its own, and NPM's `proxy.conf` already sets them.
- **Caddy:** use [`examples/caddy/dedicated-host.Caddyfile`](examples/caddy/dedicated-host.Caddyfile).

### Option B — Shared Home Assistant hostname with path prefix (`https://ha.example.com/slzb-mirror`)

Use this mode to reuse your existing Home Assistant DNS name and TLS certificate.

- Set the app's `mirror_public_origin` under **Settings → Apps → SLZB Offline Mirror → Configuration** to **`https://ha.example.com/slzb-mirror`** (no trailing slash).
- Set the SLZB device's **Firmware catalog URL** under **Settings → Devices & services → SMLIGHT SLZB → Configure** to **`https://ha.example.com/slzb-mirror/services/api/slzb-06x-ota.php`**.
- Choose a distinctive prefix (for example `/slzb-mirror`) that does not collide with Home Assistant's own top-level paths (`/api`, `/auth`, `/lovelace`, `/local`, `/media`, `/hacs`, `/services`, `/firmware`, `/healthz`).

**Exact path-stripping behavior:** the edge proxy must strip the `/slzb-mirror/` prefix before forwarding to `:8099`, while leaving the rest of the path intact:

```text
https://ha.example.com/slzb-mirror/services/api/slzb-06x-ota.php?type=ESPs3
  -> http://<HA_HOST_IP>:8099/services/api/slzb-06x-ota.php?type=ESPs3
https://ha.example.com/slzb-mirror/firmware/slzb06x/core/slzb-os-u-v3.4.8-ota.bin
  -> http://<HA_HOST_IP>:8099/firmware/slzb06x/core/slzb-os-u-v3.4.8-ota.bin
```

The mirror app itself always serves the unprefixed paths (`/services/api/slzb-06x-ota.php`, `/firmware/slzb06x/…`); only the rewritten catalog links carry the prefix.

- **Raw Nginx:** use [`examples/nginx/shared-ha-prefix.conf`](examples/nginx/shared-ha-prefix.conf). It routes:
  - `location /slzb-mirror/` → `proxy_pass http://<HA_HOST_IP>:8099/;` (the trailing slash on `proxy_pass` replaces the matched `/slzb-mirror/` prefix with `/`).
  - `location /` → `proxy_pass http://<HA_HOST_IP>:8123;` with WebSocket upgrade headers (`Upgrade $http_upgrade`, `Connection "upgrade"`) and `3600s` read/send timeouts for Home Assistant's event stream.
- **Nginx Proxy Manager (NPM):**
  1. Open your existing Proxy Host for `ha.example.com` (Forward `http://<HA_HOST_IP>:8123`, **Websockets Support ON**, Force SSL ON).
  2. Ensure its Access List allows the IoT VLAN as well as your admin VLANs (or enforce per-location ACLs).
  3. In **Advanced**, paste [`examples/nginx-proxy-manager/shared-ha-prefix-advanced.conf`](examples/nginx-proxy-manager/shared-ha-prefix-advanced.conf), replacing `<HA_HOST_IP>` and `192.0.2.0/24`. This adds only `location /slzb-mirror/` with `proxy_pass http://<HA_HOST_IP>:8099/;`, leaving NPM's generated `location /` (with WebSocket headers) intact.
  4. Do **not** use NPM's **Custom locations** UI for the mirror: its template does not strip the prefix unless Forward Path is `/`, and it writes its own `proxy_set_header` lines after the location's Advanced snippet.
- **Caddy:** use [`examples/caddy/shared-ha-prefix.Caddyfile`](examples/caddy/shared-ha-prefix.Caddyfile). `handle_path /slzb-mirror/*` strips the prefix automatically; the fallback `handle` proxies Home Assistant on `:8123` with WebSockets handled automatically.

**Home Assistant `http:` settings when proxying `ha.example.com`:** to let Home Assistant trust `X-Forwarded-For` and `X-Forwarded-Proto` from your reverse proxy (and avoid login rate-limit warnings against the proxy IP), set in `configuration.yaml` and restart Home Assistant:

```yaml
http:
  use_x_forwarded_for: true
  trusted_proxies:
    - <REVERSE_PROXY_IP>
```

## Install and start

Install and manage the app entirely through the Home Assistant **App store** UI; no SSH, `scp`, or manual file copying is required.

1. In Home Assistant, open **Settings → Apps → App store → ⋮ → Repositories**, add `https://github.com/Genesys225/smlight-offline-mirror`, and close the dialog. Supervisor clones the repository and reads `repository.yaml` and `slzb_mirror/config.yaml`.
2. Open **Settings → Apps → App store**, select **SLZB Offline Mirror**, and click **Install**. Because `slzb_mirror/config.yaml` has no prebuilt registry `image`, Supervisor builds the image locally from `slzb_mirror/Dockerfile` (which enforces `0755` on `slzb-entrypoint`, `18-slzb-options.sh`, and `25-slzb-verify-config.sh` at build time). Do not override the image `ENTRYPOINT` or `CMD`.
3. On the app's **Configuration** tab, set `mirror_public_origin` (for example `https://slzb-mirror.example.com` or `https://ha.example.com/slzb-mirror`; no trailing slash), click **Save**, then open the **Info** tab and click **Start**.
4. Confirm the **Log** tab shows `20-envsubst-on-templates.sh: Running envsubst on /etc/nginx/templates/default.conf.template to /etc/nginx/conf.d/default.conf`, `Launching /docker-entrypoint.d/25-slzb-verify-config.sh`, and `Configuration complete; ready for start up`, and that the watchdog stays healthy.

> **Upgrading from app `1.0.0`, `1.1.0`, `1.1.1`, or `1.1.2`:** open **Settings → Apps → App store → ⋮ → Reload** to pull the latest repository commit, then open **SLZB Offline Mirror** and click **Update** (or **Rebuild**) so Supervisor rebuilds the image with app `1.1.3`. A plain **Restart** reuses the old image and does not pick up `Dockerfile`, `apparmor.txt`, or `rootfs` changes.
>
> - Apps `1.0.0`/`1.1.0` ran `chmod 0755 /data` at startup, which Supervisor's AppArmor profile denies (`chmod: /data: Permission denied`) because `/data/` is intentionally read-only. App `1.1.1` removed that `chmod` and never modifies `/data` or `/data/options.json`.
> - App `1.1.1` could still start the **stock Nginx HTML server** (`GET /healthz` → `404`, `open() "/usr/share/nginx/html/healthz" failed`) under AppArmor: the profile granted `/docker-entrypoint.d/** r,` but not `r` on `/docker-entrypoint.d/` itself, so `/docker-entrypoint.sh` silently skipped `20-envsubst-on-templates.sh`. App `1.1.2` granted `/docker-entrypoint.d/ r,` and `/etc/nginx/conf.d/ rw,`, and added fail-closed entrypoint checks so Nginx only starts after the mirror template is rendered and verified.
> - Apps `1.1.1`/`1.1.2` still ran `chmod 0755 /data/cache/slzb` unconditionally as root. After the first start chowned `/data/cache/slzb` to `nginx` (`101:101`), subsequent starts failed with `chmod: /data/cache/slzb: Operation not permitted` (`EPERM`) because the AppArmor profile intentionally omits `CAP_FOWNER`. App `1.1.3` checks effective access as `nginx` and never runs `chmod` on `nginx`-owned directories (nor `chown` when the cache is already provisioned). Existing cached firmware in `/data/cache/slzb` is preserved.

**Troubleshooting `/healthz` 404:** if `curl http://<HA_HOST_IP>:8099/healthz` returns `404` or the log shows `open() "/usr/share/nginx/html/healthz" failed`, Nginx is serving the base image's stock HTML site instead of the mirror configuration. Rebuild on app `1.1.3` (not just Restart) and confirm no custom `ENTRYPOINT`/`CMD` override bypasses `/usr/local/sbin/slzb-entrypoint`. App `1.1.3` aborts startup with an explicit `slzb-entrypoint: ERROR:` or `25-slzb-verify-config.sh: ERROR:` message whenever the mirror configuration cannot be rendered and verified.

**Troubleshooting cache permission errors:** if an older release logged `chmod: /data/cache/slzb: Operation not permitted`, rebuild on app `1.1.3`. If `/data/cache/slzb` was manually tightened to a non-writable mode such as `0555 nginx:nginx`, app `1.1.3` reports `18-slzb-options.sh: ERROR: /data/cache/slzb is not writable by nginx…` instead of failing on `chmod`; restore the directory to `0755` owned by `nginx` (`101:101` in the published image) before starting the app.

`mirror_public_origin` must be an `https://` origin with an optional path prefix:

- **Accepted:** `https://slzb-mirror.example.com`, `https://slzb-mirror.example.com:8443`, `https://ha.example.com/slzb-mirror`, `https://ha.example.com:8443/iot/slzb_mirror`.
- **Rejected (fails closed at container startup and in the Supervisor schema):** `http://` URLs, embedded credentials (`user:pass@`), query strings (`?`), fragments (`#`), trailing slashes (including `/slzb-mirror/`), duplicate separators (`//`), `.` or `..` segments, percent-encoded characters (`%2e`, `%2f`), backslashes, whitespace, ports outside `1-65535`, and prefix segments that do not start and end with alphanumerics (letters, digits, with `.`, `_`, `-` allowed between them).

### Troubleshooting: Reconfigure shows only "Host"

If **Settings → Devices & services → SMLIGHT SLZB → Configure** shows only **Host** and no **Firmware catalog URL** field, Home Assistant is still running the built-in `smlight` integration — the custom integration override is not installed or has not been loaded:

1. Open **HACS** and search for **SMLIGHT Offline Mirror**. Confirm it is installed (its page shows **Update** / **Uninstall** rather than **Download**). If missing, add `https://github.com/Genesys225/smlight-offline-mirror` under **HACS → ⋮ → Custom repositories** (category **Integration**) and click **Download**.
2. Restart Home Assistant via **Settings → System → ⋮ → Restart Home Assistant**. Reloading the browser page alone does not load a newly installed custom integration.
3. Re-open **Settings → Devices & services → SMLIGHT SLZB → Configure** and confirm **Firmware catalog URL** appears below **Host**, pre-filled with `https://updates.smlight.tech/services/api/slzb-06x-ota.php` (or your saved mirror URL). If it is still missing, check **Settings → System → Logs** for `smlight` setup errors.

## Verify and pre-stage artifacts

From a workstation on the allowed network (before DNS is live, add `--resolve slzb-mirror.example.com:443:<REVERSE_PROXY_IP>` or `--resolve ha.example.com:443:<REVERSE_PROXY_IP>`):

```sh
curl -fsS http://<HA_HOST_IP>:8099/healthz   # -> ok

# Dedicated hostname:
MIRROR="https://slzb-mirror.example.com"
# Or shared HA hostname with path prefix:
# MIRROR="https://ha.example.com/slzb-mirror"

# Catalog returns rewritten links under "$MIRROR/firmware/slzb06x/":
curl -fsS "$MIRROR/services/api/slzb-06x-ota.php?type=ESPs3" | jq -r '.fw[] | select(.ver=="v3.4.8" or .ver=="v3.3.1") | .link'

# Follow a generated catalog link directly (exercises prefix stripping end-to-end):
LINK="$(curl -fsS "$MIRROR/services/api/slzb-06x-ota.php?type=ESPs3" | jq -r '.fw[] | select(.ver=="v3.4.8") | .link')"
curl -fsS "$LINK" -o /tmp/v348.bin
curl -fsSI "$LINK" | grep -i x-cache-status   # HIT
sha256sum /tmp/v348.bin   # d6ca6dac15674d8da9881d292c57c48fe41c42a8c88dc671046fa51fa42c6828 (4,354,144 bytes)

curl -fsS "$MIRROR/firmware/slzb06x/core/slzb-os-u-v3.3.1-ota.bin" -o /tmp/v331.bin
curl -fsSI "$MIRROR/firmware/slzb06x/core/slzb-os-u-v3.3.1-ota.bin" | grep -i x-cache-status   # HIT
sha256sum /tmp/v331.bin   # e89924b0799c516ce86b8684d79b489e464718e40c2544aaa457cf2c745f7312 (3,802,448 bytes)
rm -f /tmp/v348.bin /tmp/v331.bin
```

Pre-staging both the target version and the previous version ensures updates and rollbacks work from cache (`HIT`) even during an upstream outage. SMLIGHT does not publish signed manifests or checksums; verify SHA-256 values against a direct download over verified upstream TLS before relying on them. Also confirm `?type=ZB&format=slzb&device=28&idx=0` and `idx=1` (SLZB-MR5U; use your model's `device` ID for other models) return `200` JSON with all links under `$MIRROR/firmware/slzb06x/`.

## Persistence, backups, and sandbox

- Cached firmware lives in `/data/cache/slzb` (linked from `/var/cache/nginx/slzb`) and survives app restarts, rebuilds, and updates.
- **Cache ownership and `/data` permissions:** Supervisor bind-mounts the app's private data directory at `/data` (default `0755 root:root`) and enforces the `slzb_mirror` AppArmor profile, which grants read-only access to `/data/` and `/data/options.json`, write access only under `/data/cache/`, and no `CAP_FOWNER`. The entrypoint never runs `chmod` or `chown` on `/data` itself; as root (the default Supervisor and published image user model), it creates missing cache directories with `mkdir -m 0755`, checks effective access as `nginx`, only runs `chmod` on root-owned directories, and only runs `chown nginx:nginx` inside `/data/cache/slzb` when `nginx` lacks access or non-`nginx`-owned entries exist. Normal restarts perform zero `chmod`/`chown` on `/data/cache`, and `/var/cache/nginx/slzb` is linked to `/data/cache/slzb`.
- Keep `/data` readable and searchable by the container's `nginx` worker user (Supervisor's default `0755 root:root`). Do not tighten `/data` to `0700 root:root`: the entrypoint will not relax it, and Nginx workers (which run as `nginx`, not `root`) would be unable to traverse `/data` to read or write cached firmware.
- Running the image directly as a non-root user (for example `docker run --user 101:101`) is supported when `/data/cache/slzb` already exists and is writable by `nginx`, and `/var/cache/nginx`, `/etc/nginx/conf.d`, and `/run` are writable (for example via tmpfs or pre-provisioned volumes). If `/data/cache/slzb` is not writable, startup fails with an explicit `18-slzb-options.sh: ERROR:` message rather than attempting to `chown` it.
- `backup_exclude` omits `data/cache/*` and `data/*.log` from HA backups, so backups stay small.
- No Home Assistant, Supervisor, Auth, or Docker API access; no host networking; no extra host folders mapped (`map: []`); AppArmor profile `slzb_mirror` enforced.
- Access logs (`slzb_cache` format with `cache=$upstream_cache_status`) go to stdout/stderr and appear in the app's **Log** tab. Investigate sustained `502`/`504` or `SSL certificate verify error` entries.

## Rollback

- **App only:** **Settings → Apps → SLZB Offline Mirror → Stop** (or **Uninstall**; deleting app data removes only the rebuildable cache).
- **Home Assistant catalog override:** reconfigure the device's **Firmware catalog URL** back to `https://updates.smlight.tech/services/api/slzb-06x-ota.php`, or uninstall **SMLIGHT Offline Mirror** in HACS (**HACS → SMLIGHT Offline Mirror → ⋮ → Uninstall**) and restart Home Assistant.
- **Reverse proxy / DNS / firewall:** remove the `slzb-mirror.example.com` proxy host (or the `location /slzb-mirror/` block on `ha.example.com`) and revert your local DNS and firewall changes.
