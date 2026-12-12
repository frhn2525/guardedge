#!/usr/bin/env bash
# Setelah keadm join: CNI bridge lokal + aktifkan edgeStream (kubectl logs/exec).
# Usage (root): edge-post.sh <pod-subnet>   contoh: edge-post.sh 10.250.1.0/24
set -euo pipefail
SUBNET="$1"
CLOUD_STREAM="100.64.253.13:10004"

mkdir -p /etc/cni/net.d
cat > /etc/cni/net.d/10-guardedge.conflist <<EOF
{
  "cniVersion": "1.0.0",
  "name": "guardedge",
  "plugins": [
    {
      "type": "bridge",
      "bridge": "ge0",
      "isGateway": true,
      "ipMasq": true,
      "hairpinMode": true,
      "ipam": {
        "type": "host-local",
        "ranges": [[{ "subnet": "$SUBNET" }]],
        "routes": [{ "dst": "0.0.0.0/0" }]
      }
    },
    { "type": "portmap", "capabilities": { "portMappings": true } },
    { "type": "loopback" }
  ]
}
EOF

CFG=/etc/kubeedge/config/edgecore.yaml
[ -f "$CFG.bak-guardedge" ] || cp "$CFG" "$CFG.bak-guardedge"
# Ubah hanya 'enable' dan 'server' di dalam blok edgeStream
sed -i "/^  edgeStream:/,/^  [a-zA-Z]/{s/^    enable: false/    enable: true/; s/^    server: .*/    server: $CLOUD_STREAM/}" "$CFG"

systemctl restart containerd
systemctl restart edgecore
sed -n '/^  edgeStream:/,/^  [a-zA-Z]/p' "$CFG" | grep -E 'enable|server'
