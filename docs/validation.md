# Validation and test evidence

This document summarizes what was validated for the initial `2026.12.2-mirror.1` release (2026-12-19) and what remains operator-verified during rollout.

## Automated checks — passed

### `smlight` integration (against `home-assistant/core` tag `2026.12.2`, commit `9bb855bb1b7c3ac0427c71e3f6a77af9b6a27dcd`)

Environment: CPython `3.14.10`, `uv==0.13.8`, `pytest==9.2.0`, `ruff==0.17.5`, `mypy==2.4.1`, `pylint==4.1.4`, `pysmlight==0.6.3`, `bleak-smlight==1.1.0`.

| Check | Result |
|-------|--------|
| `pytest tests/components/smlight/ --cov=homeassistant.components.smlight` | **186 passed**, 44 snapshots passed, **100% line coverage** across all 15 integration modules (up from 158 tests on the unmodified tag) |
| `ruff check homeassistant/components/smlight tests/components/smlight` | **All checks passed** |
| `ruff format --check homeassistant/components/smlight tests/components/smlight` | **29 files already formatted** |
| `mypy --num-workers=4 homeassistant/components/smlight` | **Success: no issues found in 15 source files** |
| `pylint homeassistant/components/smlight` | **10.00/10**, zero warnings/errors |
| `python -m script.hassfest --integration-path homeassistant/components/smlight` | **Invalid integrations: 0** |
| Self-import check (`homeassistant.components.smlight` inside `custom_components/smlight`) | **0 matches** |
| Pristine Core `2026.12.2` worktree + exported Python/tests overlay | **186 passed**, 44 snapshots passed |
| Runtime loader check (`enable_custom_integrations` on exported `custom_components/smlight`) | Resolves `custom_components.smlight` (`overwrites_built_in=True`, version `2026.12.2-mirror.1`) and injects the mirror `FirmwareCatalog` |

New and updated tests cover:

- Stock `FW_URL` default when `catalog_url` is unset or empty, explicit stock URL, and custom mirror URL (`test_init.py`).
- Multi-entry isolation: a mirror-configured entry and a credential-protected stock entry load side-by-side with separate `FirmwareCatalog` objects, separate sessions, and unchanged stock credentials/data (`test_init.py`).
- Reconfigure pre-fill (stock vs stored mirror URL), persistence, trailing-slash/whitespace normalization, credential preservation, and untouched sibling entries (`test_config_flow.py`).
- Parametrized invalid catalog URLs (non-HTTPS, embedded credentials, missing host, wrong path, suffix-boundary trick, query, fragment, path traversal, invalid/zero port, empty, whitespace, embedded space) rejected before probing the device (`test_config_flow.py`).
- Connection-error retry and re-authentication redirect preserving the mirror catalog URL (`test_config_flow.py`).
- End-to-end `Api2` + `FirmwareCatalog` + `aioclient_mock` update install verifying the requested catalog origin/path and the `fwUrl` form field sent to `/api2` for both stock and mirror entries (`test_update.py`).

### Mirror app and layout

- `slzb_mirror/default.conf.template` is byte-for-byte identical to the PoC-validated template: SHA-256 `2654433edf01fb46c363a65a9b7990f478de5f4f52a6cae3eace82977c1da423`.
- `slzb_mirror/config.yaml` validated against Home Assistant Supervisor's `SCHEMA_APP_CONFIG` and `SCHEMA_APP_CONFIG_QUIET`; `repository.yaml` validated against `SCHEMA_REPOSITORY_CONFIG`; generated git-repository app slug and image name validated (`SLUG_MAX_LENGTH`, `docker_image`).
- `hacs.json` and `custom_components/smlight/manifest.json` validated against HACS's `HACS_MANIFEST_JSON_SCHEMA`, `INTEGRATION_MANIFEST_JSON_SCHEMA`, and `INTEGRATION_MANIFEST_CATEGORIES_SCHEMA`.
- POSIX shell syntax (`sh -n`) and `shellcheck` pass for `18-slzb-options.sh` and `slzb-entrypoint`.
- Supervisor repository discovery (`StoreData._find_app_configs` pattern `**/config.*`, excluding dot-directories and `rootfs`) matches only `slzb_mirror/config.yaml` in this combined layout; HACS resolves `custom_components/smlight` before checking for `repository.yaml`.
- All JSON/YAML files parse cleanly, and all relative Markdown links and anchors resolve.
- Ephemeral Docker build/run of the exported `slzb_mirror/Dockerfile` (with the environment variables Supervisor injects from `config.yaml`) against the live SMLIGHT feed verified:
  - `nginx -t`, `/healthz → 200 ok`, and `/var/cache/nginx/slzb → /data/cache/slzb`.
  - `?type=ESPs3` returns `200` (`MISS → HIT`) with all 16 `link` values rewritten to `https://slzb-mirror.example.com/firmware/slzb06x/…` (`v3.4.8` and `v3.3.1` present).
  - `slzb-os-u-v3.4.8-ota.bin` returns `200` (`MISS → HEAD HIT`), exact 4,354,144 bytes, SHA-256 `d6ca6dac…42c6828`, `Range: bytes=0-1023` → `206` (1,024 bytes), and `HIT` after container restart.
  - `POST → 403`, `/manifest.json → 404`, plain HTTP → `308 https://…`.
  - Invalid `mirror_public_origin` values (`http://…`, path suffix, embedded credentials) fail closed at container startup.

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

- Installing the app or override on a live Home Assistant OS system, or adding the repository through the Home Assistant App Store UI.
- A full firmware flash/reboot of a physical SLZB coordinator from the HA update entity using a DNS-hostname HTTPS `fwUrl` (a bounded non-flashing HTTPS `fwUrl` probe on SLZB-MR5U `v3.3.1` confirmed TLS download start without flashing).
- Zigbee/Thread/Z-Wave radio flashing, SMHUB updates, or Mode C transparent `updates.smlight.tech` TLS interception.

Operators should perform the pre-staging, SHA-256 verification, device backup, and health checks in [`slzb_mirror/DOCS.md`](../slzb_mirror/DOCS.md) on a non-production coordinator first.
