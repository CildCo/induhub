ARG REGISTRY=docker.io
FROM ${REGISTRY}/library/golang:1.24 AS build
ARG DEBIAN_MIRROR=deb.debian.org
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.sources; do \
        [ -f "$f" ] && sed -i "s#deb.debian.org#${DEBIAN_MIRROR}#g" "$f"; \
    done \
    && apt-get update \
    && apt-get install -y --no-install-recommends build-essential mosquitto-dev libmosquitto-dev libssl-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY . .
ENV CGO_ENABLED=1
ENV CGO_CFLAGS="-D_LARGEFILE64_SOURCE -D_GNU_SOURCE -fPIC"
ENV CGO_LDFLAGS="-shared -Wl,-unresolved-symbols=ignore-all"
ENV GOPROXY=https://goproxy.cn,direct
RUN go build -buildmode=c-archive go-auth.go \
    && go build -buildmode=c-shared -o /go-auth.so

FROM ${REGISTRY}/library/debian:stable-slim
ARG DEBIAN_MIRROR=deb.debian.org
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.sources; do \
        [ -f "$f" ] && sed -i "s#deb.debian.org#${DEBIAN_MIRROR}#g" "$f"; \
    done \
    && apt-get update \
    && apt-get install -y --no-install-recommends mosquitto libcjson1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /go-auth.so /mosquitto/auth-plug.so
CMD ["/usr/sbin/mosquitto", "-c", "/mosquitto/config/mosquitto.conf"]
