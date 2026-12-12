#!/usr/bin/env bash
# Perbarui alamat broker MQTT (IP LAN Raspi) di ConfigMap setelah pindah jaringan,
# lalu restart pod laptop yang memakainya. IP diambil dari status node raspi-edge.
set -euo pipefail
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/guardedge.conf}"
IP=$(kubectl get node raspi-edge -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}')
OLD=$(kubectl -n guardedge get cm guardedge-config -o jsonpath='{.data.MQTT_HOST_LAN}')
echo "IP LAN Raspi: $OLD -> $IP"
if [ "$IP" != "$OLD" ]; then
  kubectl -n guardedge patch cm guardedge-config --type merge -p "{\"data\":{\"MQTT_HOST_LAN\":\"$IP\"}}"
  kubectl -n guardedge rollout restart deploy/ai deploy/alarm 2>/dev/null || true
fi
