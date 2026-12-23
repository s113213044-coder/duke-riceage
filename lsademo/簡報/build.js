const SK=process.env.PPTX_SKILL; // pptx skill 的資料夾
const P=require("pptxgenjs"),React=require("react"),{renderToStaticMarkup:R}=require("react-dom/server"),sharp=require("sharp"),fa=require("react-icons/fa");
const {applyTheme}=require(SK+"/scripts/apply_theme.js");
const THEME={name:"Duke Fridge",headFontFace:"Microsoft JhengHei",bodyFontFace:"Microsoft JhengHei",colors:{dk1:"17322A",lt1:"FFFFFF",dk2:"0F3D2E",lt2:"E9F4EE",accent1:"1B6147",accent2:"E5484D",accent3:"F2B705",accent4:"3FA776",accent5:"3E5A50",accent6:"BFDCCD",hlink:"1B6147",folHlink:"3E5A50"}};
const p=new P(); p.layout="LAYOUT_WIDE"; p.theme={headFontFace:THEME.headFontFace,bodyFontFace:THEME.bodyFontFace}; p.title="Duke！飯糰硬成磚塊了你還不吃？"; p.author="LSA 第 1 組"; p.lang="zh-TW";
const C=p.SchemeColor,S=p.ShapeType;
const icon=async(n,c)=>"image/png;base64,"+(await sharp(Buffer.from(R(React.createElement(fa[n],{color:"#"+c,size:"256"})))).png().toBuffer()).toString("base64");
p.defineSlideMaster({title:"Cover",background:{color:C.text2},objects:[
 {placeholder:{options:{name:"title",type:"title",x:.9,y:2.0,w:11.5,h:1.5,fontSize:44,bold:true,color:C.background1,align:"left",valign:"middle",margin:0},text:""}},
 {placeholder:{options:{name:"body",type:"body",x:.9,y:3.6,w:11.5,h:.7,fontSize:22,color:C.accent6,align:"left",valign:"middle",margin:0},text:""}}]});
p.defineSlideMaster({title:"Content",background:{color:C.background1},slideNumber:{x:12.2,y:6.98,w:.6,h:.3,fontSize:11,color:C.accent5,align:"right"},objects:[
 {placeholder:{options:{name:"title",type:"title",x:.7,y:.45,w:11.9,h:.9,fontSize:32,bold:true,color:C.text2,align:"left",valign:"middle",margin:0},text:""}}]});
let sec="";const section=t=>{sec=t;p.addSection({title:t})};
const add=(m,t,n)=>{const s=p.addSlide({masterName:m,sectionTitle:sec});s.addText(t,{placeholder:"title"});s.addNotes(n);return s};
let k=0;const nm=x=>x+" "+(++k);
const T=(s,t,x,y,w,h,o={})=>s.addText(t,{isTextBox:true,x,y,w,h,margin:0,fontSize:16,color:C.text1,valign:"top",objectName:nm("Text"),...o});
const box=(s,x,y,w,h,f=C.background2,o={})=>s.addShape(S.roundRect,{x,y,w,h,rectRadius:.1,fill:{color:f},line:{color:f,width:0},objectName:nm("Card"),...o});
const node=(s,t,x,y,w,h,f,c,o={})=>s.addText(t,{shape:S.roundRect,rectRadius:.1,x,y,w,h,fill:{color:f},color:c,fontSize:15,align:"center",valign:"middle",margin:.06,objectName:nm("Node"),...o});
const line=(s,x1,y1,x2,y2,o={})=>s.addShape(S.line,{x:Math.min(x1,x2),y:Math.min(y1,y2),w:Math.abs(x2-x1),h:Math.abs(y2-y1),flipH:x2<x1,flipV:y2<y1,line:{color:C.accent5,width:2,endArrowType:"triangle",...o},objectName:nm("Arrow")});
const dot=(s,x,y,d,c)=>s.addShape(S.ellipse,{x,y,w:d,h:d,fill:{color:c},line:{color:c,width:0},objectName:nm("Light")});
const ic=async(s,n,x,y,d=.75,bg=C.accent1)=>{dot(s,x,y,d,bg);s.addImage({data:await icon(n,"FFFFFF"),x:x+d*.25,y:y+d*.25,w:d*.5,h:d*.5,altText:n.replace("Fa",""),objectName:nm("Icon")})};
const lights=(s,x,y,d)=>[C.accent2,C.accent3,C.accent4].forEach((c,i)=>dot(s,x+i*d*1.45,y,d,c));
const row=(a,o={})=>a.map((t,i)=>({text:t,options:{bold:i==0,...o}}));
(async()=>{
section("為什麼做"); let s;
s=add("Cover","Duke！飯糰硬成磚塊了你還不吃？","大家好，我們是第 1 組。我們用一台 Raspberry Pi，做了一個會提醒你東西快過期的智慧冰箱。");
s.addText("用 Raspberry Pi 當主機的智慧冰箱",{placeholder:"body"}); lights(s,.9,1.25,.42);
T(s,"LSA 期末專題　第 1 組",.9,5.5,11,.4,{fontSize:18,bold:true,color:C.background1});
T(s,"鄧俞明　謝翰程　羅慶豐　許恩齊　李嘉鋒",.9,5.98,11,.4,{fontSize:18,color:C.accent6});

s=add("Content","東西放進冰箱，就忘了什麼時候過期","大家應該都有這個經驗：東西買回來放進冰箱，再看到的時候已經過期了。原因有三個：日期印得小又難讀、不會每天打開檢查、共用冰箱不知道是誰的。所以我們針對這三件事各做了一個解法。");
{const d=[["FaSearch","日期又小又難讀","每件都要翻包裝找日期，印法也都不一樣","拍一張照\nAI 幫你讀日期"],["FaBell","沒有人每天檢查","想起來的時候，已經過期了","紅黃燈\n＋每天早上 Telegram 提醒"],["FaUsers","共用冰箱分不清","不知道是誰的，也不敢丟","每件都有主人\n私人物品只有自己看得到"]];
for(let i=0;i<3;i++){const x=.7+i*4.07;box(s,x,1.75,3.77,4.7);await ic(s,d[i][0],x+.35,2.1);T(s,d[i][1],x+.35,3.1,3.1,.45,{fontSize:22,bold:true});T(s,d[i][2],x+.35,3.65,3.1,.8,{color:C.accent5});node(s,d[i][3],x+.3,4.95,3.17,1.15,C.accent1,C.background1,{fontSize:17,bold:true,margin:.12})}}

s=add("Content","拍兩張照就能入庫，之後交給系統提醒","使用流程只有四步：先掃條碼，知道是什麼商品；再拍日期，AI 讀出來；使用者看過按確認才會存進資料庫；之後快過期就亮燈、傳 Telegram。重點是第三步，AI 可能會看錯，所以一定要人確認。");
{const d=[["掃條碼","手機鏡頭對準條碼，自動查出商品"],["拍日期","3060 主機上的 AI 讀出有效日期"],["人確認才入庫","AI 可能看錯，所以最後由人決定"],["自動提醒","2 天內到期亮黃燈，過期亮紅燈"]];
d.forEach((a,i)=>{const y=1.75+i*1.2;s.addText(String(i+1),{shape:S.ellipse,x:.7,y:y,w:.72,h:.72,fill:{color:i==2?C.accent3:C.accent1},color:i==2?C.text1:C.background1,fontSize:22,bold:true,align:"center",valign:"middle",margin:0,objectName:nm("Step")});T(s,a[0],1.75,y-.04,6,.42,{fontSize:22,bold:true});T(s,a[1],1.75,y+.42,6,.4,{color:C.accent5,fontSize:17})});
box(s,8.6,1.5,3.1,5.35);s.addImage({path:"phone.png",x:9.0,y:1.68,w:2.3,h:2.3*844/391,altText:"網站手機畫面：拍攝有效日期",objectName:"Phone screenshot"})}

section("怎麼做的");
s=add("Content","Pi 是中心，AI 主機關掉也能用","這是整體架構。中間的 Raspberry Pi 是主機，網站、資料庫、燈號、bot 都在上面。右邊是學校的 3060 主機，負責 AI 和存第二份備份，兩邊用 Tailscale 加密連線。重點是主機只是幫忙：它關掉，網站照樣能用，讀日期會改用 Pi 自己的文字辨識。");
{box(s,3.75,1.6,5.35,5.0);T(s,"Raspberry Pi 3B（主機）",3.95,1.72,5,.4,{fontSize:18,bold:true,align:"center"});
node(s,"Caddy　HTTPS 入口",4.1,2.3,4.65,.62,C.accent1,C.background1);node(s,"Flask 網站",4.1,3.3,4.65,.62,C.accent1,C.background1);node(s,"SQLite 資料庫",4.1,4.3,4.65,.62,C.text2,C.background1,{bold:true});
line(s,6.42,2.92,6.42,3.28);line(s,6.42,3.92,6.42,4.28);
[["燈號",4.1],["Telegram bot",5.7],["每日備份",7.3]].forEach(a=>{node(s,a[0],a[1],5.5,1.45,.75,C.background1,C.text1,{fontSize:14,line:{color:C.accent4,width:1.5}});line(s,a[1]+.72,4.92,a[1]+.72,5.48)});
node(s,"手機瀏覽器\n同一個 Wi-Fi",.7,2.1,2.0,1.0,C.accent6,C.text1);line(s,2.7,2.6,4.08,2.6);
node(s,"手機 Telegram\n哪裡都能查",.7,5.38,2.0,1.0,C.accent6,C.text1);
s.addShape(S.line,{x:2.7,y:6.05,w:.55,h:0,line:{color:C.accent5,width:2},objectName:"Bot link a"});s.addShape(S.line,{x:3.25,y:6.05,w:0,h:.72,line:{color:C.accent5,width:2},objectName:"Bot link b"});s.addShape(S.line,{x:3.25,y:6.77,w:3.17,h:0,line:{color:C.accent5,width:2},objectName:"Bot link c"});line(s,6.42,6.77,6.42,6.27);
box(s,10.35,2.2,2.3,3.7,C.accent6);T(s,"學校 3060 主機",10.35,2.35,2.3,.4,{bold:true,align:"center"});node(s,"Ollama\nqwen3.5:9b",10.55,2.95,1.9,1.05,C.background1,C.text1);node(s,"Linux VM\nNFS 備份",10.55,4.5,1.9,1.05,C.background1,C.text1);
line(s,9.1,3.48,10.33,3.48,{beginArrowType:"triangle"});line(s,9.1,5.02,10.33,5.02);T(s,"Tailscale\n加密連線",9.14,3.88,1.17,.7,{fontSize:14,align:"center",color:C.accent5})}

s=add("Content","每個功能都是獨立的 systemd 服務","我們把每個功能拆成一個 systemd 服務，壞一個不會拖垮全部，開機也會自動啟動。定時的工作用 timer，例如每天三點半備份、八點提醒。現場可以用 systemctl --user list-units 看到它們都在跑。");
{const h=o=>({bold:true,color:C.background1,fill:{color:C.accent1},...o});const r=[[{text:"服務",options:h()},{text:"做什麼",options:h()},{text:"類型",options:h()}],
...[["fridge-inventory","冰箱網站（Flask）","一直執行"],["fridge-lan-https","Caddy 反向代理，提供 HTTPS","一直執行"],["fridge-lights","每 10 秒看資料庫，控制紅黃燈","一直執行"],["fridge-bot","Telegram 查詢","一直執行"],["ts-ollama","連到學校主機的 Tailscale","一直執行"],["fridge-nfs-tunnel","到備份 VM 的 SSH 通道","一直執行"],["fridge-backup.timer","每天 03:30 備份","定時"],["fridge-remind.timer","每天 08:00 傳過期提醒","定時"]].map((a,i)=>row(a,{fill:{color:i%2?C.background1:C.background2}}))];
s.addTable(r,{x:.7,y:1.6,w:11.9,colW:[3.6,6.2,2.1],rowH:.47,fontSize:16,color:C.text1,valign:"middle",border:{type:"none"},margin:[0,.15,0,.15],objectName:"Services table"});
T(s,[{text:"為什麼拆開？",options:{bold:true}},{text:"　壞一個不影響其他；當掉會自動重啟；開機不用登入就會啟動。"}],.7,6.2,11.5,.4,{fontSize:17})}

s=add("Content","防火牆只留必要入口，網站躲在 Caddy 後面","安全方面有兩層。第一層是 nftables 防火牆：只開 SSH 跟網站的 8443，Flask 的 5088 從外面連不到。第二層是反向代理：使用者連的是 Caddy，由它處理 HTTPS，再轉給本機的 Flask。Telegram bot 是 Pi 主動往外連，所以不用多開任何 port。");
{node(s,"使用者",.7,2.0,1.9,.95,C.accent6,C.text1,{fontSize:18});node(s,"nftables\n防火牆",3.65,2.0,2.1,.95,C.accent2,C.background1,{fontSize:18,bold:true});node(s,"Caddy :8443\n處理 HTTPS",6.8,2.0,2.4,.95,C.accent1,C.background1,{fontSize:18});node(s,"Flask :5088\n只接 Caddy 轉來的",10.2,2.0,2.4,.95,C.text2,C.background1,{fontSize:16});line(s,2.6,2.47,3.62,2.47);line(s,5.75,2.47,6.77,2.47);line(s,9.2,2.47,10.17,2.47);
[["放行",C.accent4,[["22","SSH 遠端管理（只收區網、網路線、Tailscale）"],["8443","冰箱網站 HTTPS（只收區網）"]]],["擋掉",C.accent2,[["5088","Flask 直連，避免繞過 HTTPS"],["111","rpcbind，用不到的服務"]]]].forEach((g,i)=>{const x=.7+i*6.1;box(s,x,3.65,5.8,2.75);dot(s,x+.35,3.96,.26,g[1]);T(s,g[0],x+.75,3.87,3,.45,{fontSize:22,bold:true});g[2].forEach((a,j)=>{T(s,a[0],x+.35,4.6+j*.85,1.05,.45,{fontSize:24,bold:true,valign:"middle"});T(s,a[1],x+1.5,4.52+j*.85,4.05,.62,{fontSize:16,valign:"middle"})})})}

s=add("Content","AI 讀日期 11 張全對，連不到就改用文字辨識","我們用 11 張測試照片比較，其中 5 張是最難的透明包裝。學校主機的 AI 模型全部讀對，每張大約 1 到 2 秒；只用 Pi 本機的文字辨識 Tesseract，只對 4 張，而且最慢要將近一分鐘。所以平常用 AI，主機連不到時才自動改用 Tesseract。這些是我們自己做的測試圖，不代表所有包裝都能讀對。");
{const f={catAxisLabelFontFace:"+mn-lt",valAxisLabelFontFace:"+mn-lt",dataLabelFontFace:"+mn-lt",titleFontFace:"+mn-lt"};
s.addChart(p.charts.BAR,[{name:"讀對張數",labels:["3060 主機 AI（qwen3.5:9b）","Pi 本機文字辨識（Tesseract）"],values:[11,4]}],{x:.7,y:1.6,w:6.9,h:4.4,barDir:"bar",barGapWidthPct:60,chartColors:[THEME.colors.accent1],showTitle:true,title:"讀對的張數（共 11 張）",titleFontSize:18,titleColor:C.text1,showValue:true,dataLabelPosition:"outEnd",dataLabelFontSize:24,dataLabelFontBold:true,dataLabelColor:C.text1,catAxisLabelFontSize:15,catAxisLabelColor:C.text1,catAxisOrientation:"maxMin",valAxisHidden:true,valAxisMinVal:0,valAxisMaxVal:12,valGridLine:{style:"none"},catGridLine:{style:"none"},showLegend:false,altText:"AI 讀對 11 張，Tesseract 讀對 4 張",objectName:"Accuracy chart",...f});
box(s,8.0,1.6,4.6,2.05);T(s,"1.2–2.3 秒",8.3,1.8,4,.7,{fontSize:36,bold:true,color:C.accent1});T(s,"AI 讀一張",8.3,2.75,4,.4,{fontSize:17});
box(s,8.0,3.95,4.6,2.05);T(s,"3–56 秒",8.3,4.15,4,.7,{fontSize:36,bold:true,color:C.accent2});T(s,"Pi 本機文字辨識讀一張",8.3,5.1,4,.4,{fontSize:17});
T(s,"測試照片：6 張一般＋5 張透明包裝，都是自製測試圖",.7,6.3,11.9,.35,{fontSize:14,color:C.accent5})}

s=add("Content","用 Telegram 問冰箱，日期一定從資料庫來","人不在冰箱旁邊，也可以用 Telegram 問。你可以直接打字，本地模型負責聽懂你在問哪一樣東西，但日期不是模型回答的，是程式去資料庫查的，所以模型不會編一個日期出來。主機關掉的時候，指令一樣能用。");
{box(s,.7,1.6,5.5,5.1);s.addImage({path:"tg_remind.png",x:.95,y:1.85,w:5,h:5*94/430,altText:"Telegram 每日提醒畫面",objectName:"Reminder screenshot"});T(s,"每天早上自動提醒",.95,3.02,5,.35,{fontSize:14,color:C.accent5,align:"center"});s.addImage({path:"tg_ask.png",x:.95,y:3.65,w:5,h:5*182/430,altText:"Telegram 詢問冰箱內容的對話",objectName:"Question screenshot"});T(s,"直接打字也聽得懂",.95,5.95,5,.35,{fontSize:14,color:C.accent5,align:"center"});
const d=[["FaBrain","模型只負責聽懂問題","日期由程式查資料庫，不會編造"],["FaLock","只回名單上的人","私人物品只有主人私訊才看得到"],["FaPlug","不用開任何連接埠","Pi 主動往外問 Telegram 有沒有新訊息"],["FaPowerOff","主機關機也能查","/expiring、/all、/find 不需要 AI"]];
for(let i=0;i<4;i++){const y=1.7+i*1.27;await ic(s,d[i][0],6.75,y,.8);T(s,d[i][1],7.85,y-.02,4.8,.42,{fontSize:20,bold:true});T(s,d[i][2],7.85,y+.44,4.8,.4,{color:C.accent5})}}

s=add("Content","每天備份兩份，主機斷線也不會卡住","資料庫每天三點半自動備份。先用 SQLite 的備份功能複製，再檢查、壓縮，本機留七份，然後經過 SSH 通道抄一份到學校主機 VM 的 NFS。我們實際測過斷線：本機備份還是成功，網站也沒受影響。");
{[["SQLite 複製\n＋完整性檢查",C.text2,C.background1],["tar.gz 壓縮\nPi 留 7 份",C.accent1,C.background1],["SSH 通道\n走 Tailscale",C.accent6,C.text1],["VM 的 NFS\n第二份",C.accent1,C.background1]].forEach((a,i)=>{const x=.7+i*3.15;node(s,a[0],x,1.75,2.45,1.15,a[1],a[2],{fontSize:18,bold:true});if(i<3)line(s,x+2.45,2.32,x+3.12,2.32)});
T(s,"實際測過的情況",.7,3.4,8,.45,{fontSize:22,bold:true});
[["兩份一樣嗎","SHA-256 相同，解壓後資料庫檢查通過"],["備份時主機斷線","本機那份成功，網站照常回應"],["Pi 重新開機","通道和掛載自動恢復"]].forEach((a,i)=>{const x=.7+i*4.07;box(s,x,4.05,3.77,2.1);dot(s,x+.3,4.4,.26,C.accent4);T(s,a[0],x+.7,4.3,2.9,.45,{fontSize:19,bold:true});T(s,a[1],x+.3,4.98,3.2,.9)})}

section("學到什麼");
s=add("Content","最花時間的是排錯：一層一層往下查","做的過程中踩了很多坑。最大的是 Pi 突然連不上，我們從 IP、防火牆一路查到核心訊息，才發現是內建 Wi-Fi 晶片沒反應，很可能是硬體壞了，所以改用網路線。另外也發現金鑰的 restrict 設定其實不會擋指令，是實際測試才抓到的。學到的是：設定寫完要真的去試，不能假設它有效。");
{const h={bold:true,color:C.background1,fill:{color:C.accent1}};const r=[["遇到什麼","怎麼查到的","怎麼解決"].map(t=>({text:t,options:h})),
...[["Pi 突然連不上 Wi-Fi","核心訊息出現 mmc1 初始化失敗，系統沒有 wlan0","很可能是晶片壞了，改走網路線"],["接了網路線還是連不到 SSH","查 nftables 規則，SSH 只收 Wi-Fi 那個網段","加一條規則，放行網路線的 22"],["備份金鑰竟然能執行指令","拿那把金鑰實際登入測試","加上強制命令 nologin，只准連 NFS"],["AI 第一次回答會逾時","用真的模型測，載入超過 10 秒","先確認主機有開，再多等一下"]].map((a,i)=>row(a,{fill:{color:i%2?C.background1:C.background2}}))];
s.addTable(r,{x:.7,y:1.65,w:11.9,colW:[3.5,4.5,3.9],rowH:[.5,.9,.9,.9,.9],fontSize:16,color:C.text1,valign:"middle",border:{type:"none"},margin:[0,.15,0,.15],objectName:"Troubleshooting table"});
T(s,"心得：設定寫完要實際去試，不能假設它有效",.7,6.15,11.9,.45,{fontSize:20,bold:true,color:C.accent1})}

s=add("Content","把 LSA 學到的東西串成一個系統","這頁整理我們用到哪些 Linux 內容。左邊是服務和網路，右邊是安全和資料。它們不是分開的作業，而是同一個系統裡互相配合。");
{const d=[["FaCogs","systemd","服務、timer、journalctl 看紀錄"],["FaShieldAlt","防火牆","nftables 只開必要的 port"],["FaExchangeAlt","反向代理與 HTTPS","Caddy 轉給 Flask，憑證自動續期"],["FaKey","SSH","金鑰登入、通道、限制金鑰權限"],["FaNetworkWired","網路與 VPN","固定 IP、DNS、Tailscale"],["FaHdd","NFS 與掛載","fstab 自動掛載，斷線不卡住"],["FaTerminal","Shell script","備份、還原、保留 7 份"],["FaUserLock","權限","一般使用者執行，密鑰檔 600"],["FaMicrochip","Raspberry Pi","GPIO 控制紅黃 LED"]];
for(let i=0;i<9;i++){const x=.7+(i%3)*4.07,y=1.65+Math.floor(i/3)*1.68;box(s,x,y,3.77,1.4);await ic(s,d[i][0],x+.22,y+.35,.7);T(s,d[i][1],x+1.12,y+.25,2.55,.4,{fontSize:18,bold:true});T(s,d[i][2],x+1.12,y+.68,2.55,.6,{fontSize:14,color:C.accent5})}}

section("現場展示");
s=add("Content","現場 Demo","接下來現場示範。順序是：先看服務都在跑，再從手機拍照入庫，接著看燈號，然後用 Telegram 問冰箱，最後示範防火牆擋住 5088。【上台前】先把過期的示範鮮奶取出，不然紅燈會一直蓋過黃燈；先問一次 bot 讓模型載入，第一題才不會等太久。");
{const d=[["FaServer","看服務","systemctl --user list-units 'fridge*'"],["FaCamera","拍照入庫","掃條碼 → 拍日期 → 確認"],["FaLightbulb","看燈號","快過期亮黃燈，過期亮紅燈"],["FaTelegramPlane","問 Telegram","「牛奶還能喝嗎？」"],["FaShieldAlt","試著繞過防火牆","curl -m 3 http://192.168.1.110:5088"]];
for(let i=0;i<5;i++){const y=1.6+i*1.03;box(s,.7,y,11.9,.86);await ic(s,d[i][0],.95,y+.12,.62);T(s,(i+1)+"　"+d[i][1],1.9,y,3.6,.86,{fontSize:21,bold:true,valign:"middle"});T(s,d[i][2],5.6,y,6.8,.86,{fontSize:17,valign:"middle",color:C.accent5})}}

s=add("Content","還沒做完的，和下一步","最後老實說還沒做完的部分：門閂還沒有裝上去；AI 主機在學校，VM 重開後要手動打開；網站的登入保護更新已經寫好，還沒部署。下一步會先把安全更新放上去，再接門閂。");
{box(s,.7,1.65,5.8,4.3);box(s,6.8,1.65,5.8,4.3,C.accent1);T(s,"目前的限制",1.05,1.95,5,.5,{fontSize:24,bold:true});T(s,"下一步",7.15,1.95,5,.5,{fontSize:24,bold:true,color:C.background1});
const l=a=>a.map((t,i)=>({text:t,options:{bullet:true,breakLine:i<a.length-1}}));
T(s,l(["門閂還沒接上，目前只有燈號","主機上的 VM 重開後要手動啟動","AI 可能讀錯，所以一定要人確認","Pi 只有網路線能用"]),1.05,2.75,5.1,3.2,{fontSize:19,paraSpaceAfter:20});
T(s,l(["部署登入鎖定、註冊邀請碼等安全更新","接上門閂，用自己手機的指紋開門","換 USB Wi-Fi 網卡，不再綁網路線","拿更多真實包裝測試 AI"]),7.15,2.75,5.1,3.2,{fontSize:19,paraSpaceAfter:20,color:C.background1})}

s=add("Cover","謝謝大家，別讓飯糰變磚塊","謝謝大家，歡迎提問。");s.addText("歡迎提問",{placeholder:"body"});lights(s,.9,1.25,.42);
T(s,"github.com/s113213044-coder/duke-riceage",.9,5.7,11,.4,{fontSize:18,color:C.accent6});
await p.writeFile({fileName:"duke.pptx"});await applyTheme("duke.pptx",THEME);console.log("built")})();
