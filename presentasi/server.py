"""Server website presentasi GuardEdge: file statis + /api/live (status sistem asli, hanya baca).

Data LIVE diambil dari dua sumber, keduanya di sisi server sehingga token tidak pernah sampai ke browser:
  - InfluxDB (token read-only): status fusion, sensor, perangkat, buzzer, hasil AI, kesehatan node edge
  - Kubernetes API (ServiceAccount read-only): node Ready/NotReady dan penempatan pod namespace guardedge
"""
import csv
import io
import json
import os
import ssl
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STATIC = Path(__file__).resolve().parent / "static"
INFLUX_URL = os.getenv("INFLUX_URL", "http://influxdb.guardedge.svc:8086")
INFLUX_ORG = os.getenv("INFLUX_ORG", "guardedge")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET", "sensor")
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN", "")
NAMESPACE = os.getenv("WATCH_NAMESPACE", "guardedge")
SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")
CACHE_S = 2.0

cache = {"ts": 0.0, "data": None}
lock = threading.Lock()


def flux(query):
    """Jalankan query Flux, kembalikan daftar baris (dict) dari CSV hasil."""
    req = urllib.request.Request(
        f"{INFLUX_URL}/api/v2/query?org={INFLUX_ORG}", data=query.encode(),
        headers={"Authorization": f"Token {INFLUX_TOKEN}", "Content-Type": "application/vnd.flux", "Accept": "application/csv"})
    with urllib.request.urlopen(req, timeout=4) as r:
        text = r.read().decode()
    rows = []
    for block in text.split("\r\n\r\n"):
        lines = [l for l in block.splitlines() if l.strip()]
        if len(lines) > 1:
            rows += list(csv.DictReader(io.StringIO("\n".join(lines))))
    return rows


def last(measurement, rng="-10m", group=None):
    """Nilai terakhir setiap field sebuah measurement; dengan group=tag hasilnya per nilai tag."""
    q = (f'from(bucket:"{INFLUX_BUCKET}") |> range(start: {rng}) '
         f'|> filter(fn: (r) => r._measurement == "{measurement}") |> last()')
    # Satu measurement bisa punya beberapa seri (tag node/device/versi berbeda): ambil baris dengan
    # _time terbaru, lalu kumpulkan semua field yang ditulis pada saat itu.
    latest = {}
    for r in flux(q):
        key = r.get(group, "?") if group else None
        cur = latest.get(key)
        if cur is None or r["_time"] > cur["_time"]:
            latest[key] = {"_time": r["_time"], "rows": [r]}
        elif r["_time"] == cur["_time"]:
            cur["rows"].append(r)
    out = {}
    for key, v in latest.items():
        d = {r["_field"]: num(r["_value"]) for r in v["rows"]}
        d["_time"] = v["_time"]
        out[key] = d
    return out if group else out.get(None, {})


def num(v):
    if v in ("true", "false"):
        return v == "true"
    try:
        return float(v) if "." in v or "e" in v else int(v)
    except ValueError:
        return v


def kube(path):
    ctx = ssl.create_default_context(cafile=str(SA / "ca.crt"))
    req = urllib.request.Request(f"https://kubernetes.default.svc{path}",
                                 headers={"Authorization": "Bearer " + (SA / "token").read_text().strip()})
    with urllib.request.urlopen(req, timeout=4, context=ctx) as r:
        return json.loads(r.read())


def collect():
    data, errors = {"ts": int(time.time() * 1000)}, []
    try:
        data["status"] = last("status", "-2m")
        data["env"] = last("env", "-2m")
        data["motion"] = last("motion", "-2m")
        data["devices"] = {k: v.get("online") for k, v in last("device", "-24h", "device").items()}
        data["buzzer"] = last("buzzer", "-1h")
        data["verify"] = last("verify", "-24h")
        data["intrusion"] = last("intrusion", "-24h")
        data["health"] = last("node_health", "-2m", "node")
    except Exception as e:  # noqa: BLE001 - tampilkan saja di UI, website tetap jalan
        errors.append(f"influx: {e.__class__.__name__}")
    if SA.exists():
        try:
            data["nodes"] = {n["metadata"]["name"]: any(c["type"] == "Ready" and c["status"] == "True" for c in n["status"].get("conditions", []))
                             for n in kube("/api/v1/nodes")["items"]}
            data["pods"] = [{
                "app": p["metadata"].get("labels", {}).get("app", p["metadata"]["name"]),
                "node": p["spec"].get("nodeName"), "phase": p["status"].get("phase"),
                "ready": all(c.get("ready") for c in p["status"].get("containerStatuses", [])) if p["status"].get("containerStatuses") else False,
                "image": (p["spec"]["containers"][0]["image"].rsplit(":", 1) + [""])[1],
                "deleting": bool(p["metadata"].get("deletionTimestamp")),
            } for p in kube(f"/api/v1/namespaces/{NAMESPACE}/pods")["items"]]
        except Exception as e:  # noqa: BLE001
            errors.append(f"kubernetes: {e.__class__.__name__}")
    data["errors"] = errors
    return data


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(STATIC), **kw)

    def do_GET(self):
        if self.path.startswith("/api/live"):
            with lock:
                if time.time() - cache["ts"] > CACHE_S:
                    cache["data"], cache["ts"] = collect(), time.time()
                body = json.dumps(cache["data"]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/healthz":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        else:
            super().do_GET()

    def end_headers(self):
        # Browser selalu memeriksa ulang file statis, supaya perubahan setelah deploy langsung terlihat
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):
        if not self.path.startswith(("/api/live", "/healthz")):
            super().log_message(fmt, *args)


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    print(f"Presentasi GuardEdge di :{port}, LIVE dari {INFLUX_URL} + Kubernetes ({NAMESPACE})", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
