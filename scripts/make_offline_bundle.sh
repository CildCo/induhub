#!/usr/bin/env bash
# Build an air-gapped bundle: API/web images, Helm chart, values and runbooks.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
TAG=${TAG:-0.1.0}
OUT=${OUT:-"$ROOT/dist/induhub-offline-$TAG"}
REGISTRY=${REGISTRY:-docker.io}

command -v podman >/dev/null || { echo "podman is required" >&2; exit 1; }
command -v helm >/dev/null || { echo "helm is required" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$OUT/images" "$OUT/chart" "$OUT/docs"

cd "$ROOT"
podman build --build-arg REGISTRY="$REGISTRY" -t "induhub/api:$TAG" -f backend/Dockerfile .
podman build --build-arg REGISTRY="$REGISTRY" -t "induhub/web:$TAG" -f frontend/Dockerfile .
podman save --format oci-archive -o "$OUT/images/induhub-api-$TAG.tar" "induhub/api:$TAG"
podman save --format oci-archive -o "$OUT/images/induhub-web-$TAG.tar" "induhub/web:$TAG"
helm package charts/induhub -d "$OUT/chart"
cp docs/guides/install.md docs/guides/upgrade.md "$OUT/docs/"
cp README.md LICENSE "$OUT/"

tar -C "$(dirname "$OUT")" -czf "$OUT.tar.gz" "$(basename "$OUT")"
echo "bundle: $OUT.tar.gz"
