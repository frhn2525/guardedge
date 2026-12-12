#!/usr/bin/env bash
# Perbarui kode Python di image yang sudah ada tanpa build ulang dependensi (tanpa RUN, jadi arm64 tidak butuh QEMU).
# Dipakai saat builder buildx tidak bisa ke Docker Hub (mis. hotspot HP memblokir lalu lintas container).
# Build lewat dockerd host, push per-arch lalu gabungkan jadi manifest multi-arch. Laptop: import tar lokal.
# Raspi: pull dari Docker Hub, hanya layer kode baru yang diunduh (layer dependensi sudah ada di containerd).
# Usage: ./patch-image.sh v1 [v2 ...]
set -euo pipefail
cd "$(dirname "$0")/apps"
REPO=docker.io/bigbrain25/guardedge
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
for TAG in "$@"; do
  for arch in amd64 arm64; do
    printf 'FROM %s:%s\nCOPY guardedge /app/guardedge\n' "$REPO" "$TAG" > "$TMP/Dockerfile"
    docker pull -q --platform "linux/$arch" "$REPO:$TAG" >/dev/null
    docker build -q --platform "linux/$arch" -f "$TMP/Dockerfile" -t "$REPO:$TAG-$arch" . >/dev/null
    docker push -q "$REPO:$TAG-$arch" >/dev/null
    docker tag "$REPO:$TAG-$arch" "$REPO:$TAG"
    if [ "$arch" = amd64 ]; then docker save "$REPO:$TAG" -o "$TMP/$TAG-amd64.tar"; fi
  done
  docker buildx imagetools create -t "$REPO:$TAG" "$REPO:$TAG-amd64" "$REPO:$TAG-arm64" >/dev/null
  sudo ctr -n k8s.io images import "$TMP/$TAG-amd64.tar" >/dev/null
  ssh kelompok5@100.83.86.97 "sudo ctr -n k8s.io images pull --platform linux/arm64 $REPO:$TAG >/dev/null && sudo sync"
  echo "$TAG: $(docker buildx imagetools inspect "$REPO:$TAG" | grep -c 'Platform:') platform di Docker Hub, laptop + Raspi diperbarui"
done
