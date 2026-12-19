#!/bin/sh
set -eu

log() {
    if [ -z "${NGINX_ENTRYPOINT_QUIET_LOGS:-}" ]; then
        echo "18-slzb-options.sh: $*"
    fi
}

fail() {
    echo "18-slzb-options.sh: ERROR: $*" >&2
    exit 1
}

DEFAULT_ORIGIN="https://slzb-mirror.example.com"
OPTIONS_FILE="${SLZB_OPTIONS_FILE:-/data/options.json}"

if [ -f "$OPTIONS_FILE" ]; then
    ORIGIN="$(jq -er '.mirror_public_origin // empty' "$OPTIONS_FILE")" \
        || fail "missing or empty 'mirror_public_origin' in $OPTIONS_FILE"
else
    ORIGIN="${MIRROR_PUBLIC_ORIGIN:-$DEFAULT_ORIGIN}"
fi

case "$ORIGIN" in
    https://*) ;;
    *) fail "mirror_public_origin must use https:// (got '$ORIGIN')" ;;
esac

case "$ORIGIN" in
    ""|*[[:space:]]*|*'@'*|*'?'*|*'#'*|*\\*)
        fail "invalid mirror_public_origin (no whitespace, credentials, query, or fragment allowed)"
        ;;
esac

ORIGIN_HOSTPORT="${ORIGIN#https://}"
case "$ORIGIN_HOSTPORT" in
    ""|*'/'*)
        fail "mirror_public_origin must not contain a path or trailing slash"
        ;;
esac

printf '%s' "$ORIGIN" | grep -Eq '^https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?$' \
    || fail "mirror_public_origin does not match ^https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?$"

case "$ORIGIN_HOSTPORT" in
    *:*)
        PORT="${ORIGIN_HOSTPORT##*:}"
        if [ "$PORT" -lt 1 ] || [ "$PORT" -gt 65535 ]; then
            fail "mirror_public_origin port out of range (1-65535)"
        fi
        ;;
esac

export MIRROR_PUBLIC_ORIGIN="$ORIGIN"
log "using MIRROR_PUBLIC_ORIGIN=$MIRROR_PUBLIC_ORIGIN"

PERSISTENT_CACHE="/data/cache/slzb"
NGINX_CACHE="/var/cache/nginx/slzb"

chmod 0755 /data
mkdir -p /data/cache "$PERSISTENT_CACHE"
chmod 0755 /data/cache "$PERSISTENT_CACHE"

if [ -L "$NGINX_CACHE" ]; then
    if [ "$(readlink "$NGINX_CACHE")" != "$PERSISTENT_CACHE" ]; then
        rm -f "$NGINX_CACHE"
        ln -s "$PERSISTENT_CACHE" "$NGINX_CACHE"
    fi
elif [ -d "$NGINX_CACHE" ]; then
    if mountpoint -q "$NGINX_CACHE"; then
        fail "$NGINX_CACHE is a separate mount; mount persistent storage at /data instead"
    fi
    if [ -n "$(ls -A "$NGINX_CACHE")" ]; then
        log "migrating existing $NGINX_CACHE contents into $PERSISTENT_CACHE"
        cp -a "$NGINX_CACHE/." "$PERSISTENT_CACHE/"
        rm -rf "$NGINX_CACHE"
    else
        rmdir "$NGINX_CACHE"
    fi
    ln -s "$PERSISTENT_CACHE" "$NGINX_CACHE"
elif [ -e "$NGINX_CACHE" ]; then
    fail "$NGINX_CACHE exists and is neither a directory nor a symlink"
else
    ln -s "$PERSISTENT_CACHE" "$NGINX_CACHE"
fi

chown -R nginx:nginx "$PERSISTENT_CACHE"
