#!/bin/bash
# 確定要保留：取消自動撤銷，裝成開機自動載入的 service。
# 用法：先 sudo bash apply.sh，3 分鐘內測完，再 sudo bash keep.sh
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "請用 sudo bash keep.sh"; exit 1; }

# 防呆 1：自動撤銷已經觸發（或沒跑過 apply.sh）就停下，
# 不然會把「沒測過、沒在生效」的規則裝成開機自動載入。
if ! systemctl is-active --quiet fridge-fw-rollback.timer; then
    echo "自動撤銷計時器沒在跑：可能 3 分鐘已過、規則已撤銷，或還沒跑 apply.sh。"
    echo "請重跑 sudo bash apply.sh，3 分鐘內測完再執行 keep.sh。"
    exit 1
fi
if ! nft list table inet fridge >/dev/null 2>&1; then
    echo "現在沒有 inet fridge 這張表，規則沒在生效。請重跑 sudo bash apply.sh。"
    exit 1
fi

# 防呆 2：一定要用新開的 SSH 連線測過（已連著的連線會被 established 放行，不算數）。
read -r -p "已經用『新開的』SSH 連線確認登得進來，網站 8443 也正常？(y/N) " ok
case "$ok" in
    y|Y) ;;
    *) echo "沒確認，不保留。3 分鐘到會自動撤銷。"; exit 1 ;;
esac

nft -c -f fridge.nft
systemctl stop fridge-fw-rollback.timer
install -D -m 644 fridge.nft /etc/nftables.d/fridge.nft
install -m 644 fridge-firewall.service /etc/systemd/system/fridge-firewall.service
systemctl daemon-reload
systemctl enable --now fridge-firewall.service

nft list table inet fridge >/dev/null && echo "防火牆已保留，開機會自動載入（fridge-firewall.service）"
