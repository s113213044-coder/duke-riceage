#!/bin/bash
# 冰箱資料庫備份：安全複製 → 檢查 → tar 壓縮 → 只留最新 7 份 → 有掛 NFS 就再抄一份
# 用法：fridge-backup.sh（平常由 fridge-backup.timer 每天 03:30 執行）
set -euo pipefail
umask 077

DB=${FRIDGE_DB:-$HOME/barcode-demo/demo.sqlite3}
DIR=${FRIDGE_BACKUP_DIR:-$HOME/fridge-backups}
NFS=${FRIDGE_NFS_DIR:-/mnt/fridge-nfs}
KEEP=${FRIDGE_KEEP:-7}

prune() {   # 只留最新 $KEEP 份
    find "$1" -maxdepth 1 -name 'fridge-*.tar.gz' | sort -r | tail -n +$((KEEP + 1)) | xargs -r rm --
}

mkdir -p "$DIR"
work=$(mktemp -d "$DIR/.work.XXXXXX")
trap 'rm -rf "$work"' EXIT

# 網站執行中直接 cp 可能抄到寫一半的檔案，所以用 SQLite 的 backup 功能
python3 - "$DB" "$work/demo.sqlite3" <<'PY'
import sqlite3, sys
src = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
src.backup(dst)
dst.execute("PRAGMA journal_mode=DELETE")
result = dst.execute("PRAGMA integrity_check").fetchone()[0]
dst.close(); src.close()
if result != "ok":
    sys.exit(f"備份檢查失敗：{result}")
PY

name="fridge-$(date +%Y%m%d-%H%M%S).tar.gz"
tar -czf "$work/$name" -C "$work" demo.sqlite3
tar -tzf "$work/$name" >/dev/null
mv "$work/$name" "$DIR/$name"
prune "$DIR"
echo "本機備份完成：$DIR/$name"

# NFS 沒開也不算失敗，本機那份已經在了
# 先碰一下資料夾讓 systemd 自動掛載，再確認掛上的真的是 NFS（不是空資料夾）
# 剛開機時 SSH 通道可能還在連，所以最多試 4 次
nfs_ready() {
    timeout 40 stat "$NFS/." >/dev/null 2>&1 || true
    timeout 10 findmnt -rn -t nfs,nfs4 -M "$NFS" >/dev/null
}
ready=no
for try in 1 2 3 4; do
    if nfs_ready; then ready=yes; break; fi
    [ -d "$NFS" ] && [ "$try" -lt 4 ] || break
    sleep "${FRIDGE_NFS_WAIT:-15}"
done
if [ "$ready" = yes ]; then
    if timeout 60 cp "$DIR/$name" "$NFS/.$name.part" && timeout 10 mv "$NFS/.$name.part" "$NFS/$name"; then
        prune "$NFS" || echo "警告：NFS 舊備份清理失敗" >&2
        echo "NFS 備份完成：$NFS/$name"
    else
        echo "警告：NFS 寫入失敗，只有本機備份" >&2
    fi
else
    echo "NFS 沒有掛載，只做本機備份"
fi
