# HTTPS reverse-proxy examples

Ready-to-adapt HTTPS configurations for the SLZB Offline Mirror backend (`http://<HA_HOST_IP>:8099`).
Plain HTTP is not a deployment option: port `80` only redirects to HTTPS (or is handled by Caddy's automatic HTTPS redirect).

| Proxy | Dedicated hostname (`slzb-mirror.example.com`) | Shared HA hostname (`ha.example.com/slzb-mirror`) |
|-------|------------------------------------------------|---------------------------------------------------|
| Raw Nginx | [`nginx/dedicated-host.conf`](nginx/dedicated-host.conf) | [`nginx/shared-ha-prefix.conf`](nginx/shared-ha-prefix.conf) |
| Nginx Proxy Manager (Advanced tab) | [`nginx-proxy-manager/dedicated-host-advanced.conf`](nginx-proxy-manager/dedicated-host-advanced.conf) | [`nginx-proxy-manager/shared-ha-prefix-advanced.conf`](nginx-proxy-manager/shared-ha-prefix-advanced.conf) |
| Caddy | [`caddy/dedicated-host.Caddyfile`](caddy/dedicated-host.Caddyfile) | [`caddy/shared-ha-prefix.Caddyfile`](caddy/shared-ha-prefix.Caddyfile) |

Before applying an example:

1. Replace `<HA_HOST_IP>` with your Home Assistant host's LAN IP.
2. Replace the RFC 5737 documentation CIDR `192.0.2.0/24` with your actual LAN / IoT VLAN CIDRs.
3. Use a TLS certificate that both Home Assistant and your SLZB coordinators trust.
4. For the shared HA hostname, set `mirror_public_origin` under **Settings → Apps → SLZB Offline Mirror → Configuration** to `https://ha.example.com/slzb-mirror` (no trailing slash) and set the SLZB device's **Firmware catalog URL** under **Settings → Devices & services → SMLIGHT SLZB → Configure** to `https://ha.example.com/slzb-mirror/services/api/slzb-06x-ota.php`.

Full step-by-step instructions, certificate trust requirements, VLAN/firewall caveats, and Home Assistant `http:` settings are in [`../DOCS.md`](../DOCS.md#https-reverse-proxy-configurations).
