import os
import re
import secrets
import socket
import threading
import time
from pathlib import Path
from flask import Blueprint, current_app, g, jsonify, render_template, request, session

door = Blueprint("door", __name__)
TOKEN_RE = re.compile(r"[0-9a-f]{64}\Z")
ORIGIN = "https://carrotlsa.duckdns.org:8443"
# Pi runs one Flask process with concurrent request threads. Keep the state
# in the process so restarting always revokes editing (no door sensor).
mutex = threading.RLock()


def access():
    return current_app.extensions.setdefault("fridge_access", {
        "owner": None, "grant": None, "editable": False, "last_move": -100.0,
    })


def can_relock():
    a = access()
    return bool(a["owner"] and a["owner"] == session.get("account_id")
                and a["grant"] == session.get("door_grant"))


def editing():
    return bool(can_relock() and access()["editable"])


def status_fields():
    return {"can_relock": can_relock(), "door_editable": editing(),
            "door_in_use": bool(access()["owner"])}


def motor(action):
    a = access()
    delay = 2.1 - (time.monotonic() - a["last_move"])
    if delay > 0:
        time.sleep(delay)
    try:
        return actuator(action)
    except (OSError, ValueError):
        return False
    finally:
        a["last_move"] = time.monotonic()


@door.before_app_request
def guard():
    path = request.path
    operation = path == "/api/operations" or path.startswith("/api/operations/")
    writes = request.method in ("POST", "PUT", "PATCH", "DELETE") and (operation or path in ("/api/scan", "/api/scan-dates"))
    if writes or path == "/api/state" or path.startswith("/api/door/") or path == "/api/logout":
        mutex.acquire()
        g.fridge_mutex = True
    if writes and session.get("account_id") and not editing():
        return jsonify(error="door_readonly"), 403
    # Never strand the only controller by logging out while the latch is open.
    if path == "/api/logout" and request.method == "POST" and can_relock():
        return jsonify(error="lock_before_logout"), 409


@door.teardown_app_request
def unlock_mutex(error=None):
    if g.pop("fridge_mutex", False):
        mutex.release()


@door.after_app_request
def include_access(response):
    if request.path == "/api/state" and response.status_code == 200:
        body = response.get_json()
        if isinstance(body, dict):
            body.update(status_fields())
            response.set_data(current_app.json.dumps(body))
            response.headers["Cache-Control"] = "no-store"
    return response

def door_token():
    try:
        token = (Path.home() / ".config/fridge-door/token").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    return token if TOKEN_RE.fullmatch(token) else None

def actuator(action):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(20)
        client.connect("/run/fridge-door/door.sock")
        client.sendall(action.encode("ascii") + b"\n")
        with client.makefile("rb") as response:
            return response.readline(32).strip() == b"OK"

@door.get("/door")
def page():
    return render_template("door.html"), 200, {
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors none; base-uri none; form-action self",
    }

@door.post("/api/door/command")
def command():
    if not session.get("account_id"):
        return jsonify(error="login_required"), 401
    if request.headers.get("Origin") != ORIGIN or not request.is_json:
        return jsonify(error="invalid_origin"), 403
    expected = door_token()
    if expected is None:
        return jsonify(error="door_not_configured"), 503
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="invalid_request"), 400
    token, action = data.get("token"), data.get("action")
    if not isinstance(token, str) or not TOKEN_RE.fullmatch(token) or not secrets.compare_digest(expected, token):
        return jsonify(error="invalid_door_code"), 403
    if action not in ("unlock", "lock"):
        return jsonify(error="invalid_request"), 400
    a = access()
    account = session["account_id"]
    if action == "lock":
        return lock_controller()
    if a["owner"] is not None:
        if a["owner"] != account:
            # A second account can inspect inventory, but never moves the motor.
            return jsonify(ok=True, action="view", **status_fields())
        # Rescanning with the same account safely recovers lost browser state.
        # Rotate the grant to ensure only the most recent session has control.
        if not can_relock():
            a["grant"] = secrets.token_hex(24)
            session["door_grant"] = a["grant"]
        return jsonify(ok=True, action="unlock" if a["editable"] else "recover", **status_fields())
    if not motor("unlock"):
        return jsonify(error="door_unavailable"), 503
    a.update(owner=account, grant=secrets.token_hex(24), editable=True)
    session["door_grant"] = a["grant"]
    return jsonify(ok=True, action="unlock", **status_fields())


@door.get("/api/door/grant")
def grant():
    return jsonify(**status_fields()), 200, {"Cache-Control": "no-store"}


def lock_controller():
    if not can_relock():
        return jsonify(error="scan_required"), 403
    from workflow import database
    with database() as db:
        pending = db.execute("SELECT 1 FROM operations WHERE account_id = ? AND status = 'pending'",
                             (session["account_id"],)).fetchone()
    if pending:
        return jsonify(error="operation_busy"), 409
    a = access()
    a["editable"] = False
    if not motor("lock"):
        # Allow the same controller to retry; editing stays disabled.
        return jsonify(error="door_unavailable"), 503
    a.update(owner=None, grant=None, editable=False)
    session.pop("door_grant", None)
    return jsonify(ok=True, action="lock", **status_fields())


@door.post("/api/door/relock")
def relock():
    if not session.get("account_id"):
        return jsonify(error="login_required"), 401
    if request.headers.get("Origin") != ORIGIN or not request.is_json:
        return jsonify(error="invalid_origin"), 403
    return lock_controller()
