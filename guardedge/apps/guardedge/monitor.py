"""Agen monitor (DaemonSet, otomatis ada di setiap edge): kirim kesehatan node ke InfluxDB."""
import os
import time
from pathlib import Path

import requests

from .common import NODE, env_float, line, setup_logging, touch_health
from .outbox import INFLUX_BUCKET, INFLUX_ORG, INFLUX_TOKEN, INFLUX_URL

log = setup_logging("monitor")
INTERVAL = env_float("MONITOR_INTERVAL_S", 15)


def cpu_temp():
    for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
        try:
            return int((zone / "temp").read_text()) / 1000
        except (OSError, ValueError):
            continue
    return None


def mem_used_pct():
    info = dict(l.split(":", 1) for l in Path("/proc/meminfo").read_text().splitlines())
    total, avail = (int(info[k].split()[0]) for k in ("MemTotal", "MemAvailable"))
    return round(100 * (1 - avail / total), 1)


def main():
    log.info("Monitor node %s, kirim tiap %ss ke %s", NODE, INTERVAL, INFLUX_URL)
    while True:
        load1 = float(Path("/proc/loadavg").read_text().split()[0])
        row = line("node_health", {"node": NODE}, {
            "cpu_temp": cpu_temp(), "load1": load1, "mem_used_pct": mem_used_pct(), "cpus": os.cpu_count(),
        })
        try:
            requests.post(f"{INFLUX_URL}/api/v2/write",
                          params={"org": INFLUX_ORG, "bucket": INFLUX_BUCKET, "precision": "ms"},
                          headers={"Authorization": f"Token {INFLUX_TOKEN}"}, data=row, timeout=5)
        except requests.RequestException as e:
            log.warning("Cloud tidak terjangkau: %s", e.__class__.__name__)
        touch_health()
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
