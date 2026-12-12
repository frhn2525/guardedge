# GuardEdge 3D (website presentasi)

Simulasi 3D interaktif (three.js r170, tanpa CDN) untuk presentasi, dengan mode LIVE yang membaca sistem asli.

- `static/`: halaman (index.html, style.css, app.js) + three.js di `static/vendor/`
- `server.py`: server Python stdlib, menyajikan file statis + `/api/live`
  (InfluxDB dengan token read-only + Kubernetes API dengan ServiceAccount read-only)
- `Dockerfile`, `k8s.yaml`, `deploy.sh`: image `bigbrain25/guardedge-presentasi:v1`, jalan sebagai pod di
  vps2-cloud, namespace `presentasi` (namespace `guardedge` tidak diubah)

Buka lewat Tailscale: http://100.88.137.43:30088

Kontrol: panah kiri/kanan = slide, F = layar penuh, L = label pod, tombol skenario di bawah, tombol LIVE di kanan bawah.

Perbarui setelah mengubah kode: `./deploy.sh`. Uji lokal tanpa Kubernetes:
`INFLUX_URL=http://100.88.137.43:30086 INFLUX_TOKEN=... PORT=8799 python3 server.py`

Hapus setelah presentasi: `kubectl delete -f k8s.yaml` (ikut menghapus namespace, Secret, dan RBAC-nya).

## Akses publik lewat Cloudflare Tunnel

`cloudflared.yaml`: image Docker `cloudflare/cloudflared` sebagai pod di vps2-cloud (hostNetwork).
Token tunnel disimpan di `guardedge/secrets.env` (CF_TUNNEL_TOKEN) dan Secret `presentasi/cloudflared-token`.
Di dashboard Cloudflare (Zero Trust → Networks → Tunnels → Public Hostname), arahkan hostname ke
service `HTTP` dengan URL `localhost:30088`.

## Kelompok 5, Workshop Edge Computing PENS

Dika Dwiki Rama, Novaldi Bilqi Akbar Santoso, Farhan Fawwaz Saputra, Aiko Devy Ratnasari.

`static/vendor/` berisi three.js r170 (lisensi MIT, https://github.com/mrdoob/three.js).
