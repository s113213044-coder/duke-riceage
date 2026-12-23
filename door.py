import os
import re
import secrets
import socket
from pathlib import Path
from flask import Blueprint, jsonify, render_template, request, session

door = Blueprint("door", __name__)
TOKEN_RE = re.compile(r"[0-9a-f]{64}\Z")
ORIGIN = "https://carrotlsa.duckdns.org:8443"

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
    try:
        ok = actuator(action)
    except (OSError, ValueError):
        ok = False
    if not ok:
        return jsonify(error="door_unavailable"), 503
    if action == "unlock":
        session["door_relock_account"] = session["account_id"]
    else:
        session.pop("door_relock_account", None)
    return jsonify(ok=True, action=action)


def can_relock():
    account = session.get("account_id")
    return bool(account and session.get("door_relock_account") == account)


@door.get("/api/door/grant")
def grant():
    return jsonify(can_relock=can_relock()), 200, {"Cache-Control": "no-store"}


@door.post("/api/door/relock")
def relock():
    if not session.get("account_id"):
        return jsonify(error="login_required"), 401
    if request.headers.get("Origin") != ORIGIN or not request.is_json:
        return jsonify(error="invalid_origin"), 403
    if not can_relock():
        return jsonify(error="scan_required"), 403
    try:
        ok = actuator("lock")
    except (OSError, ValueError):
        ok = False
    if not ok:
        return jsonify(error="door_unavailable"), 503
    session.pop("door_relock_account", None)
    return jsonify(ok=True, action="lock")
