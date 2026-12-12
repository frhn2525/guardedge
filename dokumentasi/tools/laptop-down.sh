#!/usr/bin/env bash
# Simulasi laptop (near-edge) mati: hentikan EdgeCore + semua container pod GuardEdge di laptop.
set -u
systemctl stop edgecore
for id in $(ctr -n k8s.io containers ls -q); do
  if ctr -n k8s.io containers info "$id" 2>/dev/null | grep -q '"io.kubernetes.pod.namespace": "guardedge"'; then
    ctr -n k8s.io tasks kill -s SIGKILL "$id" 2>/dev/null && echo "container $(echo $id | cut -c1-12) dimatikan"
  fi
done
echo "edgecore: $(systemctl is-active edgecore)"
