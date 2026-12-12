# Spesifikasi Data ESP32 → Raspi (GuardEdge)
Panduan untuk pembuat firmware ESP32 A dan ESP32 B.

## 1. Koneksi MQTT
| Item | Nilai |
|---|---|
| Broker | IP LAN Raspi (minta IP tetap / DHCP reservation di router) |
| Port | `1884` (1883 dihindari karena bentrok dengan MQTT bawaan KubeEdge) |
| Client ID | `esp32-a` dan `esp32-b` (harus unik) |
| Username / password | `esp32-a` / *(diberikan terpisah)*, `esp32-b` / *(diberikan terpisah)* |
| Format payload | JSON, UTF-8, maksimal 256 byte |
| Keep alive | 15 detik |

Catatan PubSubClient: publish hanya mendukung QoS 0, subscribe bisa QoS 1. Kalau payload lebih dari 256 byte, panggil `client.setBufferSize(512)`.

## 2. Daftar Topik
| Topik | Dari | Ke | Kapan |
|---|---|---|---|
| `guardedge/room1/env` | ESP32 A | Raspi | Tiap 5 detik + langsung saat ada lonjakan suara |
| `guardedge/room1/motion` | ESP32 B | Raspi | Tiap 5 detik + langsung saat PIR/jarak berubah |
| `guardedge/room1/buzzer/cmd` | Raspi | ESP32 B | Saat Raspi memutuskan alarm (subscribe QoS 1) |
| `guardedge/room1/buzzer/state` | ESP32 B | Raspi | Setiap status buzzer berubah |
| `guardedge/room1/device/<client_id>/online` | ESP32 A & B | Raspi | Saat connect (`1`) dan via Last Will (`0`), **retained** |

## 3. ESP32 A: Lingkungan + Suara
**Topik:** `guardedge/room1/env`

```json
{
  "device_id": "esp32-a",
  "seq": 1532,
  "uptime_ms": 7660123,
  "trigger": "periodic",
  "temperature": 26.4,
  "humidity": 61.2,
  "dht_ok": true,
  "sound_avg": 812,
  "sound_peak": 2950
}
```

| Field | Tipe | Keterangan |
|---|---|---|
| `device_id` | string | Selalu `esp32-a` |
| `seq` | int | Nomor urut, naik 1 setiap publish, mulai 0 saat boot. Dipakai Raspi untuk menghitung pesan hilang |
| `uptime_ms` | int | `millis()` |
| `trigger` | string | `periodic` (tiap 5 detik) atau `sound` (lonjakan suara) |
| `temperature` | float / null | °C, 1 desimal. `null` jika DHT22 gagal dibaca |
| `humidity` | float / null | %, 1 desimal. `null` jika DHT22 gagal dibaca |
| `dht_ok` | bool | `false` jika pembacaan DHT22 gagal (data **tetap dikirim**, jangan di-skip) |
| `sound_avg` | int | Rata-rata ADC (0 sampai 4095) sejak publish terakhir |
| `sound_peak` | int | Nilai ADC tertinggi sejak publish terakhir |

**Aturan:**
- DHT22 dibaca tiap 5 detik (minimal jeda 2 detik).
- Sensor suara di-sampling **terus-menerus** (misalnya tiap 10 ms) supaya lonjakan singkat tidak terlewat. Simpan rata-rata dan puncaknya.
- Jika `sound_peak` melewati `SOUND_TRIGGER` (default 2500, dikalibrasi nanti), publish **langsung** dengan `trigger: "sound"`, lalu reset avg/peak. Beri jeda minimal 1 detik antar publish `sound` supaya tidak membanjiri broker.

## 4. ESP32 B: Gerakan + Jarak + Buzzer
**Topik:** `guardedge/room1/motion`

```json
{
  "device_id": "esp32-b",
  "seq": 884,
  "uptime_ms": 4421050,
  "trigger": "pir",
  "pir": 1,
  "distance_cm": 87.5,
  "distance_ok": true
}
```

| Field | Tipe | Keterangan |
|---|---|---|
| `device_id` | string | Selalu `esp32-b` |
| `seq` | int | Nomor urut, sama seperti ESP32 A |
| `uptime_ms` | int | `millis()` |
| `trigger` | string | `periodic`, `pir` (PIR berubah 0→1 atau 1→0), atau `distance` (jarak berubah tajam) |
| `pir` | int | `1` ada gerakan, `0` tidak ada |
| `distance_cm` | float / null | Jarak HC-SR04 dalam cm, 1 desimal. `null` jika tidak ada echo (timeout) |
| `distance_ok` | bool | `false` jika pembacaan gagal |

**Aturan:**
- HC-SR04 dibaca tiap 200 ms, pakai median dari 3 pembacaan supaya tidak loncat-loncat.
- Publish **langsung** jika PIR berubah, atau jarak berubah lebih dari 30 cm dibanding publish terakhir. Beri jeda minimal 500 ms antar publish event.
- Tetap publish `periodic` tiap 5 detik walaupun tidak ada perubahan (heartbeat).
- Firmware **tidak** menghitung skor ancaman. Keputusan intrusi ada di Raspi.

### Perintah Buzzer (ESP32 B subscribe)
**Topik:** `guardedge/room1/buzzer/cmd`

```json
{ "action": "ON", "duration_ms": 10000, "pattern": "alarm" }
```
```json
{ "action": "OFF" }
```

| Field | Nilai |
|---|---|
| `action` | `ON` atau `OFF` |
| `duration_ms` | Lama bunyi. Default `30000` jika tidak ada. **Buzzer wajib mati sendiri** setelah durasi habis, supaya tidak bunyi terus kalau Raspi mati |
| `pattern` | `alarm` (bip cepat, intrusi) atau `warning` (bip lambat, suhu/kelembapan) |

### Status Buzzer (ESP32 B publish)
**Topik:** `guardedge/room1/buzzer/state`

```json
{ "device_id": "esp32-b", "state": "ON", "pattern": "alarm", "remaining_ms": 9800 }
```
Kirim setiap kali buzzer berubah ON/OFF (termasuk saat mati otomatis).

## 5. Status Online (kedua ESP32)
- Saat `client.connect(...)`, pasang **Last Will**: topik `guardedge/room1/device/<client_id>/online`, payload `0`, retained.
- Setelah connect berhasil, publish payload `1` ke topik yang sama, **retained**.
- Dengan ini Raspi tahu sensor mana yang mati/putus tanpa menunggu timeout.

Contoh PubSubClient:
```cpp
client.connect("esp32-b", MQTT_USER, MQTT_PASS,
               "guardedge/room1/device/esp32-b/online", 1, true, "0");
client.publish("guardedge/room1/device/esp32-b/online", "1", true);
client.subscribe("guardedge/room1/buzzer/cmd", 1);
```

## 6. Pin (contoh dari PLAN)
| ESP32 | Komponen | Pin |
|---|---|---|
| A | DHT22 data | GPIO4 |
| A | Sensor suara (AO) | GPIO34 (wajib ADC1) |
| B | PIR OUT | GPIO27 |
| B | HC-SR04 TRIG / ECHO | GPIO5 / GPIO18 (ECHO lewat pembagi tegangan ke 3,3V) |
| B | Buzzer | GPIO23 (pakai transistor jika arus besar) |

## 7. Checklist Firmware
- [ ] Wi-Fi dan MQTT reconnect otomatis tanpa `delay()` panjang (pakai `millis()`)
- [ ] Field JSON sesuai tabel di atas (nama huruf kecil, snake_case)
- [ ] Sensor gagal → tetap kirim dengan `null` + flag `_ok: false`
- [ ] `seq` naik setiap publish
- [ ] Last Will + status online retained
- [ ] ESP32 B: buzzer mati otomatis setelah `duration_ms`
- [ ] Uji dari Raspi: `mosquitto_sub -h localhost -p 1884 -u <user> -P <pass> -t 'guardedge/#' -v`
