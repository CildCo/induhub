# Headless Node-RED driver host for packaged InduHub drivers.
#
# Build from the repository root so the driver package is in the context:
#   docker build -f deploy/driver-host/Dockerfile .
#   docker build -f deploy/driver-host/Dockerfile \
#       --build-arg DRIVER_PACKAGE=mqtt-bridge .
#   docker build -f deploy/driver-host/Dockerfile \
#       --build-arg DRIVER_PACKAGE=modbus-tcp \
#       --build-arg NODE_RED_IMAGE=nodered/node-red:4.0.9-22 \
#       --build-arg EXTRA_NPM_PACKAGES="node-red-contrib-modbus@5.20.0" .
#
# The base image is pinned to an exact patch release; do not use `latest`.
# NODE_RED_IMAGE defaults to the Node 20 build of 4.0.9. The bundle image for
# S7 / Modbus / OPC UA uses the Node 22 variant explicitly; the extras install
# uses `--engine-strict` so an incompatible base fails the build instead of
# only warning.
ARG NODE_RED_IMAGE=nodered/node-red:4.0.9

FROM ${NODE_RED_IMAGE}

# Driver package to embed (flow only) and optional third-party Node-RED node
# packages installed into /opt/driver-extra at build time. Nothing is installed
# at runtime.
ARG DRIVER_PACKAGE=http-pull
ARG EXTRA_NPM_PACKAGES=""
ARG NPM_REGISTRY=https://registry.npmjs.org

# Image layout:
#   /opt/driver-host/settings.js     Node-RED settings, copied to /data at start
#   /opt/driver-host/entrypoint.sh   startup entrypoint
#   /opt/driver-package/flow.json    immutable packaged driver flow
#   /opt/driver-extra/node_modules   optional build-time node packages
WORKDIR /opt/driver-host

COPY deploy/driver-host/settings.js /opt/driver-host/settings.js
COPY deploy/driver-host/entrypoint.sh /opt/driver-host/entrypoint.sh
COPY deploy/driver-host/bundle-entrypoint.sh /opt/driver-host/bundle-entrypoint.sh
COPY deploy/driver-host/bundle-runner.js /opt/driver-host/bundle-runner.js
COPY deploy/driver-host/reliability.js /opt/driver-host/reliability.js
COPY deploy/driver-host/fetch-node-packages.js /opt/driver-host/fetch-node-packages.js
COPY drivers/${DRIVER_PACKAGE}/flow.json /opt/driver-package/flow.json

USER root

# Third-party protocol nodes are pinned by the driver manifest/lock and are
# installed only here, at image build time, so the runtime stays offline and
# reproducible. `nodesDir` in settings.js loads this directory.
RUN mkdir -p /opt/driver-extra \
    && if [ -n "$EXTRA_NPM_PACKAGES" ]; then \
        npm install --engine-strict --omit=dev --no-audit --no-fund \
            --registry "$NPM_REGISTRY" \
            --prefix /opt/driver-extra $EXTRA_NPM_PACKAGES; \
    fi

# Platform-owned spool output node used by custom driver flows. It is copied
# after the optional package install so a package with the same name cannot
# replace it.
COPY deploy/driver-host/induhub-nodes /opt/driver-extra/node_modules/node-red-contrib-induhub

# Normalize line endings defensively before making the entrypoint executable;
# .gitattributes keeps the repository LF, but a Windows checkout may not.
RUN sed -i 's/\r$//' \
        /opt/driver-host/entrypoint.sh \
        /opt/driver-host/bundle-entrypoint.sh \
        /opt/driver-host/bundle-runner.js \
        /opt/driver-host/reliability.js \
        /opt/driver-host/fetch-node-packages.js \
        /opt/driver-host/settings.js \
        /opt/driver-package/flow.json \
    && chmod 0755 /opt/driver-host/entrypoint.sh \
    && chmod 0755 /opt/driver-host/bundle-entrypoint.sh \
    && chmod 0644 /opt/driver-host/bundle-runner.js \
    && chmod 0644 /opt/driver-host/reliability.js \
    && chmod 0644 /opt/driver-host/fetch-node-packages.js \
    && chmod 0644 /opt/driver-host/settings.js \
    && chmod 0644 /opt/driver-package/flow.json \
    && mkdir -p /data \
    && chown -R node-red:node-red /data /opt/driver-host /opt/driver-package /opt/driver-extra

# Pass the selected package to the entrypoint so it can require only the
# environment variables that package's flow uses.
ENV DRIVER_PACKAGE=${DRIVER_PACKAGE}

# Node-RED runs unprivileged. /data is expected to be a writable volume (emptyDir).
USER node-red

# The inherited healthcheck probes the HTTP admin endpoint, which is disabled in
# headless mode, so it would always report unhealthy.
HEALTHCHECK NONE

ENTRYPOINT ["/opt/driver-host/entrypoint.sh"]
