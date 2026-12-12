# PLAN: GuardEdge
Sistem pengaman ruang server/lab dengan orkestrasi Kubernetes + KubeEdge

## 1. Ide Singkat
Sensor di ruang server memantau **kondisi ruangan** (suhu, kelembapan) dan **penyusup** (gerakan, jarak, suara).
Dua edge node memproses data **secara lokal**: Raspi di ruang server bereaksi cepat (buzzer + foto), laptop di pos satpam memverifikasi dengan AI.
Cloud (VPS) menjadi **pusat orkestrasi**: menentukan pod jalan di node mana, menghidupkan lagi pod yang mati, mengupdate program, dan membagikan konfigurasi.

## 2. Perangkat dan Perannya
| Perangkat | Jenis node | Lokasi | Peran |
|---|---|---|---|
| VPS 1 | Cloud (control plane) | Cloud | Kubernetes control plane + KubeEdge **CloudCore** |
| VPS 2 | Cloud (worker) | Cloud | InfluxDB, Grafana, alert Telegram |
| Raspberry Pi 4 (8 GB) | Device edge, arm64 | Ruang server | Mosquitto, fusion pod, camera pod |
| Laptop (VM Ubuntu) | Near edge, amd64 | Pos satpam | AI pod (deteksi orang), alarm satpam |
| ESP32 A | Perangkat | Ruang server | DHT22 + sensor suara, ke Raspi |
| ESP32 B | Perangkat | Ruang server | PIR + HC-SR04 + buzzer, ke Raspi |
| Webcam USB | Perangkat | Ruang server | Dicolok ke Raspi, mengarah ke pintu |

Jaringan: VPS 1, VPS 2, Raspi, dan VM laptop tergabung di **Tailscale**. ESP32 ke Raspi lewat **Wi-Fi lokal**.

## 3. Arsitektur
Lihat diagram di **[arsitektur.html](arsitektur.html)** (buka di browser).

## 4. Alur Kerja
1. ESP32 mengirim data JSON ke Mosquitto di Raspi (MQTT).
2. **Fusion pod** di Raspi menggabungkan data sensor dan menghitung skor ancaman.
3. Jika INTRUSI: Raspi membunyikan buzzer (ESP32 B) dan **camera pod** memotret pintu.
4. Foto + status dikirim ke laptop. **AI pod** memastikan ada orang di foto, lalu **alarm satpam** muncul di layar.
5. Data dan foto disimpan dulu secara lokal, lalu dikirim ke VPS 2 saat online.
6. Grafana menampilkan data dan mengirim notifikasi ke Telegram.

Respons bertingkat: **Raspi** bereaksi cepat, **laptop** memverifikasi, **cloud** menyimpan dan memberi notifikasi.

### Topik MQTT
| Topik | Isi |
|---|---|
| `guardedge/room1/env` | suhu, kelembapan, level suara |
| `guardedge/room1/motion` | PIR, jarak (cm) |
| `guardedge/room1/status` | NORMAL / WASPADA / INTRUSI |
| `guardedge/room1/buzzer/cmd` | perintah ON / OFF ke ESP32 B |
| `guardedge/room1/buzzer/state` | status buzzer dari ESP32 B |
| `guardedge/room1/device/<id>/online` | status online ESP32 (Last Will) |
| `guardedge/room1/snapshot` | foto saat INTRUSI |
| `guardedge/room1/verify` | hasil AI: ada orang / tidak |

Format payload lengkap untuk firmware ESP32 ada di **[ESP32_SPEC.md](ESP32_SPEC.md)**.

### Aturan Deteksi (contoh awal, disimpan di ConfigMap)
- **Kondisi ruangan:** suhu > 30 °C atau kelembapan > 70% → alarm lingkungan.
- **Skor intrusi** (dalam jendela 5 detik): PIR aktif (+1), jarak berubah > 30 cm dari baseline (+1), suara melewati ambang (+1).
- Skor 1 = **WASPADA** (dicatat), skor ≥ 2 = **INTRUSI** (buzzer + foto + verifikasi AI + notifikasi).

### Wiring (contoh)
| ESP32 | Komponen | Pin |
|---|---|---|
| A | DHT22 data | GPIO4 |
| A | Sensor suara (AO) | GPIO34 (wajib ADC1) |
| B | PIR OUT | GPIO27 |
| B | HC-SR04 TRIG / ECHO | GPIO5 / GPIO18 (ECHO lewat pembagi tegangan) |
| B | Buzzer | GPIO23 (pakai transistor jika arus besar) |

## 5. Orkestrasi (inti tugas)
Semua komponen dijalankan sebagai **pod** dan didefinisikan di VPS 1. Kubernetes yang menentukan dan menjaga semuanya.

### 5.1 Penempatan pod
| Pod | Node | Caranya | Alasan |
|---|---|---|---|
| Mosquitto, Fusion, Camera | Raspi | `nodeSelector: sensor` | Butuh hardware (ESP32, webcam) |
| AI pod | Laptop, cadangan Raspi | **Preferred** node affinity `near-edge` + resource request | Laptop lebih cepat, Raspi sebagai cadangan |
| Alarm satpam | Laptop | `nodeSelector: near-edge` | Layar satpam ada di laptop |
| Agen monitor | Semua edge | DaemonSet | Otomatis ada di setiap edge |
| InfluxDB, Grafana | VPS 2 | `nodeSelector: cloud` | Penyimpanan jangka panjang |

### 5.2 Siklus hidup
- **Self-healing:** pod crash atau dihapus, otomatis hidup lagi.
- **Liveness probe:** program hang, direstart otomatis.
- **Rolling update + rollback:** fusion v1 ke v2 dari VPS 1, kembali dengan `kubectl rollout undo`.
- **ConfigMap + Secret:** ambang deteksi dan password diatur dari pusat.
- **Resource limit:** CPU/RAM dibatasi per pod.
- **Multi-arch image:** satu tag image jalan di Raspi (arm64) dan laptop (amd64).

### 5.3 Penanganan gangguan
| Kejadian | Yang terjadi |
|---|---|
| Internet putus | Kedua edge tetap jalan (edge autonomy), data ditahan lalu dikirim saat online |
| Laptop mati | **AI pod pindah ke Raspi** (lebih lambat tapi tetap jalan) |
| Raspi mati | Pod sensor tidak dipindah (hardware di Raspi), cloud mengirim alert node down |

Atur `tolerationSeconds` 30 sampai 60 detik untuk AI pod supaya failover tidak menunggu default 5 menit.

### 5.4 Jawaban singkat jika ditanya dosen
> "Semua komponen dijalankan sebagai pod dan didefinisikan di CloudCore. Kubernetes yang menentukan penempatannya: pod yang butuh sensor ke Raspi, pod yang butuh komputasi besar ke laptop, dan penyimpanan ke cloud. Update, konfigurasi, dan pemulihan juga dikendalikan dari pusat. Kalau koneksi ke cloud putus, edge tetap bekerja. Kalau laptop mati, AI pod pindah ke Raspi."

## 6. Tahapan Pengerjaan
**Tahap 1: Infrastruktur**
- [ ] Tailscale di VPS 1, VPS 2, Raspi, VM laptop
- [ ] Kubernetes di VPS 1, lalu VPS 2 join sebagai worker
- [ ] KubeEdge CloudCore di VPS 1
- [ ] Raspi: OS 64-bit, aktifkan memory cgroup, matikan swap, containerd, `keadm join`
- [ ] Laptop: VM Ubuntu Server (network bridged), containerd, `keadm join`
- [ ] Label node: `sensor` (Raspi), `near-edge` (laptop), `cloud` (VPS 2)

**Tahap 2: Hardware**
- [ ] Rakit wiring ESP32 A dan B, pasang webcam USB ke Raspi
- [ ] Firmware ESP32: baca sensor, publish MQTT, terima perintah buzzer
- [ ] Uji publish/subscribe dengan `mosquitto_sub`

**Tahap 3: Aplikasi Edge (semua sebagai pod)**
- [ ] Mosquitto di Raspi (username/password + ACL)
- [ ] Fusion pod: skor ancaman, kontrol buzzer, buffer SQLite
- [ ] Camera pod di Raspi: foto saat INTRUSI
- [ ] AI pod: deteksi orang, image multi-arch
- [ ] Alarm satpam di laptop dan DaemonSet agen monitor

**Tahap 4: Cloud Data**
- [ ] InfluxDB + Grafana di VPS 2 (sebagai pod)
- [ ] Dashboard: suhu, kelembapan, status, riwayat intrusi, status node
- [ ] Alert Grafana ke bot Telegram

**Tahap 5: Demo Orkestrasi**
- [ ] Jalankan dan rekam setiap poin di bagian 5

## 7. Skenario Pengujian
| Uji | Cara | Hasil yang diharapkan |
|---|---|---|
| Kondisi normal | Ruangan kosong | Status NORMAL, data masuk Grafana |
| Intrusi | Masuk ruangan + bersuara | INTRUSI, buzzer bunyi, foto diverifikasi AI, alarm satpam + Telegram |
| False alarm | Hanya picu PIR | WASPADA, buzzer tidak bunyi |
| Edge autonomy | Putus internet, lalu picu intrusi | Buzzer dan alarm satpam **tetap jalan**, data tertahan |
| Pemulihan | Sambungkan internet lagi | Data tertunda terkirim ke InfluxDB |
| Penempatan | `kubectl get pods -o wide` | Setiap pod berada di node yang benar |
| Self-healing | Hapus pod fusion | Pod otomatis jalan lagi |
| Update + rollback | `kubectl set image`, lalu `rollout undo` | Versi baru jalan, lalu bisa dikembalikan |
| Failover | Matikan laptop | AI pod pindah ke Raspi, verifikasi tetap jalan |

## 8. Catatan Penting
- HC-SR04 pin ECHO keluar 5V, **wajib** pembagi tegangan ke 3,3V.
- Sensor suara analog harus di pin **ADC1** (GPIO32 sampai 39), karena ADC2 tidak bisa dipakai saat Wi-Fi aktif.
- DHT22 dibaca paling cepat tiap 2 detik.
- Raspi 4: sudah ada heatsink + kipas + case. Pakai adaptor 5V 3A supaya tidak undervoltage, dan pantau suhu saat AI pod failover ke Raspi (`vcgencmd measure_temp`).
- KubeEdge butuh Linux. Kalau laptop pakai Windows, EdgeCore dijalankan di VM Ubuntu.
- Camera pod butuh akses `/dev/video0` (hostPath + privileged).
- Port CloudCore (10000 sampai 10004) hanya dibuka di Tailscale, bukan ke internet publik.

## 9. Perlu Dipastikan
- [x] Raspi: Raspberry Pi 4, 8 GB, sudah dengan heatsink + kipas + case
- [ ] Spesifikasi VPS (CloudCore minimal 2 vCPU, 4 GB RAM)
- [ ] OS laptop dan RAM yang bisa diberikan ke VM (minimal 2 vCPU, 4 GB)
- [ ] Webcam USB (beli atau pinjam)
