#!/usr/bin/env bash
set -euo pipefail

: "${INDUHUB_TEST_HOST:?set INDUHUB_TEST_HOST}"

ssh "$INDUHUB_TEST_HOST" "kubectl create namespace induhub --dry-run=client -o yaml | kubectl apply -f -"
ssh "$INDUHUB_TEST_HOST" "helm upgrade --install induhub /opt/induhub/charts/induhub -n induhub --wait"
ssh "$INDUHUB_TEST_HOST" "kubectl -n induhub rollout status deploy/induhub-api"
ssh "$INDUHUB_TEST_HOST" "kubectl -n induhub rollout status deploy/induhub-web"
