# GuardEdge

**Sistem pengaman ruang server/lab dengan orkestrasi Kubernetes + KubeEdge.**
Proyek akhir (UAS) Workshop Edge Computing, Program Studi Teknologi Rekayasa Internet, Politeknik Elektronika Negeri Surabaya.

GuardEdge memantau suhu dan kelembapan ruang server sekaligus mendeteksi penyusup. Dua ESP32 mengirim data sensor
melalui MQTT ke Raspberry Pi, yang menggabungkan data menjadi skor ancaman lalu membunyikan buzzer dan memotret pintu
dalam hitungan milidetik. Laptop pos satpam memverifikasi foto dengan YOLOv8n dan menampilkan alarm. Dua VPS menjadi
pusat orkestrasi, penyimpanan data, dan pengirim notifikasi Telegram. Semua komponen berjalan sebagai pod yang
dikendalikan dari pusat.

## Arsitektur

| Node | Perangkat | Peran |
|---|---|---|
| `vps1-cp` | VPS 1 (cloud) | Kubernetes control plane + KubeEdge CloudCore |
| `vps2-cloud` | VPS 2 (cloud) | InfluxDB, Grafana, notifier Telegram |
| `raspi-edge` | Raspberry Pi 4, arm64 (device edge) | Mosquitto, fusion, camera (webcam C270) |
| `laptop-edge` | Laptop, amd64 (near edge) | AI YOLOv8n, dashboard satpam |
| - | ESP32 A | DHT22 + sensor suara |
| - | ESP32 B | PIR + HC-SR04 + buzzer |

Jalur sensor (ESP32 → Raspberry Pi → laptop) sepenuhnya di LAN sehingga deteksi dan alarm tetap jalan tanpa internet.
Jalur kendali KubeEdge dan data ke cloud melewati Tailscale. Diagram lengkap ada di [`arsitektur.html`](arsitektur.html).

**Aturan deteksi:** PIR, perubahan jarak > 30 cm dari baseline, dan lonjakan suara yang aktif dalam jendela 5 detik
dijumlahkan. Skor 1 = WASPADA, skor ≥ 2 = INTRUSI (buzzer 10 detik, foto, verifikasi AI, notifikasi).

## Isi repo

```
guardedge/
├── apps/                 satu image Python untuk semua komponen (amd64 + arm64)
│   ├── Dockerfile, requirements.txt
│   └── guardedge/        fusion, camera, ai, alarm (+ alarm.html), notifier, monitor, outbox, sim
├── k8s/                  manifest: 00-config, 10-raspi, 20-laptop, 30-cloud, create-secrets.sh
├── grafana/              generator dan JSON dashboard Grafana
└── build.sh, preload-edge.sh, deploy.sh, set-lan-ip.sh, sim.sh, patch-image.sh
presentasi/               website presentasi 3D interaktif (three.js) dengan mode LIVE
script/                   cek_esp32.py, rekam_uji.py, preview_kamera.sh
dokumentasi/tools/        edge-prep.sh, edge-post.sh, cloud-cut.sh, laptop-down.sh, snap.sh, render.py
ESP32_SPEC.md             kontrak data firmware ESP32 (topik, payload, Last Will)
PLAN.md                   rancangan awal proyek
```

## Menjalankan

Prasyarat: kluster Kubernetes 1.29 dengan KubeEdge v1.19.0, node edge diberi label `guardedge/role=sensor`
(Raspberry Pi) dan `guardedge/role=near-edge` (laptop), node cloud `guardedge/role=cloud`.

```bash
# 1. Model deteksi orang (tidak disertakan di repo)
pip install ultralytics && yolo export model=yolov8n.pt format=onnx
mkdir -p guardedge/apps/ai/model && mv yolov8n.onnx guardedge/apps/ai/model/

# 2. Image multi-arsitektur (ganti nama registry di build.sh)
cd guardedge && ./build.sh v1 && ./preload-edge.sh v1

# 3. Secret (membuat secrets.env berisi password acak, chmod 600) lalu semua workload
./k8s/create-secrets.sh
kubectl apply -f k8s/00-config.yaml -f k8s/30-cloud.yaml -f k8s/10-raspi.yaml -f k8s/20-laptop.yaml
./set-lan-ip.sh            # isi MQTT_HOST_LAN dengan IP LAN raspi-edge
```

Isi `TELEGRAM_TOKEN` dan `TELEGRAM_CHAT_ID` di `secrets.env` untuk notifikasi, lalu jalankan ulang `create-secrets.sh`.
Tanpa hardware, data ESP32 bisa disimulasikan dengan `./sim.sh`. Firmware ESP32 cukup mengikuti [`ESP32_SPEC.md`](ESP32_SPEC.md).

Dashboard satpam: `http://<laptop>:8080`. Grafana: `http://<vps2>:30030`. Website presentasi: lihat [`presentasi/README.md`](presentasi/README.md).

## Hasil pengujian (sensor asli)

| Uji | Hasil |
|---|---|
| Intrusi orang sungguhan, 5× | 5/5 terdeteksi; buzzer +2–28 ms, foto +6–27 ms, AI 1 orang (conf 0,88–0,90) +65–107 ms |
| Gerakan PIR saja, 5× | 5/5 hanya WASPADA, tidak ada alarm palsu |
| Alarm suhu, 3× | 3/3 pada 30,5–30,8 °C |
| Last Will ESP32 B | OFFLINE ≤ 5 detik; buzzer mati sendiri pada 9,997 detik walau broker mati |
| Laptop mati | Pod AI siap di Raspberry Pi 77 detik kemudian |
| Koneksi cloud putus | Buzzer, foto, dan AI tetap jalan; data tertunda terkirim tanpa kehilangan |

## Kelompok 5

- Dika Dwiki Rama
- Novaldi Bilqi Akbar Santoso
- Farhan Fawwaz Saputra
- Aiko Devy Ratnasari

Pihak ketiga: three.js r170 (MIT) di `presentasi/static/vendor/`, YOLOv8n dari Ultralytics (AGPL-3.0, tidak disertakan).
