#!/usr/bin/env bash
# Jalankan simulator ESP32 dari laptop. Contoh: ./sim.sh --once intrusi   |   ./sim.sh (interaktif)
cd "$(dirname "$0")"
set -a; . ./secrets.env; set +a
export MQTT_HOST_LAN=$(KUBECONFIG=$HOME/.kube/guardedge.conf kubectl get node raspi-edge -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}')
PYTHONPATH=apps PYTHONUNBUFFERED=1 exec .venv/bin/python -m guardedge.sim "$@"
