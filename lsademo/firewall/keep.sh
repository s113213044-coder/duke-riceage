#!/bin/bash
# 確定要保留：取消自動撤銷，裝成開機自動載入的 service。
# 用法：sudo bash keep.sh
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "請用 sudo bash keep.sh"; exit 1; }

systemctl stop fridge-fw-rollback.timer 2>/dev/null || true
install -D -m 644 fridge.nft /etc/nftables.d/fridge.nft
install -m 644 fridge-firewall.service /etc/systemd/system/fridge-firewall.service
systemctl daemon-reload
systemctl enable --now fridge-firewall.service

nft list table inet fridge >/dev/null && echo "防火牆已保留，開機會自動載入（fridge-firewall.service）"
