#!/usr/bin/env bash
# Deploy semua komponen GuardEdge dari laptop (kubectl ke VPS1 lewat Tailscale).
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/guardedge.conf}"
bash k8s/create-secrets.sh
kubectl -n guardedge create configmap grafana-dashboards --from-file=guardedge.json=grafana/guardedge.json \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f k8s/
kubectl -n guardedge get pods -o wide
