FROM nginx:1.30.9-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce

RUN apk add --no-cache jq

COPY default.conf.template /etc/nginx/templates/default.conf.template
COPY rootfs /
RUN chmod 0755 /usr/local/sbin/slzb-entrypoint \
        /docker-entrypoint.d/25-slzb-verify-config.sh \
        /etc/nginx/docker-entrypoint.d/18-slzb-options.sh \
    && chmod 0644 /etc/nginx/templates/default.conf.template

ENTRYPOINT ["/usr/local/sbin/slzb-entrypoint"]
CMD ["nginx", "-g", "daemon off;"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
