#!/usr/bin/env bash
# Persiapan node edge GuardEdge (Raspi / laptop): aktifkan CRI containerd, CNI plugins, keadm v1.19.0.
# Jalankan sebagai root: sudo bash edge-prep.sh
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
ARCH=$(dpkg --print-architecture)   # amd64 / arm64

# 1. Aktifkan plugin CRI pada containerd bawaan Docker
[ -f /etc/containerd/config.toml.bak-guardedge ] || cp /etc/containerd/config.toml /etc/containerd/config.toml.bak-guardedge
sed -i 's/^disabled_plugins = \["cri"\]/#disabled_plugins = ["cri"]  # diaktifkan untuk KubeEdge/' /etc/containerd/config.toml
systemctl restart containerd

# 2. Kernel module + sysctl untuk networking pod
modprobe br_netfilter
cat > /etc/sysctl.d/90-guardedge.conf <<EOF
net.ipv4.ip_forward = 1
net.bridge.bridge-nf-call-iptables = 1
EOF
sysctl --system >/dev/null

# 3. CNI plugins (loopback, bridge, host-local)
apt-get update -qq
apt-get install -y -qq containernetworking-plugins >/dev/null
mkdir -p /opt/cni/bin
cp -a /usr/lib/cni/. /opt/cni/bin/

# 4. keadm v1.19.0
cd /tmp
curl -fsSL --retry 3 -o keadm.tgz "https://github.com/kubeedge/kubeedge/releases/download/v1.19.0/keadm-v1.19.0-linux-${ARCH}.tar.gz"
tar xzf keadm.tgz
install -m 0755 "keadm-v1.19.0-linux-${ARCH}/keadm/keadm" /usr/local/bin/keadm

echo "== arch: $ARCH"
containerd --version
ctr plugins ls | grep -E 'io.containerd.grpc.v1\s+cri|cri\s' || true
ls /opt/cni/bin | tr '\n' ' '; echo
keadm version
