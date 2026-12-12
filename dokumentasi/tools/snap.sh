#!/usr/bin/env bash
# Jalankan perintah di host tertentu, simpan perintah + output sebagai log untuk screenshot laporan.
# Usage: snap.sh <id> <host> "<judul>" "<perintah>"
#   host: vps1 | vps2 | raspi | laptop
set -uo pipefail
DOC="$(cd "$(dirname "$0")/.." && pwd)"
ID="$1"; HOST="$2"; TITLE="$3"; CMD="$4"

case "$HOST" in
  vps1)   SSH="root@100.64.253.13";        PROMPT="root@vps1-cp:~#" ;;
  vps2)   SSH="root@100.88.137.43";        PROMPT="root@vps2-cloud:~#" ;;
  raspi)  SSH="kelompok5@100.83.86.97";    PROMPT="kelompok5@raspberrypi:~\$" ;;
  laptop) SSH="";                          PROMPT="frhn@laptop:~\$" ;;
  *) echo "host tidak dikenal: $HOST" >&2; exit 2 ;;
esac

mkdir -p "$DOC/logs"
OUT="$DOC/logs/$ID.txt"
{
  echo "#title: $TITLE"
  echo "#prompt: $PROMPT"
  echo "\$ $CMD"
} > "$OUT"

if [ -z "$SSH" ]; then
  bash -c "export KUBECONFIG=\$HOME/.kube/guardedge.conf PATH=\$HOME/.local/bin:\$PATH; $CMD" 2>&1 | tee -a "$OUT"
else
  ssh -o BatchMode=yes "$SSH" "$CMD" 2>&1 | tee -a "$OUT"
fi
exit "${PIPESTATUS[0]}"
