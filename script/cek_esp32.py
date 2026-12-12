#!/usr/bin/env python3
"""Cek apakah ESP32 fisik benar-benar mengirim data ke broker MQTT di Raspi, dan apakah isinya sesuai ESP32_SPEC.md.

Dua sumber yang dipantau bersamaan:
  1. Log broker mosquitto (lewat kubectl) -> siapa yang mencoba konnek, dari IP mana, ditolak/diterima.
     Ini satu-satunya cara melihat ESP32 yang gagal login (password salah tidak pernah sampai ke topik).
  2. Topik MQTT guardedge/room1/* -> isi payload divalidasi per field, seq dicek (pesan hilang / reboot).

Pemakaian (dari folder Project_UAS, di laptop):
  guardedge/.venv/bin/python script/cek_esp32.py              # pantau sampai Ctrl+C, lalu ringkasan
  guardedge/.venv/bin/python script/cek_esp32.py --durasi 60  # pantau 60 detik
  guardedge/.venv/bin/python script/cek_esp32.py --raw        # tampilkan juga JSON mentah
  guardedge/.venv/bin/python script/cek_esp32.py --host 192.168.137.16

Password MQTT diambil dari guardedge/secrets.env (user 'guardedge', hanya baca) dan tidak pernah dicetak.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

ROOT = Path(__file__).resolve().parent.parent
SECRETS = ROOT / "guardedge" / "secrets.env"
KUBECONFIG = os.path.expanduser("~/.kube/guardedge.conf")
T = "guardedge/room1/"
MAX_PAYLOAD = 256
PERIODIC_S = 5.0  # interval heartbeat menurut spesifikasi

# ---------- tampilan ----------
TTY = sys.stdout.isatty()
def c(code, s): return f"\033[{code}m{s}\033[0m" if TTY else s
OK, WARN, BAD, DIM, BOLD = (lambda s: c("32", s)), (lambda s: c("33", s)), (lambda s: c("31", s)), (lambda s: c("2", s)), (lambda s: c("1", s))
LOCK = threading.Lock()
def out(*parts):
    with LOCK:
        print(time.strftime("%H:%M:%S"), *parts, flush=True)


# ---------- validasi payload sesuai ESP32_SPEC.md ----------
NUM = (int, float)
SPEC = {
    "env": {
        "device": "esp32-a",
        "fields": {"device_id": str, "seq": int, "uptime_ms": int, "trigger": str, "temperature": (*NUM, type(None)),
                   "humidity": (*NUM, type(None)), "dht_ok": bool, "sound_avg": int, "sound_peak": int},
        "trigger": {"periodic", "sound"},
    },
    "motion": {
        "device": "esp32-b",
        "fields": {"device_id": str, "seq": int, "uptime_ms": int, "trigger": str, "pir": int,
                   "distance_cm": (*NUM, type(None)), "distance_ok": bool},
        "trigger": {"periodic", "pir", "distance"},
    },
    "buzzer/state": {
        "device": "esp32-b",
        "fields": {"device_id": str, "state": str},
        "trigger": None,
    },
}


def validate(kind, raw):
    """Kembalikan (data, daftar masalah). Masalah = string pendek yang bisa langsung diteruskan ke pembuat firmware."""
    issues = []
    if len(raw) > MAX_PAYLOAD:
        issues.append(f"payload {len(raw)} byte > {MAX_PAYLOAD}")
    try:
        d = json.loads(raw)
    except ValueError as e:
        return None, [f"bukan JSON valid ({e})"]
    if not isinstance(d, dict):
        return None, ["JSON bukan objek {...}"]
    spec = SPEC[kind]
    for f, typ in spec["fields"].items():
        if f not in d:
            issues.append(f"field '{f}' tidak ada")
        elif isinstance(d[f], bool) and typ is not bool and bool not in (typ if isinstance(typ, tuple) else (typ,)):
            issues.append(f"'{f}' bertipe bool (true/false), harusnya angka")
        elif not isinstance(d[f], typ):
            issues.append(f"'{f}' bertipe {type(d[f]).__name__}")
    extra = set(d) - set(spec["fields"]) - {"pattern", "remaining_ms"}
    if extra:
        issues.append("field tak dikenal: " + ", ".join(sorted(extra)))
    if d.get("device_id") not in (None, spec["device"]):
        issues.append(f"device_id '{d.get('device_id')}', harusnya '{spec['device']}'")
    if spec["trigger"] and "trigger" in d and d["trigger"] not in spec["trigger"]:
        issues.append(f"trigger '{d['trigger']}' tidak dikenal")

    if kind == "env":
        if d.get("dht_ok") is False and (d.get("temperature") is not None):
            issues.append("dht_ok=false tapi temperature tidak null")
        if d.get("dht_ok") is True and d.get("temperature") is None:
            issues.append("dht_ok=true tapi temperature null")
        t, h = d.get("temperature"), d.get("humidity")
        if isinstance(t, NUM) and not -10 <= t <= 80:
            issues.append(f"suhu {t} °C tidak masuk akal")
        if isinstance(h, NUM) and not 0 <= h <= 100:
            issues.append(f"kelembapan {h} % di luar 0–100")
        for f in ("sound_avg", "sound_peak"):
            v = d.get(f)
            if isinstance(v, int) and not 0 <= v <= 4095:
                issues.append(f"{f} {v} di luar ADC 0–4095")
        if isinstance(d.get("sound_avg"), int) and isinstance(d.get("sound_peak"), int) and d["sound_peak"] < d["sound_avg"]:
            issues.append("sound_peak < sound_avg")
    elif kind == "motion":
        if d.get("pir") not in (0, 1, None):
            issues.append(f"pir {d.get('pir')}, harusnya 0/1")
        dist = d.get("distance_cm")
        if d.get("distance_ok") is False and dist is not None:
            issues.append("distance_ok=false tapi distance_cm tidak null")
        if isinstance(dist, NUM) and not 2 <= dist <= 450:
            issues.append(f"jarak {dist} cm di luar jangkauan HC-SR04 (2–400)")
    elif kind == "buzzer/state":
        if d.get("state") not in ("ON", "OFF"):
            issues.append(f"state '{d.get('state')}', harusnya ON/OFF")
    return d, issues


def summary_line(kind, d):
    f = lambda v, u="": "null" if v is None else f"{v}{u}"
    if kind == "env":
        return (f"suhu {f(d.get('temperature'), '°C')}  lembap {f(d.get('humidity'), '%')}  "
                f"suara avg/peak {f(d.get('sound_avg'))}/{f(d.get('sound_peak'))}  [{d.get('trigger')}]")
    if kind == "motion":
        return f"PIR {f(d.get('pir'))}  jarak {f(d.get('distance_cm'), ' cm')}  [{d.get('trigger')}]"
    if kind == "buzzer/state":
        return f"buzzer {d.get('state')}  pola {d.get('pattern')}  sisa {d.get('remaining_ms')} ms"
    return json.dumps(d)


# ---------- statistik per perangkat ----------
class Stat:
    def __init__(self):
        self.n = self.bad = self.lost = self.reboot = 0
        self.last_seq = self.last_t = self.last_periodic = None
        self.gaps = []          # jarak antar pesan periodic (detik)
        self.last = None        # payload terakhir
        self.online = None      # dari topik device/<id>/online (retained)
        self.ips = set()        # IP sumber koneksi dari log broker
        self.auth_fail = 0
        self.sim = False        # koneksi terakhir memakai client id berakhiran -sim
        self.ip = None          # IP koneksi terakhir yang diterima broker
        self.spam = 0           # trigger 'pir' padahal nilai PIR tidak berubah
        self.last_pir = None
        self.times = []         # waktu tiap pesan, untuk menghitung laju


STATS = {"esp32-a": Stat(), "esp32-b": Stat()}


def on_message(client, userdata, msg):
    args = userdata
    now = time.time()
    sub = msg.topic[len(T):]
    raw = msg.payload.decode("utf-8", "replace")

    if sub.startswith("device/") and sub.endswith("/online"):
        dev = sub.split("/")[1]
        st = STATS.setdefault(dev, Stat())
        st.online = raw.strip() == "1"
        tag = "(retained, status lama)" if msg.retain else ""
        out(BOLD(f"{dev:8}"), "ONLINE" if st.online else BAD("OFFLINE (Last Will)"), DIM(tag))
        return
    if sub == "buzzer/cmd":
        out(BOLD("raspi   "), DIM("→ esp32-b buzzer/cmd"), raw)
        return
    if sub not in SPEC:
        return

    d, issues = validate(sub, raw)
    dev = (d or {}).get("device_id") or SPEC[sub]["device"]
    st = STATS.setdefault(dev, Stat())
    st.n += 1
    note = []
    if d and isinstance(d.get("seq"), int) and sub != "buzzer/state":
        seq = d["seq"]
        if st.last_seq is not None:
            if seq == st.last_seq + 1:
                pass
            elif seq <= st.last_seq:
                st.reboot += 1
                note.append(WARN(f"seq turun {st.last_seq}→{seq} (ESP32 reboot?)"))
            else:
                st.lost += seq - st.last_seq - 1
                note.append(WARN(f"{seq - st.last_seq - 1} pesan hilang"))
        st.last_seq = seq
        if d.get("trigger") == "periodic":
            if st.last_periodic:
                st.gaps.append(now - st.last_periodic)
            st.last_periodic = now
        # perilaku firmware: trigger 'pir' hanya boleh saat PIR berubah 0↔1
        if sub == "motion":
            if d.get("trigger") == "pir" and st.last_pir is not None and d.get("pir") == st.last_pir:
                st.spam += 1
                note.append(WARN("trigger pir tapi PIR tidak berubah"))
            st.last_pir = d.get("pir")
    if sub != "buzzer/state":
        st.times.append(now)
    st.last_t = now
    if d:
        st.last = d
    if issues:
        st.bad += 1

    mark = BAD("✘") if issues else OK("✔")
    body = summary_line(sub, d) if d else ""
    seq_txt = DIM(f"seq {d.get('seq')}") if d and "seq" in d else ""
    out(mark, BOLD(f"{dev:8}"), f"{sub:12}", seq_txt, body, *note)
    for i in issues:
        out(" ", BAD("  ↳ " + i))
    if args.raw:
        out(" ", DIM("  " + raw))


# ---------- log broker (kubectl) ----------
RE_OK = re.compile(r"New client connected from ([\d.]+):\d+ as (\S+) .*?u'([^']*)'")
RE_FAIL = re.compile(r"Client (\S+) disconnected, not authori[sz]ed")
RE_CONN = re.compile(r"New connection from ([\d.]+):\d+")
RE_GONE = re.compile(r"Client (esp32\S*|smartroom\S*) (closed its connection|disconnected|has exceeded timeout)")
HISTORY = Counter()
IP_DEV = {}  # IP -> username ESP32 yang pernah login dari situ


def kubectl(*a, **kw):
    env = dict(os.environ, KUBECONFIG=os.environ.get("KUBECONFIG", KUBECONFIG))
    return subprocess.run(["kubectl", *a], env=env, capture_output=True, text=True, timeout=15, **kw)


def handle_broker_line(line, live=True):
    """Parse satu baris log mosquitto; hanya event yang berkaitan dengan ESP32 yang ditampilkan."""
    m = RE_CONN.search(line)
    if m:
        handle_broker_line.pending_ip = m.group(1)
        return
    # riwayat dikumpulkan dulu lalu diringkas (jumlah kejadian), supaya retry tiap 5 detik tidak membanjiri layar
    say = out if live else (lambda msg: HISTORY.update([msg]))
    m = RE_OK.search(line)
    if m and (m.group(2).startswith("esp32") or m.group(3).startswith("esp32")):
        ip, cid, user = m.groups()
        st = STATS.setdefault(user, Stat())  # perangkat dikenali dari username, client id bisa beda
        if not cid.removesuffix("-sim") == user:
            say(WARN(f"broker   client id '{cid}' tidak sesuai spek (harusnya '{user}')"))
        st.ips.add(ip)
        st.ip, st.sim = ip, cid.endswith("-sim")  # koneksi terakhir yang menentukan
        IP_DEV[ip] = user
        if st.sim:
            say(WARN(f"broker   {cid} konnek dari {ip} → ini SIMULATOR, bukan ESP32 fisik"))
        else:
            say(OK(f"broker   {cid} konnek dari {ip} (user '{user}') → login diterima"))
        return
    m = RE_FAIL.search(line)
    if m:
        # log 'not authorised' hanya memuat client id; IP dari baris 'New connection' sebelumnya
        cid, ip = m.group(1), getattr(handle_broker_line, "pending_ip", "?")
        dev = cid.removesuffix("-sim") if cid.startswith("esp32") else IP_DEV.get(ip, cid)
        st = STATS.setdefault(dev, Stat())
        if live:
            st.auth_fail += 1
        say(BAD(f"broker   {cid} dari {ip} DITOLAK: not authorised → username/password di firmware salah"))
        return
    m = RE_GONE.search(line)
    if m:
        say(WARN(f"broker   {m.group(1)} putus ({m.group(2)})"))


def follow_broker(since):
    try:
        r = kubectl("-n", "guardedge", "logs", "deploy/mosquitto", f"--since={since}")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        out(WARN("kubectl tidak tersedia → log broker (percobaan login ESP32) tidak dipantau"))
        return
    if r.returncode != 0:
        out(WARN("gagal membaca log mosquitto: " + r.stderr.strip()[:120]))
        return
    for line in r.stdout.splitlines():
        handle_broker_line(line, live=False)
    if HISTORY:
        for msg, n in HISTORY.items():
            out(DIM(f"[riwayat {since}]"), msg, DIM(f"({n}x)"))
    else:
        out(DIM(f"[riwayat {since}] tidak ada ESP32 yang mencoba konnek"))
    env = dict(os.environ, KUBECONFIG=os.environ.get("KUBECONFIG", KUBECONFIG))
    p = subprocess.Popen(["kubectl", "-n", "guardedge", "logs", "-f", "--tail=0", "deploy/mosquitto"],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    for line in p.stdout:
        handle_broker_line(line)


# ---------- konfigurasi ----------
def read_secret(name):
    try:
        for line in SECRETS.read_text().splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip("'\"")
    except OSError:
        pass
    return os.getenv(name)


def find_host():
    """IP LAN Raspi: dari status node raspi-edge, cadangan dari ConfigMap."""
    for a in (["get", "node", "raspi-edge", "-o", "jsonpath={.status.addresses[?(@.type=='InternalIP')].address}"],
              ["-n", "guardedge", "get", "cm", "guardedge-config", "-o", "jsonpath={.data.MQTT_HOST_LAN}"]):
        try:
            r = kubectl(*a)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
        except (FileNotFoundError, subprocess.TimeoutExpired):
            break
    return None


def report(started):
    dur = time.time() - started
    print()
    print(BOLD(f"===== RINGKASAN ({dur:.0f} detik) ====="))
    all_ok = True
    for dev in ("esp32-a", "esp32-b"):
        st = STATS[dev]
        print(BOLD(dev))
        print(f"  koneksi terakhir  : {st.ip or '-'}" + (" (SIMULATOR)" if st.sim else "")
              + (f"  | semua IP terlihat: {', '.join(sorted(st.ips))}" if len(st.ips) > 1 else ""))
        print(f"  status online     : {'-' if st.online is None else ('ONLINE' if st.online else 'OFFLINE')}")
        print(f"  login ditolak     : {st.auth_fail}x")
        print(f"  pesan diterima    : {st.n}  (tidak sesuai spek: {st.bad}, hilang: {st.lost}, reboot: {st.reboot})")
        if st.gaps:
            avg = sum(st.gaps) / len(st.gaps)
            print(f"  interval periodic : rata2 {avg:.1f} s, terlama {max(st.gaps):.1f} s (spek {PERIODIC_S:.0f} s)")
        if len(st.times) > 1:
            rate = (len(st.times) - 1) / (st.times[-1] - st.times[0])
            print(f"  laju pesan        : {rate:.2f} pesan/detik (normal ±0,2 = 1 per 5 s, naik sebentar saat ada event)")
        if st.n and not st.gaps and not st.last_periodic:
            print("  " + WARN("⚠ tidak ada satu pun pesan trigger 'periodic' (heartbeat 5 s tidak terkirim)"))
        if st.spam:
            print("  " + WARN(f"⚠ {st.spam} pesan trigger 'pir' padahal PIR tidak berubah: cek logika deteksi perubahan di firmware"))
        if st.last_t:
            print(f"  pesan terakhir    : {time.time() - st.last_t:.0f} detik lalu")
        if st.last:
            print(f"  payload terakhir  : {json.dumps(st.last)}")

        # kesimpulan per perangkat
        if st.n == 0:
            all_ok = False
            if st.ip and not st.sim:
                why = ("login DITERIMA tapi tidak ada pesan di topik GuardEdge: firmware kemungkinan publish ke topik lain, "
                       "dan ACL broker membuangnya diam-diam. Cek nama topik di firmware (lihat ESP32_SPEC.md)")
            elif st.auth_fail:
                why = "login ditolak broker: cek username/password firmware"
            else:
                why = "tidak ada koneksi sama sekali: cek Wi-Fi ESP32, IP broker, dan port 1884"
            print("  hasil             :", BAD(f"✘ TIDAK ADA DATA ({why})"))
        elif st.bad or (st.gaps and max(st.gaps) > PERIODIC_S * 2) or st.lost or st.spam or not st.last_periodic:
            all_ok = False
            print("  hasil             :", WARN("⚠ DATA MASUK, tapi ada yang tidak sesuai spek (lihat ✘/⚠ di atas)"))
        elif st.last_t and time.time() - st.last_t > PERIODIC_S * 3:
            all_ok = False
            print("  hasil             :", WARN("⚠ sempat kirim, tapi sekarang berhenti"))
        else:
            print("  hasil             :", OK("✔ ESP32 mengirim data sesuai spesifikasi"))
        if st.sim:
            all_ok = False
            print("  " + WARN("⚠ koneksi terakhir berasal dari SIMULATOR (client id *-sim), bukan ESP32 fisik"))
    print()
    if any(ip for st in STATS.values() for ip in st.ips if ip.startswith("100.") or ip == "127.0.0.1"):
        print(WARN("Catatan: ada koneksi dari 127.0.0.1/Tailscale, kemungkinan bukan ESP32 fisik."))
    return all_ok


def main():
    ap = argparse.ArgumentParser(description="Cek data ESP32 fisik di broker MQTT Raspi (GuardEdge).")
    ap.add_argument("--host", help="IP LAN Raspi (default: otomatis dari kubectl)")
    ap.add_argument("--port", type=int, default=1884)
    ap.add_argument("--durasi", type=float, default=0, help="berhenti otomatis setelah N detik (0 = sampai Ctrl+C)")
    ap.add_argument("--raw", action="store_true", help="tampilkan juga JSON mentah")
    ap.add_argument("--riwayat", default="10m", help="rentang log broker yang dibaca di awal (default 10m)")
    ap.add_argument("--tanpa-log", action="store_true", help="jangan baca log broker lewat kubectl")
    args = ap.parse_args()

    host = args.host or find_host()
    if not host:
        sys.exit("IP Raspi tidak ditemukan. Jalankan dengan --host <IP LAN Raspi> (cek di Raspi: hostname -I)")
    password = read_secret("MQTT_PASS_GUARDEDGE")
    if not password:
        sys.exit(f"MQTT_PASS_GUARDEDGE tidak ada di {SECRETS}")

    print(BOLD(f"Memantau ESP32 di broker {host}:{args.port}") + DIM("  (Ctrl+C untuk ringkasan)"))
    if not args.tanpa_log:
        threading.Thread(target=follow_broker, args=(args.riwayat,), daemon=True).start()

    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=f"cek-esp32-{os.getpid()}", userdata=args)
    client.username_pw_set("guardedge", password)

    def on_connect(c, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            out(BAD(f"script gagal login ke broker: {reason_code}"))
            return
        out(OK(f"script tersambung ke broker {host}:{args.port}"))
        for sub in ("env", "motion", "buzzer/state", "buzzer/cmd", "device/+/online"):
            c.subscribe(T + sub, 1)

    client.on_connect = on_connect
    client.on_message = on_message
    try:
        client.connect(host, args.port, keepalive=15)
    except OSError as e:
        sys.exit(f"Tidak bisa menjangkau broker {host}:{args.port} ({e}). Laptop dan Raspi satu jaringan?")
    client.loop_start()

    started = time.time()
    try:
        while not args.durasi or time.time() - started < args.durasi:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    client.loop_stop()
    sys.exit(0 if report(started) else 1)


if __name__ == "__main__":
    main()
