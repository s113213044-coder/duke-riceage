"""Read package dates with a vision model served by Ollama on another machine.

Configured by environment variables; without BARCODE_OLLAMA_URL nothing here runs
and date reading uses Tesseract only:

  BARCODE_OLLAMA_URL      e.g. http://100.67.38.72:11434 (the lab machine over Tailscale)
  BARCODE_OLLAMA_PROXY    HTTP proxy to reach it, e.g. http://127.0.0.1:1056 (ts-ollama on the Pi)
  BARCODE_OLLAMA_MODEL    default qwen3.5:9b
  BARCODE_OLLAMA_TIMEOUT  seconds per request, default 10

When the machine is off or slow, the caller falls back to Tesseract. After a
failure the model is skipped for a while, so people do not wait for a timeout
on every photo.
"""

import base64
import io
import json
import os
import re
import threading
import time
from datetime import date
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

from flask import current_app

RETRY_AFTER = 60  # seconds to skip the model after a failure
PROBE_TIMEOUT = 2  # seconds for the quick reachability check before sending a photo
PROBE_FRESH = 60  # seconds a successful check stays valid

_state = {"skip_until": 0.0, "probed_at": 0.0, "last_error": None, "last_ok": None, "last_seconds": None}
_lock = threading.Lock()

PROMPTS = {
    "expiry": (
        "這是食品包裝上印日期的地方。請找出有效日期（有效期限、EXP、BEST BEFORE、"
        "USE BY、賞味期限），以及製造日期（MFG、製造、生產）。"
    ),
    "manufacture": (
        "這是食品包裝上印製造日期的地方。請找出製造日期（MFG、製造、生產），"
        "也記下看到的有效日期。"
    ),
}
RULES = (
    "只回 JSON。printed 照包裝上印的樣子逐字抄下每個日期（含年份原樣，例如「115.06.30」），"
    "其他欄位的日期一律寫成 YYYY-MM-DD；民國年要換成西元（民國年 + 1911，例如 115 年 = 2026 年）。"
    "看得到日期但不知道是哪一種，放進 other。只有月和日、沒有年份的，放進 month_days，寫成 MM-DD。"
    "只填包裝上真的印出來的日期，不要自己推算：例如只印製造日期和「保存期限 10 天」，"
    "expiry 要寫 null，製造日期放 manufacture。看不清楚的不要猜，寫 null 或空陣列。"
)
SCHEMA = {
    "type": "object",
    "properties": {
        "expiry": {"type": ["string", "null"]},
        "manufacture": {"type": ["string", "null"]},
        "other": {"type": "array", "items": {"type": "string"}},
        "month_days": {"type": "array", "items": {"type": "string"}},
        "printed": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["printed", "expiry", "manufacture", "other", "month_days"],
}


def configured():
    return bool(os.environ.get("BARCODE_OLLAMA_URL"))


def status():
    with _lock:
        state = dict(_state)
    return dict(
        configured=configured(),
        model=os.environ.get("BARCODE_OLLAMA_MODEL", "qwen3.5:9b") if configured() else None,
        paused=state["skip_until"] > time.monotonic(),
        last_ok=state["last_ok"],
        last_error=state["last_error"],
        last_seconds=state["last_seconds"],
    )


def _opener():
    proxy = os.environ.get("BARCODE_OLLAMA_PROXY")
    return build_opener(ProxyHandler({"http": proxy} if proxy else {}))


def _valid_date(text):
    try:
        value = date.fromisoformat(str(text).strip())
    except ValueError:
        return None
    return value.isoformat() if 2000 <= value.year <= 2100 else None


def _valid_month_day(text):
    try:
        return date(2000, *map(int, str(text).strip().split("-"))).strftime("%m-%d")
    except (TypeError, ValueError):
        return None


ROC_DATE = re.compile(r"(?<![0-9])(1[0-4][0-9])\s*[年./-]\s*([0-9]{1,2})\s*[月./-]\s*([0-9]{1,2})(?![0-9])")


def _roc_years(answer):
    """Month-day -> western year for ROC dates the model copied as printed."""
    years = {}
    for text in answer.get("printed") or []:
        for roc, month, day in ROC_DATE.findall(str(text)):
            try:
                value = date(int(roc) + 1911, int(month), int(day))
            except ValueError:
                continue
            years[value.strftime("%m-%d")] = value.year
    return years


def _fix_roc(value, years):
    # The model sometimes adds 1910 instead of 1911. When the printed text shows
    # an ROC date with the same month and day, its conversion wins.
    if value and value[5:] in years:
        return f"{years[value[5:]]}{value[4:]}"
    return value


def to_read(answer):
    """Turn the model's JSON into the shape classified_dates() returns."""
    read = {"expiry": set(), "made": set(), "unknown": set(), "partial_made": set()}
    if not isinstance(answer, dict):
        return read
    years = _roc_years(answer)
    for key in ("expiry", "manufacture"):
        answer[key] = _fix_roc(_valid_date(answer.get(key)) if answer.get(key) else None, years)
    answer["other"] = [_fix_roc(_valid_date(value), years) for value in answer.get("other") or []]
    for key, kind in (("expiry", "expiry"), ("manufacture", "made")):
        value = _valid_date(answer.get(key)) if answer.get(key) else None
        if value:
            read[kind].add(value)
    for value in answer.get("other") or []:
        value = _valid_date(value)
        if value and value not in read["expiry"] | read["made"]:
            read["unknown"].add(value)
    for value in answer.get("month_days") or []:
        value = _valid_month_day(value)
        if value:
            read["partial_made"].add(value)
    return read


def _fail(failure):
    current_app.logger.warning("Vision model unavailable, using Tesseract: %s", failure)
    with _lock:
        _state.update(skip_until=time.monotonic() + RETRY_AFTER, probed_at=0.0,
                      last_error=str(failure)[:200])


def _reachable():
    # A photo request may take several seconds while the model loads, so it gets
    # a long timeout. Check first with a tiny request that fails fast when the
    # lab machine is off, so the first photo after it went away waits ~2 s, not 10.
    with _lock:
        if time.monotonic() - _state["probed_at"] < PROBE_FRESH:
            return True
    url = os.environ["BARCODE_OLLAMA_URL"].rstrip("/") + "/api/version"
    try:
        with _opener().open(url, timeout=PROBE_TIMEOUT) as response:
            json.load(response)
    except (OSError, URLError, ValueError) as failure:
        _fail(failure)
        return False
    with _lock:
        _state["probed_at"] = time.monotonic()
    return True


def unavailable():
    """True when the model is configured but cannot be used right now."""
    with _lock:
        return configured() and _state["skip_until"] > time.monotonic()


def read_dates(image, kind="expiry"):
    """Return one read dict, or None when the model is off, paused or failed."""
    if not configured():
        return None
    with _lock:
        if _state["skip_until"] > time.monotonic():
            return None
    if not _reachable():
        return None
    photo = image.convert("RGB")
    photo.thumbnail((1280, 1280))
    buffer = io.BytesIO()
    photo.save(buffer, "JPEG", quality=85)
    body = json.dumps(dict(
        model=os.environ.get("BARCODE_OLLAMA_MODEL", "qwen3.5:9b"),
        prompt=PROMPTS.get(kind, PROMPTS["expiry"]) + RULES,
        images=[base64.b64encode(buffer.getvalue()).decode()],
        format=SCHEMA, think=False, stream=False, keep_alive="30m",
        options=dict(temperature=0),
    )).encode()
    url = os.environ["BARCODE_OLLAMA_URL"].rstrip("/") + "/api/generate"
    timeout = float(os.environ.get("BARCODE_OLLAMA_TIMEOUT", "10"))
    started = time.monotonic()
    try:
        request = Request(url, data=body, headers={"Content-Type": "application/json"})
        with _opener().open(request, timeout=timeout) as response:
            answer = json.loads(json.load(response)["response"])
    except (OSError, URLError, ValueError, KeyError, TypeError) as failure:
        _fail(failure)
        return None
    seconds = round(time.monotonic() - started, 2)
    with _lock:
        _state.update(skip_until=0.0, probed_at=time.monotonic(), last_error=None, last_ok=time.strftime("%Y-%m-%dT%H:%M:%S"),
                      last_seconds=seconds)
    return to_read(answer)
