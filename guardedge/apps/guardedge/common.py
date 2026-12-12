"""Utilitas bersama semua komponen GuardEdge: konfigurasi, logging, MQTT, Influx line protocol."""
import logging
import os
import socket
import time
from pathlib import Path

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

ROOM = os.getenv("ROOM", "room1")
NODE = os.getenv("NODE_NAME", socket.gethostname())
VERSION = os.getenv("APP_VERSION", "v1")
HEALTH_FILE = Path(os.getenv("HEALTH_FILE", "/tmp/healthy"))


def topic(suffix):
    return f"guardedge/{ROOM}/{suffix}"


def env_float(name, default):
    return float(os.getenv(name, default))


def env_int(name, default):
    return int(os.getenv(name, default))


def setup_logging(name):
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format=f"%(asctime)s [{name} {VERSION}@{NODE}] %(levelname)s %(message)s",
    )
    return logging.getLogger(name)


def touch_health():
    """Dipakai liveness probe: file ini harus selalu diperbarui oleh loop utama."""
    HEALTH_FILE.write_text(str(time.time()))


def mqtt_client(name, subscriptions, on_message, log):
    """Client MQTT dengan reconnect otomatis; subscribe ulang setiap kali tersambung."""
    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=f"{name}-{NODE}")
    user = os.getenv("MQTT_USER")
    if user:
        client.username_pw_set(user, os.getenv("MQTT_PASS", ""))

    def on_connect(c, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.warning("MQTT gagal connect: %s", reason_code)
            return
        log.info("MQTT tersambung ke %s:%s", host, port)
        for t, qos in subscriptions:
            c.subscribe(t, qos)

    def on_disconnect(c, userdata, flags, reason_code, properties):
        log.warning("MQTT terputus: %s", reason_code)

    host = os.getenv("MQTT_HOST", "127.0.0.1")
    port = env_int("MQTT_PORT", 1884)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.reconnect_delay_set(1, 10)
    client.connect_async(host, port, keepalive=15)
    client.loop_start()
    return client


def _fmt_field(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return f"{v}i"
    if isinstance(v, float):
        return repr(v)
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def line(measurement, tags, fields, ts_ms=None):
    """Satu baris InfluxDB line protocol (precision=ms). Field bernilai None dibuang."""
    fields = {k: v for k, v in fields.items() if v is not None}
    if not fields:
        return None
    tag_str = "".join(f",{k}={str(v).replace(' ', '_')}" for k, v in tags.items() if v not in (None, ""))
    field_str = ",".join(f"{k}={_fmt_field(v)}" for k, v in fields.items())
    return f"{measurement}{tag_str} {field_str} {ts_ms or int(time.time() * 1000)}"
