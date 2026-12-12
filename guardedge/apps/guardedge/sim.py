"""Simulator ESP32 A + B (format payload sama persis dengan ESP32_SPEC.md).
Dipakai untuk uji pipeline sebelum firmware asli siap, dan untuk skenario demo yang konsisten.

  python -m guardedge.sim                  # heartbeat normal + perintah interaktif dari stdin
  python -m guardedge.sim --once intrusi   # kirim satu skenario lalu keluar

Perintah: n=normal  p=pir saja  s=suara saja  i=intrusi (pir+jarak+suara)  h=panas  q=keluar
"""
import argparse
import json
import os
import random
import sys
import threading
import time

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from .common import topic

BASE_DIST = 150.0


class Esp32:
    def __init__(self, cid, host, port, user, password):
        self.cid, self.seq = cid, 0
        self.c = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=f"{cid}-sim")
        if user:
            self.c.username_pw_set(user, password)
        online = topic(f"device/{cid}/online")
        self.c.will_set(online, "0", qos=1, retain=True)
        self.c.on_connect = lambda c, *_: c.publish(online, "1", qos=1, retain=True)
        self.c.connect(host, port, keepalive=15)
        self.c.loop_start()

    def publish(self, suffix, payload):
        payload = {"device_id": self.cid, "seq": self.seq, "uptime_ms": int(time.monotonic() * 1000), **payload}
        self.seq += 1
        self.c.publish(topic(suffix), json.dumps(payload))
        print(f"→ {suffix}: {json.dumps(payload)}")


class Sim:
    def __init__(self, args):
        self.temp = 26.0
        self.a = Esp32("esp32-a", args.host, args.port, args.user_a, args.password_a)
        self.b = Esp32("esp32-b", args.host, args.port, args.user_b, args.password_b)
        self.buzzer_off_at = None
        self.b.c.message_callback_add(topic("buzzer/cmd"), self.on_buzzer)
        self.b.c.subscribe(topic("buzzer/cmd"), 1)

    def on_buzzer(self, client, userdata, msg):
        cmd = json.loads(msg.payload)
        on = cmd.get("action") == "ON"
        dur = cmd.get("duration_ms", 30000)
        self.buzzer_off_at = time.time() + dur / 1000 if on else None
        print(f"🔔 BUZZER {cmd.get('action')} pola={cmd.get('pattern')} durasi={dur} ms")
        self.b.c.publish(topic("buzzer/state"), json.dumps(
            {"device_id": "esp32-b", "state": "ON" if on else "OFF", "pattern": cmd.get("pattern"), "remaining_ms": dur if on else 0}))

    def env(self, trigger="periodic", peak=None):
        avg = random.randint(600, 900)
        self.a.publish("env", {"trigger": trigger, "temperature": round(self.temp + random.uniform(-0.2, 0.2), 1),
                               "humidity": round(60 + random.uniform(-1, 1), 1), "dht_ok": True,
                               "sound_avg": avg, "sound_peak": peak or avg + random.randint(100, 600)})

    def motion(self, trigger="periodic", pir=0, dist=None):
        self.b.publish("motion", {"trigger": trigger, "pir": pir,
                                  "distance_cm": round(dist or BASE_DIST + random.uniform(-2, 2), 1), "distance_ok": True})

    def scenario(self, name):
        if name == "n":
            self.temp = 26.0
            self.motion("pir", 0)
        elif name == "p":
            self.motion("pir", 1)
        elif name == "s":
            self.env("sound", peak=3200)
        elif name == "i":
            self.motion("pir", 1)
            time.sleep(0.6)
            self.motion("distance", 1, dist=60.0)
            time.sleep(0.6)
            self.env("sound", peak=3500)
        elif name == "h":
            self.temp = 33.5
            self.env()

    def heartbeat(self):
        while True:
            self.env()
            self.motion()
            if self.buzzer_off_at and time.time() > self.buzzer_off_at:
                self.buzzer_off_at = None
                self.b.c.publish(topic("buzzer/state"), json.dumps({"device_id": "esp32-b", "state": "OFF", "remaining_ms": 0}))
                print("🔕 BUZZER mati otomatis")
            time.sleep(5)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default=os.getenv("MQTT_HOST_LAN", "127.0.0.1"))
    p.add_argument("--port", type=int, default=1884)
    p.add_argument("--user-a", default="esp32-a")
    p.add_argument("--user-b", default="esp32-b")
    p.add_argument("--password-a", default=os.getenv("MQTT_PASS_ESP32_A", ""))
    p.add_argument("--password-b", default=os.getenv("MQTT_PASS_ESP32_B", ""))
    p.add_argument("--once", choices=["normal", "pir", "suara", "intrusi", "panas"])
    args = p.parse_args()
    sim = Sim(args)
    time.sleep(1)
    if args.once:
        sim.scenario(args.once[0] if args.once != "panas" else "h")
        time.sleep(2)
        return
    threading.Thread(target=sim.heartbeat, daemon=True).start()
    print(__doc__)
    for cmd in sys.stdin:
        cmd = cmd.strip().lower()
        if cmd == "q":
            break
        sim.scenario(cmd)


if __name__ == "__main__":
    main()
