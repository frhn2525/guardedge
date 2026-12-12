"""Antrean lokal SQLite (store-and-forward). Data tetap tersimpan saat internet putus,
lalu dikirim ke cloud (InfluxDB / notifier) begitu koneksi kembali."""
import json
import os
import sqlite3
import threading
import time

import requests

INFLUX_URL = os.getenv("INFLUX_URL", "http://127.0.0.1:8086")
INFLUX_ORG = os.getenv("INFLUX_ORG", "guardedge")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET", "sensor")
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN", "")
NOTIFIER_URL = os.getenv("NOTIFIER_URL", "")


class Outbox:
    def __init__(self, path, log):
        self.log = log
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS pending ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, payload TEXT, created REAL)"
        )
        self.db.commit()
        self.online = None
        threading.Thread(target=self._sender, daemon=True).start()

    def put(self, kind, payload):
        if payload is None:
            return
        if not isinstance(payload, str):
            payload = json.dumps(payload)
        with self.lock:
            self.db.execute("INSERT INTO pending(kind, payload, created) VALUES (?,?,?)", (kind, payload, time.time()))
            self.db.commit()

    def count(self):
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM pending").fetchone()[0]

    def _rows(self, kind, limit):
        with self.lock:
            return self.db.execute(
                "SELECT id, payload FROM pending WHERE kind=? ORDER BY id LIMIT ?", (kind, limit)
            ).fetchall()

    def _delete(self, ids):
        with self.lock:
            self.db.executemany("DELETE FROM pending WHERE id=?", [(i,) for i in ids])
            self.db.commit()

    def _send_influx(self):
        rows = self._rows("influx", 1000)
        if not rows:
            return True
        r = requests.post(
            f"{INFLUX_URL}/api/v2/write",
            params={"org": INFLUX_ORG, "bucket": INFLUX_BUCKET, "precision": "ms"},
            headers={"Authorization": f"Token {INFLUX_TOKEN}", "Content-Type": "text/plain; charset=utf-8"},
            data="\n".join(p for _, p in rows).encode(),
            timeout=5,
        )
        if r.status_code >= 300:
            self.log.warning("Influx menolak batch (%s): %s", r.status_code, r.text[:200])
            # baris rusak jangan menyumbat antrean selamanya
            if 400 <= r.status_code < 500 and r.status_code not in (401, 403, 404, 429):
                self._delete([i for i, _ in rows])
            return False
        self._delete([i for i, _ in rows])
        if len(rows) >= 20:
            # hanya catat saat mengirim backlog (mis. setelah offline), bukan setiap batch kecil
            self.log.info("Backlog terkirim: %d baris ke InfluxDB (sisa antrean %d)", len(rows), self.count())
        return True

    def _send_notify(self):
        if not NOTIFIER_URL:
            self._delete([i for i, _ in self._rows("notify", 100)])
            return True
        for i, payload in self._rows("notify", 20):
            r = requests.post(f"{NOTIFIER_URL}/api/notify", json=json.loads(payload), timeout=10)
            if r.status_code >= 300:
                return False
            self._delete([i])
        return True

    def _sender(self):
        while True:
            try:
                ok = self._send_influx() and self._send_notify()
            except requests.RequestException as e:
                ok = False
                if self.online is not False:
                    self.log.warning("Cloud tidak terjangkau, data ditahan di antrean lokal: %s", e.__class__.__name__)
            if ok != self.online:
                self.log.info("Status koneksi cloud: %s", "ONLINE" if ok else "OFFLINE")
                self.online = ok
            time.sleep(2 if ok else 5)
