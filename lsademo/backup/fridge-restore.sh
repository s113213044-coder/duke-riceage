#!/bin/bash
# 從備份還原冰箱資料庫。
# 用法：fridge-restore.sh            列出備份
#       fridge-restore.sh 備份檔     檢查後還原（會先問，也會先留一份現在的資料）
set -euo pipefail
umask 077

LIVE=$HOME/barcode-demo/demo.sqlite3
DB=${FRIDGE_DB:-$LIVE}
DIR=${FRIDGE_BACKUP_DIR:-$HOME/fridge-backups}

if [ $# -eq 0 ]; then
    ls -lh "$DIR"/fridge-*.tar.gz
    echo "還原：$0 備份檔"
    exit 0
fi

work=$(mktemp -d "$(dirname "$DB")/.restore.XXXXXX")
trap 'rm -rf "$work"' EXIT
tar -xzf "$1" -C "$work" demo.sqlite3
check='import sqlite3,sys; r=sqlite3.connect(sys.argv[1]).execute("PRAGMA integrity_check").fetchone()[0]; print("備份檔檢查："+r); sys.exit(r!="ok")'
python3 -c "$check" "$work/demo.sqlite3"

read -r -p "會用 $(basename "$1") 蓋掉現在的資料，確定？(y/N) " ok
[[ $ok == [yY] ]] || { echo "取消，沒有改任何東西。"; exit 1; }

services=()
if [ "$DB" = "$LIVE" ]; then
    services=(fridge-inventory.service fridge-lights.service)
    systemctl --user stop "${services[@]}"
    trap 'systemctl --user start "${services[@]}"; rm -rf "$work"' EXIT
fi

before="$DIR/before-restore-$(date +%Y%m%d-%H%M%S).sqlite3"
python3 -c 'import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()' "$DB" "$before"
rm -f "$DB-wal" "$DB-shm"
mv "$work/demo.sqlite3" "$DB"
echo "還原完成。還原前的資料留在：$before"
