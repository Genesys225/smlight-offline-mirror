# SLZB Offline Mirror — HA OS Supervisor App Bundle

Supervisor app (`slzb_mirror/config.yaml`, Supervisor slug `51a25c0e_slzb_mirror`) for Home Assistant OS. Operator instructions are in [`DOCS.md`](DOCS.md).

## Layout

```text
config.yaml                                            Supervisor manifest, schema, port 8099:80, sandbox, backup_exclude
Dockerfile                                             Pinned nginx:1.30.9-alpine + jq + rootfs
apparmor.txt                                           AppArmor profile `slzb_mirror` (default deny)
default.conf.template                                  Read-only Nginx caching/rewriting template
examples/                                              HTTPS reverse-proxy examples (raw Nginx, Nginx Proxy Manager, Caddy)
rootfs/usr/local/sbin/slzb-entrypoint                  Sources options hook, checks rendering prerequisites fail-closed, then execs /docker-entrypoint.sh
rootfs/etc/nginx/docker-entrypoint.d/18-slzb-options.sh Validates /data/options.json, prepares /data/cache/slzb without touching /data or needing CAP_FOWNER, and links /var/cache/nginx/slzb -> /data/cache/slzb
rootfs/docker-entrypoint.d/25-slzb-verify-config.sh    Verifies /etc/nginx/conf.d/default.conf was rendered from the mirror template (not stock HTML config)
```

`slzb-entrypoint` sources `18-slzb-options.sh` before running the stock `/docker-entrypoint.sh` because the
stock entrypoint executes `*.sh` hooks in a subshell; sourcing it ensures `export MIRROR_PUBLIC_ORIGIN`
reaches `20-envsubst-on-templates.sh`. The hook is idempotent when `/docker-entrypoint.sh` runs it again.

Before delegating, `slzb-entrypoint` fails closed if the template is unreadable, `/docker-entrypoint.d/`
cannot be listed, `20-envsubst-on-templates.sh` is not executable, or `/etc/nginx/conf.d` is not writable.
`25-slzb-verify-config.sh` then runs in the official hook sequence after `20-envsubst-on-templates.sh` and
aborts startup if `default.conf` is empty, still points at `/usr/share/nginx/html`, contains unexpanded
variables, or lacks the mirror endpoints and configured `mirror_public_origin` firmware prefix.

`apparmor.txt` grants `r` on `/docker-entrypoint.d/` itself (so `/docker-entrypoint.sh`'s `find` can list the
official hooks) and `rw` on `/etc/nginx/conf.d/` itself (so rendered output and temporary files can be
written), in addition to the `/**` rules for their contents. `/data/` remains strictly read-only.

Because the profile intentionally omits `CAP_FOWNER`, `18-slzb-options.sh` never runs `chmod` on directories
already owned by `nginx` (such as `/data/cache/slzb` after a previous start). It creates missing directories
with `mkdir -m 0755`, checks effective access as `nginx` via `su`, only runs `chmod` on root-owned
directories, and only runs `chown` (`CAP_CHOWN`, granted) when `nginx` lacks access or non-`nginx`-owned
entries exist — so normal restarts perform zero `chmod`/`chown` on `/data/cache`.

## Install on Home Assistant OS

Install the app entirely through the Home Assistant **App store** UI (no SSH, `scp`, or manual file copying):

1. Open **Settings → Apps → App store → ⋮ → Repositories**, add `https://github.com/Genesys225/smlight-offline-mirror`, and close the dialog.
2. Open **Settings → Apps → App store**, select **SLZB Offline Mirror**, and click **Install**. Supervisor clones the repository and builds the image locally from `Dockerfile`.
3. On the app's **Configuration** tab, set `mirror_public_origin` (an `https://` origin with an optional path prefix such as `https://slzb-mirror.example.com` or `https://ha.example.com/slzb-mirror`, no trailing slash), save, and click **Start** on the **Info** tab.

See [`DOCS.md`](DOCS.md) and [`examples/`](examples/README.md) for HTTPS reverse-proxy configs, certificate trust, DNS/firewall prerequisites, SHA-256 pre-staging, and rollback.
