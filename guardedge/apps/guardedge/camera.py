"""Camera pod (Raspi): saat fusion memerintahkan (INTRUSI), ambil foto pintu dari webcam USB,
kirim ke AI pod lewat MQTT, simpan lokal, lalu unggah ke cloud (ditahan jika offline)."""
import base64
import json
import os
import threading
import time
from pathlib import Path

import cv2
import requests

from .common import NODE, env_int, mqtt_client, setup_logging, topic, touch_health

log = setup_logging("camera")

DEVICE = os.getenv("CAMERA_DEVICE", "/dev/video0")
WIDTH, HEIGHT = env_int("CAMERA_WIDTH", 640), env_int("CAMERA_HEIGHT", 480)
DATA = Path(os.getenv("DATA_DIR", "/var/lib/guardedge"))
NOTIFIER_URL = os.getenv("NOTIFIER_URL", "")
SNAP_DIR, PENDING_DIR = DATA / "snapshots", DATA / "pending"

latest = {"frame": None, "ts": 0.0}


def grabber():
    """Baca frame terus-menerus supaya foto saat event adalah frame terbaru (bukan sisa buffer)."""
    while True:
        cap = cv2.VideoCapture(DEVICE, cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
        cap.set(cv2.CAP_PROP_FPS, 10)
        if not cap.isOpened():
            log.error("Webcam %s tidak bisa dibuka, coba lagi 5 detik", DEVICE)
            time.sleep(5)
            continue
        log.info("Webcam %s terbuka %dx%d", DEVICE, WIDTH, HEIGHT)
        while True:
            ok, frame = cap.read()
            if not ok:
                log.warning("Gagal membaca frame, buka ulang webcam")
                break
            latest["frame"], latest["ts"] = frame, time.time()
            touch_health()
        cap.release()
        time.sleep(1)


def on_message(client, userdata, msg):
    cmd = json.loads(msg.payload)
    event_id = cmd.get("event_id") or time.strftime("%Y%m%d-%H%M%S")
    frame = latest["frame"]
    if frame is None or time.time() - latest["ts"] > 3:
        log.error("Tidak ada frame terbaru untuk event %s", event_id)
        return
    frame = frame.copy()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    cv2.putText(frame, f"GuardEdge {stamp}", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
    ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        return
    data = jpg.tobytes()
    (SNAP_DIR / f"{event_id}.jpg").write_bytes(data)
    meta = {"event_id": event_id, "ts": int(time.time() * 1000), "node": NODE,
            "reasons": cmd.get("reasons", []), "score": cmd.get("score")}
    (PENDING_DIR / f"{event_id}.json").write_text(json.dumps(meta))
    client.publish(topic("snapshot"), json.dumps({**meta, "jpeg_b64": base64.b64encode(data).decode()}), qos=1)
    log.info("Foto event %s diambil (%d KB) dan dikirim ke AI", event_id, len(data) // 1024)


def uploader():
    """Unggah foto ke cloud; jika gagal (offline) file tetap di pending/ dan dicoba lagi."""
    while True:
        for meta_file in sorted(PENDING_DIR.glob("*.json")):
            if not NOTIFIER_URL:
                break
            meta = json.loads(meta_file.read_text())
            jpg = SNAP_DIR / f"{meta['event_id']}.jpg"
            try:
                r = requests.post(f"{NOTIFIER_URL}/api/snapshot", data={"meta": json.dumps(meta)},
                                  files={"photo": (jpg.name, jpg.read_bytes(), "image/jpeg")}, timeout=15)
                if r.status_code < 300:
                    meta_file.unlink()
                    log.info("Foto %s terunggah ke cloud", meta["event_id"])
            except (requests.RequestException, FileNotFoundError) as e:
                log.warning("Unggah foto %s tertunda: %s", meta["event_id"], e.__class__.__name__)
                break
        time.sleep(5)


def main():
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=grabber, daemon=True).start()
    threading.Thread(target=uploader, daemon=True).start()
    mqtt_client("camera", [(topic("camera/cmd"), 1)], on_message, log)
    while True:
        time.sleep(60)


if __name__ == "__main__":
    main()
