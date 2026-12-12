# 部署到 Raspberry Pi

以下範例假設把專案放在使用者家目錄的 `barcode-demo`，使用支援的 Linux Node.js 22 以上版本、Python 3.10 以上及 npm。

## 安裝與驗證

```bash
cd ~/barcode-demo
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --ignore-scripts
.venv/bin/waitress-serve --host=127.0.0.1 --port=5088 --call app:create_app
```

在 Pi 上用 `curl http://127.0.0.1:5088/api/health` 檢查服務。若 Python 缺少 venv 模組，請按該 Linux 發行版的方式安裝 Python venv 套件。安裝 Node.js 前先執行 `uname -m`，用和 Pi 架構相符的版本。

搬遷既有網站時，可用 SQLite backup API 取得一致的 `demo.sqlite3` 副本，再用 SFTP 傳到 Pi。資料庫使用 WAL 模式，服務執行中最新的寫入可能還在 `demo.sqlite3-wal`，不要只複製 `demo.sqlite3` 單一檔案。若 Pi 已有資料庫，先備份並確認目標，避免覆蓋兩邊各自新增的資料。

## 開機自動啟動

先用 `command -v node` 確認 Node.js 路徑。建立 `~/.config/systemd/user/fridge-inventory.service`，並將範例的 `/usr/bin/node` 改成實際路徑。

```ini
[Unit]
Description=Fridge inventory website

[Service]
Type=simple
WorkingDirectory=%h/barcode-demo
Environment=BARCODE_NODE=/usr/bin/node
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=BARCODE_HTTPS_ONLY=1
Environment=BARCODE_SCAN_SLOTS=1
ExecStart=%h/barcode-demo/.venv/bin/waitress-serve --host=127.0.0.1 --port=5088 --threads=4 --call app:create_app
Restart=on-failure
RestartSec=3
MemoryMax=700M
UMask=0077
NoNewPrivileges=true

[Install]
WantedBy=default.target
```

服務只聽 `127.0.0.1`，區網裝置只能經由 Caddy 或 Tailscale Serve 的 HTTPS 進入。Caddy 的反向代理目標要是 `127.0.0.1:5088`。`MemoryMax` 讓記憶體用量超標時只重啟這個服務，不拖垮整台 Pi；`MemoryMax` 需要 cgroup v2，可用 `systemctl --user show fridge-inventory.service -p MemoryMax` 確認。

目前的邀請碼記在 [README](README.md#註冊邀請碼)。用 `systemctl --user edit fridge-inventory.service` 加入下列設定；沒有設定時網站不開放註冊。接燈號硬體時再加 `BARCODE_DEVICE_TOKEN`，可用 `openssl rand -hex 16` 產生，硬體讀 `/api/light` 時帶 `Authorization: Bearer <token>`。

```ini
[Service]
Environment=BARCODE_INVITE_CODE=95513
Environment=BARCODE_DEVICE_TOKEN=換成 openssl 產生的值
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now fridge-inventory.service
loginctl enable-linger "$USER"
systemctl --user status fridge-inventory.service
```

若系統要求管理員授權，使用 `sudo loginctl enable-linger "$USER"`。可用 `journalctl --user -u fridge-inventory.service -n 50` 查啟動日誌。這套指令用於受信任的區網測試環境。

## 更新到新版

從舊版更新時照順序做。每一步確認沒有錯誤再做下一步。

1. **先備份資料庫**。舊版還沒有 `backup` 指令，用 Python 內建的 SQLite 備份：

   ```bash
   cd ~/barcode-demo
   .venv/bin/python -c "import sqlite3; s=sqlite3.connect('demo.sqlite3'); d=sqlite3.connect('$HOME/pre-update.sqlite3'); s.backup(d); d.close(); print('ok')"
   ```

2. 用 `git pull` 或 SFTP 換上新版程式。**不要覆蓋** `demo.sqlite3`、`demo.sqlite3-wal`、`demo.sqlite3-shm`。
3. 安裝新依賴（新版需要 waitress）：`.venv/bin/python -m pip install -r requirements.txt`，`package-lock.json` 有變時再執行 `npm ci --ignore-scripts`。
4. 對照上方「開機自動啟動」更新 service：`ExecStart` 要是 waitress 並只聽 `127.0.0.1`，並設定 `BARCODE_INVITE_CODE`。
5. 確認 Caddy 轉送到 `127.0.0.1:5088`，否則服務改聽 127.0.0.1 後網站會連不上：

   ```bash
   grep -n reverse_proxy /etc/caddy/Caddyfile
   ```

6. 重新啟動並確認版本：

   ```bash
   systemctl --user daemon-reload
   systemctl --user restart fridge-inventory.service
   curl -s http://127.0.0.1:5088/api/health
   ```

   回傳的 `build` 要和 `app.py` 的 `BUILD_ID` 相同。手機重新整理後會載入新版畫面。更新後所有人需要重新登入一次。
7. 出問題要退回時：停止服務，把 `~/pre-update.sqlite3` 複製成 `demo.sqlite3`（同時刪除舊的 `-wal`、`-shm`），換回舊版程式再啟動。

## 資料庫自動備份

`flask --app app backup` 用 SQLite 備份 API 在網站執行中複製資料庫，包含還在 WAL 檔裡的寫入，檢查完整性後存成單一檔案，只保留最新 14 份（`--keep` 調整）。存放位置用 `BARCODE_BACKUP_DIR` 或 `--dir` 指定，預設為專案的 `backups/`。

建立 `~/.config/systemd/user/fridge-backup.service`：

```ini
[Unit]
Description=Back up the fridge inventory database

[Service]
Type=oneshot
WorkingDirectory=%h/barcode-demo
Environment=BARCODE_BACKUP_DIR=%h/fridge-backups
UMask=0077
ExecStart=%h/barcode-demo/.venv/bin/flask --app app backup --keep 14
```

建立 `~/.config/systemd/user/fridge-backup.timer`，每天 03:30 執行，Pi 當時關機則開機後補做：

```ini
[Unit]
Description=Daily fridge inventory backup

[Timer]
OnCalendar=*-*-* 03:30
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now fridge-backup.timer
systemctl --user start fridge-backup.service
ls -l ~/fridge-backups
systemctl --user list-timers fridge-backup.timer
```

備份和資料庫在同一張 SD 卡上，卡壞了會一起不見。定期從電腦把最新一份複製出來，例如 `scp 使用者@Pi位址:fridge-backups/fridge-*.sqlite3 .`。

還原：`systemctl --user stop fridge-inventory.service`，把現有的 `demo.sqlite3`、`demo.sqlite3-wal`、`demo.sqlite3-shm` 移到別處，將要還原的備份複製成 `~/barcode-demo/demo.sqlite3`，再 `systemctl --user start fridge-inventory.service`。

## 只允許區網連線

網站只給同一個 Wi‑Fi 或 Tailscale 裡的裝置用。以下兩層各自生效，建議都做。先查 Pi 的區網網段，例如 `192.168.1.23/24` 的網段就是 `192.168.1.0/24`：

```bash
ip -4 -br addr show wlan0
```

**Caddy**：在 `carrotlsa.duckdns.org:8443` 的網站區塊內加入下面兩行，放在 `reverse_proxy` 前。不是私人網段或 Tailscale（`100.64.0.0/10`）的連線會直接斷開。

```caddyfile
@outside not remote_ip 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12 100.64.0.0/10 127.0.0.1/8
abort @outside
```

`sudo caddy validate --config /etc/caddy/Caddyfile` 通過後再 `sudo systemctl reload caddy`。Duck DNS 憑證若是 DNS 驗證取得，續約不受影響。

**ufw 防火牆**：預設擋掉所有連入，只開 SSH 和 8443 給區網。**一定要先加允許 SSH 的規則再 `enable`**，否則會把自己鎖在外面。用 Tailscale 連 SSH 的人，第三行也要先加。把 `192.168.1.0/24` 換成上面查到的網段：

```bash
sudo apt install ufw
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow from 192.168.1.0/24 to any port 22 proto tcp
sudo ufw allow from 192.168.1.0/24 to any port 8443 proto tcp
sudo ufw allow in on tailscale0
sudo ufw enable
sudo ufw status verbose
```

做完從另一台區網裝置開 `https://carrotlsa.duckdns.org:8443/api/health` 並重新 SSH 一次確認還連得上。萬一被鎖在外面，接 HDMI 螢幕和鍵盤登入執行 `sudo ufw disable`。網站服務本身只聽 `127.0.0.1:5088`，ufw 不需要為 5088 開規則。

## 部署後手機檢查

用手機從 HTTPS 網址實際操作一次，每一項都確認：

- [ ] 錯誤邀請碼顯示「邀請碼不正確」；正確的 `95513` 能建立帳號
- [ ] 登入、登出；改密碼後另一台裝置被登出
- [ ] 即時相機掃到條碼並自動查商品；拍照和手動輸入條碼也可用
- [ ] 拍日期能讀出效期，可以修改；申請入庫 → 確認入庫，庫存清單出現
- [ ] 庫存清單「修改」能改效期與品名，後台「效期修改紀錄」有紀錄
- [ ] 申請取出 → 確認取出；申請後 90 秒不確認會自動取消
- [ ] 私人食物用別的帳號取不出來
- [ ] 帳號設定的刪除帳號（用測試帳號試）
- [ ] 效期燈號顯示正確；通行密鑰（Face ID）仍可登入
- [ ] iPhone Safari 和 Android Chrome 各試一次，畫面沒有跑版

## 可選的本機日期 OCR

預設使用專案附帶的 Tesseract.js。Pi 可以另外使用 Tesseract 5 執行檔，減少日期辨識的等待。安裝 Tesseract 5 後，將相同的繁中和英文辨識模型解壓到家目錄。

```bash
cd ~/barcode-demo
mkdir -p ~/.local/share/fridge-tessdata
for model in eng chi_tra; do
    gzip -dc "ocr-model/$model.traineddata.gz" > "$HOME/.local/share/fridge-tessdata/$model.traineddata"
done
```

使用 `systemctl --user edit fridge-inventory.service` 加入以下設定。將第一個路徑改成 `command -v tesseract` 顯示的完整路徑。

```ini
[Service]
Environment=BARCODE_TESSERACT=/usr/bin/tesseract
Environment=BARCODE_TESSDATA=%h/.local/share/fridge-tessdata
```

以 `systemctl --user restart fridge-inventory.service` 套用後，拍一張日期照片確認辨識。若本機程式出錯，網站會改用 Tesseract.js。

## 手機即時相機

手機瀏覽器需要 HTTPS 才能取得即時影像。Pi 已連到 Tailscale 時，可在 Pi 上用 Serve 為同一個 Flask 網站提供 HTTPS。

```bash
tailscale serve --bg http://127.0.0.1:5088
tailscale serve status
```

如果 Serve 要求權限，可在 Pi 上以 `sudo` 執行第一行。若 Tailscale 提示啟用 HTTPS，請用管理 tailnet 的帳號完成提示。手機連上同一個 Tailscale 網路後，以瀏覽器開啟 Serve 顯示的 HTTPS 網址並允許相機。原本的 HTTP 網址可繼續使用拍照辨識。

[Tailscale Serve 說明](https://tailscale.com/docs/features/tailscale-serve)

### 區網 HTTPS 改用 Wi‑Fi

Pi 的有線與無線網卡各有自己的 DHCP 租約。切換時，先在 Pi 上用 `ip -4 -br addr show wlan0` 確認無線 IP。為無線網卡保留該 IP，再將 Caddy 的 `bind` 和 Duck DNS 的 A 記錄更新為同一個 IP，保留原有網域、HTTPS 連接埠和憑證。

重啟區網 HTTPS 服務後，從同一個 Wi‑Fi 的另一台裝置檢查 `https://carrotlsa.duckdns.org:8443/api/health`。確認瀏覽器連到無線 IP 後再拔除網路線。

## 通行密鑰

通行密鑰只在 `BARCODE_PASSKEY_ORIGIN` 指定的網站來源顯示。預設為 `https://carrotlsa.duckdns.org:8443`。如果變更部署，將完整 HTTPS 網址（含非預設連接埠、不加結尾斜線）設定到服務環境變數，再重新啟動。更換網域後，使用者應先用帳密登入，再為新網域設定通行密鑰。
