import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlsplit

from flask import Blueprint, current_app, jsonify, request, session
from webauthn import (
    generate_authentication_options, generate_registration_options,
    options_to_json, verify_authentication_response, verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorAttachment, AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
    ResidentKeyRequirement, UserVerificationRequirement,
)
from werkzeug.security import check_password_hash

from workflow import database, error, json_data, set_account


passkeys = Blueprint("passkeys", __name__, url_prefix="/api/passkeys")
VERIFICATION = UserVerificationRequirement.REQUIRED


@passkeys.before_request
def require_origin():
    origin = current_app.config["PASSKEY_ORIGIN"]
    if not request.is_json or request.headers.get("Origin") != origin:
        return error("passkey_origin", 403)


def verification_context(challenge):
    origin = current_app.config["PASSKEY_ORIGIN"]
    return dict(expected_challenge=challenge, expected_origin=origin,
                expected_rp_id=urlsplit(origin).hostname, require_user_verification=True)


def rp_id():
    return urlsplit(current_app.config["PASSKEY_ORIGIN"]).hostname


def account_handle(account_id):
    return hmac.digest(current_app.secret_key.encode(), str(account_id).encode(), hashlib.sha256)


def password_account():
    account_id = session.get("account_id")
    password = json_data().get("password")
    if not account_id or not isinstance(password, str) or not 8 <= len(password) <= 128:
        return None
    with database() as db:
        account = db.execute("SELECT * FROM accounts WHERE account_id = ?", (account_id,)).fetchone()
    return account if account and check_password_hash(account["password_hash"], password) else None


def start_challenge(purpose, options):
    key = secrets.token_urlsafe(24)
    now = int(time.time())
    with database(write=True) as db:
        db.execute("DELETE FROM passkey_challenges WHERE expires_at <= ? OR challenge_id = ?",
                   (now, session.get("passkey_challenge")))
        db.execute("INSERT INTO passkey_challenges VALUES (?, ?, ?, ?)", (key, purpose, options.challenge, now + 180))
    session["passkey_challenge"] = key
    response = jsonify(json.loads(options_to_json(options)))
    response.headers["Cache-Control"] = "no-store"
    return response


def consume_challenge(purpose):
    key = session.pop("passkey_challenge", None)
    if not key:
        return None
    with database(write=True) as db:
        row = db.execute("DELETE FROM passkey_challenges WHERE challenge_id = ? RETURNING *", (key,)).fetchone()
    if row and row["purpose"] == purpose and row["expires_at"] > int(time.time()):
        return row["challenge"]
    return None


@passkeys.post("/register/options")
def registration_options():
    account = password_account()
    if account is None:
        return error("invalid_credentials", 401)
    account_id = account["account_id"]
    with database() as db:
        credentials = db.execute("SELECT credential_id FROM account_passkeys WHERE account_id = ?", (account_id,))
        excluded = [PublicKeyCredentialDescriptor(id=row["credential_id"]) for row in credentials]
    options = generate_registration_options(
        rp_id=rp_id(), rp_name="冰箱庫存", user_id=account_handle(account_id),
        user_name=account["username"], exclude_credentials=excluded,
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=VERIFICATION,
        ),
    )
    return start_challenge(f"register:{account_id}", options)


@passkeys.post("/register/verify")
def registration_verify():
    account_id = session.get("account_id")
    if account_id is None:
        return error("login_required", 401)
    challenge = consume_challenge(f"register:{account_id}")
    if challenge is None:
        return error("passkey_verification", 400)
    try:
        result = verify_registration_response(credential=json_data(), **verification_context(challenge))
    except (WebAuthnException, ValueError, TypeError):
        return error("passkey_verification", 400)
    with database(write=True) as db:
        inserted = db.execute(
            """INSERT INTO account_passkeys (credential_id, account_id, public_key, sign_count)
               VALUES (?, ?, ?, ?) ON CONFLICT(credential_id) DO NOTHING""",
            (result.credential_id, account_id, result.credential_public_key, result.sign_count),
        )
        if not inserted.rowcount:
            return error("passkey_exists", 409)
    return jsonify(ok=True), 201


@passkeys.post("/login/options")
def login_options():
    if session.get("account_id"):
        return error("passkey_verification", 409)
    return start_challenge("login", generate_authentication_options(rp_id=rp_id(), user_verification=VERIFICATION))


@passkeys.post("/login/verify")
def login_verify():
    challenge = consume_challenge("login")
    data = json_data()
    identifier = data.get("id")
    if challenge is None or not isinstance(identifier, str) or len(identifier) > 2048:
        return error("passkey_verification", 401)
    try:
        credential_id = base64url_to_bytes(identifier)
    except (ValueError, TypeError):
        return error("passkey_verification", 401)
    with database(write=True) as db:
        key = db.execute(
            """SELECT account_passkeys.*, accounts.username FROM account_passkeys
               JOIN accounts USING (account_id) WHERE credential_id = ?""", (credential_id,),
        ).fetchone()
        if key is None:
            return error("passkey_verification", 401)
        try:
            response = data.get("response")
            if not isinstance(response, dict):
                return error("passkey_verification", 401)
            if response.get("userHandle") is not None:
                handle = response["userHandle"]
                if not isinstance(handle, str) or not hmac.compare_digest(
                        base64url_to_bytes(handle), account_handle(key["account_id"])):
                    return error("passkey_verification", 401)
            result = verify_authentication_response(
                credential=data, credential_public_key=key["public_key"],
                credential_current_sign_count=key["sign_count"], **verification_context(challenge),
            )
        except (WebAuthnException, ValueError, TypeError):
            return error("passkey_verification", 401)
        if result.credential_id != credential_id:
            return error("passkey_verification", 401)
        db.execute("UPDATE account_passkeys SET sign_count = ? WHERE credential_id = ?",
                   (result.new_sign_count, credential_id))
    return set_account(key["account_id"], key["username"])


@passkeys.post("/remove")
def remove_passkeys():
    account = password_account()
    if account is None:
        return error("invalid_credentials", 401)
    account_id = account["account_id"]
    with database(write=True) as db:
        db.execute("DELETE FROM account_passkeys WHERE account_id = ?", (account_id,))
        db.execute("DELETE FROM passkey_challenges WHERE purpose = ?", (f"register:{account_id}",))
    return jsonify(ok=True)
