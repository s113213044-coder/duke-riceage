"""用假的 Telegram、假的模型和暫存資料庫測試，不會連到外面。執行：python3 -m unittest -v test_fridge_bot"""
import importlib.util, json, os, sqlite3, subprocess, sys, tempfile, threading, time, unittest
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("bot", HERE / "fridge-bot.py")
bot = importlib.util.module_from_spec(spec); spec.loader.exec_module(bot)
TOKEN = "123:TEST-SECRET"


class Fake(BaseHTTPRequestHandler):
    sent, polls, queue, status, model, model_calls = [], [], [], 200, {}, 0

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/generate":
            Fake.model_calls += 1
            Fake.prompt = data["prompt"]
            return self.reply({"response": Fake.model if isinstance(Fake.model, str) else json.dumps(Fake.model)})
        method = self.path.rsplit("/", 1)[1]
        result = True
        if method == "getUpdates":
            Fake.polls.append(data)
            result, Fake.queue = [u for u in Fake.queue if u["update_id"] >= data["offset"]], []
            if not result:
                time.sleep(.1)
        elif method == "sendMessage":
            Fake.sent.append((data["chat_id"], data["text"]))
        self.reply({"ok": True, "result": result}, Fake.status)

    def do_GET(self): self.reply({"version": "test"})

    def reply(self, value, status=200):
        body = json.dumps(value).encode()
        self.send_response(status); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def log_message(self, *_): pass


class BotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "t.sqlite3"
        day = lambda n: (bot.today() + timedelta(days=n)).isoformat()
        conn = sqlite3.connect(self.db)
        conn.executescript("""CREATE TABLE accounts(account_id INTEGER PRIMARY KEY, username TEXT);
            CREATE TABLE active_inventory(name TEXT, expiry_date TEXT, owner_id INTEGER);
            INSERT INTO accounts VALUES (1,'ming'),(2,'hua');""")
        conn.executemany("INSERT INTO active_inventory VALUES (?,?,?)", [
            ("示範鮮奶", day(-3), None), ("舒跑", day(2), None), ("可口可樂", day(3), None),
            ("青草茶", None, None), ("小明布丁", day(0), 1), ("小華蛋糕", day(1), 2)])
        conn.commit(); conn.close()
        bot.DB, bot.API, bot.OLLAMA_URL, bot._model_skip_until = self.db, self.url, "", 0.0
        os.environ["TELEGRAM_TOKEN"] = TOKEN
        Fake.sent, Fake.polls, Fake.queue, Fake.status, Fake.model_calls = [], [], [], 200, 0

    def ask(self, text, account="ming", **kw): return bot.answer(text, bot.load_items(account, **kw))

    def message(self, text, sender=1, kind="private", chat=1, n=1):
        return {"update_id": n, "message": {"from": {"id": sender}, "chat": {"id": chat, "type": kind}, "text": text}}

    def test_expiring_matches_yellow_light_limit(self):
        reply = self.ask("/expiring")
        self.assertIn("過期 3 天", reply); self.assertIn("今天到期", reply); self.assertIn("舒跑", reply)
        self.assertNotIn("可口可樂", reply); self.assertNotIn("青草茶", reply)
        self.assertLess(reply.index("示範鮮奶"), reply.index("舒跑"))

    def test_private_items_only_for_owner(self):
        self.assertIn("小明布丁", self.ask("/all")); self.assertNotIn("小華蛋糕", self.ask("/all"))
        for account in (None, "nobody"):
            self.assertNotIn("小", self.ask("/all", account))

    def test_group_shows_shared_only(self):
        bot.handle(self.message("/all", kind="group", chat=-5), {1: "ming"})
        self.assertEqual(Fake.sent[0][0], -5); self.assertNotIn("小明布丁", Fake.sent[0][1]); self.assertIn("舒跑", Fake.sent[0][1])

    def test_stranger_gets_nothing(self):
        with self.assertLogs(level="WARNING") as logs: bot.handle(self.message("/all", sender=99), {1: "ming"})
        self.assertEqual(Fake.sent, []); self.assertIn("99", logs.output[0])

    def test_find_and_unknown_command(self):
        self.assertIn("示範鮮奶", self.ask("/find@my_bot 鮮奶")); self.assertIn("找不到", self.ask("/find 榴槤"))
        self.assertIn("例如", self.ask("/find")); self.assertIn("不認得", self.ask("/drop"))

    def test_model_picks_item_but_date_comes_from_db(self):
        bot.OLLAMA_URL = self.url; Fake.model = {"intent": "item", "names": ["示範鮮奶", "編出來的東西"], "date": "2099-01-01"}
        reply = self.ask("牛奶還能喝嗎")
        self.assertIn("過期 3 天", reply); self.assertNotIn("2099", reply); self.assertNotIn("編出來", reply)
        self.assertNotIn("小華蛋糕", Fake.prompt)

    def test_model_intents(self):
        bot.OLLAMA_URL = self.url
        for intent, part in (("expiring", "已過期和快過期"), ("all", "冰箱裡有"), ("other", "只會查冰箱"), ("item", "找不到")):
            Fake.model = {"intent": intent, "names": []}; self.assertIn(part, self.ask("問題"))

    def test_named_item_wins_over_expiring(self):
        bot.OLLAMA_URL = self.url; Fake.model = {"intent": "expiring", "names": ["可口可樂"]}
        reply = self.ask("可樂什麼時候到期"); self.assertIn("可口可樂", reply); self.assertNotIn("舒跑", reply)

    def test_bad_model_answer_falls_back_then_pauses(self):
        bot.OLLAMA_URL = self.url; Fake.model = "不是 JSON"
        with self.assertLogs(level="WARNING"): self.assertIn("示範鮮奶", self.ask("鮮奶什麼時候過期？"))
        self.ask("鮮奶"); self.assertEqual(Fake.model_calls, 1)

    def test_model_off(self):
        self.assertIn("示範鮮奶", self.ask("鮮奶什麼時候過期？")); self.assertNotIn("舒跑", self.ask("鮮奶什麼時候過期？"))
        self.assertIn("已過期和快過期", self.ask("有哪些快過期")); self.assertIn("找不到", self.ask("榴槤呢"))

    def test_database_missing(self):
        bot.DB = Path(self.tmp.name) / "none.sqlite3"
        with self.assertLogs(level="ERROR"): bot.handle(self.message("/all"), {1: "ming"})
        self.assertIn("讀不到", Fake.sent[0][1]); self.assertFalse(bot.DB.exists())

    def test_reminder_per_person(self):
        self.assertEqual(bot.remind({1: "ming", 2: "hua"}), 0)
        sent = dict(Fake.sent)
        self.assertIn("小明布丁", sent[1]); self.assertNotIn("小華", sent[1]); self.assertIn("小華蛋糕", sent[2])

    def test_long_reply_is_split(self):
        bot.send(1, "字" * 9000); self.assertEqual([len(text) for _, text in Fake.sent], [4000, 4000, 1000])

    def run_bot(self, seconds=None, **env):
        env = {**os.environ, "TELEGRAM_API": self.url, "FRIDGE_DB": str(self.db), "TELEGRAM_TOKEN": TOKEN,
               "TELEGRAM_USERS": "1:ming", "BARCODE_OLLAMA_URL": "", "PYTHONIOENCODING": "utf-8", **env}
        process = subprocess.Popen([sys.executable, str(HERE / "fridge-bot.py")], env=env, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        if seconds: time.sleep(seconds); process.terminate()
        _, log = process.communicate(timeout=15); self.assertNotIn("TEST-SECRET", log)
        return process.returncode, log

    def test_real_process_answers_and_acknowledges(self):
        Fake.queue = [self.message("/all", n=7), {"update_id": 8, "message": {"from": {"id": 1}, "chat": {"id": 1}, "photo": []}}]
        self.run_bot(4)
        self.assertEqual(len(Fake.sent), 1); self.assertEqual(Fake.polls[0]["timeout"], 50); self.assertEqual(Fake.polls[-1]["offset"], 9)

    def test_bad_token_stops_without_leaking(self):
        Fake.status = 401; code, log = self.run_bot(); self.assertEqual(code, 78); self.assertIn("token 不對", log)

    def test_missing_or_bad_settings(self):
        self.assertEqual(self.run_bot(TELEGRAM_TOKEN="")[0], 78); self.assertEqual(self.run_bot(TELEGRAM_USERS="ming")[0], 78)


if __name__ == "__main__": unittest.main()
