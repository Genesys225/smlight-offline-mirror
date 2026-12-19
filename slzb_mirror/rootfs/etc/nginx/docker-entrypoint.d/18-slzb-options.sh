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
    ""|*[[:space:]]*|*'@'*|*'?'*|*'#'*|*\\*|*'%'*)
        fail "invalid mirror_public_origin (no whitespace, credentials, query, fragment, backslashes, or percent-encoding allowed)"
        ;;
esac

ORIGIN_RE='^https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?(/[a-zA-Z0-9]+([._-][a-zA-Z0-9]+)*)*$'
printf '%s' "$ORIGIN" | grep -Eq "$ORIGIN_RE" \
    || fail "mirror_public_origin does not match $ORIGIN_RE (optional path prefix segments must start/end with alphanumerics; no trailing slash, duplicate separators, '.', or '..')"

ORIGIN_HOSTPORT="${ORIGIN#https://}"
ORIGIN_HOSTPORT="${ORIGIN_HOSTPORT%%/*}"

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

for CACHE_DIR in /data/cache "$PERSISTENT_CACHE"; do
    if [ ! -d "$CACHE_DIR" ] && { [ -e "$CACHE_DIR" ] || [ -L "$CACHE_DIR" ]; }; then
        fail "$CACHE_DIR exists and is not a directory"
    fi
    if [ ! -d "$CACHE_DIR" ]; then
        mkdir -m 0755 "$CACHE_DIR"
    fi
done

if [ "$(id -u)" = "0" ]; then
    su -s /bin/sh nginx -c '[ -x /data ]' \
        || fail "/data is not searchable by nginx (mode $(stat -c %a /data), uid $(stat -c %u /data)); restore Supervisor's default 0755 root:root on /data (CAP_FOWNER is not granted under AppArmor)"
    if ! su -s /bin/sh nginx -c '[ -x /data/cache ]'; then
        if [ "$(stat -c %u /data/cache)" = "0" ]; then
            chmod 0755 /data/cache || fail "cannot chmod /data/cache (read-only mount?)"
        else
            fail "/data/cache is not searchable by nginx and is not root-owned; fix it to 0755 on the host (CAP_FOWNER is not granted under AppArmor)"
        fi
    fi
fi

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

if [ "$(id -u)" = "0" ]; then
    if ! su -s /bin/sh nginx -c "[ -w '$PERSISTENT_CACHE' ] && [ -x '$PERSISTENT_CACHE' ]"; then
        if [ "$(stat -c %u "$PERSISTENT_CACHE")" = "0" ] && [ "$(stat -c %a "$PERSISTENT_CACHE")" != "755" ]; then
            chmod 0755 "$PERSISTENT_CACHE" || fail "cannot chmod $PERSISTENT_CACHE (read-only mount?)"
        fi
        chown -R nginx:nginx "$PERSISTENT_CACHE" || fail "cannot chown $PERSISTENT_CACHE to nginx (read-only mount?)"
    elif [ -n "$(find "$PERSISTENT_CACHE" ! -user nginx -print -quit)" ]; then
        chown -R nginx:nginx "$PERSISTENT_CACHE" || fail "cannot chown $PERSISTENT_CACHE to nginx (read-only mount?)"
    fi
    su -s /bin/sh nginx -c "[ -w '$PERSISTENT_CACHE' ] && [ -x '$PERSISTENT_CACHE' ]" \
        || fail "$PERSISTENT_CACHE is not writable by nginx; fix it to 0755 nginx:nginx on the host (CAP_FOWNER is not granted under AppArmor)"
elif [ ! -w "$PERSISTENT_CACHE" ] || [ ! -x "$PERSISTENT_CACHE" ]; then
    fail "$PERSISTENT_CACHE is not writable by uid $(id -u); pre-create it writable by nginx or run as root"
fi
