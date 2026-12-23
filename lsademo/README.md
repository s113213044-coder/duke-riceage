# LSA 期末 Demo：以 Raspberry Pi 為主機的智慧冰箱

暨大 LSA-I（115-1）期末分組專題的 Linux 適配工作區。網站程式本體在 `D:\大三\fridge-inventory`（Flask＋SQLite），部署在 Raspberry Pi；這裡放的是**規劃**和 **Pi 上的系統設定**（防火牆、systemd 等）。

**從這裡開始**：[期末規劃.md](期末規劃.md)（架構、現況、適配清單、分階段、demo 劇本、待決定事項）

## 目錄結構

```
D:\lsademo\
├── README.md                本檔
├── 期末規劃.md              完整規劃
├── firewall\                Pi 防火牆（nftables）
│   ├── fridge.nft             規則：只管 inet fridge 表，不 flush（保留 Tailscale 規則）
│   ├── apply.sh               試套：3 分鐘後自動撤銷
│   ├── keep.sh                保留：裝成開機自動載入（有防呆：撤銷已觸發就停、要確認新 SSH 測過）
│   └── fridge-firewall.service
├── backup\                  資料庫每日備份、還原（shell＋tar＋systemd timer）
├── nfs-vm\                  第二份備份：3060 主機 VM 的 NFS（VM 安裝腳本、Pi 的通道服務、fstab、連 VM 用的 ssh_config）
├── open-fridge.cmd         筆電點兩下開冰箱網站（SSH 通道＋Edge，Pi 要用網路線接筆電）
├── telegram-bot\            Telegram bot：查過期、每日提醒（@duke_fridge_bot，Pi 上的 fridge-bot、fridge-remind.timer；名單在 ~/.config/fridge-bot.env）
├── 簡報\                    期末簡報 PPTX＋PDF（講稿在備忘稿）
├── 評審\                    Ang 與兩個 bot 對規劃的評價
└── 開發日誌\                做了什麼的紀錄，按月份分檔
```

## 機器

| 機器 | 位址 | 角色 |
|---|---|---|
| Raspberry Pi 3B | 內建 Wi-Fi 壞了，走網路線；網路孔固定帶 192.168.1.110（HTTPS 用），直連筆電用 169.254.253.35；Tailscale 100.101.12.49（組員的 tailnet）＋ `pi-ollama` 100.102.6.61（用戶的 tailnet） | 主機：網站、HTTPS、燈號、門閂 |
| 3060 主機（學校實驗室，`desktop-6shpsc9`） | 10.56.20.25（固定）；Tailscale 100.67.38.72 | Ollama `qwen3.5:9b`（有 vision）讀日期，選配；不用帶去 demo |
| Android 手機 | 同一台路由器 | 冰箱操控板 |

連 Pi：平常接黑色路由器（我不是傻屌）→ `ssh pi@192.168.1.110`；網路線直連筆電 → `ssh pi@169.254.253.35`
連 VM：`ssh -F D:\lsademo\nfs-vm\ssh_config fridge-vm`（筆電 → Pi → Tailscale → 主機 2222 → VM 22；VM 是 VirtualBox NAT，Ubuntu 26.04）

## 防火牆用法（在 Pi 上）

```bash
sudo bash ~/fridge-firewall/apply.sh   # 試套，3 分鐘後自動撤銷
sudo bash ~/fridge-firewall/keep.sh    # 用「新開的」SSH 測過才保留
sudo nft list table inet fridge        # 看規則和被擋的次數
sudo nft delete table inet fridge      # 臨時關掉（重開機會再載入）
sudo systemctl disable --now fridge-firewall.service   # 永久關掉
```

已裝成 `fridge-firewall.service`（開機載入 `/etc/nftables.d/fridge.nft`）。改規則：改本資料夾的 `fridge.nft` → 複製到 Pi → 重跑 apply.sh／keep.sh。

## 備份用法（在 Pi 上）

每天 03:30 由 `fridge-backup.timer` 自動備份到 `~/fridge-backups/`，留 7 份；關機錯過會在開機後補做。

```bash
systemctl --user start fridge-backup.service      # 馬上備份一次
systemctl --user list-timers fridge-backup.timer  # 看下次時間
~/.local/bin/fridge-restore.sh                    # 列出備份
~/.local/bin/fridge-restore.sh 備份檔             # 還原（會先問，也會留一份現在的資料）
```

每次備份會再抄一份到 VM 的 `/srv/fridge-backup`（Pi 上是 `/mnt/fridge-nfs`，用到才自動掛載）。路線：Pi `127.0.0.1:12049` → user 服務 `fridge-nfs-tunnel` → VM 2049；NFS 只分享給 VM 自己。主機或 VM 沒開時只做本機那份，不算失敗，漏掉的不會補抄。

## Pi 連 3060 的 Ollama

Pi 上的 user 服務 `ts-ollama`（`~/.config/systemd/user/ts-ollama.service`）是第二個 userspace Tailscale，加入用戶的 tailnet，UDP 41642。程式經 HTTP proxy `127.0.0.1:1056` 呼叫：

```bash
curl -x http://127.0.0.1:1056 http://100.67.38.72:11434/api/tags
```

網站（`fridge-inventory.service`）的設定在 `~/.config/systemd/user/fridge-inventory.service.d/ollama.conf`（`BARCODE_OLLAMA_URL`／`_PROXY`／`_MODEL`）。讀效期先問 qwen3.5:9b，連不到自動改用 Tesseract。檢查：`curl -sk https://carrotlsa.duckdns.org:8443/api/health` 的 `vision` 欄位。

## 規矩

- 改 Pi 之前先說要改什麼，等用戶同意
- 不用 Debian 預設的 `/etc/nftables.conf`（有 `flush ruleset`，會清掉 Tailscale 規則）
- Ollama 不對校園網路或 IPv6 開放，只走 Tailscale（校網直連 11434 已驗證被擋；IPv6 未驗）
