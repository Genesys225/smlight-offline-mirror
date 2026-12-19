# SLZB Offline Mirror

Read-only caching mirror for the SMLIGHT SLZB-OS OTA catalog and firmware images, packaged as a local Home Assistant OS Supervisor app (`local_slzb_mirror`).

- Publishes container port `80/tcp` on host port **`8099`** (`http://<HA_HOST_IP>:8099`).
- Rewrites catalog `link` values to **`https://slzb-mirror.example.com/firmware/…`** (configured via `mirror_public_origin`).
- Caches catalogs for `60s` (with synchronous revalidation and `STALE`-on-error) and versioned `/firmware/slzb06x/` binaries for `365d` (`max_size=2g`, `inactive=180d`, `Range` supported).
- Serves only `GET`/`HEAD` on `/healthz`, `/services/api/slzb-06x-ota.php`, and `/firmware/slzb06x/`. `POST` returns `403`; all other paths return `404` with zero upstream calls; requests without `X-Forwarded-Proto: https` return `308`.

## Role in offline updates

Home Assistant's `custom_components/smlight` override fetches catalog metadata from this mirror for each
config entry whose **Firmware catalog URL** points here. Because the mirror rewrites every firmware `link`
to `mirror_public_origin`, Home Assistant passes a local `fwUrl` to the SLZB coordinator during
`update.install`, so the coordinator downloads its firmware image from the local mirror instead of the
public internet. Entries left on the default catalog URL continue to use SMLIGHT's official server.

## Prerequisites (network / edge setup)

Before starting the app, configure your local edge (reverse proxy, DNS, and firewall):

1. **Local DNS:** resolve `slzb-mirror.example.com` to your TLS reverse proxy's LAN address (for example `192.0.2.20`, an RFC 5737 documentation address — replace with your own). Use an authoritative local override so `A`/`AAAA`/`HTTPS` (type 65) queries do not leak to a public wildcard or return unreachable IPv6/ECH records.
2. **TLS reverse proxy** (for example Nginx Proxy Manager, Traefik, or Caddy): proxy `slzb-mirror.example.com` → `http://<HA_HOST_IP>:8099` with a valid certificate for `slzb-mirror.example.com`, Force SSL enabled, a LAN/VLAN-only access list (deny all other sources), and these upstream headers:
   ```nginx
   proxy_set_header Host $host;
   proxy_set_header X-Forwarded-Proto https;
   proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
   proxy_buffering on;
   proxy_read_timeout 60s;
   ```
3. **Firewall exception (isolated IoT VLANs):** if the SLZB coordinator sits on an isolated VLAN without internet egress, allow only that coordinator's IP (for example `<SLZB_DEVICE_IP>`) to reach `<REVERSE_PROXY_IP>` on TCP `443`. Keep direct access from the IoT VLAN to `<HA_HOST_IP>:8099` and all WAN egress blocked.

## Install and start

1. Copy this bundle to **`/local_apps/slzb_mirror/`** on HA OS (via the SSH & Web Terminal app or your usual file copy method). Preserve the executable bit on `rootfs/etc/nginx/docker-entrypoint.d/18-slzb-options.sh` and `rootfs/usr/local/sbin/slzb-entrypoint` (the `Dockerfile` also enforces `0755` at build time).
2. In Home Assistant, open **Settings → Apps → App store → ⋮ → Reload**.
3. Open **SLZB Offline Mirror** under **Local apps**, click **Install**, set `mirror_public_origin` to your mirror's HTTPS origin (for example `https://slzb-mirror.example.com`), then click **Start**.
4. Confirm the **Log** tab shows `Configuration complete; ready for start up` and Nginx running, and that the watchdog stays healthy.

`mirror_public_origin` must be an `https://` origin with no path, trailing slash, query, fragment, or embedded credentials (e.g. `https://slzb-mirror.example.com` or `https://slzb-mirror.example.com:8443`). Invalid values fail closed at container startup.

## Verify and pre-stage artifacts

From a workstation on the allowed network (before DNS is live, add `--resolve slzb-mirror.example.com:443:<REVERSE_PROXY_IP>`):

```sh
curl -fsS http://<HA_HOST_IP>:8099/healthz   # -> ok
MIRROR="https://slzb-mirror.example.com"

curl -fsS "$MIRROR/services/api/slzb-06x-ota.php?type=ESPs3" | jq -r '.fw[] | select(.ver=="v3.4.8" or .ver=="v3.3.1") | .link'

curl -fsS "$MIRROR/firmware/slzb06x/core/slzb-os-u-v3.4.8-ota.bin" -o /tmp/v348.bin
curl -fsSI "$MIRROR/firmware/slzb06x/core/slzb-os-u-v3.4.8-ota.bin" | grep -i x-cache-status   # HIT
sha256sum /tmp/v348.bin   # d6ca6dac15674d8da9881d292c57c48fe41c42a8c88dc671046fa51fa42c6828 (4,354,144 bytes)

curl -fsS "$MIRROR/firmware/slzb06x/core/slzb-os-u-v3.3.1-ota.bin" -o /tmp/v331.bin
curl -fsSI "$MIRROR/firmware/slzb06x/core/slzb-os-u-v3.3.1-ota.bin" | grep -i x-cache-status   # HIT
sha256sum /tmp/v331.bin   # e89924b0799c516ce86b8684d79b489e464718e40c2544aaa457cf2c745f7312 (3,802,448 bytes)
rm -f /tmp/v348.bin /tmp/v331.bin
```

Pre-staging both the target version and the previous version ensures updates and rollbacks work from cache (`HIT`) even during an upstream outage. SMLIGHT does not publish signed manifests or checksums; verify SHA-256 values against a direct download over verified upstream TLS before relying on them. Also confirm `?type=ZB&format=slzb&device=28&idx=0` and `idx=1` (SLZB-MR5U; use your model's `device` ID for other models) return `200` JSON with all links under `https://slzb-mirror.example.com/firmware/slzb06x/`.

## Persistence, backups, and sandbox

- Cached firmware lives in `/data/cache/slzb` (linked from `/var/cache/nginx/slzb`) and survives app restarts, rebuilds, and updates.
- `backup_exclude` omits `data/cache/*` and `data/*.log` from HA backups, so backups stay small.
- No Home Assistant, Supervisor, Auth, or Docker API access; no host networking; no extra host folders mapped (`map: []`); AppArmor profile `slzb_mirror` enforced.
- Access logs (`slzb_cache` format with `cache=$upstream_cache_status`) go to stdout/stderr and appear in the app's **Log** tab. Investigate sustained `502`/`504` or `SSL certificate verify error` entries.

## Rollback

- **App only:** **Settings → Apps → SLZB Offline Mirror → Stop** (or **Uninstall**; deleting app data removes only the rebuildable cache).
- **Home Assistant catalog override:** reconfigure the device's **Firmware catalog URL** back to `https://updates.smlight.tech/services/api/slzb-06x-ota.php`, or remove `/config/custom_components/smlight/` and restart Home Assistant.
- **Reverse proxy / DNS / firewall:** remove the `slzb-mirror.example.com` proxy host and revert your local DNS and firewall changes.
