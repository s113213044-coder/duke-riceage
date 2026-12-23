import os
import re
import secrets
import socket
import subprocess
import math
import threading
import time
from pathlib import Path
from flask import Blueprint, current_app, g, jsonify, render_template, request, session

door = Blueprint("door", __name__)
TOKEN_RE = re.compile(r"[0-9a-f]{64}\Z")
ORIGIN = "https://carrotlsa.duckdns.org:8443"
# Pi runs one Flask process with concurrent request threads. Keep the state
# in the process so restarting always revokes editing.
mutex = threading.RLock()


def access():
    return current_app.extensions.setdefault("fridge_access", {
        "owner": None, "grant": None, "editable": False, "last_move": -100.0,
        "cycle": None, "phase": "locked",
    })


def can_relock():
    a = access()
    return bool(a["owner"] and a["owner"] == session.get("account_id")
                and a["grant"] == session.get("door_grant"))


def editing():
    return bool(can_relock() and access()["editable"])


def foil_enabled():
    return (Path.home() / ".config/fridge-door/foil-enabled").is_file()


def sensor_closed():
    result = subprocess.run(["/usr/bin/pinctrl", "get", "23"], capture_output=True,
                            text=True, check=True, timeout=1)
    match = re.search(r"23:\s+ip\b[^|]*\|\s*(hi|lo)\b", result.stdout)
    if not match:
        raise ValueError("GPIO23 is not a readable input")
    return match.group(1) == "lo"


def init_sensor():
    subprocess.run(["/usr/bin/pinctrl", "set", "23", "ip", "pu"],
                   check=True, capture_output=True, timeout=2)
    return sensor_closed()


class FoilCycle:
    def __init__(self, started):
        self.deadline = started + 8
        self.open_since = self.closed_since = None
        self.saw_open = False

    def observe(self, closed, now):
        if not closed:
            self.closed_since = None
            if self.open_since is None:
                self.open_since = now
            if now - self.open_since >= .2:
                self.saw_open = True
            return False
        self.open_since = None
        if self.closed_since is None:
            self.closed_since = now
        return now - self.closed_since >= 1 and (self.saw_open or now >= self.deadline)


def status_fields():
    a = access()
    cycle = a["cycle"]
    remaining = max(0, math.ceil(cycle.deadline - time.monotonic())) if cycle and not cycle.saw_open else None
    return {"can_relock": can_relock(), "door_editable": editing(),
            "door_in_use": bool(a["owner"]), "door_phase": a["phase"],
            "door_seconds_remaining": remaining, "foil_enabled": foil_enabled()}


def motor(action, require_closed=False):
    a = access()
    delay = 2.1 - (time.monotonic() - a["last_move"])
    if delay > 0:
        time.sleep(delay)
    if require_closed:
        try:
            if not sensor_closed():
                return None
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
    try:
        return actuator(action)
    except (OSError, ValueError):
        return False
    finally:
        a["last_move"] = time.monotonic()


def clear_access(a):
    a.update(owner=None, grant=None, editable=False, cycle=None, phase="locked")


def fault(a):
    a.update(editable=False, cycle=None, phase="fault")


def tick(closed, now):
    """Called with the door mutex held and the Flask app context active."""
    a = access()
    cycle = a["cycle"]
    if cycle is None:
        return
    if not cycle.observe(closed, now):
        a["phase"] = "opened" if cycle.saw_open else "awaiting_open"
        return
    if now - a["last_move"] < 2.1:
        return
    a["editable"] = False
    previous = a["phase"]
    a["phase"] = "locking"
    result = motor("lock", require_closed=True)
    if result is None:
        a.update(editable=True, phase=previous)
        cycle.closed_since = None
    elif result:
        # Any pending inventory operation remains unconfirmed in the database.
        clear_access(a)
    else:
        fault(a)


def watch_foil(app, cycle):
    with app.app_context():
        while True:
            with mutex:
                a = access()
                if a["cycle"] is not cycle:
                    return
                try:
                    tick(sensor_closed(), time.monotonic())
                except (OSError, ValueError, subprocess.SubprocessError):
                    if a["cycle"] is cycle:
                        fault(a)
                    return
            time.sleep(.12)


def start_watch(cycle):
    threading.Thread(target=watch_foil, args=(current_app._get_current_object(), cycle),
                     name="fridge-foil-watch", daemon=True).start()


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
    enabled = foil_enabled()
    if enabled:
        try:
            init_sensor()
        except (OSError, ValueError, subprocess.SubprocessError):
            return jsonify(error="sensor_unavailable"), 503
    if not motor("unlock"):
        return jsonify(error="door_unavailable"), 503
    a.update(owner=account, grant=secrets.token_hex(24), editable=True,
             cycle=None, phase="manual")
    session["door_grant"] = a["grant"]
    if enabled:
        cycle = FoilCycle(time.monotonic())
        a.update(cycle=cycle, phase="awaiting_open")
        start_watch(cycle)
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
    enabled = foil_enabled()
    if enabled:
        try:
            for _ in range(11):
                if not sensor_closed():
                    return jsonify(error="door_open"), 409
                time.sleep(.1)
        except (OSError, ValueError, subprocess.SubprocessError):
            fault(a)
            return jsonify(error="sensor_unavailable"), 503
    was_editable = a["editable"]
    a["editable"] = False
    result = motor("lock", require_closed=enabled)
    if result is None:
        a["editable"] = was_editable
        return jsonify(error="door_open"), 409
    if not result:
        fault(a)
        return jsonify(error="door_unavailable"), 503
    clear_access(a)
    session.pop("door_grant", None)
    return jsonify(ok=True, action="lock", **status_fields())


@door.post("/api/door/relock")
def relock():
    if not session.get("account_id"):
        return jsonify(error="login_required"), 401
    if request.headers.get("Origin") != ORIGIN or not request.is_json:
        return jsonify(error="invalid_origin"), 403
    return lock_controller()
