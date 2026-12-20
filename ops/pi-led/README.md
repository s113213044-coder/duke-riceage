# 樹莓派紅黃效期燈

此服務和冰箱網站分開執行，使用專案既有的 `workflow.light_status` 與台灣日期，只讀取網站 SQLite 資料庫中的有效庫存到期日；不需網站帳密或硬體 Token。不對外提供新端點。每約 10 秒更新，紅燈優先於黃燈。

## 接線（先關機、拔電）

- 紅燈：實體 Pin 11（BCM GPIO17）。
- 黃燈：實體 Pin 15（BCM GPIO22）。
- 每顆 LED 串接自己的 330 Ω 電阻後接 GND。不要接 5V 腳位。

## 安裝

先依 [Pi 部署文件](../../DEPLOY-PI.md)完成 `fridge-inventory.service`。用能執行該 user service、能讀取網站資料庫及操作 GPIO 的同一個帳號執行下列指令。網站專案須有 `.venv/bin/python`；系統 Python 須有 `gpiozero`。如果還有手動測試程式在操作 GPIO，先結束它。

從專案根目錄：

```sh
install -d "$HOME/.local/bin" "$HOME/.config/systemd/user"
install -m 644 ops/pi-led/fridge-lights.py "$HOME/.local/bin/fridge-lights.py"
install -m 644 ops/pi-led/fridge-lights.service "$HOME/.config/systemd/user/fridge-lights.service"
systemctl --user daemon-reload
systemctl --user enable --now fridge-lights.service
loginctl enable-linger "$USER"
```

若最後一行需要管理員授權，依 Pi 部署文件以 `sudo loginctl enable-linger "$USER"` 設定。燈號服務會使用網站服務相同的 SQLite 路徑（包含 `BARCODE_DB` 設定），以唯讀模式開啟。網站暫時不可用時兩燈熄滅，錯誤會寫入日誌；不能用熄燈判定沒有過期食物，需先確認服務正常。

## 驗證

```sh
systemctl --user is-active fridge-inventory.service fridge-lights.service
systemctl --user is-enabled fridge-lights.service
loginctl show-user "$USER" -p Linger
journalctl --user -u fridge-lights.service -n 10 --no-pager
```

日誌 `Expiry light: red`、`yellow`、`off` 應對應紅亮、黃亮、兩燈熄滅。讓 Pi 重開機後再核對一次，確認不用手動跑測試。要暫停燈號而不影響網站：`systemctl --user disable --now fridge-lights.service`。
