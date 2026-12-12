"""Fusion pod (Raspi): gabungkan data sensor, hitung skor ancaman, kendalikan buzzer + kamera.

Skor intrusi dalam jendela WINDOW_S detik: PIR (+1), jarak berubah > DIST_DELTA_CM dari baseline (+1),
suara > SOUND_THRESHOLD (+1). Skor 1 = WASPADA, skor >= 2 = INTRUSI.
"""
import json
import os
import threading
import time
import uuid

from .common import NODE, VERSION, env_float, env_int, line, mqtt_client, setup_logging, topic, touch_health
from .outbox import Outbox

log = setup_logging("fusion")

WINDOW_S = env_float("WINDOW_S", 5)
DIST_DELTA_CM = env_float("DIST_DELTA_CM", 30)
SOUND_THRESHOLD = env_int("SOUND_THRESHOLD", 2500)
# Lonjakan listrik (DHT22/Wi-Fi) memberi peak tinggi dengan rata-rata rendah; suara asli menaikkan keduanya.
SOUND_AVG_MIN = env_int("SOUND_AVG_MIN", 0)
TEMP_MAX = env_float("TEMP_MAX", 30)
HUM_MAX = env_float("HUM_MAX", 70)
HOLD_S = env_float("INTRUSION_HOLD_S", 30)
BUZZER_MS = env_int("BUZZER_MS", 10000)
STATUS_EVERY_S = env_float("STATUS_EVERY_S", 5)

outbox = Outbox(os.getenv("QUEUE_DB", "/var/lib/guardedge/fusion-queue.db"), log)
lock = threading.Lock()
st = {
    "pir_ts": 0.0, "dist_ts": 0.0, "sound_ts": 0.0,
    "baseline": None, "distance": None, "pir": 0,
    "temperature": None, "humidity": None, "sound_peak": None,
    "env_alarm": False, "status": "NORMAL", "score": 0, "reasons": [],
    "intrusion_until": 0.0, "event_id": None, "devices": {}, "buzzer": "OFF",
}


def publish(client, suffix, payload, qos=0, retain=False):
    client.publish(topic(suffix), json.dumps(payload), qos=qos, retain=retain)


def handle_env(d, now):
    st["temperature"], st["humidity"] = d.get("temperature"), d.get("humidity")
    st["sound_peak"] = d.get("sound_peak")
    if (st["sound_peak"] or 0) >= SOUND_THRESHOLD and (d.get("sound_avg") or 0) >= SOUND_AVG_MIN:
        st["sound_ts"] = now
    outbox.put("influx", line("env", {"room": "room1", "device": d.get("device_id")}, {
        "temperature": d.get("temperature"), "humidity": d.get("humidity"),
        "sound_avg": d.get("sound_avg"), "sound_peak": d.get("sound_peak"),
        "dht_ok": d.get("dht_ok"), "seq": d.get("seq"),
    }))


def handle_motion(d, now):
    st["pir"] = int(d.get("pir") or 0)
    if st["pir"]:
        st["pir_ts"] = now
    dist = d.get("distance_cm") if d.get("distance_ok") else None
    st["distance"] = dist
    if dist is not None:
        if st["baseline"] is None:
            st["baseline"] = dist
        elif abs(dist - st["baseline"]) > DIST_DELTA_CM:
            st["dist_ts"] = now
        elif now - max(st["pir_ts"], st["dist_ts"]) > WINDOW_S:
            # baseline hanya diperbarui saat ruangan tenang
            st["baseline"] = round(0.8 * st["baseline"] + 0.2 * dist, 1)
    outbox.put("influx", line("motion", {"room": "room1", "device": d.get("device_id")}, {
        "pir": st["pir"], "distance_cm": dist, "baseline_cm": st["baseline"], "seq": d.get("seq"),
    }))


def handle_verify(d):
    outbox.put("influx", line("verify", {"room": "room1", "node": d.get("node")}, {
        "person": bool(d.get("person")), "count": int(d.get("count", 0)),
        "confidence": float(d.get("confidence", 0.0)), "latency_ms": float(d.get("latency_ms", 0.0)),
        "event_id": d.get("event_id"),
    }))
    who = f"{d.get('count')} orang" if d.get("person") else "TIDAK ada orang"
    outbox.put("notify", {"text": (
        f"🤖 Verifikasi AI event {d.get('event_id')}: {who} "
        f"(conf {d.get('confidence', 0):.2f}, {d.get('latency_ms', 0):.0f} ms di {d.get('node')})"
    )})


def on_message(client, userdata, msg):
    now = time.time()
    try:
        d = json.loads(msg.payload) if msg.payload[:1] in (b"{", b"[") else msg.payload.decode()
    except (ValueError, UnicodeDecodeError):
        log.warning("Payload tidak valid di %s", msg.topic)
        return
    with lock:
        if msg.topic == topic("env"):
            handle_env(d, now)
        elif msg.topic == topic("motion"):
            handle_motion(d, now)
        elif msg.topic == topic("verify"):
            handle_verify(d)
        elif msg.topic == topic("buzzer/state"):
            st["buzzer"] = d.get("state", "?")
            outbox.put("influx", line("buzzer", {"room": "room1"}, {"on": st["buzzer"] == "ON", "pattern": d.get("pattern")}))
        elif msg.topic.startswith(topic("device/")):
            dev = msg.topic.split("/")[-2]
            st["devices"][dev] = d == "1" or d == 1
            outbox.put("influx", line("device", {"room": "room1", "device": dev}, {"online": st["devices"][dev]}))
            log.info("Perangkat %s %s", dev, "ONLINE" if st["devices"][dev] else "OFFLINE")


def evaluate(client, now):
    reasons = [r for r, k in (("pir", "pir_ts"), ("jarak", "dist_ts"), ("suara", "sound_ts")) if now - st[k] <= WINDOW_S]
    score = len(reasons)
    if score >= 2:
        if now >= st["intrusion_until"]:
            st["event_id"] = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
            log.warning("INTRUSI! event=%s alasan=%s", st["event_id"], reasons)
            publish(client, "buzzer/cmd", {"action": "ON", "duration_ms": BUZZER_MS, "pattern": "alarm"}, qos=1)
            publish(client, "camera/cmd", {"event_id": st["event_id"], "reasons": reasons, "score": score}, qos=1)
            outbox.put("influx", line("intrusion", {"room": "room1"}, {"score": score, "reasons": ",".join(reasons), "event_id": st["event_id"]}))
        st["intrusion_until"] = now + HOLD_S
    status = "INTRUSI" if now < st["intrusion_until"] else ("WASPADA" if score == 1 else "NORMAL")

    env_alarm = (st["temperature"] or 0) > TEMP_MAX or (st["humidity"] or 0) > HUM_MAX
    if env_alarm and not st["env_alarm"]:
        log.warning("Alarm lingkungan: suhu=%s kelembapan=%s", st["temperature"], st["humidity"])
        publish(client, "buzzer/cmd", {"action": "ON", "duration_ms": 3000, "pattern": "warning"}, qos=1)
        outbox.put("notify", {"text": f"🌡️ Alarm lingkungan ruang server: suhu {st['temperature']} °C, kelembapan {st['humidity']} %"})
    st["env_alarm"] = env_alarm

    changed = (status, reasons) != (st["status"], st["reasons"])
    if status != st["status"]:
        log.info("Status %s -> %s (skor %d %s)", st["status"], status, score, reasons)
    st.update(status=status, score=score, reasons=reasons)
    return changed


def status_payload():
    return {
        "status": st["status"], "score": st["score"], "reasons": st["reasons"],
        "event_id": st["event_id"] if st["status"] == "INTRUSI" else None,
        "env_alarm": st["env_alarm"], "temperature": st["temperature"], "humidity": st["humidity"],
        "distance_cm": st["distance"], "baseline_cm": st["baseline"], "pir": st["pir"],
        "sound_peak": st["sound_peak"], "buzzer": st["buzzer"], "devices": st["devices"],
        "cloud_online": outbox.online, "queue": outbox.count(),
        "node": NODE, "version": VERSION, "ts": int(time.time() * 1000),
    }


def main():
    log.info("Fusion start: window=%ss jarak>%scm suara>%s (avg>=%s) suhu>%s kelembapan>%s",
             WINDOW_S, DIST_DELTA_CM, SOUND_THRESHOLD, SOUND_AVG_MIN, TEMP_MAX, HUM_MAX)
    subs = [(topic(s), 1) for s in ("env", "motion", "verify", "buzzer/state", "device/+/online")]
    client = mqtt_client("fusion", subs, on_message, log)
    last_pub = 0.0
    while True:
        now = time.time()
        with lock:
            changed = evaluate(client, now)
            if changed or now - last_pub >= STATUS_EVERY_S:
                p = status_payload()
                publish(client, "status", p, qos=1, retain=True)
                outbox.put("influx", line("status", {"room": "room1", "node": NODE, "version": VERSION}, {
                    "level": {"NORMAL": 0, "WASPADA": 1, "INTRUSI": 2}[p["status"]],
                    "status": p["status"], "score": p["score"], "env_alarm": p["env_alarm"],
                }))
                last_pub = now
        touch_health()
        time.sleep(0.5)


if __name__ == "__main__":
    main()
