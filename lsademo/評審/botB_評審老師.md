# 評審紀錄：LSA 期末 Demo「以 Raspberry Pi 為主機的智慧冰箱」

> 評審：botB（角色＝嚴格評審老師）｜日期：2026-12-20
> 只讀了：`期末規劃.md`、`README.md`、`firewall/`（fridge.nft、apply.sh、keep.sh、fridge-firewall.service）
> 沒連任何機器、沒跑任何指令。以下「可能翻車」都是**從文件推出來的**，沒在機器上驗過。

---

## 1. 逐步觀看（照第 6 節 Demo 劇本）

### 第 1 步：架構（`systemctl --user list-units 'fridge*'`）

- **看到什麼**：學生秀一張架構圖，再打 `systemctl --user list-units 'fridge*'`，畫面上大概出現 `fridge-lights.service`（門閂服務還沒做，所以可能只有這一個）。
- **我會問**：
  1. 為什麼用 `--user`？那 Caddy、Tailscale、防火牆（`fridge-firewall.service` 是**系統**服務）、備份 timer 都不會出現在這張清單裡。你說「一張圖講 Pi 跑哪些服務」，清單卻只秀出一個。
  2. 使用者服務要靠 `loginctl enable-linger pi` 才會在**沒人登入時**開機自動起來。你們有開 linger 嗎？A1 說要「開機不進桌面」，如果現在是靠桌面自動登入才把 user service 帶起來，A1 一做燈號就不會自己起來。規劃裡完全沒提 linger。
  3. 第 7 節寫「服務以 pi 使用者執行、`UMask=0077`」，這是系統服務加 `User=pi` 的寫法，還是 user service？兩種寫法的權限模型不一樣，你們到底是哪一種？
  4. `Restart=` 怎麼設？服務掛了會不會自己起來？當場 `systemctl --user kill fridge-lights` 給我看。
- **可能翻車**：清單幾乎是空的（門閂沒做、其他是系統服務），一開場就顯得單薄；若 Pi 重開過而沒 linger，清單裡的服務是 inactive。
- **展示的 Linux 技能**：systemd（只有 list-units，很淺）。沒看到 unit 檔內容、相依、`Restart=`、timer、journalctl。

### 第 2 步：入庫（前鏡頭掃條碼 → 拍日期 → 3060 千問出日期 → 確認）

- **看到什麼**：手機貼在冰箱上，拿商品對前鏡頭，條碼讀到，再拍日期，等幾秒後畫面出現日期，按確認，庫存列表多一筆。
- **我會問**：
  1. 3060 在學校實驗室，Pi 接在你們自己帶來的路由器上。**這台路由器的對外網路從哪來？** 校園網要不要網頁登入（captive portal）？沒有對外網路，Tailscale 就連不到 3060，第 2 步會直接變成 Tesseract，第 6 步就沒東西可秀了。
  2. Ollama 第一次請求要先把模型載進 VRAM，7B 視覺模型冷啟動很可能超過你們設的 20 秒逾時。demo 前有沒有先暖機、`keep_alive` 設多久？
  3. 前鏡頭讀點陣日期，E2 自己都寫「可能讀不清，要實測」，D1 的實測表也還沒做出來。你現場拿哪一件商品？有沒有在現場燈光下試過？
  4. 這一步跟 Linux 系統管理有什麼關係？
- **可能翻車**：上游網路不通（最可能）、模型冷啟動逾時、日期讀錯或模型編日期、Pi 3B 只有 2.4 GHz Wi-Fi，教室 2.4 GHz 很擠，上傳照片變慢。
- **展示的 Linux 技能**：**幾乎沒有**。這是網頁加機器學習的功能。勉強算 Tailscale（VPN 網路）的用途，但現場看不到任何設定或指令。

### 第 3 步：燈號（入庫明天到期的 → 10 秒內黃燈 → 取出 → 燈滅）

- **看到什麼**：入庫一件明天到期的商品，等最多 10 秒，黃色 LED 亮；取出後燈滅。
- **我會問**：
  1. 現況表寫「目前應亮紅燈（2 件過期）」。**紅燈已經亮著，黃燈看得出來嗎？取出那一件後，燈為什麼會「滅」？** 紅燈還會因為那 2 件過期品一直亮著。紅黃兩個燈的優先順序是怎麼定的？
  2. 「明天到期」是誰算的「明天」？Pi 3 **沒有 RTC**，現場路由器如果沒對外網路就沒有 NTP，開機時間只是 fake-hwclock 存的上次關機時間。`timedatectl` 給我看時區和同步狀態。
  3. GPIO 用什麼介面？kernel 6.18 下舊的 `/sys/class/gpio` 不能用（或編號已經變了），你們是 libgpiod 還是 gpiozero？pi 使用者為什麼有權限開 `/dev/gpiochip*`（gpio 群組）？
  4. 燈號服務的 log 呢？現況表寫「使用者服務的 journal 沒保存，查不到燈號 log」，那出事時怎麼查？
- **可能翻車**：紅燈蓋過黃燈、取出後燈不滅（還有過期品）、Pi 時鐘差一天導致不亮、實體燈根本沒看過（現況表寫「實體燈沒看到」）、杜邦線鬆脫。
- **展示的 Linux 技能**：Raspberry Pi／GPIO、systemd 服務。這是整場最像 LSA 的一步，但沒展示 journalctl，也沒講權限。

### 第 4 步：開門（按開門 → 指紋 → 門閂放開 → 關門自動上鎖）

- **看到什麼**：按「開門」，手機跳出指紋，伺服馬達轉動放開門閂，關門後門磁觸發又鎖上。
- **我會問**：
  1. 待決定第 5 點：**伺服馬達、門磁有了嗎？** 第 5 階段整段都還沒做。硬體都沒到，為什麼寫在劇本裡？
  2. 通行密鑰是綁網域的（RP ID）。README 寫的是「Face ID／指紋」，Face ID 是 iPhone。**冰箱上那支 Android 手機登記過通行密鑰了嗎？** 用 `pi.tail29f879.ts.net` 開網頁的話，通行密鑰不能用。
  3. 伺服馬達用什麼 PWM？Pi 3 的軟體 PWM 會抖，硬體 PWM 要 dtoverlay，你們用哪一種？
  4. 門磁的上拉電阻、彈跳（debounce）怎麼處理？
  5. 備案寫「放之前的 QR 開門示範影片」，那是 **QR 開門**，不是指紋開門，等於備案秀的是另一個功能。
- **可能翻車**：硬體沒到（最可能）、伺服馬達抽電讓 Pi 重開（F4 自己也寫了）、PWM 抖動、門磁誤判、指紋 prompt 跳不出來。
- **展示的 Linux 技能**：GPIO、systemd（F3 的獨立服務），**前提是做得出來**。目前什麼都沒有。

### 第 5 步：安全（電腦 `curl :5088` 被擋、`nft list ruleset` 的 counter 增加）

- **看到什麼**：筆電打 `curl http://192.168.1.110:5088`，連線卡住；Pi 上 `nft list ruleset` 看到 `Flask direct` 的 counter 往上跳。
- **我會問**：
  1. 規則是 `drop` 不是 `reject`，curl 會一直等到連線逾時（Linux 預設要等一兩分鐘）。你有加 `--connect-timeout 3` 嗎？不然 demo 現場就是大家盯著一個卡住的終端機。
  2. **你的筆電從哪個介面連？** `fridge.nft` 裡 `iifname "tailscale0" accept` 排在 5088 的 drop **前面**。只要筆電也在 tailnet，打 `100.101.12.49:5088` 就**直接通**，繞過 Caddy 的 HTTPS。C2（Flask 改聽 127.0.0.1）還沒做，現在這個洞是真的存在的。
  3. A2 說要把 rpcbind 停掉，停掉之後 111 那兩條規則就是死規則，要留嗎？
  4. 重開機規則還在嗎？現場 `systemctl status fridge-firewall` 和 `reboot` 給我看（keep.sh 有沒有真的跑過？現況寫的是「草稿……已自動撤銷」，表示**現在 Pi 上沒有防火牆**）。
  5. 你們有 log 前綴 `fridge-block-5088:`，為什麼不順便 `journalctl -k | grep fridge-block` 秀出來？
  6. SSH 只用金鑰（C3）呢？為什麼不當場用密碼登入被拒絕來證明？
- **可能翻車**：curl 卡住冷場；筆電剛好走 Tailscale，結果 curl **成功**；demo 前忘了跑 keep.sh，防火牆根本不在；counter 很小被一行行洗掉看不清。
- **展示的 Linux 技能**：nftables 防火牆，這是全場最紮實的一步。檔案本身寫得不錯：只管自己那張表、不 flush 掉 Tailscale 的規則、有 counter、有限速 log，試套時用 `systemd-run --on-active=180` 排自動撤銷，這點我會加分。

### 第 6 步：容錯（關掉 3060 的 Ollama → 再入庫 → 自動改用 Tesseract）

- **看到什麼**：有人把 3060 的 Ollama 關掉，再入庫一次，等比較久，Pi 用 Tesseract 讀出日期（或讀不出）。
- **我會問**：
  1. 3060 在實驗室、是 Windows（C4 寫 Windows 防火牆）。**demo 現場誰、怎麼去關 Ollama？** 遠端桌面？規劃沒寫。
  2. 關 Ollama 會讓連線馬上被拒（立刻 fallback）；Tailscale 斷線則要等滿 20 秒逾時。你示範的是哪一種？兩種的等待時間差很多。
  3. 為什麼不在 **Pi 上**用 nftables 加一條 output 規則擋掉往 3060 的 11434 來模擬故障？那才是 Linux 技能，而且不用碰遠端 Windows。
  4. Tesseract 讀點陣日期的準確度量過嗎？「慢但能用」的「能用」是怎麼證明的？Pi 上真的裝了 Tesseract 嗎？905 MB RAM 扣掉桌面 250 MB，跑 OCR 會不會被 OOM？
- **可能翻車**：沒人能即時去關 3060；Tesseract 讀錯，現場顯示亂碼日期；如果第 2 步就已經因為斷網走了 Tesseract，這一步就沒有對照。
- **展示的 Linux 技能**：很弱。容錯邏輯寫在 Flask 程式裡，是應用層的東西。Tesseract 是 Linux 套件，但只是 apt 裝一個程式。

### 劇本整體觀察

- 6 步裡，第 2、6 步（約 40% 的時間）在講辨識和 AI，**不是 LSA**；第 4 步硬體不存在。真正在展示 Linux 的只有第 3、5 步，第 1 步也勉強算。
- 第 7 節列了 9 個課程主題，但**劇本裡完全沒出現**的有：DNS、反向代理（Caddy）、SSH 金鑰、網路排錯、權限、journalctl、備份 timer。等於清單上寫了，現場卻看不到。

---

## 2. 我會問的前 5 個尖銳問題

| # | 問題 | 規劃裡有答案嗎？ |
|---|---|---|
| 1 | 筆電在 tailnet 裡打 `100.101.12.49:5088` 會怎樣？`iifname "tailscale0" accept` 在 5088 drop 之前，這不就是繞過 HTTPS 的洞？ | **沒有**。C2 能補，但還沒做；規劃沒發現這條規則順序的問題。 |
| 2 | 你們用 `systemctl --user`：開機沒人登入時服務會起來嗎？有開 linger 嗎？A1 不進桌面之後還會起來嗎？Caddy、防火牆、timer 為什麼不在清單裡？ | **沒有**。只寫了「開機自動起服務」，沒有 linger，user／system 服務也沒講清楚。 |
| 3 | 備案 B3 的 dnsmasq：你的 nftables **沒開 53 port**，手機的 DNS 查詢會被 policy drop 擋掉。手機又怎麼知道要用 Pi 當 DNS（路由器 DHCP 會發 Pi 當 DNS 嗎）？路由器沒對外網路時，Android 會把 Wi-Fi 標成「沒有網際網路」，會不會改走行動數據，結果根本連不到 192.168.1.110？ | **沒有**。B3 只寫了「Pi 上跑 dnsmasq」，沒跟防火牆對過，也沒寫手機端怎麼設。 |
| 4 | 紅燈已經因為 2 件過期品亮著，第 3 步的黃燈看得到嗎？取出後燈真的會滅嗎？Pi 沒 RTC，離線時「明天」是哪天？ | **沒有**。現況表自己寫了紅燈亮著，劇本卻假設燈會滅，兩邊互相矛盾。 |
| 5 | 現場路由器的對外網路從哪來？模型冷啟動超過 20 秒怎麼辦？第 6 步誰去關遠端 Windows 上的 Ollama？ | **部分有**。備案寫「斷網就自動用 Tesseract」，但這樣第 2、6 步就變成同一件事；冷啟動和誰去關 Ollama 都沒寫。 |

（第 6 題留著：伺服馬達和門磁都還沒買，第 4 步為什麼在劇本裡？規劃有自覺，列在待決定第 5 點，但劇本沒反映出來。）

---

## 3. Linux 內容評分（每項 0–3）

評分標準：0＝沒有；1＝規劃有寫但沒做或 demo 看不到；2＝有做、demo 看得到，但有明顯漏洞；3＝做好、驗過、demo 能證明。

| 課程主題 | 分數 | 理由 |
|---|---|---|
| systemd、journalctl | **2** | 燈號是 systemd 服務；防火牆 unit 寫得對（`DefaultDependencies=no`、`Before=network-pre.target`、oneshot＋`RemainAfterExit`）；`systemd-run` 排撤銷計時器很漂亮。扣分：user／system 服務混用、沒提 linger、journal 沒保存（A3 沒做）、劇本只有 `list-units`、備份 timer 沒做。 |
| 防火牆（nftables） | **2** | 全專題最紮實：只管自己的表、不 flush 掉 Tailscale 規則、counter＋限速 log、試套有自動撤銷，也有實測紀錄。扣分：`tailscale0` 全放行造成 5088 繞過；沒替 B3 開 53；**現在 Pi 上其實沒有防火牆**（只試套過，keep.sh 沒跑）。差一點就 3 分。 |
| SSH 金鑰 | **1** | C3 有寫（關密碼、刪過期金鑰），但沒做，劇本裡也沒有。 |
| DNS | **1** | 只出現在備案 B3，和防火牆互相衝突（53 沒開），手機端怎麼拿到 DNS 沒想過，劇本裡也沒有。Duck DNS 指向私有 IP 這件事本身沒拿來講。 |
| 反向代理 | **1** | Caddy 確實在跑 HTTPS，但劇本完全沒秀 Caddyfile、憑證、代理流程；憑證到期日沒查；目前 5088 在區網和 tailnet 都能繞過 Caddy；Tailscale Serve 是第二條繞過 Caddy 的路，也沒實測。 |
| 網路排錯 | **0** | 只有第 7 節一行「照這順序查」，沒有步驟、沒有指令、沒有 demo。 |
| 權限、使用者 | **1** | 寫了 `UMask=0077`、資料庫 600，但沒驗；user service 的說法和「以 pi 使用者執行」的寫法對不上；GPIO 群組權限沒提；共用手機指紋分不出人這點有自覺（F 節），算半個加分。 |
| Raspberry Pi、GPIO | **2** | 燈號服務已部署、接腳規劃有避開衝突、伺服馬達要另外供電和斷電不鎖都想到了（F4、F5）。扣分：實體燈沒看過、門閂硬體不存在、GPIO 介面和 PWM 方式沒寫。 |
| LDAP（選配） | 不計 | 規劃自己標「可選」，不扣分也不加分。 |
| **總分** | **10 / 24** | |

一句話總評：**防火牆那一包看得出真的懂，其他課程主題大多停在「規劃表上有一列」**。demo 時間大半花在 AI 辨識，那不是這門課要考的。

---

## 4. 最可能翻車的三件事與建議備案

### ① 現場網路：路由器對外網路、Tailscale 到 3060、DNS 備案（影響第 2、6 步，甚至整個 HTTPS）

- 為什麼會翻：路由器的對外網路來源沒定；校園網可能要網頁登入；模型冷啟動超過 20 秒；B3 的 dnsmasq 被自己的防火牆擋住（53 沒開）；Android 在「沒有網際網路」的 Wi-Fi 上可能改走行動數據；Pi 只有 2.4 GHz。
- 備案：
  - 對外網路固定用**組員手機熱點**接路由器 WAN，前一天在 demo 教室實測。
  - demo 前 5 分鐘先送一張照片給 Ollama 暖機，`keep_alive` 調長。
  - B3 真的要用的話：nftables 加 `ip saddr @lan4 udp dport 53 accept`（tcp 也要），路由器 DHCP 把 DNS 發成 192.168.1.110；手機關掉「私人 DNS」、關掉行動數據。**拔掉路由器 WAN 實測一次**。
  - 第 6 步改成在 **Pi 上**用 nftables 加一條 output reject 擋往 3060 的 11434，示範完再刪。不用碰遠端 Windows，又多秀一次 Linux 防火牆。

### ② 第 4 步門閂：硬體還不存在

- 為什麼會翻：伺服馬達、門磁沒買（待決定 5）、整個第 5 階段沒開始；伺服馬達抽電讓 Pi 重開；Android 手機的通行密鑰沒確認登記過；備案影片是 QR 開門，不是指紋。
- 備案：
  - 硬體來不及的話，**用一顆 LED（或繼電器）代表門閂**，保留「指紋 → Pi 驗證 → 門閂 systemd 服務 → GPIO」整條路，旁邊開 `journalctl -u fridge-door -f` 看到開鎖紀錄。這樣 Linux 的部分照樣秀得出來。
  - 重錄備案影片，要錄**指紋開門**。
  - demo 前在冰箱那支 Android 手機上實際登記一次通行密鑰，用 `carrotlsa.duckdns.org:8443` 打開，不要用 ts.net 網址。

### ③ 第 3 步燈號：紅燈蓋過黃燈、燈不滅、時鐘錯

- 為什麼會翻：資料庫裡已有 2 件過期品（紅燈常亮）；「取出 → 燈滅」只有在沒有其他過期或快過期品時才會發生；Pi 沒 RTC，離線時日期可能錯；實體燈沒人看過。
- 備案：
  - 寫一支 **demo 重設腳本**：備份資料庫、清空或改成乾淨的 demo 資料、重啟燈號服務。彩排和正式 demo 前都跑。
  - demo 前跑 `timedatectl` 確認時間和時區，有網路時確認 NTP 已同步。
  - 把燈號規則寫清楚（紅黃是各自獨立，還是有優先順序），講稿照實際規則講。
  - 旁邊開 `journalctl --user -u fridge-lights -f`（先做 A3），燈沒亮也能從 log 證明服務有在判斷。

（第 4 名：第 5 步 curl 卡住或走到 Tailscale 結果打通。加 `--connect-timeout 3`、先秀 `ip -br a` 證明筆電走的是 192.168.1.x，並且把 `tailscale0` 的放行收窄。）

---

## 5. 如果只能改三個地方

1. **劇本換成以 Linux 為主軸**：第 2、6 步合併成一步（約 1 分鐘，在 Pi 上用 nft 擋 3060 示範 fallback）。空出來的時間加一步「**換網路現場排錯**」：`ip -br a` → `ip route` → `resolvectl query carrotlsa.duckdns.org`（或 `dig`，順便秀 dnsmasq）→ `ss -tlnp`（看到 Flask 只聽 127.0.0.1、Caddy 聽 8443）→ `curl -I https://…:8443`（看 Caddy 憑證）。這樣一步就把 DNS、反向代理、網路排錯三個 0–1 分的主題補起來。
2. **防火牆和相關安全項目收尾**：`tailscale0` 不要全放行（只開 22／443，或在那條 accept 前先 drop 5088）；把 C2 做完；替 dnsmasq 開 53（只限 lan4）；**真的跑 keep.sh 並重開機驗證**；做完 C3，第 5 步現場示範密碼登入被拒、`journalctl -k | grep fridge-block` 看到被擋紀錄。
3. **systemd 統一並能證明自癒**：決定全部用系統服務（`User=pi`，權限說法才對得上）或 user service（那就要 `enable-linger`）；A3 journald 持久化；第 1 步改成 `systemctl list-units 'fridge*' caddy tailscaled fridge-firewall` ＋ `systemctl list-timers`（看到備份 timer），再 `systemctl kill` 燈號服務，現場看它被 `Restart=` 拉起來。這比單純 list-units 有說服力得多。
