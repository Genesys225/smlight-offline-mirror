# SLZB Offline Mirror — HA OS Supervisor App Bundle

Local Supervisor app (`local_slzb_mirror`) for Home Assistant OS. Operator instructions are in [`DOCS.md`](DOCS.md).

## Layout

```text
config.yaml                                            Supervisor manifest, schema, port 8099:80, sandbox, backup_exclude
Dockerfile                                             Pinned nginx:1.30.9-alpine + jq + rootfs
apparmor.txt                                           AppArmor profile `slzb_mirror` (default deny)
default.conf.template                                  Read-only Nginx caching/rewriting template
examples/                                              HTTPS reverse-proxy examples (raw Nginx, Nginx Proxy Manager, Caddy)
rootfs/usr/local/sbin/slzb-entrypoint                  Sources options hook into the environment, then execs /docker-entrypoint.sh
rootfs/etc/nginx/docker-entrypoint.d/18-slzb-options.sh Validates /data/options.json, prepares /data/cache/slzb without touching /data, and links /var/cache/nginx/slzb -> /data/cache/slzb
```

`slzb-entrypoint` sources `18-slzb-options.sh` before running the stock `/docker-entrypoint.sh` because the
stock entrypoint executes `*.sh` hooks in a subshell; sourcing it ensures `export MIRROR_PUBLIC_ORIGIN`
reaches `20-envsubst-on-templates.sh`. The hook is idempotent when `/docker-entrypoint.sh` runs it again.

## Install on Home Assistant OS

Copy the contents of this directory to `/local_apps/slzb_mirror/` on your HA OS host (preserving modes):

```sh
scp -rp . root@<HA_HOST_IP>:/local_apps/slzb_mirror/
```

Then reload the App store in Home Assistant (**Settings → Apps → App store → ⋮ → Reload**), install
**SLZB Offline Mirror** from **Local apps**, set `mirror_public_origin` (an `https://` origin with an optional
path prefix such as `https://slzb-mirror.example.com` or `https://ha.example.com/slzb-mirror`), and start it.
See [`DOCS.md`](DOCS.md) and [`examples/`](examples/README.md) for HTTPS reverse-proxy configs, certificate trust,
DNS/firewall prerequisites, SHA-256 pre-staging, and rollback.
