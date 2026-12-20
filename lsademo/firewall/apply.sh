#!/bin/bash
# 試套防火牆：先排 3 分鐘後自動撤銷，SSH 被鎖也會自己恢復。
# 用法：sudo bash apply.sh
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "請用 sudo bash apply.sh"; exit 1; }

nft -c -f fridge.nft
echo "語法檢查 OK"

# 清掉上次的撤銷計時器（如果有）
systemctl stop fridge-fw-rollback.timer fridge-fw-rollback.service 2>/dev/null || true
systemctl reset-failed fridge-fw-rollback.timer fridge-fw-rollback.service 2>/dev/null || true

systemd-run --quiet --unit=fridge-fw-rollback --on-active=180 /usr/sbin/nft delete table inet fridge
nft -f fridge.nft

echo "已套用。3 分鐘後會自動撤銷。"
echo "請用『新開的』SSH 連線測試（已連著的不算），網站 8443 也打開看看。"
echo "都正常後，3 分鐘內執行：sudo bash keep.sh"
