#!/usr/bin/env bash
# Kirim image ke containerd node edge lewat LAN (tanpa pull dari internet). Tag sama dengan di Docker Hub,
# jadi pod (imagePullPolicy: IfNotPresent) langsung memakai image lokal.
# Usage: ./preload-edge.sh v2
set -euo pipefail
cd "$(dirname "$0")/apps"
TAG="${1:-v1}"
IMAGE="docker.io/bigbrain25/guardedge:$TAG"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
for arch in amd64 arm64; do
  docker buildx build --builder guardedge --platform "linux/$arch" --build-arg APP_VERSION="$TAG" \
    -t "$IMAGE" -o "type=docker,dest=$TMP/$arch.tar" . >/dev/null 2>&1
done
sudo ctr -n k8s.io images import "$TMP/amd64.tar" >/dev/null
scp -q "$TMP/arm64.tar" kelompok5@100.83.86.97:/tmp/ge.tar
ssh kelompok5@100.83.86.97 "sudo ctr -n k8s.io images import /tmp/ge.tar >/dev/null; rm /tmp/ge.tar; sudo sync"
echo "laptop: $(sudo ctr -n k8s.io images ls | grep -c "guardedge:$TAG") image | raspi: $(ssh kelompok5@100.83.86.97 "sudo ctr -n k8s.io images ls | grep -c guardedge:$TAG") image"
