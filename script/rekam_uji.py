#!/usr/bin/env python3
"""Perekam pengujian hardware GuardEdge: catat lini masa semua topik MQTT selama satu sesi uji.

Yang dicatat (dengan cap waktu milidetik):
  - data sensor ESP32 (env, motion), status online / Last Will
  - perubahan status fusion (NORMAL/WASPADA/INTRUSI, skor, alasan, alarm suhu)
  - perintah & status buzzer, foto dari kamera, hasil verifikasi AI
Di akhir: ringkasan per event INTRUSI (selisih waktu pemicu -> buzzer -> foto -> hasil AI).

Hasil:
  dokumentasi/logs/hw-<label>.txt       log lengkap (tanpa warna)
  dokumentasi/foto-uji/<label>-*.jpg    foto snapshot + foto beranotasi AI

Pemakaian (dari folder Project_UAS):
  guardedge/.venv/bin/python script/rekam_uji.py --label h5-intrusi --durasi 300
  guardedge/.venv/bin/python script/rekam_uji.py --label h3-normal --sensor   # tampilkan juga tiap pesan sensor
"""
import argparse
import base64
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cek_esp32 import find_host, read_secret  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "dokumentasi" / "logs"
FOTO = ROOT / "dokumentasi" / "foto-uji"
T = "guardedge/room1/"

state = {"status": None, "score": None, "reasons": None, "env_alarm": None, "buzzer": None}
events = {}          # event_id -> dict waktu tiap tahap
last_intrusi = None  # event_id terakhir, untuk mengaitkan buzzer/foto
alarm_cmd_ts = None  # waktu buzzer/cmd alarm terakhir (dikirim fusion sebelum camera/cmd dan status)
LOGF = None


def ts():
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def log(src, text):
    line = f"{ts()}  {src:<8} {text}"
    print(line, flush=True)
    LOGF.write(re.sub(r"\033\[[0-9;]*m", "", line) + "\n")
    LOGF.flush()


def on_message(client, args, msg):
    global last_intrusi, alarm_cmd_ts
    now = time.time()
    sub = msg.topic[len(T):]
    try:
        d = json.loads(msg.payload)
    except ValueError:
        d = msg.payload.decode("utf-8", "replace")

    if sub == "status" and isinstance(d, dict):
        if msg.retain:
            log("fusion", f"status awal {d.get('status')} (retained) baseline {d.get('baseline_cm')} cm")
        key = {k: d.get(k) for k in state if k != "buzzer"}
        changed = {k: v for k, v in key.items() if state[k] != v}
        if changed and not msg.retain:
            log("fusion", f"{d.get('status'):<8} skor {d.get('score')} alasan {d.get('reasons')}"
                          f"{'  ALARM SUHU' if d.get('env_alarm') else ''}  | suhu {d.get('temperature')} "
                          f"jarak {d.get('distance_cm')}/{d.get('baseline_cm')} cm  pir {d.get('pir')} suara {d.get('sound_peak')}")
        if d.get("status") == "INTRUSI" and d.get("event_id") and d["event_id"] not in events:
            last_intrusi = d["event_id"]
            events[last_intrusi] = {"t0": now, "reasons": d.get("reasons")}
            log("fusion", f"*** EVENT {last_intrusi} dimulai, alasan {d.get('reasons')}")
        state.update(key)
    elif sub in ("env", "motion"):
        if args.sensor:
            body = {k: v for k, v in d.items() if k not in ("device_id", "uptime_ms")}
            log(d.get("device_id", sub), json.dumps(body))
    elif sub == "buzzer/cmd":
        log("raspi", f"→ buzzer/cmd {json.dumps(d)}")
        if d.get("action") == "ON" and d.get("pattern") == "alarm":
            alarm_cmd_ts = now
    elif sub == "buzzer/state":
        log("esp32-b", f"buzzer {d.get('state')} pola {d.get('pattern')} sisa {d.get('remaining_ms')} ms")
        if last_intrusi and d.get("state") == "ON":
            events[last_intrusi].setdefault("buzzer_on", now)
    elif sub == "camera/cmd":
        log("raspi", f"→ camera/cmd event {d.get('event_id')}")
        # Event dimulai di sini: status INTRUSI bisa tiba setelah buzzer ON, jadi jangan menunggu status.
        last_intrusi = d.get("event_id")
        events.setdefault(last_intrusi, {"t0": alarm_cmd_ts or now, "reasons": d.get("reasons")})
    elif sub == "snapshot" and isinstance(d, dict):
        eid = d.get("event_id")
        size = len(d.get("jpeg_b64", "")) * 3 // 4
        f = FOTO / f"{args.label}-{eid}-foto.jpg"
        f.write_bytes(base64.b64decode(d["jpeg_b64"]))
        log("camera", f"foto event {eid} ({size // 1024} KB) → {f.relative_to(ROOT)}")
        events.setdefault(eid, {"t0": now}).setdefault("foto", now)
    elif sub == "verify" and isinstance(d, dict):
        eid = d.get("event_id")
        res = f"{d.get('count')} ORANG" if d.get("person") else "tidak ada orang"
        extra = ""
        if d.get("annotated_b64"):
            f = FOTO / f"{args.label}-{eid}-ai.jpg"
            f.write_bytes(base64.b64decode(d["annotated_b64"]))
            extra = f" → {f.relative_to(ROOT)}"
        log("ai", f"event {eid}: {res}, conf {d.get('confidence', 0):.2f}, inferensi {d.get('latency_ms', 0):.0f} ms "
                  f"di {d.get('node')}{extra}")
        e = events.setdefault(eid, {"t0": now})
        e.update(verify=now, person=d.get("person"), conf=d.get("confidence"), lat=d.get("latency_ms"), node=d.get("node"))
    elif sub.startswith("device/") and sub.endswith("/online"):
        log(sub.split("/")[1], ("ONLINE" if str(d) == "1" else "OFFLINE (Last Will)") + (" (retained)" if msg.retain else ""))


def summary():
    log("ringkas", f"===== {len(events)} event INTRUSI =====")
    ms = lambda e, k: f"{(e[k] - e['t0']) * 1000:.0f} ms" if k in e else "-"
    for i, (eid, e) in enumerate(events.items(), 1):
        ai = ("ORANG" if e.get("person") else "tidak ada orang") if "verify" in e else "-"
        log("ringkas", f"{i}. {eid} alasan {e.get('reasons')} | buzzer +{ms(e, 'buzzer_on')} | foto +{ms(e, 'foto')} | "
                       f"AI +{ms(e, 'verify')} = {ai} conf {e.get('conf') or 0:.2f} ({e.get('lat') or 0:.0f} ms @ {e.get('node')})")


def main():
    global LOGF
    ap = argparse.ArgumentParser(description="Rekam lini masa pengujian hardware GuardEdge.")
    ap.add_argument("--label", required=True, help="nama sesi, mis. h5-intrusi (dipakai untuk nama file)")
    ap.add_argument("--durasi", type=float, default=0, help="berhenti setelah N detik (0 = sampai Ctrl+C)")
    ap.add_argument("--sensor", action="store_true", help="catat juga setiap pesan sensor env/motion")
    ap.add_argument("--host")
    args = ap.parse_args()

    LOGS.mkdir(parents=True, exist_ok=True)
    FOTO.mkdir(parents=True, exist_ok=True)
    LOGF = open(LOGS / f"hw-{args.label}.txt", "a", encoding="utf-8")
    host = args.host or find_host()
    LOGF.write(f"\n# Sesi {args.label} mulai {datetime.now():%Y-%m-%d %H:%M:%S}, broker {host}:1884\n")

    c = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=f"rekam-uji-{args.label}", userdata=args)
    c.username_pw_set("guardedge", read_secret("MQTT_PASS_GUARDEDGE"))
    c.on_connect = lambda cl, *a: (cl.subscribe(T + "#", 1), log("rekam", f"tersambung {host}:1884, sesi '{args.label}'"))
    c.on_message = on_message
    c.connect(host, 1884, keepalive=15)
    c.loop_start()
    start = time.time()
    try:
        while not args.durasi or time.time() - start < args.durasi:
            time.sleep(0.3)
    except KeyboardInterrupt:
        pass
    c.loop_stop()
    summary()
    LOGF.close()


if __name__ == "__main__":
    main()
