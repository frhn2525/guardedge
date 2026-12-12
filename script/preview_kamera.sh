#!/usr/bin/env bash
# Preview live webcam Raspi di browser untuk mengatur posisi kamera.
# Webcam hanya bisa dipakai satu proses, jadi pod camera di-scale ke 0 dulu lalu dikembalikan saat selesai.
# Preview jalan di Raspi memakai image guardedge (sudah ada OpenCV), tanpa install apa pun.
# Usage: script/preview_kamera.sh        lalu buka http://<IP-LAN-Raspi>:8090 , Ctrl+C untuk selesai
set -euo pipefail
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/guardedge.conf}"
RASPI=kelompok5@100.83.86.97
IMG=docker.io/bigbrain25/guardedge:v2
IP=$(kubectl get node raspi-edge -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}')

restore() {
  ssh "$RASPI" "sudo ctr -n k8s.io task kill -s KILL preview >/dev/null 2>&1; sudo ctr -n k8s.io container rm preview >/dev/null 2>&1" || true
  kubectl -n guardedge scale deploy/camera --replicas=1 >/dev/null
  echo "Selesai, pod camera dijalankan lagi."
}
trap restore EXIT INT TERM

kubectl -n guardedge scale deploy/camera --replicas=0 >/dev/null
kubectl -n guardedge wait --for=delete pod -l app=camera --timeout=90s >/dev/null 2>&1 || true

read -r -d '' PY <<'EOF' || true
import cv2, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
cap = cv2.VideoCapture("/dev/video0", cv2.CAP_V4L2)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/stream":
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
            self.wfile.write(b"<body style='margin:0;background:#111'><img src='/stream' style='width:100%'></body>")
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f"); self.end_headers()
        while True:
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.1); continue
            jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()
            try:
                self.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
            except OSError:
                return
    def log_message(self, *a): pass
ThreadingHTTPServer(("0.0.0.0", 8090), H).serve_forever()
EOF

echo "Preview: http://$IP:8090  (Ctrl+C untuk selesai)"
ssh "$RASPI" "sudo ctr -n k8s.io run --rm --net-host --device /dev/video0 $IMG preview python -c $(printf '%q' "$PY")"
