#!/usr/bin/env bash
# Simulasi internet/cloud putus untuk node edge: blok CloudCore (VPS1) dan layanan data (VPS2).
# SSH & API server tetap dibuka agar pengujian bisa diamati. Usage (root): cloud-cut.sh on|off
set -u
RULES=(
  "OUTPUT -d 100.64.253.13 -p tcp --dport 10000:10004 -j DROP"
  "OUTPUT -d 100.88.137.43 -p tcp -m multiport --dports 30030,30086,30800 -j DROP"
)
for r in "${RULES[@]}"; do
  if [ "$1" = on ]; then
    iptables -C $r 2>/dev/null || iptables -I $r
  else
    while iptables -C $r 2>/dev/null; do iptables -D $r; done
  fi
done
iptables -S OUTPUT | grep -E '100\.(64\.253\.13|88\.137\.43)' || echo "(tidak ada blokir ke cloud)"
