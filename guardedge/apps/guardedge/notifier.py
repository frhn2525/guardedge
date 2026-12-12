"""Notifier (cloud, VPS2): terima foto intrusi + pesan dari edge, simpan foto di volume,
kirim ke Telegram, dan pantau status node lewat Kubernetes API (alert node down)."""
import json
import logging
import os
import threading
import time
from pathlib import Path

import requests
from flask import Flask, request, send_from_directory

from .common import setup_logging

log = setup_logging("notifier")
app = Flask(__name__)
logging.getLogger("werkzeug").setLevel(logging.WARNING)

DATA = Path(os.getenv("DATA_DIR", "/data"))
SNAP_DIR = DATA / "snapshots"
TG_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TG_CHAT = os.getenv("TELEGRAM_CHAT_ID", "")
WATCH_NODES = [n for n in os.getenv("WATCH_NODES", "").split(",") if n]
SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")


def telegram(method, **kwargs):
    if not (TG_TOKEN and TG_CHAT):
        log.info("[telegram nonaktif] %s %s", method, kwargs.get("data", {}).get("text") or kwargs.get("data", {}).get("caption"))
        return
    try:
        r = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/{method}", timeout=20, **kwargs)
        if not r.ok:
            log.warning("Telegram %s gagal: %s", method, r.text[:200])
    except requests.RequestException as e:
        log.warning("Telegram tidak terjangkau: %s", e)


def send_text(text):
    telegram("sendMessage", data={"chat_id": TG_CHAT, "text": text})


@app.post("/api/snapshot")
def snapshot():
    meta = json.loads(request.form["meta"])
    photo = request.files["photo"].read()
    (SNAP_DIR / f"{meta['event_id']}.jpg").write_bytes(photo)
    (SNAP_DIR / f"{meta['event_id']}.json").write_text(json.dumps(meta))
    delay = time.time() - meta["ts"] / 1000
    caption = (f"🚨 INTRUSI di ruang server\nEvent: {meta['event_id']}\nPemicu: {', '.join(meta.get('reasons', []))}"
               f"\nWaktu: {time.strftime('%d-%m-%Y %H:%M:%S', time.localtime(meta['ts'] / 1000))}")
    if delay > 60:
        caption += f"\n(tertunda {delay / 60:.0f} menit, edge sempat offline)"
    log.info("Foto %s diterima dari %s (tertunda %.0f s)", meta["event_id"], meta.get("node"), delay)
    telegram("sendPhoto", data={"chat_id": TG_CHAT, "caption": caption}, files={"photo": ("foto.jpg", photo, "image/jpeg")})
    return {"ok": True}


@app.post("/api/notify")
def notify():
    text = request.get_json()["text"]
    log.info("Notifikasi: %s", text)
    send_text(text)
    return {"ok": True}


@app.get("/snapshots/<path:name>")
def get_snapshot(name):
    return send_from_directory(SNAP_DIR, name)


@app.get("/healthz")
def healthz():
    return {"ok": True, "snapshots": len(list(SNAP_DIR.glob("*.jpg")))}


def node_watcher():
    """Kirim alert ke Telegram saat node edge berubah Ready <-> NotReady."""
    if not SA.exists():
        log.info("Bukan di dalam cluster, node watcher nonaktif")
        return
    api = f"https://{os.environ['KUBERNETES_SERVICE_HOST']}:{os.environ['KUBERNETES_SERVICE_PORT']}"
    headers = {"Authorization": f"Bearer {(SA / 'token').read_text()}"}
    last = {}
    while True:
        try:
            nodes = requests.get(f"{api}/api/v1/nodes", headers=headers, verify=str(SA / "ca.crt"), timeout=10).json()["items"]
            for n in nodes:
                name = n["metadata"]["name"]
                if WATCH_NODES and name not in WATCH_NODES:
                    continue
                ready = next((c["status"] == "True" for c in n["status"]["conditions"] if c["type"] == "Ready"), False)
                if name in last and last[name] != ready:
                    msg = f"✅ Node {name} kembali Ready" if ready else f"⚠️ Node {name} DOWN (NotReady), cek perangkat/koneksi"
                    log.warning(msg)
                    send_text(msg)
                last[name] = ready
        except (requests.RequestException, KeyError) as e:
            log.warning("Gagal membaca status node: %s", e)
        time.sleep(10)


def main():
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=node_watcher, daemon=True).start()
    send_text("ℹ️ GuardEdge notifier aktif")
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")), threaded=True)


if __name__ == "__main__":
    main()
