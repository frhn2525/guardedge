"""Generate dashboard Grafana GuardEdge (InfluxDB Flux)."""
import json
from pathlib import Path

DS = {"type": "influxdb", "uid": "influxdb"}
R = 'from(bucket: "sensor") |> range(start: v.timeRangeStart, stop: v.timeRangeStop)'
panels, pid = [], 0


def panel(kind, title, query, x, y, w, h, **extra):
    global pid
    pid += 1
    p = {"id": pid, "type": kind, "title": title, "datasource": DS,
         "gridPos": {"x": x, "y": y, "w": w, "h": h},
         "targets": [{"refId": "A", "datasource": DS, "query": query}],
         "fieldConfig": {"defaults": {"displayName": extra.pop("display", "${__field.name}"), **extra.pop("defaults", {})},
                         "overrides": extra.pop("overrides", [])},
         "options": extra.pop("options", {})}
    p.update(extra)
    panels.append(p)


status_map = [{"type": "value", "options": {
    "0": {"text": "NORMAL", "color": "green"}, "1": {"text": "WASPADA", "color": "yellow"},
    "2": {"text": "INTRUSI", "color": "red"}}}]

panel("stat", "Status ruang server",
      f'{R} |> filter(fn: (r) => r._measurement == "status" and r._field == "level") |> group() |> sort(columns: ["_time"]) |> last()',
      0, 0, 6, 5, defaults={"mappings": status_map, "color": {"mode": "thresholds"},
                            "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 2}]}},
      options={"colorMode": "background", "graphMode": "none", "textMode": "value", "reduceOptions": {"calcs": ["lastNotNull"]}})
panel("stat", "Suhu", f'{R} |> filter(fn: (r) => r._measurement == "env" and r._field == "temperature") |> last()',
      6, 0, 4, 5, defaults={"unit": "celsius", "decimals": 1, "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}, {"color": "red", "value": 30}]}},
      options={"colorMode": "value", "graphMode": "area", "textMode": "value", "reduceOptions": {"calcs": ["lastNotNull"]}})
panel("stat", "Kelembapan", f'{R} |> filter(fn: (r) => r._measurement == "env" and r._field == "humidity") |> last()',
      10, 0, 4, 5, defaults={"unit": "humidity", "decimals": 1, "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}, {"color": "red", "value": 70}]}},
      options={"colorMode": "value", "graphMode": "area", "textMode": "value", "reduceOptions": {"calcs": ["lastNotNull"]}})
panel("stat", "Jumlah intrusi (rentang waktu)", f'{R} |> filter(fn: (r) => r._measurement == "intrusion" and r._field == "score") |> count()',
      14, 0, 5, 5, defaults={"color": {"mode": "fixed", "fixedColor": "red"}}, options={"colorMode": "value", "graphMode": "none", "textMode": "value", "reduceOptions": {"calcs": ["sum"]}})
panel("stat", "Perangkat ESP32 online",
      f'{R} |> filter(fn: (r) => r._measurement == "device" and r._field == "online") |> last() |> map(fn: (r) => ({{r with _value: if r._value then 1 else 0}})) |> group(columns: ["device"])',
      19, 0, 5, 5, display="${__field.labels.device}", defaults={"mappings": [{"type": "value", "options": {"0": {"text": "OFFLINE", "color": "red"}, "1": {"text": "ONLINE", "color": "green"}}}]},
      options={"colorMode": "background", "graphMode": "none", "textMode": "value_and_name", "reduceOptions": {"calcs": ["lastNotNull"]}})

panel("state-timeline", "Riwayat status",
      f'{R} |> filter(fn: (r) => r._measurement == "status" and r._field == "level") |> group() |> sort(columns: ["_time"]) |> aggregateWindow(every: v.windowPeriod, fn: max, createEmpty: false) |> keep(columns: ["_time", "_value"])',
      0, 5, 24, 4, display="Status", defaults={"mappings": status_map, "color": {"mode": "thresholds"},
                            "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 2}]}},
      options={"showValue": "never", "legend": {"showLegend": False}})

panel("timeseries", "Suhu & kelembapan",
      f'{R} |> filter(fn: (r) => r._measurement == "env" and (r._field == "temperature" or r._field == "humidity")) |> aggregateWindow(every: v.windowPeriod, fn: mean, createEmpty: false)',
      0, 9, 12, 8, overrides=[{"matcher": {"id": "byName", "options": "humidity"}, "properties": [{"id": "custom.axisPlacement", "value": "right"}, {"id": "unit", "value": "humidity"}]},
                              {"matcher": {"id": "byName", "options": "temperature"}, "properties": [{"id": "unit", "value": "celsius"}]}])
panel("timeseries", "Sensor intrusi: jarak (cm), PIR, puncak suara",
      f'{R} |> filter(fn: (r) => (r._measurement == "motion" and (r._field == "distance_cm" or r._field == "baseline_cm" or r._field == "pir")) or (r._measurement == "env" and r._field == "sound_peak")) |> aggregateWindow(every: v.windowPeriod, fn: max, createEmpty: false)',
      12, 9, 12, 8, overrides=[{"matcher": {"id": "byName", "options": "sound_peak"}, "properties": [{"id": "custom.axisPlacement", "value": "right"}]}])

panel("table", "Event intrusi",
      f'{R} |> filter(fn: (r) => r._measurement == "intrusion") |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value") |> keep(columns: ["_time", "event_id", "score", "reasons"]) |> sort(columns: ["_time"], desc: true)',
      0, 17, 12, 8)
panel("table", "Verifikasi AI",
      f'{R} |> filter(fn: (r) => r._measurement == "verify") |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value") |> group() |> keep(columns: ["_time", "event_id", "node", "person", "count", "confidence", "latency_ms"]) |> sort(columns: ["_time"], desc: true)',
      12, 17, 12, 8)

panel("timeseries", "Suhu CPU node edge",
      f'{R} |> filter(fn: (r) => r._measurement == "node_health" and r._field == "cpu_temp") |> aggregateWindow(every: v.windowPeriod, fn: mean, createEmpty: false)',
      0, 25, 12, 7, display="${__field.labels.node}", defaults={"unit": "celsius"})
panel("timeseries", "Beban CPU node edge (load1)",
      f'{R} |> filter(fn: (r) => r._measurement == "node_health" and r._field == "load1") |> aggregateWindow(every: v.windowPeriod, fn: mean, createEmpty: false)',
      12, 25, 12, 7, display="${__field.labels.node}")

dash = {"uid": "guardedge", "title": "GuardEdge - Ruang Server", "timezone": "browser", "refresh": "5s",
        "time": {"from": "now-1h", "to": "now"}, "schemaVersion": 39, "panels": panels, "tags": ["guardedge"]}
out = Path(__file__).with_name("guardedge.json")
out.write_text(json.dumps(dash, indent=2))
print(out)
