# 智慧冰箱 QR 門鎖

原網站、帳號、資料庫、紅黃效期 LED 保留。FS90 硬體 PWM0 使用 GPIO18 / Pin 12，預設 1.0ms 鎖門、2.0ms 解鎖。機械固定後依實際方向校準。
沒有鋁箔或門感應器時，掃碼只解鎖門閂；實際開關門由人操作，關門後按鎖門按鈕。沒有自動回鎖，不聲稱感應器確認了門狀態。

## Pi 安裝
Pi 目前使用 ~/barcode-demo 非 Git 工作區。以 pi 帳號從本分支執行:
```bash
bash ops/pi-door/deploy.sh
```
安裝保留舊 app.py 的備份，只加入新功能及註冊門鎖 Blueprint，原資料庫及環境不覆蓋。
解鎖 QR 專用網址安裝後本機產生。原首頁不會解鎖，專用 QR 需要已登入的冰箱帳號。
QR 可被複製，請保護其內容；首次掃碼若未登入，輸入原帳密後自動解鎖。
掃碼網址的能力碼置於片段，避免寫入伺服器存取紀錄。不要將其提交 GitHub。

產生 QR PNG（若缺少 qrencode，再安裝官方套件 sudo apt-get --no-remove install qrencode）:
```bash
qrencode -s 10 -o "$HOME/fridge-door-qr.png" "https://carrotlsa.duckdns.org:8443/door#token=$(cat "$HOME/.config/fridge-door/token")"
```
Windows CMD 下載（需輸入 Pi 密碼）:
```cmd
scp pi@100.101.12.49:fridge-door-qr.png .
```
測試時舵機保持空載; 正式帶動負載建議獨立穩定5V電源並與Pi共地，避免卡死。

```bash
systemctl is-active fridge-door.service
systemctl --user is-active fridge-inventory.service fridge-lights.service
```
停止門鎖：sudo systemctl disable --now fridge-door。原網站庫存服務不受影響。

解鎖後持續硬體 PWM，直到手動鎖門或服務停止。正式安裝必須避免轉臂受阻，建議舵機獨立供電；長時間待機不應有負載或發熱。

## QR login and redirect
The QR-specific page authenticates, sends unlock, then redirects to the ordinary inventory homepage. A signed session marker permits manual lock only, never unlock. No motor command is issued by a normal homepage visit or ordinary login. The marker is cleared after successful locking or logout. No QR secret is embedded in source or in the test ZIP.

To test the UI on an existing door-enabled Pi: run bash ops/pi-door/deploy-ui-test.sh. It backs up and updates only the door UI/backend files and the inventory template; it does not change GPIO, token, database, motor service, expiry LEDs, or the network.

## Exclusive door session and read-only inventory
The supported Pi setup uses one Flask process and a request mutex. The first authenticated QR user gets a single editing grant. Other accounts may read inventory but will not send a motor command or edit. Duplicate unlock requests are idempotent; the same account can regain control by rescanning the QR (rotating the grant, no motor movement). The controller must confirm or cancel their pending inventory operation before locking and must lock before logging out. All inventory mutation routes reject requests unless the grant is active, including direct API requests. Locking revokes editing; motor errors also fail closed. No physical close sensor is fitted, so this is commanded state only. Lock physically before any app restart; a restart intentionally resets all editing grants.

## Foil closure sensor (optional, tested GPIO23 / GND)
Power off before wiring. The sensor uses GPIO23 (physical 16) and GND (physical 25); never connect it to 5 V. Two separate contacts are bridged on door closure. Enable only after mechanically verifying latch clearance by running the UI test installer with --foil while the contacts are joined and servo is locked. No flag means manual locking only. After QR unlock completes, the first 8 seconds allow the door to open; if it never opens and contacts stay closed, relock. Once open is stable for 0.2 s, the opening timeout is cancelled and closing must be stable for 1 s before auto-lock. Re-check contact immediately before physical movement; sensor faults disable inventory editing without moving the latch. Unconfirmed operations stay pending, not silently confirmed. The app uses one process and a worker only during a granted unlock cycle. The motor service and LED service are unchanged. Foil contacts indicate closure; they do not prove mechanical lock position or prevent all contact faults.
