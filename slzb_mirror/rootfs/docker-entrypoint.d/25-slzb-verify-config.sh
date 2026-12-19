#!/bin/sh
set -eu

fail() {
    echo "25-slzb-verify-config.sh: ERROR: $*" >&2
    exit 1
}

RENDERED="/etc/nginx/conf.d/default.conf"
[ -s "$RENDERED" ] || fail "$RENDERED is missing or empty; template rendering did not run"

if grep -q '/usr/share/nginx/html' "$RENDERED"; then
    fail "$RENDERED still contains the stock Nginx HTML root"
fi
grep -q 'location = /healthz' "$RENDERED" || fail "$RENDERED is missing location = /healthz"
grep -q 'location = /services/api/slzb-06x-ota.php' "$RENDERED" || fail "$RENDERED is missing the catalog location"
grep -q 'location /firmware/slzb06x/' "$RENDERED" || fail "$RENDERED is missing the firmware location"
grep -q '^proxy_cache_path /var/cache/nginx/slzb ' "$RENDERED" || fail "$RENDERED is missing proxy_cache_path"

if grep -Eq '\$\{(MIRROR_PUBLIC_ORIGIN|NGINX_LOCAL_RESOLVERS)\}' "$RENDERED"; then
    fail "$RENDERED contains unexpanded template variables"
fi

EXPECTED_PREFIX="${MIRROR_PUBLIC_ORIGIN:?MIRROR_PUBLIC_ORIGIN is not set}/firmware/"
grep -Fq "default                     \"${EXPECTED_PREFIX}\";" "$RENDERED" \
    || fail "$RENDERED does not contain expected firmware prefix ${EXPECTED_PREFIX}"
