#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

if ! command -v podman >/dev/null 2>&1; then
    echo "podman is required to build the images" >&2
    exit 1
fi

REGISTRY=${REGISTRY:-docker.io}

podman build --build-arg REGISTRY="$REGISTRY" -t induhub/api:0.1.0 -f backend/Dockerfile .
podman build --build-arg REGISTRY="$REGISTRY" -t induhub/web:0.1.0 -f frontend/Dockerfile .

podman save --format oci-archive -o /tmp/induhub-api.tar induhub/api:0.1.0
podman save --format oci-archive -o /tmp/induhub-web.tar induhub/web:0.1.0

if command -v ctr >/dev/null 2>&1; then
    sudo ctr -n k8s.io images import /tmp/induhub-api.tar
    sudo ctr -n k8s.io images import /tmp/induhub-web.tar
fi
