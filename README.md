# 手機掃碼與冰箱庫存

[開發日誌](DEVLOG.md) · [Raspberry Pi 部署](DEPLOY-PI.md) · [門閂安裝構想](docs/fridge-latch-concept.png) · [QR 開門流程示範（MP4）](docs/fridge-qr-unlock-demo.mp4)

## 註冊邀請碼

建立帳號需輸入邀請碼 **`95513`**，登入不需要。所有人合計 15 分鐘內輸錯 10 次會暫停註冊 15 分鐘（登入不受影響）。伺服器以環境變數 `BARCODE_INVITE_CODE` 讀取，設定方式見下方 Windows 啟動及 [Raspberry Pi 部署](DEPLOY-PI.md)。repo 若改為公開，先換掉邀請碼並更新這一段。

## Windows 啟動

若舊版 Flask 正在執行，先到原本的命令視窗按 Ctrl+C。在專案目錄雙擊 `start.cmd`，或輸入以下指令。安裝依賴需要 Python 3.10 以上及 Node.js 22 以上。

```cmd
python -m pip install -r requirements.txt
npm ci --ignore-scripts
python -m flask --app app run --host=0.0.0.0 --port=5088
```

電腦通常可開啟 `http://127.0.0.1:5088/`。如果舊服務仍佔用 5088，`start.cmd` 會使用下一個可用埠。以視窗列出的最新網址為準。手機與電腦連同一個可信任的 Wi-Fi，使用同一視窗列出的區網網址。若 Windows 防火牆詢問，只允許私人網路。這個原型在區網使用 HTTP，請用測試專用密碼，服務用完後在啟動視窗按 Ctrl+C。

建立帳號需要邀請碼。啟動前在同一個命令視窗執行 `set BARCODE_INVITE_CODE=95513`，沒有設定時只能登入既有帳號。同一帳號 15 分鐘內登入失敗 5 次會暫停登入；申請入庫或取出後 90 秒未確認會自動取消（可用 `BARCODE_PENDING_TIMEOUT` 以秒數調整），管理員也可從首頁取消別人卡住的操作。

## 手機操作

在支援通行密鑰的冰箱 HTTPS 網址登入後，可點「設定通行密鑰（Face ID）」。輸入帳號密碼，按「新增通行密鑰」，再按「在手機上儲存通行密鑰」並依手機提示完成設定。若從 LINE 開啟網站，請用右上角選單改用 Safari。原帳密可用來登入和撤銷該帳號的通行密鑰。

1. 建立帳號或登入。
2. 點「開啟鏡頭即時掃碼」，允許相機並將一個條碼對準畫面中央。讀到後會自動查商品並關閉鏡頭。手機需從 HTTPS 網址開啟即時相機。也可以拍照、從相簿上傳，或手動輸入條碼。若是新商品，輸入品名。
3. 拍攝包裝上的日期，或按「從相簿選日期照片」，也可以直接在「核對日期」欄位輸入。選好照片後用手指拖一個框框住日期那一行，再按「用框選範圍辨識」，只會上傳框內的範圍，成分表、電話、改版日期等其他數字不會被讀進來，點陣印字也比整張辨識容易讀到。不想框可按「不框，用整張」。日期類型預設為有效日期。辨識結果可修正，確認入庫後，同一帳號再次上傳同一張照片（或同一個框選範圍）會帶入修正後的日期。
4. 選擇存放位置與私人或共用，再按「申請入庫」。待確認畫面中按「確認入庫」才會寫入商品及庫存。按「取消」會保留原庫存。
5. 在庫存清單按「申請取出」，再按「確認取出」。其他帳號無法取出私人食物。每次只能有一筆待確認操作，可以登入原帳號繼續或取消。

同一種商品用同一條碼，每件食物有獨立的庫存編號。操作紀錄會列出操作者和時間。所有登入帳號可看共用食物的紀錄，私人食物的紀錄僅在操作者自己的帳號顯示。首頁也會顯示效期燈號。依台北日期，剩 0 到 2 天為黃燈，過了效期日為紅燈，紅燈優先。畫面會定期重新讀取，服務重啟後也會依當天日期與現有庫存重新計算。

### 從製造日期推算有效期限

1. 第一次使用某個商品時，拍完並核對日期，再選「製造日期」或「截止日期」。若選截止日期，畫面會直接使用該日期。
2. 若選製造日期，輸入包裝標示的保存期限（年、月或天）。頁面會自動計算截止日期，確認入庫後會記住該條碼的保存期限。
3. 下次掃到同一條碼，只需拍攝日期。辨識到明確的截止日期標示時會直接填入；只有日期數字或製造日期時，會按已保存的期限推算，仍可修正日期或日期類型。例：製造日 2026-11-27，保存一年，截止日是 2027-11-27。

在「目前庫存」切換「我的商品」，可以查看目前仍在庫、由自己登錄的私人和共用食物。預先匯入的共用示範資料仍可在「全部庫存」查看。

「冰箱分區」可依冷凍室、冷藏上層、冷藏下層或門架篩選庫存，也可和「我的商品」同時使用。原有庫存會放在「未分區」。

庫存清單的「修改」可更正效期及商品名稱。效期由登錄該件食物的帳號或管理員修改，每次修改都會記錄在後台「效期修改紀錄」；商品名稱由第一個登錄該條碼的帳號或管理員修改，同條碼的商品一起更新。該件食物有待確認的取出時不能改效期。

「帳號設定」可修改密碼或刪除帳號，兩者都要輸入目前密碼。修改密碼後其他裝置需要重新登入。冰箱裡還有自己的私人食物時不能刪除帳號；刪除後操作紀錄保留，操作者顯示為「已刪除#編號」。忘記密碼請找管理員重設，見[管理後台](#管理後台)。

條碼支援 EAN-13、EAN-8 和 UPC-A。首次辨識失敗時，會以局部裁切、對比、銳利度和角度重試。日期辨識會在必要時校正傾斜、嘗試不同方向，並為瓶身點陣印字做局部增強。效期支援西元 YYYY-MM-DD、YYYY/MM/DD、YYYY.MM.DD、YYYYMMDD、民國三位數年份加分隔符號，以及日/月/年（DD/MM/YYYY）、兩位數年份（YY.MM.DD 或 DD.MM.YY）和只有年月（MM/YYYY、YYYY/MM，視為當月最後一天）。日與月都不超過 12、無法判斷順序時，會列出兩個候選日期讓使用者選。上傳格式為 JPG 或 PNG，檔案上限為 16 MB。燈號呈現在頁面和 API，門閂與 GPIO 尚未接線。

繁體中文 OCR 模型來自 Tesseract tessdata_fast 4.1.0，英文模型沿用 Tesseract.js 的 `eng/4.0.0_best_int`。 [繁中模型](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0) · [英文模型](https://www.npmjs.com/package/@tesseract.js-data/eng)

## 示範資料與 API

`sample-ean13.png` 是條碼 4711234567899 的測試圖片。可用它練習新商品建檔，或在啟動前執行 `python -m flask --app app seed-demo` 預先加入示範鮮奶及兩筆共用庫存。已存在的 `demo.sqlite3` 可以直接使用，原有庫存會列為共用。

| API | 用途 |
| --- | --- |
| `POST /api/register`、`/api/login`、`/api/logout` | 帳號與登入工作階段 |
| `POST /api/scan`、`/api/scan-dates` | multipart 的 `photo` 欄位傳圖片。掃條碼時可加 `barcode_only=1` 跳過同張照片的日期辨識。`/api/scan-dates` 可帶 `kind`（expiry 或 manufacture）及 `region`（full 為整張、crop 為框選後的小圖），其他值回 400 `invalid_field` |
| `GET /api/products/<barcode>` | 驗證手動輸入的條碼並查商品 |
| `GET /api/products/<barcode>/expiry-estimate` | 提供 `manufactured_on`，用已保存的期限推算，也可帶 `period` 及 `unit`（years、months 或 days）試算 |
| `GET /api/inventory`、`/api/state`、`/api/light` | 查庫存、介面狀態與效期燈號 |
| `POST /api/operations` | 申請；帶 `action`（in/out）及 32 位小寫十六進位 `request_id` |
| `POST /api/operations/<operation_id>/confirm` 或 `/cancel` | 以 JSON 送出確認或取消，重送同一動作不會重複異動。管理員可取消別人的操作 |
| `POST /api/inventory/<inventory_id>/expiry` | 修改效期，JSON 帶 `expiry_date` |
| `POST /api/products/<barcode>/name` | 修改商品名稱，JSON 帶 `name` |
| `POST /api/account/password` | 修改密碼，JSON 帶 `current_password`、`new_password` |
| `POST /api/account/delete` | 刪除帳號，JSON 帶 `password` |

申請入庫另需 `barcode`、`expiry_date`（YYYY-MM-DD），並可帶 `private` 布林值、新商品的 `name` 與 `storage_area`（freezer、upper、lower、door 或 unassigned）。申請取出需帶 `inventory_id`。除註冊和登入外，各 API 需帶登入後的工作階段 Cookie。

燈號硬體讀 `/api/light` 時不需帳號：在伺服器設定 `BARCODE_DEVICE_TOKEN`，請求帶 `Authorization: Bearer <token>`。這個 token 只能讀燈號。

## 安全性

- SQL 注入：所有使用者輸入（帳號、品名、條碼、效期、後台搜尋）都以參數 `?` 傳給 SQLite，不會拼進 SQL 字串。後台的資料表名稱只接受程式內建的清單。日期辨識的 `kind`、`region` 只接受固定值。
- XSS：手機頁面用 `textContent` 顯示資料，後台由 Jinja 自動轉義，品名填 `<script>` 只會顯示成文字。
- 上傳：只收 JPG 與 PNG，單檔上限 16 MB，超過 5000 萬像素拒收；同時辨識的照片數有上限。框選在手機上完成，伺服器只收到裁好的圖片，不收座標。
- 帳號：註冊需要邀請碼，邀請碼錯太多次暫停註冊，同一帳號登入失敗 5 次暫停登入，詳見上方說明。

## 管理後台

登入管理員帳號後，從首頁點「管理後台」，或直接開 `/admin/`。可唯讀查詢商品、庫存（含已取出）、帳號、操作紀錄、製造日期、保存期限與效期修改紀錄。帳號表僅顯示編號、帳號和角色。後台不提供密碼雜湊或系統簽章金鑰。

在同一個專案與資料庫環境下，使用以下指令授權已存在的網站帳號。加上 `--revoke` 可撤銷後台權限。

```bash
python -m flask --app app admin access "網站帳號"
```

使用者忘記密碼時，用以下指令產生臨時密碼，交給本人登入後到「帳號設定」改掉。原本登入中的裝置會被登出，登入失敗的鎖定也會解除。

```bash
python -m flask --app app admin reset-password "網站帳號"
```

備份資料庫用以下指令，網站執行中也可以做。Pi 上設定每日自動備份及還原方式見 [Raspberry Pi 部署](DEPLOY-PI.md#資料庫自動備份)。

```bash
python -m flask --app app backup
```
