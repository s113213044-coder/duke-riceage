#!/usr/bin/env python3
"""冰箱 Telegram bot：查什麼時候過期、每天提醒。只用 Python 內建套件。

  fridge-bot.py            一直執行，回答訊息（fridge-bot.service）
  fridge-bot.py --remind   傳一次過期提醒就結束（fridge-remind.timer）

日期一律從資料庫拿（唯讀）；模型只用來聽懂使用者在問哪一項，連不到就改用關鍵字。

環境變數（放在 ~/.config/fridge-bot.env，權限 600）：
  TELEGRAM_TOKEN   BotFather 給的 token
  TELEGRAM_USERS   允許的人，「Telegram 編號:網站帳號」，用空白隔開，例如 111:ming 222:hua
                   只寫編號也可以，那個人就只看得到共用的東西
"""
import json
import logging
import os
import signal
import sqlite3
import sys
import time
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener, urlopen
from zoneinfo import ZoneInfo

SOON_DAYS = 2           # 跟黃燈一樣：今天到 2 天後
POLL_SECONDS = 50
MODEL_TIMEOUT = 40      # 模型閒置後重新載入要十幾秒
PROBE_TIMEOUT = 4       # 先確認主機有開，沒開就不用等 40 秒
MODEL_RETRY_AFTER = 60  # 模型失敗後，這段時間內直接用關鍵字
CONFIG_ERROR = 78       # systemd 看到這個代碼就不再重啟

API = os.environ.get("TELEGRAM_API", "https://api.telegram.org").rstrip("/")
DB = Path(os.environ.get("FRIDGE_DB") or Path.home() / "barcode-demo/demo.sqlite3")
OLLAMA_URL = os.environ.get("BARCODE_OLLAMA_URL", "").rstrip("/")
OLLAMA_PROXY = os.environ.get("BARCODE_OLLAMA_PROXY", "")
OLLAMA_MODEL = os.environ.get("BARCODE_OLLAMA_MODEL", "qwen3.5:9b")

HELP = """可以這樣問我：
/expiring　已過期和 2 天內到期的
/all　冰箱裡全部的東西
/find 鮮奶　找某一樣
也可以直接打字，例如「鮮奶什麼時候過期？」

別人的私人物品不會顯示。"""
COMMANDS = [
    {"command": "expiring", "description": "已過期和快過期的"},
    {"command": "all", "description": "冰箱裡全部的東西"},
    {"command": "find", "description": "找某一樣，例如 /find 鮮奶"},
    {"command": "help", "description": "使用說明"},
]
SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["item", "expiring", "all", "other"]},
        "names": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["intent", "names"],
}
_model_skip_until = 0.0


def today():
    return datetime.now(ZoneInfo("Asia/Taipei")).date()


def parse_users(text):
    users = {}
    for entry in text.split():
        number, _, account = entry.partition(":")
        users[int(number)] = account or None
    return users


# ---------- 資料庫 ----------

def load_items(account, shared_only=False):
    """這個人看得到的東西：共用的，加上自己的私人物品。快到期的排前面。"""
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True, timeout=5)) as conn:
        rows = conn.execute(
            """SELECT active_inventory.name, active_inventory.expiry_date, accounts.username
               FROM active_inventory
               LEFT JOIN accounts ON accounts.account_id = active_inventory.owner_id
               WHERE active_inventory.owner_id IS NULL OR (? AND accounts.username = ?)""",
            (not shared_only and account is not None, account),
        ).fetchall()
    items = []
    for name, expiry, owner in rows:
        try:
            day = date.fromisoformat(expiry) if expiry else None
        except ValueError:
            day = None
        items.append({"name": name, "day": day, "private": owner is not None})
    return sorted(items, key=lambda item: (item["day"] is None, item["day"] or date.max, item["name"]))


def describe(item, now):
    label = item["name"] + ("（私人）" if item["private"] else "")
    if item["day"] is None:
        return f"⚪ {label}：沒有登記有效日期"
    left = (item["day"] - now).days
    when = item["day"].isoformat()
    if left < 0:
        return f"🔴 {label}：{when}，過期 {-left} 天"
    if left == 0:
        return f"🟡 {label}：{when}，今天到期"
    return f"{'🟡' if left <= SOON_DAYS else '🟢'} {label}：{when}，還有 {left} 天"


def due(items, now):
    return [item for item in items if item["day"] and (item["day"] - now).days <= SOON_DAYS]


def listing(title, items, empty):
    now = today()
    return "\n".join([title, *(describe(item, now) for item in items)]) if items else empty


# ---------- 聽懂問題 ----------

def ask_model(text, names):
    """回傳 (intent, names)；沒設定、連不到或答案不合格都回傳 None。"""
    global _model_skip_until
    if not OLLAMA_URL or time.monotonic() < _model_skip_until:
        return None
    prompt = (
        "你負責判斷使用者想查冰箱的什麼，只回 JSON，不要回答日期。\n"
        "intent：item＝問某樣指名的東西（包括它何時到期、還能不能吃、有沒有；清單裡沒有的食物也算）；expiring＝沒有指名，問哪些過期或快過期；all＝問冰箱有什麼；other＝跟冰箱無關。\n"
        "names：intent 是 item 時，從清單裡逐字挑出符合的名稱（例如問牛奶，鮮奶也算），沒有就留空陣列。\n"
        f"清單：{json.dumps(names, ensure_ascii=False)}\n"
        f"使用者：{json.dumps(text, ensure_ascii=False)}"
    )
    body = json.dumps({
        "model": OLLAMA_MODEL, "prompt": prompt, "format": SCHEMA, "think": False,
        "stream": False, "keep_alive": "30m", "options": {"temperature": 0},
    }).encode()
    opener = build_opener(ProxyHandler({"http": OLLAMA_PROXY} if OLLAMA_PROXY else {}))
    try:
        with opener.open(OLLAMA_URL + "/api/version", timeout=PROBE_TIMEOUT) as response:
            json.load(response)
        request = Request(OLLAMA_URL + "/api/generate", data=body,
                          headers={"Content-Type": "application/json"})
        with opener.open(request, timeout=MODEL_TIMEOUT) as response:
            answer = json.loads(json.load(response)["response"])
        intent, picked = answer["intent"], answer["names"]
        if intent not in SCHEMA["properties"]["intent"]["enum"] or not isinstance(picked, list):
            raise ValueError("unexpected answer")
    except (OSError, ValueError, KeyError, TypeError) as failure:
        logging.warning("模型不能用，改用關鍵字：%s", failure)
        _model_skip_until = time.monotonic() + MODEL_RETRY_AFTER
        return None
    picked = [name for name in names if name in picked]
    if intent == "expiring" and picked:   # 「可樂什麼時候到期」是問可樂，不是問全部
        intent = "item"
    return intent, picked


def search(items, word):
    word = word.casefold().strip()
    return [item for item in items if word and word in item["name"].casefold()]


def keyword_match(items, text):
    """模型不能用時：名稱裡任兩個連續的字有出現在問題裡就算。"""
    text = text.casefold()

    def hit(name):
        name = "".join(ch for ch in name.casefold() if ch.isalnum())
        return any(name[i:i + 2] in text for i in range(len(name) - 1))
    return [item for item in items if hit(item["name"])]


def answer(text, items):
    text = text.strip()
    command, _, rest = text.partition(" ")
    command = command.split("@")[0].lower()
    all_reply = lambda: listing("冰箱裡有：", items, "冰箱裡沒有你看得到的東西。")
    due_reply = lambda: listing("已過期和快過期的：", due(items, today()), "沒有過期或 2 天內到期的東西 👍")

    if command in ("/start", "/help"):
        return HELP
    if command == "/all":
        return all_reply()
    if command == "/expiring":
        return due_reply()
    if command == "/find":
        if not rest.strip():
            return "要找什麼？例如：/find 鮮奶"
        return listing("找到：", search(items, rest), f"冰箱裡找不到「{rest.strip()[:30]}」。")
    if command.startswith("/"):
        return "我不認得這個指令。\n\n" + HELP

    result = ask_model(text[:300], sorted({item["name"] for item in items}))
    if result:
        intent, names = result
        if intent == "all":
            return all_reply()
        if intent == "expiring":
            return due_reply()
        if intent == "other":
            return "我只會查冰箱裡的東西。\n\n" + HELP
        found = [item for item in items if item["name"] in names]
    else:
        found = keyword_match(items, text)
        if not found and "過期" in text and any(word in text for word in ("什麼東西", "哪些", "哪個", "有沒有", "快")):
            return due_reply()
    return listing("找到：", found, "冰箱裡找不到你問的東西。用 /all 可以看全部。")


# ---------- Telegram ----------

def telegram(method, http_timeout=20, **params):
    request = Request(f"{API}/bot{os.environ['TELEGRAM_TOKEN']}/{method}",
                      data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=http_timeout) as response:
        return json.load(response)["result"]


def send(chat, text):
    for start in range(0, len(text), 4000):   # Telegram 一則上限 4096 字
        telegram("sendMessage", chat_id=chat, text=text[start:start + 4000])


def handle(update, users):
    message = update.get("message") or {}
    sender, chat, text = message.get("from", {}).get("id"), message.get("chat", {}), message.get("text")
    if not text:
        return
    if sender not in users:
        logging.warning("不在名單上，沒有回覆。Telegram 編號：%s", sender)
        return
    try:
        telegram("sendChatAction", chat_id=chat["id"], action="typing")
    except (OSError, ValueError, KeyError):
        pass   # 只是「輸入中…」的提示，失敗沒關係
    try:
        # 群組裡大家都看得到回覆，所以只列共用的東西
        reply = answer(text, load_items(users[sender], shared_only=chat.get("type") != "private"))
    except sqlite3.Error as failure:
        logging.error("讀不到資料庫：%s", failure)
        reply = "現在讀不到冰箱的資料，請稍後再試。"
    send(chat["id"], reply)


def serve(users):
    offset, wait, announced = 0, 5, False
    while True:
        try:
            if not announced:
                telegram("setMyCommands", commands=COMMANDS)
                announced = True
                logging.info("bot 開始工作，允許 %d 人", len(users))
            updates = telegram("getUpdates", http_timeout=POLL_SECONDS + 10, offset=offset,
                               timeout=POLL_SECONDS, allowed_updates=["message"])
            wait = 5
        except HTTPError as failure:
            if failure.code in (401, 404):
                logging.error("token 不對，請檢查 ~/.config/fridge-bot.env")
                return CONFIG_ERROR
            logging.warning("Telegram 回應 %s，%d 秒後再試", failure.code, wait)
        except (OSError, ValueError, KeyError) as failure:
            logging.warning("連不到 Telegram（%s），%d 秒後再試", failure, wait)
        else:
            for update in updates:
                offset = update["update_id"] + 1
                try:
                    handle(update, users)
                except Exception as failure:   # 一則訊息出錯不能讓整個 bot 停掉
                    logging.error("處理訊息失敗：%s", failure)
            continue
        time.sleep(wait)
        wait = min(wait * 2, 60)


def remind(users):
    failed = False
    for number, account in users.items():
        items = due(load_items(account), today())
        if not items:
            continue
        try:
            send(number, listing("⏰ 今天的冰箱提醒：", items, ""))
        except (OSError, ValueError, KeyError) as failure:
            logging.error("提醒傳送失敗（%s）：%s", number, failure)
            failed = True
    return 1 if failed else 0


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        users = parse_users(os.environ.get("TELEGRAM_USERS", ""))
    except ValueError:
        logging.error("TELEGRAM_USERS 格式不對，要像 111:ming 222:hua")
        return CONFIG_ERROR
    if not os.environ.get("TELEGRAM_TOKEN"):
        logging.error("還沒設定 TELEGRAM_TOKEN")
        return CONFIG_ERROR
    return remind(users) if "--remind" in sys.argv[1:] else serve(users)


if __name__ == "__main__":
    sys.exit(main())
