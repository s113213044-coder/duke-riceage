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
