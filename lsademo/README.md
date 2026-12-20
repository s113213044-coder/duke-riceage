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
│   ├── keep.sh                保留：裝成開機自動載入
│   └── fridge-firewall.service
└── 開發日誌\                做了什麼的紀錄，按月份分檔
```

## 機器

| 機器 | 位址 | 角色 |
|---|---|---|
| Raspberry Pi 3B | 192.168.1.110（固定）、Tailscale 100.101.12.49 | 主機：網站、HTTPS、燈號、門閂 |
| 3060 主機（學校實驗室） | 10.56.20.25（固定） | Ollama 千問視覺模型，選配 |
| Android 手機 | 同一台路由器 | 冰箱操控板 |

連 Pi：`ssh pi@192.168.1.110`（電腦要在同一台路由器底下）

## 防火牆用法（在 Pi 上）

```bash
sudo bash ~/fridge-firewall/apply.sh   # 試套，3 分鐘後自動撤銷
sudo bash ~/fridge-firewall/keep.sh    # 確認沒問題才保留
sudo nft delete table inet fridge      # 臨時關掉
```

## 規矩

- 改 Pi 之前先說要改什麼，等用戶同意
- 不用 Debian 預設的 `/etc/nftables.conf`（有 `flush ruleset`，會清掉 Tailscale 規則）
- Ollama 不對校園網路或 IPv6 開放，只讓 Pi 的 Tailscale IP 連
