#!/usr/bin/env bash
# Buat/perbarui Secret GuardEdge dari ../secrets.env (dibuat otomatis jika belum ada).
# Isi secrets.env JANGAN dimasukkan ke laporan / git.
set -euo pipefail
cd "$(dirname "$0")"
ENV_FILE=../secrets.env
NS=guardedge

if [ ! -f "$ENV_FILE" ]; then
  gen() { openssl rand -hex 12; }
  umask 077
  cat > "$ENV_FILE" <<EOF
MQTT_PASS_ESP32_A=$(gen)
MQTT_PASS_ESP32_B=$(gen)
MQTT_PASS_GUARDEDGE=$(gen)
INFLUX_TOKEN=$(openssl rand -hex 32)
INFLUX_PASSWORD=$(gen)
GRAFANA_PASSWORD=$(gen)
TELEGRAM_TOKEN=
TELEGRAM_CHAT_ID=
EOF
  echo "secrets.env dibuat"
fi
set -a; . "$ENV_FILE"; set +a

# File password Mosquitto (hash) dibuat dengan mosquitto_passwd dari image resmi
PASSWD=$(docker run --rm eclipse-mosquitto:2.0.20 sh -c "
  mosquitto_passwd -b -c /tmp/p esp32-a '$MQTT_PASS_ESP32_A' &&
  mosquitto_passwd -b /tmp/p esp32-b '$MQTT_PASS_ESP32_B' &&
  mosquitto_passwd -b /tmp/p guardedge '$MQTT_PASS_GUARDEDGE' && cat /tmp/p" 2>/dev/null)

kubectl get ns "$NS" >/dev/null 2>&1 || kubectl create ns "$NS"
apply() { kubectl -n "$NS" create secret generic "$@" --dry-run=client -o yaml | kubectl apply -f -; }
apply mosquitto-passwd --from-literal=passwd="$PASSWD"
apply guardedge-secret \
  --from-literal=MQTT_USER=guardedge \
  --from-literal=MQTT_PASS="$MQTT_PASS_GUARDEDGE" \
  --from-literal=INFLUX_TOKEN="$INFLUX_TOKEN" \
  --from-literal=TELEGRAM_TOKEN="$TELEGRAM_TOKEN" \
  --from-literal=TELEGRAM_CHAT_ID="$TELEGRAM_CHAT_ID"
apply guardedge-cloud \
  --from-literal=INFLUX_PASSWORD="$INFLUX_PASSWORD" \
  --from-literal=GRAFANA_PASSWORD="$GRAFANA_PASSWORD"
