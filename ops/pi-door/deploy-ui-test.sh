#!/usr/bin/env bash
set -Eeuo pipefail
src=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
appdir="$HOME/barcode-demo"
[[ "$(id -un)" == pi && -f "$appdir/door.py" && -x "$appdir/.venv/bin/python" ]]
[[ "$(systemctl --user show fridge-inventory.service -p WorkingDirectory --value)" == "$appdir" ]]
systemctl is-active --quiet fridge-door.service
backup=$(mktemp -d "$HOME/fridge-door-ui-backup.XXXXXX")
paths=(door.py templates/door.html static/door.js static/door-home.js templates/mobile.html static/mobile.js)
for path in "${paths[@]}"; do
    if [[ -f "$appdir/$path" ]]; then
        mkdir -p "$backup/$(dirname "$path")"
        cp -p "$appdir/$path" "$backup/$path"
    fi
done
rollback() {
    for path in "${paths[@]}"; do
        if [[ -f "$backup/$path" ]]; then cp -p "$backup/$path" "$appdir/$path"
        else rm -f -- "$appdir/$path"; fi
    done
    systemctl --user restart fridge-inventory.service || true
    echo "UI update reverted. Backup: $backup" >&2
}
trap rollback ERR
for path in door.py templates/door.html static/door.js static/door-home.js; do
    install -m 644 "$src/$path" "$appdir/$path"
done
python3 "$src/ops/pi-door/patch-home.py" "$appdir/templates/mobile.html" "$appdir/static/mobile.js"
"$appdir/.venv/bin/python" -m py_compile "$appdir/door.py"
systemctl --user restart fridge-inventory.service
ok=0
for _ in {1..15}; do
    if curl -fsS --max-time 2 http://127.0.0.1:5088/api/health >/dev/null &&
       curl -fsS --max-time 2 http://127.0.0.1:5088/ | grep 'qr-door-controls' >/dev/null &&
       curl -fsS --max-time 2 http://127.0.0.1:5088/api/door/grant | grep 'false' >/dev/null; then ok=1; break; fi
    sleep 1
done
[[ "$ok" == 1 ]]
systemctl --user is-active fridge-inventory.service fridge-lights.service
systemctl is-active fridge-door.service
printf 'UI test installed. Backup: %s\n' "$backup"
