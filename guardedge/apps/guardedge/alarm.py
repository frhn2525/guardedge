"""Alarm satpam (laptop pos satpam): web dashboard lokal yang menampilkan status ruang server,
foto intrusi + hasil AI, dan membunyikan alarm di browser. Tidak butuh internet (tanpa CDN)."""
import json
import logging
import os
import queue
import threading
import time
from pathlib import Path

from flask import Flask, Response, send_file

from .common import NODE, VERSION, mqtt_client, setup_logging, topic, touch_health

log = setup_logging("alarm")
app = Flask(__name__)
logging.getLogger("werkzeug").setLevel(logging.WARNING)
PAGE = Path(__file__).with_name("alarm.html")

state = {"status": None, "snapshot": None, "verify": None, "devices": {}, "log": []}
listeners = []
lock = threading.Lock()


def broadcast(kind, data):
    msg = f"event: {kind}\ndata: {json.dumps(data)}\n\n"
    with lock:
        for q in list(listeners):
            try:
                q.put_nowait(msg)
            except queue.Full:
                listeners.remove(q)


def add_log(text):
    entry = {"ts": int(time.time() * 1000), "text": text}
    state["log"] = ([entry] + state["log"])[:50]
    broadcast("log", entry)


def on_message(client, userdata, msg):
    t = msg.topic
    if t.startswith(topic("device/")):
        dev = t.split("/")[-2]
        state["devices"][dev] = msg.payload.decode() == "1"
        broadcast("devices", state["devices"])
        return
    d = json.loads(msg.payload)
    if t == topic("status"):
        prev = (state["status"] or {}).get("status")
        state["status"] = d
        if d["status"] != prev:
            add_log(f"Status {prev or '-'} → {d['status']} {', '.join(d.get('reasons') or [])}")
        broadcast("status", d)
    elif t == topic("snapshot"):
        state["snapshot"] = d
        add_log(f"Foto event {d['event_id']} diterima dari {d['node']}")
        broadcast("snapshot", d)
    elif t == topic("verify"):
        state["verify"] = d
        verdict = f"{d['count']} orang terdeteksi" if d["person"] else "tidak ada orang"
        add_log(f"AI ({d['node']}, {d['latency_ms']:.0f} ms): {verdict}")
        broadcast("verify", d)


@app.get("/")
def index():
    return send_file(PAGE)


@app.get("/events")
def events():
    q = queue.Queue(maxsize=100)
    with lock:
        listeners.append(q)
    snapshot = {k: state[k] for k in ("status", "snapshot", "verify", "devices", "log")}

    def stream():
        yield f"event: init\ndata: {json.dumps(snapshot)}\n\n"
        try:
            while True:
                try:
                    yield q.get(timeout=15)
                except queue.Empty:
                    yield ": ping\n\n"
        finally:
            with lock:
                if q in listeners:
                    listeners.remove(q)

    return Response(stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def healthz():
    return {"ok": True, "node": NODE, "version": VERSION}


def heartbeat():
    while True:
        touch_health()
        time.sleep(5)


def main():
    subs = [(topic(s), 1) for s in ("status", "snapshot", "verify", "device/+/online")]
    mqtt_client("alarm", subs, on_message, log)
    threading.Thread(target=heartbeat, daemon=True).start()
    port = int(os.getenv("ALARM_PORT", "8080"))
    log.info("Dashboard satpam di http://0.0.0.0:%d", port)
    app.run(host="0.0.0.0", port=port, threaded=True)


if __name__ == "__main__":
    main()
