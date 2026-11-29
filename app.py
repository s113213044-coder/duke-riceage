import base64
import io
import json
import os
import re
import subprocess
import unicodedata
from contextlib import closing
from datetime import date
from pathlib import Path

import click
from flask import Flask, current_app, jsonify, render_template, request
from PIL import Image, ImageChops, ImageFilter, ImageOps

from workflow import STORAGE_AREAS, api, connect, database, error, initialize, shelf_life, valid_barcode
from admin import admin


DEMO_BARCODE = "4711234567899"
BUILD_ID = "inventory-admin-20261129-1"
ROOT = Path(__file__).resolve().parent


def read_photo():
    photo = request.files.get("photo")
    if photo is None or not photo.filename:
        return None, error("photo_required", 400)
    try:
        with Image.open(photo.stream, formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > 50_000_000:
                return None, error("image_too_large", 413)
            grayscale = ImageOps.exif_transpose(image).convert("L")
        return grayscale, None
    except Image.DecompressionBombError:
        return None, error("image_too_large", 413)
    except (OSError, ValueError):
        return None, error("invalid_image", 400)


def png_bytes(image):
    png = io.BytesIO()
    image.save(png, format="PNG", compress_level=1)
    return png.getvalue()


def decoder(script, payload, timeout, *args):
    try:
        result = subprocess.run(
            [os.environ.get("BARCODE_NODE", "node"), str(ROOT / script), *args],
            input=payload, capture_output=True, check=True, timeout=timeout,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        current_app.logger.exception("Image decoder failed for %s", script)
        return None


def scaled(image, limit):
    width, height = image.size
    ratio = limit / max(width, height)
    if ratio >= 1:
        return image
    size = (max(1, round(width * ratio)), max(1, round(height * ratio)))
    return image.resize(size, Image.Resampling.LANCZOS, reducing_gap=2)


def sharpen_for_barcode(image, limit):
    return ImageOps.autocontrast(scaled(image, limit), cutoff=1).filter(ImageFilter.SHARPEN)


def barcode_variants(image, whole):
    enhanced = sharpen_for_barcode(whole, 1700)
    yield enhanced
    width, height = image.size
    if max(width, height) > 900:
        for x, y in ((0, 0), (0.35, 0), (0.175, 0.175), (0, 0.35), (0.35, 0.35)):
            box = (int(x * width), int(y * height), int((x + 0.65) * width), int((y + 0.65) * height))
            if box[0] < box[2] and box[1] < box[3]:
                yield sharpen_for_barcode(image.crop(box), 1700)
    # Try slanted labels in the full frame so a centered crop cannot cut the code off.
    angled = scaled(enhanced, 1200)
    for angle in (-30, 30):
        yield angled.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)


def read_barcodes(image):
    whole = scaled(image, 3600)
    codes = decoder("scan.cjs", png_bytes(whole), 15)
    if codes != []:
        return codes

    payload = [base64.b64encode(png_bytes(region)).decode("ascii") for region in barcode_variants(image, whole)]
    return decoder("scan.cjs", json.dumps(payload).encode("ascii"), 20, "variants")


DATE_PATTERN = re.compile(
    r"(?<![0-9])(?:(20[0-9]{2})([0-9]{2})([0-9]{2})|"
    r"(20[0-9]{2}|1[0-9]{2})(?:[ \t]*[-./年][ \t]*|[ \t]+)"
    r"([0-9]{1,2})(?:[ \t]*[-./月][ \t]*|[ \t]+)([0-9]{1,2}))(?![0-9])"
)
DATE_LABEL = re.compile(
    r"(?P<expiry>\b(?:EXP(?:IRY|IRATION)?|BEST\s+BEFORE|USE\s+BY|BBE)\b|有效(?:期限|日期)?|到期|賞味期限)"
    r"|(?P<made>\b(?:MFG|MFD|MANUFACTURED|PROD(?:UCTION)?)\b|製造|生產)", re.IGNORECASE
)
MONTH_DAY = re.compile(r"(?<![0-9])([0-9]{1,2})\s*[-./月]\s*([0-9]{1,2})(?:日)?(?![0-9])")


def classified_dates(text, manufacture_photo=False):
    found = {"expiry": set(), "made": set(), "unknown": set(), "partial_made": set()}
    next_label = "unknown"
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("−–—", "---"))
    text = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+(?=[\u4e00-\u9fff])", "", text)
    for line in text.splitlines():
        if not line.strip():
            continue
        labels = list(DATE_LABEL.finditer(line))
        matches = list(DATE_PATTERN.finditer(line))
        for match in matches:
            preceding = [label for label in labels if label.end() <= match.start()]
            kind = preceding[-1].lastgroup if preceding else next_label
            # A trailing label applies only when the line contains one date and one label.
            if not preceding and len(labels) == len(matches) == 1:
                kind = labels[0].lastgroup
            compact_year, compact_month, compact_day, year, month, day = match.groups()
            try:
                year_number = int(compact_year or year)
                if year_number < 200:
                    year_number += 1911
                candidate = date(year_number, int(compact_month or month), int(compact_day or day)).isoformat()
            except ValueError:
                continue
            found[kind].add(candidate)
        for partial in MONTH_DAY.finditer(line):
            if any(partial.start() < match.end() and match.start() < partial.end() for match in matches):
                continue
            preceding = [label for label in labels if label.end() <= partial.start()]
            kind = preceding[-1].lastgroup if preceding else next_label
            if kind == "made" or (kind == "unknown" and manufacture_photo and not labels):
                try:
                    found["partial_made"].add(date(2000, *map(int, partial.groups())).strftime("%m-%d"))
                except ValueError:
                    continue
        next_label = labels[-1].lastgroup if labels and not matches else "unknown"
    return found


def expiry_candidates(reads, manufacture_photo=False):
    expiry = set().union(*(read["expiry"] for read in reads))
    made = set().union(*(read["made"] for read in reads))
    unknown = set().union(*(read["unknown"] for read in reads))
    candidates = expiry or (set() if manufacture_photo else unknown - made)
    if not candidates:
        return [], "none"
    if len(candidates) > 1:
        return sorted(candidates), "conflict"
    if len(reads) > 1 and all(candidates <= (read["expiry"] | read["unknown"]) for read in reads):
        return sorted(candidates), "matched"
    return sorted(candidates), "review"


def date_candidates(*texts):
    return expiry_candidates([classified_dates(text) for text in texts if text is not None])


def read_dot_print(image, manufacture_photo):
    width, height = image.size
    if min(width, height) < 200:
        return None
    if max(width, height) < 2000:
        ratio = 2000 / max(width, height)
        image = image.resize((round(width * ratio), round(height * ratio)), Image.Resampling.LANCZOS)
        width, height = image.size
    # A narrow band avoids nearby batch codes and packaging graphics. Remove soft
    # illumination before joining the small gaps between dark ink dots.
    for left, right, top, threshold in (
        (0.15, 0.70, 0.48, 24),
        (0.15, 0.70, 0.48, 29),
        (0.17, 0.65, 0.48, 24),
        (0.15, 0.70, 0.37, 24),
        (0.15, 0.70, 0.59, 24),
    ):
        box = (int(width * left), int(height * top), int(width * right), int(height * (top + 0.082)))
        strip = image.crop(box)
        detail = ImageChops.subtract(strip.filter(ImageFilter.GaussianBlur(15)), strip)
        ink = detail.point(lambda value: 0 if value > threshold else 255)
        ink = ink.filter(ImageFilter.MinFilter(7)).filter(ImageFilter.MaxFilter(3))
        detected = decoder("dates.cjs", png_bytes(ink), 8, "dot-print")
        if detected:
            # On ink-dot dates a space or dot sometimes reads as a colon.
            if re.fullmatch(r"\s*20[0-9]{2}[ ./:\-]+[0-9]{2}[ ./:\-]+[0-9]{2}\s*", detected):
                detected = detected.replace(":", " ")
            reading = classified_dates(detected, manufacture_photo)
            if reading["unknown"]:
                return reading
    return None


def read_dates(image, retry=False, manufacture_photo=False):
    image = scaled(image, 2000)
    text = decoder("dates.cjs", png_bytes(image), 20)
    reads = [classified_dates(text, manufacture_photo)] if text is not None else []
    if retry and reads and not any(reads[0].values()):
        dot_read = read_dot_print(image, manufacture_photo)
        if dot_read:
            reads.append(dot_read)
    if len(reads) == 1 and (retry or any(reads[0].values())):
        enhanced = ImageOps.autocontrast(image, cutoff=1)
        if not any(reads[0].values()) and enhanced.height > enhanced.width:
            enhanced = enhanced.transpose(Image.Transpose.ROTATE_90)
        second_text = decoder("dates.cjs", png_bytes(enhanced), 20, "contrast")
        if second_text is not None:
            reads.append(classified_dates(second_text, manufacture_photo))
    dates, quality = expiry_candidates(reads, manufacture_photo)
    made = set().union(*(read["made"] for read in reads))
    if manufacture_photo and not made:
        made = set().union(*(read["unknown"] for read in reads)) - set(dates)
    partial = set().union(*(read["partial_made"] for read in reads))
    labeled_expiry = set().union(*(read["expiry"] for read in reads))
    unlabeled = set().union(*(read["unknown"] for read in reads)) - made - labeled_expiry
    return dict(date_candidates=dates, date_quality=quality, manufacture_candidates=sorted(made),
                manufacture_month_days=sorted(partial), ocr_available=text is not None,
                observed_dates=dict(expiry=sorted(labeled_expiry), manufacture=sorted(made),
                                    unlabeled=sorted(unlabeled), month_days=sorted(partial)))


def lookup_product(barcode):
    with database() as db:
        product = db.execute("SELECT name FROM products WHERE barcode = ?", (barcode,)).fetchone()
        return product, shelf_life(db, barcode)


@api.get("/products/<barcode>")
def product_by_barcode(barcode):
    barcode = barcode.zfill(13) if len(barcode) == 12 else barcode
    if not valid_barcode(barcode):
        return error("invalid_barcode", 400)
    product, rule = lookup_product(barcode)
    if product is None:
        return jsonify(barcode=barcode, error="product_not_found"), 404
    return jsonify(barcode=barcode, name=product["name"], shelf_life=rule)


@api.post("/scan")
def scan():
    image, failure = read_photo()
    if failure is not None:
        return failure
    codes = read_barcodes(image)
    if codes is None:
        return error("decoder_unavailable", 503)
    if not codes:
        return error("barcode_not_found", 422)
    if len(codes) > 1:
        return jsonify(error="multiple_barcodes", barcodes=codes), 422

    barcode = codes[0]
    product, rule = lookup_product(barcode)
    result = dict(barcode=barcode, shelf_life=rule, **read_dates(image))
    if product is None:
        return jsonify(**result, error="product_not_found"), 404
    return jsonify(**result, name=product["name"])


@api.post("/scan-dates")
def scan_dates():
    image, failure = read_photo()
    if failure is not None:
        return failure
    result = read_dates(image, retry=True, manufacture_photo=request.form.get("kind") == "manufacture")
    if not result["ocr_available"]:
        return error("ocr_unavailable", 503)
    return jsonify(result)


def create_app(db_path=None):
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.config.update(MAX_CONTENT_LENGTH=16 * 1024 * 1024, SESSION_COOKIE_SAMESITE="Strict")
    db_path = db_path or os.environ.get("BARCODE_DB") or ROOT / "demo.sqlite3"
    app.config.update(DATABASE=db_path, SECRET_KEY=initialize(db_path))
    app.register_blueprint(api)
    app.register_blueprint(admin)

    @app.cli.command("seed-demo")
    def seed_demo():
        with closing(connect(db_path)) as db, db:
            inserted = db.execute(
                "INSERT INTO products VALUES (?, ?) ON CONFLICT(barcode) DO NOTHING",
                (DEMO_BARCODE, "示範鮮奶"),
            ).rowcount
            if inserted:
                db.executemany(
                    "INSERT INTO inventory (barcode, expiry_date) VALUES (?, ?)",
                    [(DEMO_BARCODE, "2026-12-05"), (DEMO_BARCODE, "2026-12-09")],
                )
        click.echo("Demo product and inventory initialized.")

    @app.get("/")
    def home():
        return render_template("mobile.html", storage_areas=STORAGE_AREAS, build_id=BUILD_ID)

    @app.get("/api/health")
    def health():
        return jsonify(build=BUILD_ID), 200, {"Cache-Control": "no-store"}

    @app.errorhandler(413)
    def too_large(_exception):
        return error("upload_too_large", 413)

    return app
