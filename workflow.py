import hmac
import os
import re
import secrets
import sqlite3
import time
from calendar import monthrange
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request, session
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash


api = Blueprint("workflow", __name__, url_prefix="/api")
STORAGE_AREAS = {
    "freezer": "冷凍室",
    "upper": "冷藏上層",
    "lower": "冷藏下層",
    "door": "冰箱門架",
    "unassigned": "未分區",
}
# A pending operation models one person standing at the fridge door. Release
# it automatically when that person walks away without confirming.
PENDING_TIMEOUT_SECONDS = int(os.environ.get("BARCODE_PENDING_TIMEOUT", "300"))
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 15 * 60


def expire_pending(db):
    db.execute(
        """UPDATE operations SET status = 'cancelled', finished_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
           WHERE status = 'pending' AND created_at <= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?)""",
        (f"-{PENDING_TIMEOUT_SECONDS} seconds",),
    )


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize(path):
    with closing(connect(path)) as db, db:
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        db.executescript(schema)
        db.execute("BEGIN IMMEDIATE")
        fields = {row["name"] for row in db.execute("PRAGMA table_info(operations)")}
        if "storage_area" not in fields:
            db.execute("ALTER TABLE operations ADD COLUMN storage_area TEXT NOT NULL DEFAULT 'unassigned'")
        db.execute("INSERT OR IGNORE INTO settings VALUES (?, ?)", ("session_key", secrets.token_hex(32)))
        return db.execute("SELECT value FROM settings WHERE key = 'session_key'").fetchone()["value"]


@contextmanager
def database(write=False):
    with closing(connect(current_app.config["DATABASE"])) as db, db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def is_admin_account(db, account_id):
    return db.execute("SELECT 1 FROM admin_accounts WHERE account_id = ?", (account_id,)).fetchone() is not None


def error(code, status):
    return jsonify(error=code), status


def json_data():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def date_scan_signature():
    return URLSafeTimedSerializer(current_app.secret_key, salt="date-photo-feedback")


def store_date_feedback(db, operation_id, account_id, item, data):
    token = data.get("date_scan_token")
    if not isinstance(token, str) or len(token) > 4096:
        return
    try:
        scan = date_scan_signature().loads(token, max_age=86400)
    except BadData:
        return
    if scan["account"] != account_id or scan["barcode"] != item["barcode"]:
        return
    kind = "manufacture" if item["manufactured_on"] else "expiry"
    corrected = item["manufactured_on"] or item["expiry_date"]
    dates = scan["dates"]
    preferred = dates[kind] or dates["unlabeled"]
    if preferred and corrected not in preferred:
        db.execute("INSERT INTO operation_date_feedback VALUES (?, ?, ?, ?, ?)",
                   (operation_id, scan["image"], kind, ",".join(preferred), corrected))


def valid_barcode(barcode):
    if not isinstance(barcode, str) or not re.fullmatch(r"(?:[0-9]{8}|[0-9]{13})", barcode):
        return False
    total = sum(int(digit) * (1 if offset % 2 == 0 else 3)
                for offset, digit in enumerate(reversed(barcode)))
    return total % 10 == 0


def expiry_day(value):
    try:
        day = date.fromisoformat(value)
        return day if day.isoformat() == value else None
    except (TypeError, ValueError):
        return None


def fridge_day():
    return datetime.now(ZoneInfo("Asia/Taipei")).date()


def add_months(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    month += 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def shelf_period(manufactured, expiry):
    months = (expiry.year - manufactured.year) * 12 + expiry.month - manufactured.month
    if months > 0 and add_months(manufactured, months) == expiry:
        return months, "months"
    return (expiry - manufactured).days, "days"


def shelf_life(db, barcode):
    row = db.execute(
        "SELECT period, unit, last_manufactured_on FROM product_shelf_life WHERE barcode = ?", (barcode,)
    ).fetchone()
    return dict(row) if row else None


def normalize_period(period, unit):
    if type(period) is not int or not (0 < period <= 36525) or unit not in ("years", "months", "days"):
        return None
    return (period * 12, "months") if unit == "years" else (period, unit)


def add_period(manufactured, period, unit):
    return add_months(manufactured, period) if unit == "months" else manufactured + timedelta(days=period)


@api.get("/products/<barcode>/expiry-estimate")
def expiry_estimate(barcode):
    manufactured = expiry_day(request.args.get("manufactured_on"))
    if not valid_barcode(barcode) or manufactured is None:
        return error("invalid_manufactured_on", 400)
    if "period" in request.args or "unit" in request.args:
        override = normalize_period(request.args.get("period", type=int), request.args.get("unit"))
        if override is None:
            return error("invalid_shelf_life", 400)
        period, unit = override
        rule = None
    else:
        with database() as db:
            rule = shelf_life(db, barcode)
        if rule is None:
            return error("shelf_life_unknown", 404)
        period, unit = rule["period"], rule["unit"]
    try:
        expiry = add_period(manufactured, period, unit)
    except (ValueError, OverflowError):
        return error("invalid_manufactured_on", 400)
    return jsonify(expiry_date=expiry.isoformat(), shelf_life=rule)


def light_status(items, today):
    remaining = [(day - today).days for item in items
                 if (day := expiry_day(item["expiry_date"])) is not None]
    expired = sum(days < 0 for days in remaining)
    due_soon = sum(0 <= days <= 2 for days in remaining)
    color = "red" if expired else "yellow" if due_soon else "off"
    return dict(color=color, expired=expired, due_soon=due_soon, date=today.isoformat())


@api.before_request
def require_account():
    if request.endpoint not in {"workflow.register", "workflow.login"} and not session.get("account_id"):
        return error("login_required", 401)


def set_account(account_id, username):
    session.clear()
    session.update(account_id=account_id, username=username)
    return jsonify(username=username)


@api.post("/register")
def register():
    data = json_data()
    username, password = data.get("username"), data.get("password")
    if not isinstance(username, str) or not re.fullmatch(r"[\w.-]{2,32}", username.strip()):
        return error("invalid_username", 400)
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        return error("invalid_password", 400)
    invite = os.environ.get("BARCODE_INVITE_CODE", "")
    if not invite:
        return error("registration_closed", 403)
    supplied = data.get("invite_code")
    if not isinstance(supplied, str) or not hmac.compare_digest(supplied.encode(), invite.encode()):
        return error("invalid_invite_code", 403)
    username = username.strip()
    password_hash = generate_password_hash(password)
    with database(write=True) as db:
        row = db.execute(
            "INSERT INTO accounts (username, password_hash) VALUES (?, ?) ON CONFLICT(username) DO NOTHING",
            (username, password_hash),
        )
        if not row.rowcount:
            return error("username_taken", 409)
        account_id = row.lastrowid
    return set_account(account_id, username), 201


@api.post("/login")
def login():
    data = json_data()
    username, password = data.get("username"), data.get("password")
    if not isinstance(username, str) or not isinstance(password, str) or len(password) > 128:
        return error("invalid_credentials", 401)
    username = username.strip()
    now = int(time.time())
    with database(write=True) as db:
        db.execute("DELETE FROM login_failures WHERE failed_at <= ?", (now - LOGIN_WINDOW_SECONDS,))
        failures = db.execute("SELECT COUNT(*) FROM login_failures WHERE username = ?", (username,)).fetchone()[0]
        if failures >= LOGIN_MAX_FAILURES:
            return error("too_many_attempts", 429)
        row = db.execute("SELECT * FROM accounts WHERE username = ?", (username,)).fetchone()
        if row is None or not check_password_hash(row["password_hash"], password):
            db.execute("INSERT INTO login_failures VALUES (?, ?)", (username, now))
            return error("invalid_credentials", 401)
        db.execute("DELETE FROM login_failures WHERE username = ?", (username,))
    return set_account(row["account_id"], row["username"])


@api.post("/logout")
def logout():
    if not request.is_json:
        return error("invalid_request", 400)
    session.clear()
    return jsonify(ok=True)


def inventory_list(db):
    account_id = session["account_id"]
    rows = db.execute(
        """SELECT active_inventory.*, placed.account_id AS added_by,
                  COALESCE(placed.storage_area, 'unassigned') AS storage_area
           FROM active_inventory LEFT JOIN operations AS placed
             ON placed.inventory_id = active_inventory.inventory_id
                AND placed.action = 'in' AND placed.status = 'confirmed'
           ORDER BY active_inventory.inventory_id DESC""",
    ).fetchall()
    return [dict(inventory_id=row["inventory_id"], barcode=row["barcode"], name=row["name"],
                 expiry_date=row["expiry_date"], private=row["owner_id"] is not None,
                 mine=account_id in (row["added_by"], row["owner_id"]), storage_area=row["storage_area"],
                 can_take=row["owner_id"] in (None, account_id))
            for row in rows]


@api.get("/inventory")
def inventory():
    with database() as db:
        return jsonify(items=inventory_list(db))


@api.get("/state")
def state():
    account_id = session["account_id"]
    with database(write=True) as db:
        expire_pending(db)
        items = inventory_list(db)
        admin_access = is_admin_account(db, account_id)
        pending = db.execute("SELECT * FROM operations WHERE status = 'pending'").fetchone()
        history = db.execute(
            """SELECT operations.*, accounts.username AS operator
               FROM operations JOIN accounts USING (account_id)
               WHERE status != 'pending' AND (operations.account_id = ? OR private = 0)
               ORDER BY finished_at DESC, operations.rowid DESC LIMIT 20""",
            (account_id,),
        ).fetchall()
    return jsonify(
        username=session["username"], items=items, light=light_status(items, fridge_day()), admin_access=admin_access,
        pending=dict(pending) if pending and pending["account_id"] == account_id else None,
        busy=pending is not None, pending_timeout=PENDING_TIMEOUT_SECONDS,
        blocking_operation=pending["operation_id"] if pending and admin_access else None, history=[dict(row) for row in history], storage_areas=STORAGE_AREAS,
    )


@api.get("/light")
def light():
    with database() as db:
        items = db.execute("SELECT expiry_date FROM active_inventory").fetchall()
    return jsonify(light_status(items, fridge_day()))


def prepare_in(db, data):
    barcode, expiry = data.get("barcode"), data.get("expiry_date")
    name, private = data.get("name", ""), data.get("private", False)
    storage_area = data.get("storage_area", "unassigned")
    if not valid_barcode(barcode):
        return "invalid_barcode", 400
    if expiry_day(expiry) is None:
        return "invalid_expiry_date", 400
    if not isinstance(name, str) or len(name.strip()) > 120 or type(private) is not bool:
        return "invalid_request", 400
    if not isinstance(storage_area, str) or storage_area not in STORAGE_AREAS:
        return "invalid_storage_area", 400
    row = db.execute("SELECT name FROM products WHERE barcode = ?", (barcode,)).fetchone()
    name = row["name"] if row else name.strip()
    if not name:
        return "product_name_required", 400
    manufactured_on = data.get("manufactured_on") or None
    remember = data.get("remember_shelf_life", False)
    specified = data.get("shelf_life_period")
    period, unit = None, None
    manufactured = expiry_day(manufactured_on)
    if manufactured_on is not None and (manufactured is None or manufactured > expiry_day(expiry)):
        return "invalid_manufactured_on", 400
    if type(remember) is not bool or (remember and (manufactured is None or manufactured == expiry_day(expiry))):
        return "invalid_shelf_life", 400
    if specified is not None:
        override = normalize_period(specified.get("period"), specified.get("unit")) if isinstance(specified, dict) else None
        if override is None or not remember:
            return "invalid_shelf_life", 400
        period, unit = override
        try:
            if add_period(manufactured, period, unit) != expiry_day(expiry):
                return "shelf_life_mismatch", 400
        except (ValueError, OverflowError):
            return "invalid_shelf_life", 400
    return dict(barcode=barcode, expiry_date=expiry, name=name, private=private, inventory_id=None,
                storage_area=storage_area, manufactured_on=manufactured_on, remember=remember,
                period=period, unit=unit)


def prepare_out(db, data, account_id):
    inventory_id = data.get("inventory_id")
    if type(inventory_id) is not int or not 0 < inventory_id < 2**63:
        return "invalid_inventory_id", 400
    row = db.execute("SELECT * FROM active_inventory WHERE inventory_id = ?", (inventory_id,)).fetchone()
    if row is None:
        return "inventory_not_found", 404
    if row["owner_id"] not in (None, account_id):
        return "access_denied", 403
    placed = db.execute(
        """SELECT storage_area FROM operations
           WHERE inventory_id = ? AND action = 'in' AND status = 'confirmed'""",
        (inventory_id,),
    ).fetchone()
    return dict(barcode=row["barcode"], expiry_date=row["expiry_date"], name=row["name"],
                private=row["owner_id"] is not None, inventory_id=inventory_id,
                storage_area=placed["storage_area"] if placed else "unassigned")


@api.post("/operations")
def begin_operation():
    data = json_data()
    account_id = session["account_id"]
    action, key = data.get("action"), data.get("request_id")
    if action not in ("in", "out") or not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{32}", key):
        return error("invalid_request", 400)

    with database(write=True) as db:
        expire_pending(db)
        prior = db.execute("SELECT * FROM operations WHERE operation_id = ?", (key,)).fetchone()
        if prior is not None:
            same_item = (prior["barcode"], prior["expiry_date"], bool(prior["private"]), prior["storage_area"]) == (
                data.get("barcode"), data.get("expiry_date"), data.get("private", False),
                data.get("storage_area", "unassigned"),
            ) if action == "in" else prior["inventory_id"] == data.get("inventory_id")
            if prior["account_id"] != account_id or prior["action"] != action or not same_item:
                return error("request_conflict", 409)
            if action == "in":
                saved = db.execute("SELECT * FROM operation_manufacture WHERE operation_id = ?", (key,)).fetchone()
                manufacture = (saved["manufactured_on"], bool(saved["remember"])) if saved else (None, False)
                specified = data.get("shelf_life_period")
                override = (normalize_period(specified.get("period"), specified.get("unit"))
                            if isinstance(specified, dict) else None)
                stored_period = (saved["period"], saved["unit"]) if saved and saved["period"] is not None else None
                if (manufacture != (data.get("manufactured_on") or None, data.get("remember_shelf_life", False))
                        or stored_period != override or (specified is not None and override is None)):
                    return error("request_conflict", 409)
            return jsonify(dict(prior))

        item = prepare_in(db, data) if action == "in" else prepare_out(db, data, account_id)
        if isinstance(item, tuple):
            return error(*item)
        if db.execute("SELECT 1 FROM operations WHERE status = 'pending'").fetchone():
            return error("operation_busy", 409)
        db.execute(
            """INSERT INTO operations (operation_id, account_id, action, status,
                       barcode, name, expiry_date, private, inventory_id, storage_area)
               VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?)""",
            (key, account_id, action, item["barcode"], item["name"], item["expiry_date"],
             item["private"], item["inventory_id"], item["storage_area"]),
        )
        if action == "in" and item["manufactured_on"]:
            db.execute("INSERT INTO operation_manufacture VALUES (?, ?, ?, ?, ?)",
                       (key, item["manufactured_on"], item["remember"], item["period"], item["unit"]))
        if action == "in":
            store_date_feedback(db, key, account_id, item, data)
        return jsonify(dict(db.execute("SELECT * FROM operations WHERE operation_id = ?", (key,)).fetchone())), 201


def apply_operation(db, row):
    if row["action"] == "out":
        item = prepare_out(db, {"inventory_id": row["inventory_id"]}, row["account_id"])
        return item if isinstance(item, tuple) else row["inventory_id"]
    db.execute(
        "INSERT INTO products VALUES (?, ?) ON CONFLICT(barcode) DO NOTHING",
        (row["barcode"], row["name"]),
    )
    inventory_id = db.execute(
        "INSERT INTO inventory (barcode, expiry_date) VALUES (?, ?)", (row["barcode"], row["expiry_date"])
    ).lastrowid
    if row["private"]:
        db.execute("INSERT INTO inventory_owners VALUES (?, ?)", (inventory_id, row["account_id"]))
    manufacture = db.execute("SELECT * FROM operation_manufacture WHERE operation_id = ?",
                             (row["operation_id"],)).fetchone()
    if manufacture:
        manufactured_on = manufacture["manufactured_on"]
        if manufacture["remember"]:
            if manufacture["period"] is None:
                period, unit = shelf_period(expiry_day(manufactured_on), expiry_day(row["expiry_date"]))
            else:
                period, unit = manufacture["period"], manufacture["unit"]
            db.execute(
                """INSERT INTO product_shelf_life VALUES (?, ?, ?, ?)
                   ON CONFLICT(barcode) DO UPDATE SET period = excluded.period, unit = excluded.unit,
                   last_manufactured_on = excluded.last_manufactured_on""",
                (row["barcode"], period, unit, manufactured_on),
            )
        else:
            db.execute(
                "UPDATE product_shelf_life SET last_manufactured_on = ? WHERE barcode = ?",
                (manufactured_on, row["barcode"]),
            )
    return inventory_id


@api.post("/operations/<operation_id>/<decision>")
def finish_operation(operation_id, decision):
    statuses = {"confirm": "confirmed", "cancel": "cancelled"}
    status = statuses.get(decision)
    if not status or not request.is_json:
        return error("invalid_request", 400)
    with database(write=True) as db:
        expire_pending(db)
        row = db.execute("SELECT * FROM operations WHERE operation_id = ?", (operation_id,)).fetchone()
        if row is None:
            return error("operation_not_found", 404)
        # Administrators may release someone else's abandoned operation, but not confirm it.
        admin_cancel = status == "cancelled" and is_admin_account(db, session["account_id"])
        if row["account_id"] != session["account_id"] and not admin_cancel:
            return error("access_denied", 403)
        if row["status"] == status:
            return jsonify(dict(row))
        if row["status"] != "pending":
            return error("operation_finished", 409)
        inventory_id = apply_operation(db, row) if status == "confirmed" else row["inventory_id"]
        if isinstance(inventory_id, tuple):
            return error(*inventory_id)
        db.execute(
            """UPDATE operations SET status = ?, inventory_id = ?,
                   finished_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
               WHERE operation_id = ?""",
            (status, inventory_id, operation_id),
        )
        return jsonify(dict(db.execute(
            "SELECT * FROM operations WHERE operation_id = ?", (operation_id,)
        ).fetchone()))
