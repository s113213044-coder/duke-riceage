# Ang 評價：期末 Demo 規劃（Pi 為主機的智慧冰箱）

> 評審視角：LSA 期末評審＋Linux 系統管理員｜依據：`期末規劃.md`、`firewall/*`、`開發日誌/2026-12.md`、`D:\大三\fridge-inventory` 程式碼。

---

## 1. 總評

照這份規劃全做完在期末前風險極高，因為同時新開「跨網 3060 VLM、操控板改版、門閂硬體與指紋驗證重寫」三條高風險戰線，卻連 demo 日期、分工與實體燈號都還沒確認。以 LSA 評審角度看，重心偏去 Windows 3060 與前端改版會失焦，反而暴露出開發伺服器上線、無離線對時、防火牆與 dnsmasq 衝突、Pi 3 記憶體瓶頸等系統管理硬傷。必須砍掉 LDAP、把 3060 降為可選、改以「Pi 有線＋純離線穩定運作」為主軸並補齊系統調校，才能做完且真正打動評審。

---

## 2. 錯誤或不可行的地方

- **[高] `fridge.nft` 與 B3（dnsmasq）直接衝突，且 `tailscale0` 規則違反最小權限**
  - `firewall/fridge.nft` 的 `input` policy 為 `drop`，未放行 53/udp、53/tcp，跑了 dnsmasq 手機也查不到；而且只裝 dnsmasq 不改路由器 DHCP 派發的 DNS Server 位址，手機根本不會問 Pi。
  - `lan4` 寫死 `192.168.1.0/24`，若換路由器或改網段會直接鎖死 SSH 與 8443。
  - `iifname "tailscale0" accept` 對整張 tailscale0 介面無差別放行（含 5088、111、22），與 C2「多一層防護」矛盾；評審若追問 tailnet 側向存取會直接被問倒。

- **[高]「沿用現有通行密鑰開門」在程式上行不通，且離線與換網域都會炸**
  - 看 `passkeys.py`：現有 WebAuthn 只實作了登入，且 `login_options()` 明文寫 `if session.get("account_id"): return error("passkey_verification", 409)`，**已登入狀態無法觸發驗證**；開門必須另寫 step-up 驗證 API 與專用 challenge。
  - `PASSKEY_ORIGIN` 綁死單一網域（預設 `https://carrotlsa.duckdns.org:8443`），一旦切換到 Tailscale 網址或 IP 會回 `403 passkey_origin`，且 WebAuthn `rp_id` 換網域後已註冊金鑰全數失效。
  - Android Chrome 的 Passkey 依賴 Google Play Services／憑證管理員，在**完全無外網的離線區網**下能否穩定喚起本地指紋驗證（未查證），極可能成為現場地雷。

- **[高] 兩支服務同時搶 GPIO22（黃燈）＋SQLite 無 WAL／`busy_timeout`**
  - F2 要門閂服務在「開門超時時閃黃燈」，但現況 `fridge-lights.service` 已每 10 秒控制 GPIO17（紅）與 GPIO22（黃）。Debian 13（kernel 6.18）下兩支獨立行程同時佔用同一支 GPIO line（視燈號實作套件而定，未查證）會觸發 `EBUSY` 失敗，或每 10 秒互相覆蓋燈態；必須整併為單一硬體控制服務或改走 IPC。
  - `workflow.py` 的 SQLite 連線沒有設定 `PRAGMA journal_mode=WAL` 與足夠的 `busy_timeout`（僅設 `foreign_keys = ON`）。加上網站、燈號每 10 秒讀、門閂寫紀錄、備份 timer 與 20 秒阻塞請求併行，高機率噴 `database is locked`。

- **[高] Pi 3B（905 MB RAM）跑目前架構有嚴重 OOM 風險**
  - 現況可用 RAM 僅約 520 MB（桌面就吃 ~250 MB）。`DEPLOY-PI.md` 預設 OCR 是由 Python 呼叫 Node.js 22 跑 `tesseract.js`（WASM + LSTM）與 `zxing-wasm`，加上 `app.py` 用 Pillow 讀入最高 50MP 圖片並產生多組大圖變體；目前 Pi 上是否已安裝本機 Tesseract 5 並設定 `BARCODE_TESSERACT`（未查證），也沒查 swap／zram（未查證）。一旦 fallback 進 `tesseract.js` 或兩筆掃描重疊，極易觸發 OOM killer 隨機殺掉 Flask、Caddy 或 SSH。

- **[高] Android 前鏡頭拍點陣日期＋Screen Pinning 呼叫相機有硬體與系統衝突**
  - 多數 Android 手機前鏡頭為固定焦距、無自動對焦且近拍易糊，要讀瓶身點陣日期與細條碼可行性極低。
  - `templates/mobile.html` 的拍照是 `<input type="file" capture="environment">`（拉起外部系統相機 App），`mobile.js` 即時掃碼也寫死 `facingMode: { ideal: "environment" }`。一旦啟用 E4 的 Android「應用程式固定（Screen Pinning）」，系統會封鎖跨 App 跳轉，外部相機根本打不開；要改全網頁內 `getUserMedia` 截圖，工程量遠超規劃估計。

- **[中] 以 Flask 開發伺服器（Werkzeug）上線且缺少反向代理與 Cookie 安全設定**
  - `DEPLOY-PI.md` 用 `flask --app app run` 直接當常駐服務，LSA 評審看到開發伺服器擺在 Caddy 後面必扣分（應改 `gunicorn` 或 `waitress` 並限制 worker/thread 數）。
  - `app.py` 未設定 `SESSION_COOKIE_SECURE=True`、`SESSION_COOKIE_HTTPONLY=True`，也未掛 `ProxyFix`（導致應用端 log 的來源 IP 全是 `127.0.0.1`）。

- **[中] 階段順序自相矛盾**
  - 階段 1 要實測 Pi 連 3060 的千問 VL，但 3060 裝 Tailscale（B2）和防火牆（C4）排在階段 3；沒先打通網路怎麼從 Pi 實測？
  - B3（離線 DNS）排在最後階段 6，卻是現場無外網時 HTTPS、相機、Passkey 唯一能活命的前提。

---

## 3. 遺漏

- **[高] Pi 3 沒有硬體 RTC：無外網時系統時間會錯亂**
  - 現場自帶路由器若沒接外網，Pi 斷電重開連不到 NTP，時間會停在關機時的 `fake-hwclock`。會連鎖導致：效期燈號算錯、TLS 憑證被瀏覽器判定過期／尚未生效、WebAuthn 異常。規劃完全沒寫離線對時對策（加裝 DS3231 RTC、路由器開 NTP、或現場由筆電手動校時）。

- **[高] HTTPS 憑證到期日與離線防爆未排入檢查**
  - 第 3 節自己寫了「憑證到期日沒查」（未查證），後續步驟卻隻字未提。若 Let's Encrypt 憑證在 demo 前過期，現場無外網無法續約，HTTPS＋即時相機＋Passkey 會一次全掛。

- **[高] 系統層級衝突、開機自啟與 SD 卡空間上限未驗收**
  - 未確認 Pi 上 Debian 預設 `nftables.service` 或 `ufw` 是否已停用（未查證），否則開機時預設 `flush ruleset` 會洗掉 `fridge-firewall.service` 的表與 Tailscale 規則。
  - A3 開啟 journald 持久化卻沒設 `SystemMaxUse` 上限；16 GB SD 卡只剩 7.3 GB，沒做容量控管與 swap/zram 規劃會寫爆或卡死。
  - 沒確認 `loginctl enable-linger pi` 與「不登入、不接螢幕冷開機」後所有 `--user` 與系統服務都能自動起來。
  - 沒規劃在動手改 Pi 前，先把 Pi 現況（`demo.sqlite3`、Caddyfile、systemd unit、不在 repo 的燈號程式）完整拉回備份。

- **[高] 資料庫鎖死與門閂硬體防呆規則**
  - `schema.sql` 有 `only_one_pending` 唯一索引：若有人按了申請入庫／取出沒按確認就走掉，整台冰箱會永久卡在「另一個帳號正在操作」，缺少自動逾時釋放機制。
  - 門閂（F1–F5）漏掉：開門後未關門的重試／逾時保護、伺服馬達堵轉保護與到達定位後切斷 PWM（避免線圈發燙與拉垮電源）、門磁開關防抖（debounce）、非 root 存取 `/dev/gpiochip*` 的群組權限（`gpio`）與資料庫 `600` 權限之間的跨服務權限相容性。

- **[中] 3060 實驗室主機的維運風險未處理**
  - 實驗室 Windows 主機是否會自動休眠／Windows Update 重開機後 Ollama 與 Tailscale 未自啟（未查證）。
  - 學校網路 10.56.20.25 是否封鎖 UDP 導致 Tailscale 落回 DERP 中繼造成高延遲（未查證）。
  - Ollama 冷啟動載入模型耗時極易撞破 20 秒 timeout，缺少 `keep_alive` 預熱步驟；且 3060 Ti 8 GB VRAM 在 Windows 下扣除桌面佔用後跑 `qwen2.5vl:7b` 很緊，未規劃 `num_ctx` 上限或爆顯存退回策略。

- **[中] SSH 鎖定與權限稽核驗收不足**
  - C3 關 SSH 密碼登入沒要求用 `sshd -T` 驗證實際生效值（避免 `/etc/ssh/sshd_config.d/*.conf` 覆蓋），也沒驗收 `PermitRootLogin no`、備份檔案（G1）的檔案權限是否維持 `600`（資料庫內含 `session_key` 與密碼雜湊）。

- **[中] 缺少「純離線冷開機」彩排驗收**
  - 階段 7 沒要求：拔掉路由器 WAN、Pi 斷電重開、不開 SSH、不接螢幕，驗證從通電到所有服務就緒、燈號正常、手機成功入庫與開門。

---

## 4. 建議砍掉或延後的

- **[高] 直接砍掉：LDAP（W13）**
  - 系統已有 SQLite 帳號、管理後台與 Passkey；在 905 MB 的 Pi 3 上硬塞 OpenLDAP 並改寫認證，工程量大、易出錯，且評審一眼看出是為湊課程關鍵字硬套，對專題減分大於加分。

- **[高] 延後／降級為可選加分項：3060 跨網 Ollama 辨識（B2、C4、D1–D3）**
  - `DEVLOG.md` 已實測：Pi 3 搭配本機 Tesseract 5 即可達到 10/10 測試圖全對、單張 ~9.7 秒。把跨網 Windows 3060＋Tailscale＋防火牆＋LLM 幻覺防呆塞進主流程，會把大量時間耗在脆弱的外部依賴上。先把 Pi 本機 Tesseract 5 確認裝好測穩即可，有餘力再補 3060 加速。

- **[中] 砍掉／簡化：操控板前鏡頭改造、四個大按鈕重寫、應用程式固定（E2–E4）**
  - LSA 評分核心是 Linux 系統管理而非前端 UI。現有 `mobile.html` 已堪用，重做介面與克服前鏡頭模糊＋Screen Pinning 擋相機極耗時間。建議只在現有頁面上加「開門」按鈕，維持後鏡頭或個人手機操作。

- **[中] 延後：門磁自動上鎖與黃燈閃爍整合（F2）**
  - 門閂先做最小可行版：**驗證通過 → 馬達開鎖 → 固定 N 秒後復位（或按鈕上鎖）**。避開門磁接線防抖與搶 GPIO22 問題，等主體全通再補。

- **[低] 砍掉：照片留存與定期清理（D4）**
  - 系統已有 `image_hash` 做修正記憶，直接不存原圖，省 SD 卡空間、省清理 timer、少一項隱私問題。

---

## 5. 對 Claude 判斷的反對意見

- **[高] 反對把「3060 跨網 Ollama＋20 秒逾時回退」當成架構主角**
  - Claude 嘴上說 3060「可有可無」，卻把它放進架構圖、階段 1/3 和 Demo 劇本第 2、6 步。
  - 理由：專案本機 Tesseract 5 在 Pi 3 上已經夠準夠快（~10 秒），沒必要為了省幾秒綁死一台校園網裡的 Windows 電腦。更糟的是，**20 秒逾時在 demo 現場是災難**：真斷網時評審要乾等 20 秒逾時再等 10 秒 Tesseract（合計超過 30 秒）；若只是關掉 Ollama 服務立刻收到 TCP RST，又跟真實斷網不符。把心力拿去把 Pi 本身調校成教科書等級的 Linux 主機（gunicorn、zram、systemd hardening、離線 DNS/NTP、完整監控與自動化部署）在 LSA 課更吃香。

- **[高] 反對自帶路由器卻仍讓 Pi 走 Wi-Fi**
  - 既然 demo 要帶自己的路由器去現場，Pi 就在路由器旁邊，卻還讓**只支援 2.4 GHz Wi-Fi 的 Pi 3B** 扛全場連線，在教室這種 2.4 GHz 塞爆的環境完全是自找麻煩。應直接把 Pi 用網路線插進自帶路由器的 LAN 埠（`eth0`），把 Wi-Fi 留給手機就好。

- **[高] 反對「共用手機指紋就夠用（選項①）」的妥協**
  - 在共用操控板手機上常駐單一帳號＋指紋開門，會讓系統原本做好的「多帳號、私人食物權限、操作人稽核紀錄」全部廢掉，也無法回答評審「為什麼不直接買 200 元指紋鎖模組，而要走網頁 Passkey」。
  - 若要展示 WebAuthn 指紋開門，應採選項③（**各自用自己的手機連網頁做指紋開門與存取私人食物**），或至少採選項②（開門前選帳號＋個人驗證），不要用「demo 夠用」敷衍過去。

- **[中] 反對把「關桌面（A1）」列為「待決定」**
  - 已經有免密碼 SSH 了，一台 905 MB RAM 的 Linux 伺服器把近三成記憶體白白送給桌面環境，在 LSA 課直接扣分且大幅墊高 OOM 風險。這應該是**必做項目**，不是待決定。

- **[中] 反對把「純離線區網（B3）」當成次要備案**
  - 教室環境隨時可能沒外網或卡認證，**離線可用應該是第一優先假設**，而不是階段 6 的附帶備案。若自帶路由器本身支援靜態 DNS / Host Override，甚至比在 Pi 另跑 dnsmasq 更穩；若要為了展現 W5 DNS 課程內容而跑 dnsmasq，就要提早到階段 2 跟防火牆 53 port、路由器 DHCP 一起定案並壓測。

- **[中] 反對「階段 2 就關 SSH 密碼」與「階段 5 才碰硬體」的排序**
  - 分工與組員金鑰都還沒收齊就在階段 2 關密碼登入，極易在除錯時把自己或組員鎖在外面；應確認全員金鑰＋保留本機 tty 登入後再關。
  - 硬體（確認現有實體燈號、伺服馬達與外接獨立電源、門閂機構）變數最大、排錯最久，目前連既有的紅／黃實體燈都還沒肉眼確認，拖到階段 5 才做一旦卡關會整段報廢，必須拉到階段 1 優先驗證。

- **[低] 反對「5 分鐘劇本塞 6 段」的樂觀估計**
  - 劇本含架構解說、兩次入庫辨識、等 10 秒燈號、指紋開門、防火牆展示、關 3060 容錯，實戰至少 8–10 分鐘，現場必超時。建議將燈號檢查間隔縮短（如 2 秒或事件觸發），並把劇本壓縮到 3–4 個最硬的實機展示點，其餘用一張系統架構／檢查總表帶過。
