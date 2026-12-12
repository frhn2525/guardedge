// GuardEdge 3D: simulasi interaktif untuk presentasi (three.js r170).
// Mode SIMULASI memutar skenario; mode LIVE membaca /api/live (InfluxDB + Kubernetes, hanya baca).
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";

const $ = (s) => document.querySelector(s);
const C = { edge: 0x2bd4a4, near: 0xf5a524, cloud: 0x8b8fff, red: 0xff4d5e, yellow: 0xffd23f, white: 0xffffff, mqtt: 0x45c4ff, data: 0x8b8fff, cmd: 0xff4d5e, photo: 0xf5a524 };

// ───────────────────────── renderer, kamera, kontrol ─────────────────────────
const host = $("#scene");
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
renderer.shadowMap.enabled = true;
host.appendChild(renderer.domElement);
const labels = new CSS2DRenderer();
labels.setSize(innerWidth, innerHeight);
Object.assign(labels.domElement.style, { position: "absolute", top: "0", left: "0" });
host.appendChild(labels.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x070b16);
scene.fog = new THREE.Fog(0x070b16, 26, 60);
const camera = new THREE.PerspectiveCamera(45, innerWidth / innerHeight, 0.1, 200);
camera.position.set(1, 10, 17);
const controls = new OrbitControls(camera, labels.domElement);
controls.target.set(0, 1.6, 0);
controls.enableDamping = true;
controls.maxPolarAngle = Math.PI * 0.49;
controls.minDistance = 3;
controls.maxDistance = 60;

scene.add(new THREE.HemisphereLight(0xbfd4ff, 0x0b1020, 1.1));
const sun = new THREE.DirectionalLight(0xffffff, 1.6);
sun.position.set(6, 14, 8);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -16, right: 16, top: 16, bottom: -16 });
scene.add(sun);

// Panel slide menutupi sisi kanan: geser pusat proyeksi ke kiri agar scene berada di area yang terlihat
// Desktop: panel kanan menutupi sisi kanan, jadi pusat proyeksi digeser ke kiri.
// HP: panel berupa lembar bawah, jadi pusat proyeksi digeser ke atas; layar tegak memakai FOV lebih lebar.
const MOBILE = matchMedia("(max-width: 760px), (max-height: 500px)");
const SHORT = matchMedia("(max-height: 500px) and (orientation: landscape)");
let DIST = 1.15;
function fit() {
  const W = innerWidth, H = innerHeight;
  camera.aspect = W / H;
  const portrait = W / H < 0.9;
  camera.fov = portrait ? 60 : 45;
  DIST = portrait ? 1.85 : 1.15;
  if (SHORT.matches) camera.setViewOffset(W + 308, H, 308, 0, W, H); // HP mendatar: panel sempit di kanan
  else if (MOBILE.matches) {
    const top = document.getElementById("panel")?.getBoundingClientRect().top ?? H;
    const ph = Math.max(0, Math.min(H * 0.6, H - top));
    camera.setViewOffset(W, H + ph, 0, ph, W, H);
  } else if (W > 900) camera.setViewOffset(W + 400, H, 400, 0, W, H);
  else camera.clearViewOffset();
  camera.updateProjectionMatrix();
  renderer.setSize(W, H);
  labels.setSize(W, H);
}
addEventListener("resize", () => { fit(); if (typeof fly === "function") fly(SLIDES[slide].v, 1); });
fit();
if (MOBILE.matches) document.body.classList.add("hide-pods");

// ───────────────────────── animasi & util ─────────────────────────
const tweens = new Set();
const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);
// Jam simulasi: maju sebesar waktu nyata × speed, sehingga mode slow motion memperlambat semua animasi,
// jeda skenario, dan aliran paket secara serempak (polling LIVE dan UI tetap memakai waktu nyata).
let speed = 1, simNow = 0;
const timers = new Set();
function after(ms, fn) { const t = { at: simNow + ms, fn }; timers.add(t); return t; }
function every(ms, fn) { const tick = () => { fn(); after(ms, tick); }; return after(ms, tick); }
function tween(dur, fn) {
  return new Promise((res) => tweens.add({ t0: simNow, dur, fn, res }));
}
let runId = 0;
const CANCEL = Symbol("cancel");
const wait = (ms) => new Promise((res, rej) => { const id = runId; after(ms, () => (id === runId ? res() : rej(CANCEL))); });
const v3 = (x, y, z) => new THREE.Vector3(x, y, z);
const mat = (color, o = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.55, metalness: 0.15, ...o });
function box(w, h, d, color, o) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat(color, o));
  m.castShadow = m.receiveShadow = true;
  return m;
}
function label(html, cls, parent, pos) {
  const div = document.createElement("div");
  div.className = "lbl " + cls;
  div.innerHTML = html;
  const o = new CSS2DObject(div);
  o.position.copy(pos);
  parent.add(o);
  return o;
}
const fmt = (n, d = 1) => (n == null || Number.isNaN(n) ? "-" : Number(n).toFixed(d).replace(".", ","));

// ───────────────────────── lingkungan: lantai & zona ─────────────────────────
const ground = new THREE.Mesh(new THREE.PlaneGeometry(120, 120), new THREE.MeshStandardMaterial({ color: 0x0a1122, roughness: 1 }));
ground.rotation.x = -Math.PI / 2;
ground.receiveShadow = true;
scene.add(ground);
const grid = new THREE.GridHelper(60, 60, 0x1d2a4a, 0x121b33);
grid.position.y = 0.002;
scene.add(grid);

function zone(x, z, w, d, color, title, y = 0) {
  const g = new THREE.Group();
  const plate = new THREE.Mesh(new THREE.BoxGeometry(w, 0.12, d), mat(0x101a30, { roughness: 0.9 }));
  plate.receiveShadow = true;
  g.add(plate);
  const edge = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(w, 0.12, d)), new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.7 }));
  g.add(edge);
  g.position.set(x, y + 0.06, z);
  scene.add(g);
  label(title, "zone", g, v3(-w / 2 + 1.6, 0.1, d / 2 + 0.35));
  return g;
}
zone(-2.6, 3.6, 7.6, 7.2, C.edge, "RUANG SERVER · DEVICE EDGE");
zone(6.6, 3.8, 4.4, 4.4, C.near, "POS SATPAM · NEAR EDGE");
const cloudZone = zone(0.4, -6.2, 11.5, 4.6, C.cloud, "CLOUD · 2 VPS DIGITALOCEAN", 3.4);
// tiang penyangga awan
[-4.5, 5.3].forEach((x) => {
  const p = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 3.4), new THREE.MeshBasicMaterial({ color: 0x24305a }));
  p.position.set(x, 1.7, -4.2);
  scene.add(p);
});

// dinding ruang server (rendah, transparan) dengan pintu di depan
const wallMat = new THREE.MeshStandardMaterial({ color: 0x23406a, transparent: true, opacity: 0.25 });
[[-2.6, -0.1, 7.6, 0.08], [-6.4, 3.6, 0.08, 7.2], [1.2, 3.6, 0.08, 7.2], [-5.0, 7.2, 2.8, 0.08], [-0.2, 7.2, 2.8, 0.08]].forEach(([x, z, w, d]) => {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, 1.1, d), wallMat);
  m.position.set(x, 0.67, z);
  scene.add(m);
});
const doorFrame = new THREE.Mesh(new THREE.BoxGeometry(2.0, 1.6, 0.1), new THREE.MeshStandardMaterial({ color: 0x3b5b8f, wireframe: true }));
doorFrame.position.set(-2.6, 0.92, 7.2);
scene.add(doorFrame);
label("Pintu", "zone", doorFrame, v3(0, 1.0, 0));
// rak server sebagai dekorasi
for (let i = 0; i < 3; i++) {
  const r = box(0.9, 1.9, 0.7, 0x161f36);
  r.position.set(-5.6 + i * 1.05, 1.07, 0.5);
  scene.add(r);
  for (let k = 0; k < 6; k++) {
    const led = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.03, 0.01), new THREE.MeshBasicMaterial({ color: k % 2 ? 0x2bd4a4 : 0x45c4ff }));
    led.position.set(-5.6 + i * 1.05, 0.45 + k * 0.27, 0.86);
    scene.add(led);
  }
}
const roomLight = new THREE.PointLight(0xff3344, 0, 14, 1.4);
roomLight.position.set(-2.6, 2.6, 3.6);
scene.add(roomLight);

// ───────────────────────── node (komputer) ─────────────────────────
const nodes = {};
function makeNode(key, obj, color, title, sub, labelPos, slotFn) {
  scene.add(obj);
  const lbl = label(`<span class="dot"></span>${title}<small>${sub}</small>`, "node " + color, obj, labelPos);
  nodes[key] = { key, obj, lbl, slots: slotFn, pods: [], ready: true, title, sub };
  return nodes[key];
}

// Raspberry Pi
const raspi = new THREE.Group();
raspi.add(box(1.3, 0.34, 0.9, 0x1b1f27));
const board = box(1.18, 0.04, 0.8, 0x0e7a3c);
board.position.y = 0.19;
raspi.add(board);
const cam = new THREE.Group();
const camBody = box(0.42, 0.22, 0.16, 0x30343c);
cam.add(camBody);
const lens = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.06, 16), mat(0x0d1018));
lens.rotation.x = Math.PI / 2;
lens.position.z = 0.1;
cam.add(lens);
cam.position.set(0.2, 0.5, 0.35);
cam.lookAt(-2.6, 0.6, 7.2);
raspi.add(cam);
const flash = new THREE.PointLight(0xffffff, 0, 6);
flash.position.set(0.2, 0.6, 0.6);
raspi.add(flash);
raspi.position.set(-1.4, 0.3, 3.0);
makeNode("raspi", raspi, "edge", "Raspberry Pi 4", "raspi-edge · device edge", v3(0, 2.05, 0),
  (i) => v3(-0.75 + (i % 4) * 0.5, 0.62 + Math.floor(i / 4) * 0.36, -0.2));
const queueLbl = label("Antrean SQLite: 0 baris", "fx amber", raspi, v3(0, -0.5, 0.9));
queueLbl.visible = false;

// Laptop pos satpam
const laptop = new THREE.Group();
laptop.add(box(1.6, 0.07, 1.05, 0x2a2f3a));
const screenCanvas = document.createElement("canvas");
screenCanvas.width = 512; screenCanvas.height = 300;
const screenTex = new THREE.CanvasTexture(screenCanvas);
screenTex.colorSpace = THREE.SRGBColorSpace;
const screen = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 0.88), new THREE.MeshBasicMaterial({ map: screenTex }));
const lid = box(1.6, 0.96, 0.04, 0x2a2f3a);
lid.position.set(0, 0.5, -0.5);
lid.rotation.x = -0.18;
screen.position.set(0, 0, 0.025);
lid.add(screen);
laptop.add(lid);
laptop.position.set(6.3, 0.17, 4.1);
laptop.rotation.y = -0.5;
makeNode("laptop", laptop, "near", "Laptop", "laptop-edge · near edge", v3(0, 2.2, -0.5),
  (i) => v3(-0.55 + i * 0.55, 1.18, -0.75));

// VPS (rak server di awan)
function vps(x, color) {
  const g = new THREE.Group();
  const b = box(1.5, 2.3, 1.3, 0x161d36);
  b.position.y = 1.15;
  g.add(b);
  for (let k = 0; k < 5; k++) {
    const s = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.05, 0.02), new THREE.MeshBasicMaterial({ color }));
    s.position.set(0, 0.35 + k * 0.42, 0.66);
    g.add(s);
  }
  g.position.set(x, 3.52, -6.4);
  return g;
}
makeNode("vps1", vps(-2.6, C.cloud), "cloud", "VPS 1", "vps1-cp · control plane + CloudCore", v3(0, 3.75, 0),
  (i) => v3(-0.4 + i * 0.8, 2.62, 0.2));
makeNode("vps2", vps(2.9, C.cloud), "cloud", "VPS 2", "vps2-cloud · InfluxDB, Grafana, Telegram", v3(0, 3.75, 0),
  (i) => v3(-0.5 + (i % 3) * 0.5, 2.62 + Math.floor(i / 3) * 0.36, 0.2));

// HP pengelola (Telegram)
const phone = new THREE.Group();
phone.add(box(0.5, 0.95, 0.06, 0x1b2233));
const phoneScreen = new THREE.Mesh(new THREE.PlaneGeometry(0.42, 0.82), new THREE.MeshBasicMaterial({ color: 0x229ed9 }));
phoneScreen.position.z = 0.035;
phone.add(phoneScreen);
phone.position.set(7.6, 4.5, -6.0);
phone.rotation.y = -0.4;
scene.add(phone);
label("HP pengelola<small>Telegram</small>", "node dev", phone, v3(0, 0.85, 0));

// ───────────────────────── perangkat sensor ─────────────────────────
const devices = {};
function esp(x, z, title, sub) {
  const g = new THREE.Group();
  g.add(box(0.62, 0.05, 0.3, 0x1a1a1a));
  const chip = box(0.26, 0.05, 0.2, 0xaab2bf, { metalness: 0.6 });
  chip.position.set(0.1, 0.05, 0);
  g.add(chip);
  const led = new THREE.Mesh(new THREE.SphereGeometry(0.03), new THREE.MeshBasicMaterial({ color: C.edge }));
  led.position.set(-0.24, 0.06, 0.1);
  g.add(led);
  const bb = box(1.0, 0.04, 0.55, 0xe9e5dc);
  bb.position.y = -0.04;
  g.add(bb);
  g.position.set(x, 0.18, z);
  scene.add(g);
  const lbl = label(`<span class="dot"></span>${title}<small>${sub}</small>`, "node dev", g, v3(0, 0.75, 0));
  return { g, led, lbl, online: true };
}
devices.espA = esp(-4.6, 3.6, "ESP32 A", "DHT22 + sensor suara");
devices.espB = esp(-4.5, 6.2, "ESP32 B", "PIR + HC-SR04 + buzzer");

// DHT22 dan termometer
const dht = box(0.16, 0.24, 0.08, 0xf2f2f2);
dht.position.set(-0.35, 0.16, -0.1);
devices.espA.g.add(dht);
const thermo = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 1), new THREE.MeshBasicMaterial({ color: C.edge }));
thermo.position.set(-0.35, 0.55, -0.1);
thermo.geometry.translate(0, 0.5, 0);
thermo.position.y = 0.3;
devices.espA.g.add(thermo);
// mikrofon
const mic = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.07, 0.08, 16), mat(0x202020));
mic.position.set(0.38, 0.1, 0.12);
devices.espA.g.add(mic);
// PIR (kubah) + kerucut deteksi
const pir = new THREE.Mesh(new THREE.SphereGeometry(0.11, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2), mat(0xf4f4f4, { roughness: 0.3 }));
pir.position.set(0.3, 0.05, 0);
devices.espB.g.add(pir);
const pirCone = new THREE.Mesh(new THREE.ConeGeometry(1.15, 2.6, 28, 1, true), new THREE.MeshBasicMaterial({ color: C.yellow, transparent: true, opacity: 0.06, side: THREE.DoubleSide, depthWrite: false }));
pirCone.rotation.z = Math.PI / 2;
pirCone.position.set(1.6, 0.3, 0.1);
devices.espB.g.add(pirCone);
// HC-SR04 + berkas ultrasonik melintang di depan pintu
const sr = new THREE.Group();
sr.add(box(0.36, 0.14, 0.05, 0x1565c0));
[-0.1, 0.1].forEach((x) => {
  const c = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.055, 0.07, 16), mat(0xc0c6cf, { metalness: 0.7 }));
  c.rotation.x = Math.PI / 2;
  c.position.set(x, 0, 0.05);
  sr.add(c);
});
sr.position.set(0.1, 0.18, 0.18);
sr.rotation.y = Math.PI / 2;
devices.espB.g.add(sr);
const BEAM_FULL = 3.4; // panjang berkas saat jarak = baseline
const beam = new THREE.Mesh(new THREE.BoxGeometry(1, 0.05, 0.05), new THREE.MeshBasicMaterial({ color: C.mqtt, transparent: true, opacity: 0.55 }));
beam.geometry.translate(0.5, 0, 0);
beam.position.set(0.3, 0.18, 0.2);
beam.scale.x = BEAM_FULL;
devices.espB.g.add(beam);
// buzzer
const buzzer = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 0.1, 20), mat(0x111111));
buzzer.position.set(-0.32, 0.08, -0.1);
devices.espB.g.add(buzzer);
const buzzLbl = label("BUZZER", "fx", devices.espB.g, v3(-0.3, 0.45, 0));
buzzLbl.visible = false;

// penyusup
const intruder = new THREE.Group();
const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.22, 0.75, 6, 12), mat(0xd94a5a));
body.position.y = 0.6;
const head = new THREE.Mesh(new THREE.SphereGeometry(0.17, 16, 12), mat(0xe8c39e));
head.position.y = 1.28;
intruder.add(body, head);
intruder.traverse((m) => (m.castShadow = true));
intruder.position.set(-2.6, 0.12, 10);
intruder.visible = false;
scene.add(intruder);

// ───────────────────────── jalur komunikasi & paket ─────────────────────────
const anchors = {
  espA: () => devices.espA.g.position.clone().add(v3(0, 0.15, 0)),
  espB: () => devices.espB.g.position.clone().add(v3(0, 0.15, 0)),
  raspi: () => raspi.position.clone().add(v3(0, 0.45, 0)),
  laptop: () => laptop.position.clone().add(v3(0, 0.6, 0)),
  vps1: () => nodes.vps1.obj.position.clone().add(v3(0, 1.2, 0.7)),
  vps2: () => nodes.vps2.obj.position.clone().add(v3(0, 1.2, 0.7)),
  phone: () => phone.position.clone(),
};
const links = {};
function curveBetween(a, b, lift) {
  const pa = anchors[a](), pb = anchors[b]();
  const mid = pa.clone().lerp(pb, 0.5);
  mid.y += lift ?? Math.max(0.8, pa.distanceTo(pb) * 0.25);
  return new THREE.QuadraticBezierCurve3(pa, mid, pb);
}
function link(a, b, color, kind) {
  const curve = curveBetween(a, b);
  const geo = new THREE.BufferGeometry().setFromPoints(curve.getPoints(48));
  const m = kind === "tunnel"
    ? new THREE.LineDashedMaterial({ color, dashSize: 0.25, gapSize: 0.15, transparent: true, opacity: 0.7 })
    : new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.45 });
  const line = new THREE.Line(geo, m);
  if (kind === "tunnel") line.computeLineDistances();
  scene.add(line);
  links[a + ">" + b] = links[b + ">" + a] = { line, color, ok: true };
}
link("espA", "raspi", C.mqtt);
link("espB", "raspi", C.mqtt);
link("raspi", "laptop", C.mqtt);
link("raspi", "vps2", C.cloud, "tunnel");
link("laptop", "vps2", C.cloud, "tunnel");
link("vps1", "raspi", C.cloud, "tunnel");
link("vps1", "laptop", C.cloud, "tunnel");
link("vps2", "phone", 0x229ed9);

function glowSprite(color) {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d");
  const grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grd.addColorStop(0, "rgba(255,255,255,1)");
  grd.addColorStop(0.3, "rgba(255,255,255,.6)");
  grd.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grd;
  g.fillRect(0, 0, 64, 64);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), color, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
  s.scale.setScalar(0.55);
  return s;
}
function packet(a, b, color, dur = 900, text) {
  const l = links[a + ">" + b];
  if (l && !l.ok) return blocked(a, b, color);
  const curve = curveBetween(a, b);
  const p = new THREE.Group();
  p.add(new THREE.Mesh(new THREE.SphereGeometry(0.08, 12, 8), new THREE.MeshBasicMaterial({ color })));
  p.add(glowSprite(color));
  let tag;
  if (text) tag = label(text, "fx " + (color === C.cmd ? "" : color === C.photo ? "amber" : color === C.cloud || color === C.data ? "blue" : "green"), p, v3(0, 0.3, 0));
  scene.add(p);
  return tween(dur, (t) => p.position.copy(curve.getPoint(ease(t)))).then(() => {
    if (tag) tag.element.remove();
    scene.remove(p);
    return true;
  });
}
// paket gagal: berhenti di tengah lalu jatuh (koneksi terputus)
function blocked(a, b, color) {
  const curve = curveBetween(a, b);
  const p = new THREE.Mesh(new THREE.SphereGeometry(0.08, 12, 8), new THREE.MeshBasicMaterial({ color, transparent: true }));
  scene.add(p);
  return tween(700, (t) => { p.position.copy(curve.getPoint(t * 0.35)); p.material.opacity = 1 - t * 0.8; }).then(() => { scene.remove(p); return false; });
}
function setLink(a, b, ok) {
  const l = links[a + ">" + b];
  l.ok = ok;
  l.line.material.color.setHex(ok ? l.color : C.red);
  l.line.material.opacity = ok ? 0.7 : 0.25;
}
function rings(parent, pos, color, n = 3, dur = 900, size = 0.9) {
  for (let i = 0; i < n; i++) {
    after(i * (dur / n), () => {
      const r = new THREE.Mesh(new THREE.RingGeometry(0.1, 0.13, 32), new THREE.MeshBasicMaterial({ color, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
      r.position.copy(pos);
      r.rotation.x = -Math.PI / 2;
      parent.add(r);
      tween(dur, (t) => { r.scale.setScalar(1 + t * size * 8); r.material.opacity = 1 - t; }).then(() => parent.remove(r));
    }, i * (dur / n));
  }
}

// ───────────────────────── pod ─────────────────────────
const pods = [];
const POD = { mosquitto: 0x45c4ff, fusion: C.edge, camera: 0x26a69a, monitor: 0x9aa5b1, ai: C.near, alarm: 0xff8a65, influxdb: 0x7c83ff, grafana: 0xf46800, notifier: 0x229ed9, apiserver: 0x5c6bc0, cloudcore: 0x3949ab };
function makePod(app, nodeKey, version = "") {
  const g = new THREE.Group();
  const m = box(0.36, 0.26, 0.36, POD[app] || 0xcccccc, { emissive: POD[app] || 0xcccccc, emissiveIntensity: 0.25 });
  g.add(m);
  const lbl = label(app + (version ? " " + version : ""), "pod", g, v3(0, 0.3, 0));
  const pod = { app, node: nodeKey, g, m, lbl, version };
  pods.push(pod);
  scene.add(g);
  nodes[nodeKey].pods.push(pod);
  layout(nodeKey, true);
  return pod;
}
function slotPos(nodeKey, i) {
  const n = nodes[nodeKey];
  return n.slots(i).applyMatrix4(n.obj.matrixWorld);
}
function layout(nodeKey, instant) {
  nodes[nodeKey].obj.updateMatrixWorld();
  nodes[nodeKey].pods.forEach((p, i) => {
    const target = slotPos(nodeKey, i);
    p.lbl.position.y = 0.3 + (i % 2) * 0.26; // label selang-seling agar tidak bertumpuk
    if (instant) p.g.position.copy(target);
    else { const from = p.g.position.clone(); tween(600, (t) => p.g.position.lerpVectors(from, target, ease(t))); }
  });
}
function removePod(pod) {
  const n = nodes[pod.node];
  n.pods.splice(n.pods.indexOf(pod), 1);
  pods.splice(pods.indexOf(pod), 1);
  pod.lbl.element.remove();
  scene.remove(pod.g);
}
async function movePod(pod, toKey, dur = 1600) {
  const from = pod.g.position.clone();
  const n0 = nodes[pod.node];
  n0.pods.splice(n0.pods.indexOf(pod), 1);
  layout(pod.node);
  pod.node = toKey;
  nodes[toKey].pods.push(pod);
  nodes[toKey].obj.updateMatrixWorld();
  const to = slotPos(toKey, nodes[toKey].pods.length - 1);
  const mid = from.clone().lerp(to, 0.5);
  mid.y += 3;
  const curve = new THREE.QuadraticBezierCurve3(from, mid, to);
  await tween(dur, (t) => pod.g.position.copy(curve.getPoint(ease(t))));
  layout(toKey);
}
const pod = (app, node) => pods.find((p) => p.app === app && (!node || p.node === node));
function setPodLabel(p, text, term) {
  p.lbl.element.textContent = text;
  p.lbl.element.classList.toggle("term", !!term);
}
function initPods() {
  [...pods].forEach(removePod);
  ["mosquitto", "fusion", "camera", "monitor"].forEach((a) => makePod(a, "raspi", a === "fusion" ? "v1" : ""));
  ["ai", "alarm", "monitor"].forEach((a) => makePod(a, "laptop"));
  ["apiserver", "cloudcore"].forEach((a) => makePod(a, "vps1"));
  ["influxdb", "grafana", "notifier"].forEach((a) => makePod(a, "vps2"));
}
initPods();

function setNodeReady(key, ready) {
  const n = nodes[key];
  n.ready = ready;
  n.lbl.element.classList.toggle("down", !ready);
  n.lbl.element.innerHTML = `<span class="dot"></span>${n.title}${ready ? "" : " · NotReady"}<small>${n.sub}</small>`;
  n.obj.traverse((m) => { if (m.material && m.material.color && !m.userData.keep) m.material.transparent = true, m.material.opacity = ready ? 1 : 0.35; });
}
function setDevice(key, online) {
  const d = devices[key];
  d.online = online;
  d.lbl.element.classList.toggle("down", !online);
  d.led.material.color.setHex(online ? C.edge : C.red);
}

// ───────────────────────── status, layar laptop, angka sensor ─────────────────────────
const S = { status: "NORMAL", temp: 28.4, hum: 66.1, dist: 103.2, base: 103.2, sound: 712, pir: 0, score: 0, envAlarm: false, ai: null };
function drawScreen() {
  const g = screenCanvas.getContext("2d");
  const col = { NORMAL: "#0f5c46", WASPADA: "#8a6d00", INTRUSI: "#a3162a" }[S.status];
  g.fillStyle = "#0b1020"; g.fillRect(0, 0, 512, 300);
  g.fillStyle = nodes.laptop.ready ? col : "#000"; g.fillRect(16, 16, 480, 120);
  if (!nodes.laptop.ready) { screenTex.needsUpdate = true; return; }
  g.fillStyle = "#fff"; g.font = "800 54px system-ui"; g.textAlign = "center";
  g.fillText(S.status, 256, 96);
  g.font = "600 24px system-ui"; g.fillStyle = "#cfd8ea"; g.textAlign = "left";
  g.fillText(`Suhu ${fmt(S.temp)} °C   Lembap ${fmt(S.hum)} %`, 22, 180);
  g.fillText(`Jarak ${fmt(S.dist)} cm   Suara ${S.sound}`, 22, 214);
  g.fillStyle = S.ai ? "#ffb4bd" : "#7d8aa8";
  g.fillText(S.ai ? `AI: ${S.ai}` : "AI: belum ada event", 22, 260);
  screenTex.needsUpdate = true;
}
function render() {
  const pill = $("#status-pill");
  pill.textContent = S.status;
  pill.className = "pill " + S.status.toLowerCase();
  $("#env-pill").classList.toggle("hidden", !S.envAlarm);
  $("#r-temp").textContent = fmt(S.temp);
  $("#r-temp").className = S.temp > 30 ? "alert" : "";
  $("#r-hum").textContent = fmt(S.hum);
  $("#r-dist").textContent = fmt(S.dist, 0);
  $("#r-dist").className = Math.abs(S.dist - S.base) > 30 ? "alert" : "";
  $("#r-base").textContent = fmt(S.base, 0);
  $("#r-sound").textContent = S.sound;
  $("#r-sound").className = S.sound >= 2500 ? "alert" : "";
  $("#r-pir").textContent = S.pir;
  $("#r-pir").className = S.pir ? "warn" : "";
  $("#r-score").textContent = S.score;
  // efek 3D
  thermo.scale.y = THREE.MathUtils.clamp((S.temp - 20) / 15, 0.1, 1);
  thermo.material.color.setHex(S.temp > 30 ? C.red : S.temp > 29 ? C.yellow : C.edge);
  pirCone.material.opacity = S.pir ? 0.3 : 0.06;
  beam.scale.x = BEAM_FULL * THREE.MathUtils.clamp(S.dist / S.base, 0.08, 1.2);
  beam.material.color.setHex(Math.abs(S.dist - S.base) > 30 ? C.red : C.mqtt);
  roomLight.color.setHex(S.status === "INTRUSI" ? 0xff2233 : 0xffc400);
  roomLight.intensity = S.status === "INTRUSI" ? 26 : S.status === "WASPADA" ? 10 : 0;
  drawScreen();
}
function setStatus(status, score) {
  S.status = status;
  S.score = score ?? S.score;
  render();
}

const logEl = $("#log");
function log(text, cls = "") {
  const row = document.createElement("div");
  row.className = "row " + cls;
  const now = new Date();
  row.innerHTML = `<span class="t">${now.toLocaleTimeString("id-ID", { hour12: false })}</span>${text}`;
  logEl.appendChild(row);
  setTimeout(() => row.remove(), 30000);
  while (logEl.children.length > 5) logEl.firstChild.remove();
}
function toast(text, ms = 2600) {
  const t = $("#toast");
  t.textContent = text;
  t.classList.remove("hidden");
  clearTimeout(toast.h);
  toast.h = setTimeout(() => t.classList.add("hidden"), ms);
}

// ───────────────────────── aliran data normal (latar) ─────────────────────────
let LIVE = false, busy = false;
every(2600, () => {
  if (LIVE) return;
  if (devices.espA.online) packet("espA", "raspi", C.mqtt, 900);
  if (devices.espB.online) after(400, () => packet("espB", "raspi", C.mqtt, 900));
  after(1200, () => {
    if (!links["raspi>vps2"].ok) { queue(1); return; }
    packet("raspi", "vps2", C.data, 1300);
  });
  after(1700, () => packet("laptop", "vps2", C.data, 1300));
});
let queued = 0;
function queue(n) {
  queued = Math.max(0, queued + n);
  queueLbl.visible = queued > 0;
  queueLbl.element.textContent = `Antrean SQLite: ${queued} baris`;
}

// ───────────────────────── skenario ─────────────────────────
let buzzEnd = 0;
function buzz(ms, pattern = "alarm") {
  buzzLbl.visible = true;
  buzzLbl.element.textContent = pattern === "alarm" ? "BUZZER 10 s" : "BUZZER warning 3 s";
  buzzEnd = simNow + ms;
  const ring = () => { if (simNow >= buzzEnd) { buzzLbl.visible = false; return; } rings(devices.espB.g, v3(-0.32, 0.2, -0.1), C.red, 1, 700, 0.5); after(350, ring); };
  ring();
}
function snap() {
  tween(500, (t) => (flash.intensity = 30 * (1 - t)));
}
async function walk(from, to, ms) {
  intruder.visible = true;
  const a = from.clone(), b = to.clone();
  intruder.lookAt(b.x, intruder.position.y, b.z);
  await tween(ms, (t) => { intruder.position.lerpVectors(a, b, t); intruder.position.y = 0.12 + Math.abs(Math.sin(t * 18)) * 0.05; });
}
const DOOR_OUT = v3(-2.6, 0.12, 10.2), DOOR_IN = v3(-2.6, 0.12, 6.4), INSIDE = v3(-2.6, 0.12, 4.6);

const SC = {
  async waspada() {
    log("Gerakan di depan PIR saja (tanpa melewati HC-SR04)", "yellow");
    S.pir = 1; render();
    await packet("espB", "raspi", C.mqtt, 700, "motion pir=1");
    setStatus("WASPADA", 1);
    log("Fusion: skor 1 (pir) → WASPADA, buzzer tetap diam", "yellow");
    await wait(3000);
    S.pir = 0; render();
    await wait(2000);
    setStatus("NORMAL", 0);
    log("Jendela 5 detik habis → NORMAL (uji hardware: 5/5 WASPADA, 0 alarm palsu)", "edge");
  },

  async intrusi(fast) {
    log("Orang masuk lewat pintu", "red");
    await walk(DOOR_OUT, DOOR_IN, 1800);
    S.pir = 1; render();
    packet("espB", "raspi", C.mqtt, 600, "pir=1");
    await wait(350);
    S.dist = 24.5; render();
    await packet("espB", "raspi", C.mqtt, 600, "jarak 24 cm");
    setStatus("INTRUSI", 2);
    log("Fusion: skor 2 (pir + jarak) → INTRUSI", "red");
    packet("raspi", "espB", C.cmd, 450, "buzzer ON").then(() => { buzz(10000); log("Buzzer ESP32 B bunyi (+2–28 ms)", "red"); });
    await wait(120);
    snap();
    log("Webcam C270 memotret pintu (+6–27 ms)", "edge");
    await packet("raspi", "laptop", C.photo, 700, "foto");
    pod("ai")?.m.material.emissiveIntensity && tween(600, (t) => (pod("ai").m.material.emissiveIntensity = 0.25 + Math.sin(t * Math.PI) * 1.5));
    await wait(500);
    S.ai = "1 orang, conf 0,90";
    render();
    log(`AI YOLOv8n di ${pod("ai")?.node === "raspi" ? "Raspberry Pi (± 705 ms)" : "laptop (44–62 ms)"}: 1 orang, conf 0,90`, "near");
    const sent = await packet("raspi", "vps2", C.data, 1100, "event + foto");
    if (sent) {
      await packet("vps2", "phone", 0x229ed9, 900, "Telegram");
      log("Telegram menerima foto + hasil AI (± 1,1 s)", "cloud");
    } else {
      queue(3);
      log("Cloud tidak terjangkau: event dan foto ditahan di antrean lokal", "yellow");
    }
    await walk(DOOR_IN, INSIDE, 1500);
    await wait(fast ? 1500 : 3000);
    S.pir = 0; S.dist = 103.2; render();
    intruder.visible = false;
    await wait(fast ? 1500 : 3500);
    setStatus("NORMAL", 0);
    log("Masa tahan INTRUSI 30 s selesai → NORMAL (dipercepat)", "edge");
  },

  async suhu() {
    log("DHT22 ditiup napas hangat", "yellow");
    for (const t of [29.2, 29.8, 30.3, 30.8]) { S.temp = t; render(); await packet("espA", "raspi", C.mqtt, 500, `${fmt(t)} °C`); }
    S.envAlarm = true; render();
    log("Fusion: suhu 30,8 °C > TEMP_MAX 30 → alarm lingkungan", "red");
    await packet("raspi", "espB", C.cmd, 450, "warning");
    buzz(3000, "warning");
    packet("raspi", "vps2", C.data, 1000).then(() => packet("vps2", "phone", 0x229ed9, 800, "🌡️ Telegram"));
    log("Status keamanan tetap NORMAL (alarm lingkungan terpisah)", "edge");
    await wait(4500);
    for (const t of [30.1, 29.4, 28.6]) { S.temp = t; render(); await wait(700); }
    S.envAlarm = false; render();
    log("Suhu turun di bawah 30 °C (uji hardware: 3/3 alarm)", "edge");
  },

  async lwt() {
    log("Daya ESP32 B dicabut", "red");
    setDevice("espB", false);
    await wait(900);
    await packet("raspi", "laptop", C.cmd, 700, "Last Will: OFFLINE");
    log("Broker mengumumkan Last Will → dashboard: esp32-b OFFLINE (2–5 s)", "red");
    await wait(3500);
    setDevice("espB", true);
    await packet("espB", "raspi", C.mqtt, 700, "online 1");
    log("ESP32 B dicolok lagi → ONLINE", "edge");
  },

  async heal() {
    const f = pod("fusion");
    log("kubectl delete pod fusion", "cloud");
    await packet("vps1", "raspi", C.cloud, 900, "hapus pod");
    setPodLabel(f, "fusion (dihapus)", true);
    await tween(500, (t) => f.g.scale.setScalar(1 - t * 0.9));
    removePod(f);
    layout("raspi");
    log("ReplicaSet melihat pod kurang → buat pengganti", "cloud");
    await packet("vps1", "raspi", C.cloud, 900, "pod baru");
    const n = makePod("fusion", "raspi", f.version);
    n.g.scale.setScalar(0.1);
    await tween(500, (t) => n.g.scale.setScalar(0.1 + t * 0.9));
    log("Pod fusion baru Running dalam 3 detik (self-healing)", "edge");
  },

  async update() {
    const f = pod("fusion");
    const to = f.version === "v2" ? "v1" : "v2";
    log(to === "v2" ? "kubectl set image deploy/fusion fusion=guardedge:v2" : "kubectl rollout undo deploy/fusion", "cloud");
    await packet("vps1", "raspi", C.cloud, 900, to === "v2" ? "image v2" : "rollback");
    setPodLabel(f, `fusion ${f.version} (berhenti)`, true);
    await tween(600, (t) => f.g.scale.setScalar(1 - t * 0.9));
    log("maxSurge 0: pod lama berhenti dulu (hostNetwork + client ID MQTT sama)", "cloud");
    removePod(f);
    const n = makePod("fusion", "raspi", to);
    n.m.material.color.setHex(to === "v2" ? 0x00bcd4 : C.edge);
    n.g.scale.setScalar(0.1);
    await tween(600, (t) => n.g.scale.setScalar(0.1 + t * 0.9));
    log(`fusion ${to} berjalan, versi tampil di dashboard satpam`, "edge");
  },

  async failover() {
    log("Laptop dimatikan", "red");
    setNodeReady("laptop", false);
    setLink("vps1", "laptop", false);
    setLink("laptop", "vps2", false);
    setLink("raspi", "laptop", false);
    render();
    await wait(1500);
    log("t+40 s: node laptop-edge NotReady (dipercepat)", "red");
    packet("vps2", "phone", 0x229ed9, 900, "⚠️ laptop-edge DOWN");
    await wait(1500);
    log("t+70 s: tolerationSeconds 30 habis → pod AI dikeluarkan", "cloud");
    const ai = pod("ai", "laptop");
    await packet("vps1", "raspi", C.cloud, 900, "jadwalkan AI");
    if (ai) await movePod(ai, "raspi");
    log("t+77 s: AI siap di Raspberry Pi (inferensi ± 705 ms, tetap memverifikasi)", "edge");
    toast("Coba skenario Intrusi sekarang: AI berjalan di Raspberry Pi");
  },

  async restoreLaptop() {
    log("Laptop dinyalakan lagi", "edge");
    setNodeReady("laptop", true);
    ["vps1>laptop", "laptop>vps2", "raspi>laptop"].forEach((k) => setLink(...k.split(">"), true));
    render();
    await wait(800);
    const ai = pod("ai", "raspi");
    if (ai) {
      log("Failback manual: hapus pod AI → dijadwalkan ulang ke laptop (preferred affinity)", "cloud");
      await movePod(ai, "laptop");
    }
    log("Semua node Ready", "edge");
  },

  async autonomy() {
    log("Raspberry Pi diputus dari cloud (internet putus)", "red");
    setLink("raspi", "vps2", false);
    setLink("vps1", "raspi", false);
    await wait(800);
    log("Fusion: \"Cloud tidak terjangkau, data ditahan di antrean lokal\"", "yellow");
    queue(5);
    await wait(1600);
    packet("vps2", "phone", 0x229ed9, 900, "⚠️ raspi-edge DOWN");
    await SC.intrusi(true);
    log("Intrusi tetap ditangani lokal: buzzer +33 ms, AI +86 ms (uji H8)", "edge");
    await wait(1500);
    log("Koneksi tersambung kembali", "edge");
    setLink("raspi", "vps2", true);
    setLink("vps1", "raspi", true);
    const n = queued;
    for (let i = 0; i < 6; i++) { packet("raspi", "vps2", C.data, 800); await wait(180); }
    queue(-queued);
    log(`Backlog ${Math.max(n, 67)} baris terkirim dengan timestamp asli, foto "tertunda 1 menit"`, "cloud");
    await packet("vps2", "phone", 0x229ed9, 900, "✅ Ready + foto tertunda");
  },

  async reset() {
    intruder.visible = false;
    buzzLbl.visible = false;
    buzzEnd = 0;
    Object.assign(S, { status: "NORMAL", temp: 28.4, hum: 66.1, dist: 103.2, base: 103.2, sound: 712, pir: 0, score: 0, envAlarm: false, ai: null });
    Object.keys(nodes).forEach((k) => setNodeReady(k, true));
    Object.keys(links).forEach((k) => setLink(...k.split(">"), true));
    Object.keys(devices).forEach((k) => setDevice(k, true));
    queue(-queued);
    initPods();
    render();
  },
};

async function runScenario(name) {
  if (LIVE) setLive(false);
  if (name === "reset") { runId++; busy = false; await SC.reset(); log("Reset ke kondisi awal"); return; }
  if (name === "failover" && !nodes.laptop.ready) name = "restoreLaptop";
  if (busy) { runId++; await SC.reset(); }
  busy = true;
  const btn = document.querySelector(`[data-sc="${name}"]`);
  btn?.classList.add("running");
  try { await SC[name](); }
  catch (e) { if (e !== CANCEL) console.error(e); }
  finally { busy = false; btn?.classList.remove("running"); updateFailoverBtn(); }
}
function updateFailoverBtn() {
  const b = document.querySelector('[data-sc="failover"]');
  b.textContent = nodes.laptop.ready ? "Laptop mati" : "Nyalakan laptop";
}
document.querySelectorAll("[data-sc]").forEach((b) => b.addEventListener("click", () => runScenario(b.dataset.sc)));

// ───────────────────────── kamera ─────────────────────────
const VIEWS = {
  overview: [v3(1.5, 9, 17), v3(0.3, 2.0, 0.8)],
  edge: [v3(-2.2, 4.6, 12), v3(-2.6, 0.6, 4.2)],
  sensors: [v3(-2.6, 2.6, 9.6), v3(-4.0, 0.4, 5.4)],
  raspi: [v3(0.4, 2.8, 6.6), v3(-1.4, 0.6, 3.0)],
  door: [v3(2.2, 5.2, 13.8), v3(-2.2, 0.5, 4.6)],
  laptop: [v3(9.2, 3.2, 8.4), v3(6.3, 0.8, 4.0)],
  cloud: [v3(0.6, 8.4, 3.4), v3(0.4, 4.6, -6.2)],
  failover: [v3(2.6, 9.5, 15.5), v3(2.2, 0.8, 3.4)],
  wide: [v3(0.5, 10.5, 18.5), v3(0.3, 2.2, 0.6)],
};
function fly(view, ms = 1400) {
  const [p0v, t] = VIEWS[view];
  const p = t.clone().add(p0v.clone().sub(t).multiplyScalar(DIST)); // lebih jauh karena panel, dan lagi di layar HP tegak
  const p0 = camera.position.clone(), t0 = controls.target.clone();
  return tween(ms * speed, (k) => { const e = ease(k); camera.position.lerpVectors(p0, p, e); controls.target.lerpVectors(t0, t, e); });
}

// ───────────────────────── slide presentasi ─────────────────────────
const act = (label, sc) => ({ label, sc });
const SLIDES = [
  { t: "GuardEdge", v: "overview", h: `
    <p class="big">Pengaman ruang server berbasis edge computing</p>
    <p>Kubernetes 1.29 + KubeEdge 1.19 pada 4 node: Raspberry Pi, laptop, dan 2 VPS.</p>
    <table><tr><th>Kelompok 5</th><th>NRP</th></tr>
    <tr><td>Dika Dwiki Rama</td><td>2423600037</td></tr><tr><td>Novaldi Bilqi Akbar Santoso</td><td>2423600038</td></tr>
    <tr><td>Farhan Fawwaz Saputra</td><td>2423600048</td></tr><tr><td>Aiko Devy Ratnasari</td><td>2423600059</td></tr></table>
    <p class="note">Dosen pengampu: Febby Ronaldo, S.Tr.T., M.Tr.Kom. Geser layar untuk memutar, scroll untuk zoom. Tombol → untuk lanjut.</p>` },
  { t: "Masalahnya", v: "edge", h: `
    <p>Ruang server berisi perangkat mahal, tetapi tidak dijaga orang 24 jam.</p>
    <ul><li><b>Penyusup</b> bisa masuk diam-diam.</li><li><b>Suhu dan kelembapan</b> berlebih merusak server.</li>
    <li>Reaksi harus <b>dalam milidetik</b> dan tetap jalan saat <b>internet putus</b>.</li></ul>
    <p>Karena itu keputusan diambil <b>di dekat sensor (edge)</b>, bukan di cloud.</p>` },
  { t: "Arsitektur tiga lapis", v: "wide", h: `
    <ul><li><span class="tag edge">DEVICE EDGE</span> Raspberry Pi di ruang server: broker MQTT, fusion, kamera.</li>
    <li><span class="tag near">NEAR EDGE</span> Laptop pos satpam: AI deteksi orang + dashboard alarm.</li>
    <li><span class="tag cloud">CLOUD</span> VPS 1 pusat kendali (control plane + CloudCore), VPS 2 data (InfluxDB, Grafana, Telegram).</li></ul>
    <p>Semua node terhubung lewat <b>Tailscale</b> (garis putus-putus). Semua komponen berjalan sebagai <b>pod</b> yang diatur dari pusat.</p>` },
  { t: "Sensor dan ESP32", v: "sensors", h: `
    <ul><li><b>ESP32 A</b>: DHT22 (suhu, kelembapan) + sensor suara.</li>
    <li><b>ESP32 B</b>: PIR (gerak) + HC-SR04 (jarak, berkas biru) + buzzer.</li>
    <li>Data dikirim tiap 5 detik lewat <b>MQTT</b> ke broker di Raspberry Pi (port 1884, login + ACL).</li>
    <li><b>Last Will</b>: kalau ESP32 mati mendadak, broker mengumumkan OFFLINE.</li></ul>`,
    a: [act("ESP32 B mati", "lwt")] },
  { t: "Fusion: skor ancaman", v: "raspi", h: `
    <table><tr><th>Pemicu dalam 5 detik</th><th>Skor</th></tr>
    <tr><td>PIR mendeteksi gerak</td><td>+1</td></tr><tr><td>Jarak berubah &gt; 30 cm dari baseline</td><td>+1</td></tr>
    <tr><td>Suara peak ≥ 2500 dan rata-rata ≥ 400</td><td>+1</td></tr></table>
    <p><b>Skor 1 = WASPADA</b> (dicatat, buzzer diam). <b>Skor ≥ 2 = INTRUSI</b>. Satu sensor bisa salah, dua sensor yang setuju jauh lebih meyakinkan.</p>`,
    a: [act("Coba: PIR saja", "waspada")], auto: "waspada" },
  { t: "Alur intrusi", v: "door", h: `
    <ol style="padding-left:18px;margin:0 0 10px"><li>PIR + HC-SR04 terpicu → fusion: <b>INTRUSI</b>.</li>
    <li>Buzzer ESP32 B bunyi <b>+2–28 ms</b>.</li><li>Webcam memotret <b>+6–27 ms</b>.</li>
    <li>AI di laptop: <b>1 orang</b>, conf 0,88–0,90, <b>+65–107 ms</b>.</li><li>Telegram menerima foto ± 1,1 s.</li></ol>
    <p class="note">Angka dari uji hardware H5 (5 dari 5 intrusi terdeteksi). Langkah 1–4 tidak butuh internet.</p>`,
    a: [act("Putar ulang intrusi", "intrusi")], auto: "intrusi" },
  { t: "Verifikasi AI di near edge", v: "laptop", h: `
    <ul><li>Model <b>YOLOv8n</b> (ONNX Runtime) di laptop: inferensi <b>44–62 ms</b>.</li>
    <li>Laptop dipilih karena CPU lebih kuat; Raspi sudah sibuk dengan broker, fusion, dan kamera.</li>
    <li>Dashboard satpam (layar laptop) berubah merah dan menampilkan foto + hasil AI.</li>
    <li>Kalau laptop mati, AI <b>pindah otomatis</b> ke Raspberry Pi.</li></ul>` },
  { t: "Cloud: kendali dan data", v: "cloud", h: `
    <ul><li><b>VPS 1</b>: control plane Kubernetes + KubeEdge CloudCore. Semua pod edge dikendalikan dari sini.</li>
    <li><b>VPS 2</b>: InfluxDB (riwayat sensor), Grafana (grafik), notifier Telegram.</li>
    <li>Cloud <b>tidak</b> mengambil keputusan keamanan. Cloud menyimpan, memantau, dan mengatur.</li></ul>` },
  { t: "Orkestrasi", v: "raspi", h: `
    <ul><li><b>Self-healing</b>: pod fusion dihapus → pod baru Running dalam 3 detik.</li>
    <li><b>Rolling update / rollback</b>: fusion v1 → v2 lalu kembali, maxSurge 0.</li>
    <li><b>Liveness probe</b>, <b>ConfigMap/Secret</b>, <b>resource limit</b>, <b>DaemonSet</b> monitor, dan satu image untuk arm64 + amd64.</li></ul>`,
    a: [act("Self-healing", "heal"), act("Rolling update", "update")] },
  { t: "Failover: laptop mati", v: "failover", h: `
    <p>Pod AI memakai <b>tolerationSeconds: 30</b> (default Kubernetes 5 menit).</p>
    <table><tr><th>Waktu</th><th>Kejadian</th></tr><tr><td>t+40 s</td><td>laptop-edge NotReady, Telegram DOWN</td></tr>
    <tr><td>t+70 s</td><td>pod AI dikeluarkan</td></tr><tr><td>t+77 s</td><td>AI siap di Raspberry Pi (± 705 ms)</td></tr></table>
    <p class="note">Animasi dipercepat. Klik lagi untuk menyalakan laptop dan failback.</p>`,
    a: [act("Laptop mati / nyalakan", "failover"), act("Intrusi saat failover", "intrusi")], auto: "failover" },
  { t: "Edge autonomy", v: "wide", h: `
    <p>Raspberry Pi diputus dari cloud. Hasil uji H8 dengan hardware asli:</p>
    <ul><li>Buzzer <b>+33 ms</b>, AI mengenali orang <b>+86 ms</b>, semuanya tanpa cloud.</li>
    <li>Data ditahan di antrean SQLite, lalu <b>67 baris</b> terkirim setelah tersambung, tanpa ada yang hilang.</li>
    <li>Telegram menerima foto dengan keterangan "tertunda 1 menit".</li></ul>`,
    a: [act("Putar: internet putus", "autonomy")], auto: "autonomy" },
  { t: "Hasil uji hardware", v: "overview", h: `
    <table><tr><th>Uji</th><th>Hasil</th></tr>
    <tr><td>H4 PIR saja</td><td>5/5 WASPADA, 0 alarm palsu</td></tr>
    <tr><td>H5 Intrusi</td><td>5/5, buzzer 2–28 ms, AI conf 0,88–0,90</td></tr>
    <tr><td>H6 Alarm suhu</td><td>3/3 pada 30,5–30,8 °C</td></tr>
    <tr><td>H7 Last Will</td><td>OFFLINE terdeteksi 2–5 s</td></tr>
    <tr><td>H7 Buzzer</td><td>mati sendiri 9,997 s walau broker mati</td></tr>
    <tr><td>H8 Autonomy</td><td>intrusi ditangani tanpa cloud, 67 baris menyusul</td></tr>
    <tr><td>Failover AI</td><td>77 s ke Raspberry Pi</td></tr></table>` },
  { t: "Kesimpulan", v: "wide", h: `
    <ul><li>Keputusan keamanan dibuat <b>di edge</b> dalam hitungan milidetik.</li>
    <li>Sistem <b>tetap aman saat internet putus</b>; data menyusul tanpa hilang.</li>
    <li>Kubernetes + KubeEdge membuat 11 workload di 4 node bisa diatur, dipulihkan, dan diperbarui dari satu tempat.</li>
    <li>Keterbatasan: uji di kamar dengan 5 percobaan, margin ambang suara sempit, AI belum bisa membedakan orang asli dan foto.</li></ul>` },
  { t: "Mode LIVE", v: "edge", h: `
    <p>Model 3D sekarang mengikuti <b>sistem asli</b>: status fusion, sensor, perangkat, buzzer, hasil AI, dan posisi pod dibaca dari InfluxDB dan Kubernetes tiap 2 detik.</p>
    <p>Silakan lambaikan tangan di depan PIR, tutup HC-SR04, atau matikan laptop, lalu lihat modelnya bereaksi.</p>`,
    a: [act("Nyalakan LIVE", "live")] },
];
let slide = 0;
function showSlide(i) {
  slide = Math.max(0, Math.min(SLIDES.length - 1, i));
  const s = SLIDES[slide];
  $("#slide-no").textContent = `${slide + 1} / ${SLIDES.length}`;
  $("#slide-title").textContent = s.t;
  $("#slide-body").innerHTML = s.h;
  const actions = $("#slide-actions");
  actions.innerHTML = "";
  (s.a || []).forEach(({ label: l, sc }) => {
    const b = document.createElement("button");
    b.textContent = l;
    b.onclick = () => (sc === "live" ? setLive(true) : runScenario(sc));
    actions.appendChild(b);
  });
  fly(s.v);
  const idx = slide;
  if (s.auto && !LIVE) after(1500 * speed, () => slide === idx && runScenario(s.auto === "failover" && !nodes.laptop.ready ? "restoreLaptop" : s.auto));
  try { localStorage.setItem("ge-slide", slide); } catch { /* abaikan */ }
}
$("#prev").onclick = () => showSlide(slide - 1);
// HP: panel sebagai lembar bawah yang bisa dibuka/tutup, geser kiri/kanan untuk pindah slide
const panel = $("#panel");
$("#sheet-toggle").onclick = () => { panel.classList.toggle("open"); requestAnimationFrame(() => { fit(); fly(SLIDES[slide].v, 500); }); };
let touchX = null;
panel.addEventListener("touchstart", (e) => (touchX = e.touches[0].clientX), { passive: true });
panel.addEventListener("touchend", (e) => {
  if (touchX == null) return;
  const dx = e.changedTouches[0].clientX - touchX;
  touchX = null;
  if (Math.abs(dx) > 60) showSlide(slide + (dx < 0 ? 1 : -1));
}, { passive: true });
$("#next").onclick = () => showSlide(slide + 1);
addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT") return;
  if (e.key === "ArrowRight" || e.key === "PageDown") showSlide(slide + 1);
  else if (e.key === "ArrowLeft" || e.key === "PageUp") showSlide(slide - 1);
  else if (e.key === "f" || e.key === "F") toggleFull();
  else if (e.key === "l" || e.key === "L") togglePodLabels();
  else if (e.key === "s" || e.key === "S") setSlow(speed === 1);
});
function toggleFull() { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); }
function togglePodLabels() { document.body.classList.toggle("hide-pods"); }
$("#full-btn").onclick = toggleFull;

// ───────────────────────── slow motion ─────────────────────────
function setSlow(on) {
  speed = on ? +$("#slow-rate").value : 1;
  $("#slow-btn").classList.toggle("on", on);
  const p = $("#slow-pill");
  p.textContent = `SLOW ${String(speed).replace(".", ",")}×`;
  p.classList.toggle("hidden", !on);
  log(on ? `Slow motion ${String(speed).replace(".", ",")}× aktif` : "Slow motion mati, kecepatan normal", "cloud");
}
$("#slow-btn").onclick = () => setSlow(speed === 1);
$("#slow-rate").onchange = () => setSlow(true);
$("#labels-btn").onclick = togglePodLabels;

// ───────────────────────── mode LIVE ─────────────────────────
let liveTimer = null, prev = {};
function setLive(on) {
  LIVE = on;
  $("#live-btn").classList.toggle("on", on);
  const mp = $("#mode-pill");
  mp.textContent = on ? "LIVE" : "SIMULASI";
  mp.classList.toggle("live", on);
  clearInterval(liveTimer);
  if (on) {
    runId++; busy = false;
    SC.reset();
    prev = {};
    log("Mode LIVE: membaca sistem asli tiap 2 detik", "cloud");
    poll();
    liveTimer = setInterval(poll, 2000);
  } else {
    log("Mode SIMULASI");
    SC.reset();
  }
}
$("#live-btn").onclick = () => setLive(!LIVE);

const NODE_KEY = { "raspi-edge": "raspi", "laptop-edge": "laptop", "vps1-cp": "vps1", "vps2-cloud": "vps2" };
async function poll() {
  let d;
  try {
    const r = await fetch("api/live", { cache: "no-store" });
    d = await r.json();
  } catch {
    toast("Server LIVE tidak terjangkau");
    return;
  }
  if (!LIVE) return;
  if (d.errors?.length) toast("Sebagian data LIVE gagal: " + d.errors.join(", "), 1900);
  const st = d.status || {}, env = d.env || {}, mo = d.motion || {};
  if (env.temperature != null) S.temp = env.temperature;
  if (env.humidity != null) S.hum = env.humidity;
  if (env.sound_peak != null) S.sound = env.sound_peak;
  if (mo.distance_cm != null) S.dist = mo.distance_cm;
  if (mo.baseline_cm != null) S.base = mo.baseline_cm;
  S.pir = mo.pir ? 1 : 0;
  S.envAlarm = !!st.env_alarm;
  if (d.verify?.event_id) S.ai = d.verify.person ? `${d.verify.count} orang, conf ${fmt(d.verify.confidence, 2)}` : "tidak ada orang";
  const status = typeof st.status === "string" ? st.status : "NORMAL";
  if (status !== prev.status) {
    if (status !== "NORMAL") log(`LIVE: ${status} (skor ${st.score ?? "?"})`, status === "INTRUSI" ? "red" : "yellow");
    else if (prev.status) log("LIVE: kembali NORMAL", "edge");
  }
  setStatus(status, st.score ?? 0);
  // paket mengikuti data baru
  if (env._time && env._time !== prev.env) packet("espA", "raspi", C.mqtt, 800);
  if (mo._time && mo._time !== prev.motion) packet("espB", "raspi", C.mqtt, 800);
  if (st._time && st._time !== prev.st && links["raspi>vps2"].ok) packet("raspi", "vps2", C.data, 1200);
  // buzzer & event intrusi
  if (d.buzzer?.on && prev.buzz !== undefined && d.buzzer._time !== prev.buzz) { buzz(d.buzzer.pattern === "warning" ? 3000 : 10000, d.buzzer.pattern); log(`LIVE: buzzer ON (${d.buzzer.pattern || "alarm"})`, "red"); }
  if (d.intrusion?.event_id && d.intrusion.event_id !== prev.event && prev.event !== undefined) {
    snap();
    packet("raspi", "laptop", C.photo, 700, "foto");
    log(`LIVE: event ${d.intrusion.event_id} (${d.intrusion.reasons})`, "red");
  }
  if (d.verify?.event_id && d.verify.event_id !== prev.verify && prev.verify !== undefined) {
    log(`LIVE: AI ${S.ai}, ${fmt(d.verify.latency_ms, 0)} ms di ${d.verify.node}`, "near");
    packet("vps2", "phone", 0x229ed9, 900, "Telegram");
  }
  // perangkat
  Object.entries(d.devices || {}).forEach(([k, on]) => {
    const key = k === "esp32-a" ? "espA" : k === "esp32-b" ? "espB" : null;
    if (key && devices[key].online !== !!on) { setDevice(key, !!on); log(`LIVE: ${k} ${on ? "ONLINE" : "OFFLINE (Last Will)"}`, on ? "edge" : "red"); }
  });
  // node & pod dari Kubernetes
  Object.entries(d.nodes || {}).forEach(([name, ready]) => {
    const key = NODE_KEY[name];
    if (key && nodes[key].ready !== ready) {
      setNodeReady(key, ready);
      log(`LIVE: node ${name} ${ready ? "Ready" : "NotReady"}`, ready ? "edge" : "red");
      if (key === "raspi") { setLink("raspi", "vps2", ready); setLink("vps1", "raspi", ready); }
      if (key === "laptop") ["vps1>laptop", "laptop>vps2"].forEach((k) => setLink(...k.split(">"), ready));
    }
  });
  if (d.pods) syncPods(d.pods);
  const h = d.health || {};
  [["raspi-edge", "raspi"], ["laptop-edge", "laptop"]].forEach(([name, key]) => {
    const x = h[name];
    const n = nodes[key];
    if (x && n.ready) n.lbl.element.innerHTML = `<span class="dot"></span>${n.title}<small>${n.sub} · CPU ${fmt(x.cpu_temp, 0)} °C · RAM ${fmt(x.mem_used_pct, 0)} %</small>`;
  });
  render();
  prev = { status, env: env._time, motion: mo._time, st: st._time, buzz: d.buzzer?._time ?? null, event: d.intrusion?.event_id ?? null, verify: d.verify?.event_id ?? null };
}
function syncPods(live) {
  const want = live.filter((p) => !p.deleting && NODE_KEY[p.node]).map((p) => ({ ...p, key: NODE_KEY[p.node] }));
  // pindahkan pod yang berganti node (failover), versi fusion dari tag image
  want.forEach((w) => {
    if (pods.some((p) => p.app === w.app && p.node === w.key)) return;
    const cand = pods.find((p) => p.app === w.app && !want.some((x) => x.app === p.app && x.key === p.node));
    if (cand) { movePod(cand, w.key); log(`LIVE: pod ${w.app} sekarang di ${w.node}`, "cloud"); }
    else makePod(w.app, w.key);
  });
  pods.filter((p) => ["vps1"].indexOf(p.node) < 0).forEach((p) => {
    const w = want.find((x) => x.app === p.app && x.key === p.node);
    if (!w) return;
    p.m.material.opacity = w.ready ? 1 : 0.4;
    p.m.material.transparent = !w.ready;
    if (p.app === "fusion" && w.image && p.version !== w.image) { p.version = w.image; setPodLabel(p, "fusion " + w.image); }
  });
}

// ───────────────────────── loop ─────────────────────────
let lastReal = performance.now();
function loop(now) {
  requestAnimationFrame(loop);
  simNow += Math.min(100, now - lastReal) * speed; // dibatasi agar tab yang tertunda tidak melompat
  lastReal = now;
  for (const t of [...timers]) if (t.at <= simNow) { timers.delete(t); t.fn(); }
  for (const tw of tweens) {
    const t = Math.min(1, (simNow - tw.t0) / tw.dur);
    tw.fn(t);
    if (t >= 1) { tweens.delete(tw); tw.res(); }
  }
  const s = simNow / 1000;
  phone.position.y = 4.5 + Math.sin(s * 1.4) * 0.06;
  pirCone.material.opacity = S.pir ? 0.22 + Math.sin(s * 10) * 0.08 : 0.06;
  controls.update();
  renderer.render(scene, camera);
  labels.render(scene, camera);
}
render();
let startSlide = 0;
try { startSlide = +localStorage.getItem("ge-slide") || 0; } catch { /* abaikan */ }
showSlide(startSlide);
requestAnimationFrame(loop);
log("Simulasi berjalan. Pilih skenario atau lanjutkan slide (→)", "edge");
