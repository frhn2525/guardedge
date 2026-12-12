#!/usr/bin/env bash
# Build + push image multi-arch (amd64 untuk laptop/VPS, arm64 untuk Raspi) dengan satu tag.
# Usage: ./build.sh v1
set -euo pipefail
cd "$(dirname "$0")/apps"
TAG="${1:-v1}"
IMAGE="docker.io/bigbrain25/guardedge:$TAG"
docker buildx build --builder guardedge \
  --platform linux/amd64,linux/arm64 \
  --build-arg APP_VERSION="$TAG" \
  -t "$IMAGE" --push .
docker buildx imagetools inspect "$IMAGE" | grep -E 'Name:|Platform:'
