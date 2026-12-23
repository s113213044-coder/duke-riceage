#!/usr/bin/env bash
set -Eeuo pipefail
src=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
appdir="$HOME/barcode-demo"
[[ "$(id -un)" == pi && -f "$appdir/app.py" && -x "$appdir/.venv/bin/python" ]] || {
  echo "Please run as pi on the existing barcode-demo deployment."; exit 1; }
[[ "$(systemctl --user show fridge-inventory.service -p WorkingDirectory --value)" == "$appdir" ]] || {
  echo "Unexpected service directory; stopped."; exit 1; }
backup=$(mktemp -d "$HOME/fridge-door-backup.XXXXXX")
cp -p "$appdir/app.py" "$backup/"
changed=0
rollback() {
  if [[ "$changed" == 1 ]]; then
    cp -p "$backup/app.py" "$appdir/app.py"
    systemctl --user restart fridge-inventory.service || true
    sudo systemctl disable --now fridge-door.service || true
  fi
  echo "Deployment stopped; backup: $backup" >&2
}
trap rollback ERR
for path in door.py templates/door.html static/door.js; do
  if [[ -e "$appdir/$path" ]]; then
    mkdir -p "$backup/$(dirname "$path")"; cp -p "$appdir/$path" "$backup/$path"
  fi
done
install -d -m 700 "$HOME/.config/fridge-door"
if [[ ! -f "$HOME/.config/fridge-door/token" ]]; then
  (umask 077; python3 -c 'import secrets; print(secrets.token_hex(32))' > "$HOME/.config/fridge-door/token")
fi
chmod 600 "$HOME/.config/fridge-door/token"
install -m 644 "$src/door.py" "$appdir/door.py"
install -m 644 "$src/templates/door.html" "$appdir/templates/door.html"
install -m 644 "$src/static/door.js" "$appdir/static/door.js"
changed=1
python3 - "$appdir/app.py" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
text=p.read_text(encoding='utf-8')
for anchor,new in [('from admin import admin','from door import door'),('    app.register_blueprint(admin)','    app.register_blueprint(door)')]:
    if new not in text:
        if text.count(anchor) != 1:
            raise SystemExit('Unexpected app.py structure; no patch written')
        text=text.replace(anchor,anchor+'\n'+new,1)
compile(text,str(p),'exec')
p.write_text(text,encoding='utf-8')
PY
"$appdir/.venv/bin/python" -m py_compile "$appdir/door.py" "$appdir/app.py"
sudo install -d /usr/local/lib/fridge-door
sudo install -m 755 "$src/ops/pi-door/fridge-door.py" /usr/local/lib/fridge-door/fridge-door.py
sudo install -m 644 "$src/ops/pi-door/fridge-door.service" /etc/systemd/system/fridge-door.service
sudo systemctl daemon-reload
sudo systemctl enable --now fridge-door.service
systemctl --user restart fridge-inventory.service
ok=0
for _ in {1..15}; do
  if curl -fsS --max-time 2 http://127.0.0.1:5088/api/health >/dev/null &&
     curl -fsS --max-time 2 http://127.0.0.1:5088/door >/dev/null; then ok=1; break; fi
  sleep 1
done
if [[ "$ok" != 1 ]]; then
  cp -p "$backup/app.py" "$appdir/app.py"
  systemctl --user restart fridge-inventory.service
  sudo systemctl disable --now fridge-door.service
  echo "Deployment health check failed; original app.py restored: $backup"
  exit 1
fi
systemctl is-active fridge-door.service
systemctl --user is-active fridge-inventory.service
printf 'Backup: %s\n' "$backup"
printf 'QR URL (private): https://carrotlsa.duckdns.org:8443/door#token=%s\n' "$(cat "$HOME/.config/fridge-door/token")"
