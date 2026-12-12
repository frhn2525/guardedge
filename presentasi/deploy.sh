#!/usr/bin/env bash
# Build image website presentasi, push ke Docker Hub, lalu jalankan di vps2-cloud (namespace presentasi).
# Pertama kali: buat token InfluxDB khusus baca (bucket sensor) dan simpan sebagai Secret. Token tidak pernah dicetak.
# Usage: ./deploy.sh
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/guardedge.conf}"
IMG=docker.io/bigbrain25/guardedge-presentasi:v1

docker build -q --platform linux/amd64 -t "$IMG" . >/dev/null
docker push -q "$IMG" >/dev/null
echo "image $IMG terkirim ke Docker Hub"

kubectl apply -f k8s.yaml >/dev/null
if ! kubectl -n presentasi get secret presentasi-influx >/dev/null 2>&1; then
  set -a; . ../guardedge/secrets.env; set +a
  python3 - <<'EOF' | kubectl -n presentasi create secret generic presentasi-influx --from-file=INFLUX_TOKEN=/dev/stdin >/dev/null
import json, os, sys, urllib.request
URL, H = "http://100.88.137.43:30086", {"Authorization": "Token " + os.environ["INFLUX_TOKEN"], "Content-Type": "application/json"}
get = lambda p: json.load(urllib.request.urlopen(urllib.request.Request(URL + p, headers=H), timeout=10))
org = get("/api/v2/orgs?org=guardedge")["orgs"][0]["id"]
bucket = get("/api/v2/buckets?name=sensor")["buckets"][0]["id"]
body = {"orgID": org, "description": "presentasi-3d (read-only)",
        "permissions": [{"action": "read", "resource": {"type": "buckets", "id": bucket, "orgID": org}}]}
req = urllib.request.Request(URL + "/api/v2/authorizations", data=json.dumps(body).encode(), headers=H, method="POST")
sys.stdout.write(json.load(urllib.request.urlopen(req, timeout=10))["token"])
EOF
  echo "token InfluxDB read-only dibuat (Secret presentasi/presentasi-influx)"
fi
kubectl -n presentasi rollout restart deploy/presentasi >/dev/null
kubectl -n presentasi rollout status deploy/presentasi --timeout=180s
echo "Buka: http://100.88.137.43:30088"
