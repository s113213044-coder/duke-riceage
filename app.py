import base64
import hashlib
import sqlite3
from calendar import monthrange
from collections import Counter
import io
import json
import os
import re
import subprocess
import threading
import unicodedata
from contextlib import closing
from datetime import date, datetime
from itertools import islice
from pathlib import Path

import click
from flask import Flask, abort, current_app, jsonify, render_template, request, send_file, session
from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

from workflow import STORAGE_AREAS, api, connect, database, date_scan_signature, error, initialize, shelf_life, valid_barcode
from admin import admin

try:
    from passkeys import passkeys
except ImportError:
    passkeys = None


DEMO_BARCODE = "4711234567899"
BUILD_ID = "inventory-fixes-20261208-2"
ROOT = Path(__file__).resolve().parent
# Each scan starts Node or Tesseract and loads an OCR model. Limit how many run
# at once so a few simultaneous uploads cannot exhaust a Raspberry Pi's memory.
SCAN_SLOTS = threading.BoundedSemaphore(max(1, int(os.environ.get("BARCODE_SCAN_SLOTS", "1"))))
SCAN_WAIT_SECONDS = 30


def limit_scans(view):
    def wrapped(*args, **kwargs):
        if not SCAN_SLOTS.acquire(timeout=SCAN_WAIT_SECONDS):
            return error("scanner_busy", 503)
        try:
            return view(*args, **kwargs)
        finally:
            SCAN_SLOTS.release()
    wrapped.__name__ = view.__name__
    return wrapped
ZXING_ASSETS = {
    "reader.js": ("iife/reader/index.js", "text/javascript"),
    "reader.wasm": ("reader/zxing_reader.wasm", "application/wasm"),
}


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
    if max(image.size) > 900:
        yield from (sharpen_for_barcode(tile, 1700) for tile in barcode_tiles(image))
    angled = scaled(enhanced, 1300)
    for angle in (-30, 30, 45):
        yield rotate_image(angled, angle)


def barcode_tiles(image):
    width, height = image.size
    for x, y in ((0.175, 0.175), (0, 0), (0.35, 0), (0, 0.35), (0.35, 0.35)):
        left, top = int(x * width), int(y * height)
        right = max(left + 1, int((x + 0.65) * width))
        bottom = max(top + 1, int((y + 0.65) * height))
        yield image.crop((left, top, right, bottom))


def distant_barcode_variants(image):
    # Prefer detailed tiles so a distant barcode is sampled at near-native size.
    def detail_score(tile):
        sample = scaled(tile, 640)
        detail = ImageChops.difference(sample, sample.filter(ImageFilter.BoxBlur(2)))
        return ImageStat.Stat(detail).rms[0]

    tiles = sorted(barcode_tiles(image), key=detail_score, reverse=True)
    for tile in tiles[:3]:
        tile = scaled(tile, 2100)
        # On an isolated label the bars form strong parallel lines. Align them
        # before the reader samples the bars across their width.
        angle = date_alignment(tile)
        yield rotate_image(sharpen_for_barcode(tile, 2100), angle)
        if abs(angle % 90 - 45) > 5:
            yield rotate_image(tile, 45)


def read_barcodes(image):
    whole = scaled(image, 3600)
    codes = decoder("scan.cjs", png_bytes(whole), 12)
    if codes != []:
        return codes

    for variants in (barcode_variants(image, whole),
                     distant_barcode_variants(image) if max(image.size) > 1500 else ()):
        payload = image_batch(variants, jpeg=True)
        if payload == b"[]":
            continue
        codes = decoder("scan.cjs", payload, 18, "variants")
        if codes != []:
            return codes
    return []


def image_batch(images, jpeg=False):
    encoded = []
    for image in images:
        if jpeg:
            data = io.BytesIO()
            image.save(data, "JPEG", quality=94)
            value = data.getvalue()
        else:
            value = png_bytes(image)
        encoded.append(base64.b64encode(value).decode("ascii"))
    return json.dumps(encoded).encode("ascii")


def date_ocr(images, timeout, mode=None):
    images = list(images)
    executable = os.environ.get("BARCODE_TESSERACT")
    if executable:
        command = [executable, "stdin", "stdout", "--oem", "1"]
        model_dir = os.environ.get("BARCODE_TESSDATA")
        if model_dir:
            command.extend(("--tessdata-dir", model_dir))
        if mode == "dot-batch":
            command.extend(("-l", "eng", "--psm", "7",
                            "-c", "tessedit_char_whitelist=0123456789./:- "))
        elif mode == "line-batch":
            command.extend(("-l", "eng+chi_tra", "--psm", "6"))
        else:
            command.extend(("-l", "eng+chi_tra", "--psm", "11",
                            "-c", f"thresholding_method={2 if mode else 0}"))
        try:
            if len(images) == 1:
                payload = png_bytes(images[0])
            else:
                pages = io.BytesIO()
                images[0].save(pages, "TIFF", save_all=True, append_images=images[1:],
                               compression="tiff_deflate")
                payload = pages.getvalue()
            result = subprocess.run(command, input=payload, capture_output=True, check=True,
                                    timeout=timeout, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
            return result.stdout.decode("utf-8").split("\f")
        except (OSError, ValueError, subprocess.SubprocessError):
            current_app.logger.warning("Local Tesseract failed, trying Tesseract.js", exc_info=True)
    if mode:
        return decoder("dates.cjs", image_batch(images), timeout, mode) or []
    text = decoder("dates.cjs", png_bytes(images[0]), timeout)
    return [] if text is None else [text]


DATE_PATTERN = re.compile(
    r"(?<![0-9])(?:(20[0-9]{2})([0-9]{2})([0-9]{2})|"
    r"(20[0-9]{2}|1[0-9]{2})(?:[ \t]*[-./年][ \t]*|[ \t]+)"
    r"([0-9]{1,2})(?:[ \t]*[-./月][ \t]*|[ \t]+)([0-9]{1,2}))(?![0-9])"
)
DATE_LABEL = re.compile(
    r"(?P<expiry>\b(?:EXP(?:IRY|IRATION)?|BEST\s+BEFORE|USE\s+BY|BBE)(?![A-Za-z])|有效(?:期限|日期)?|到期|賞味期限)"
    r"|(?P<made>\b(?:MFG|MFD|MANUFACTURED|PROD(?:UCTION)?)(?![A-Za-z])|製造|生產)", re.IGNORECASE
)
MONTH_DAY = re.compile(r"(?<![0-9])([0-9]{1,2})\s*[-./月]\s*([0-9]{1,2})(?:日)?(?![0-9])")
# Formats with the year last or abbreviated. These are ambiguous, so every valid
# reading becomes a candidate and the user picks one when there is more than one.
# 12/06/2027: day/month/year (European imports) or month/day/year (US imports).
YEAR_LAST = re.compile(
    r"(?<![0-9./-])([0-9]{1,2})[ \t]*[-./][ \t]*([0-9]{1,2})[ \t]*[-./][ \t]*(20[0-9]{2})(?![0-9])"
)
# 27.06.12: year.month.day (Asian packaging) or day.month.year (European packaging).
SHORT_YEAR = re.compile(r"(?<![0-9./-])([0-9]{2})[-./]([0-9]{2})[-./]([0-9]{2})(?![0-9]|[-./][0-9])")
# 06/2027 or 2027/06: best before the end of that month.
MONTH_YEAR = re.compile(
    r"(?<![0-9./-])(?:([0-9]{1,2})[ \t]*[-./][ \t]*(20[0-9]{2})|(20[0-9]{2})[ \t]*[-./年][ \t]*([0-9]{1,2})月?)"
    r"(?![0-9]|[ \t]*[-./月][ \t]*[0-9])"
)


def valid_dates(*parts, earliest_year=2000):
    dates = []
    for year, month, day in parts:
        try:
            value = date(year, month, day).isoformat()
        except ValueError:
            continue
        if year >= earliest_year and value not in dates:
            dates.append(value)
    return dates


def other_date_formats(line):
    for match in YEAR_LAST.finditer(line):
        first, second, year = map(int, match.groups())
        yield match, valid_dates((year, second, first), (year, first, second))
    for match in SHORT_YEAR.finditer(line):
        first, middle, last = map(int, match.groups())
        # Expiry dates are recent, which rules out readings with a year before 2020.
        yield match, valid_dates((2000 + first, middle, last), (2000 + last, middle, first), earliest_year=2020)
    for match in MONTH_YEAR.finditer(line):
        month, year, year_first, month_second = match.groups()
        year, month = (int(year), int(month)) if year else (int(year_first), int(month_second))
        if 1 <= month <= 12:
            yield match, valid_dates((year, month, monthrange(year, month)[1]))


def overlaps(span, spans):
    return any(span.start() < other.end() and other.start() < span.end() for other in spans)


def classified_dates(text, manufacture_photo=False):
    found = {"expiry": set(), "made": set(), "unknown": set(), "partial_made": set()}
    next_label = "unknown"
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("−–—", "---"))
    text = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+(?=[\u4e00-\u9fff])", "", text)
    for line in text.splitlines():
        if not line.strip():
            continue
        labels = list(DATE_LABEL.finditer(line))
        readings = []
        for match in DATE_PATTERN.finditer(line):
            compact_year, compact_month, compact_day, year, month, day = match.groups()
            try:
                year_number = int(compact_year or year)
                if year_number < 200:
                    year_number += 1911
                candidate = date(year_number, int(compact_month or month), int(compact_day or day)).isoformat()
            except ValueError:
                continue
            readings.append((match, [candidate]))
        for match, candidates in other_date_formats(line):
            if candidates and not overlaps(match, [span for span, _ in readings]):
                readings.append((match, candidates))
        spans = [span for span, _ in readings]
        for match, candidates in readings:
            preceding = [label for label in labels if label.end() <= match.start()]
            kind = preceding[-1].lastgroup if preceding else next_label
            # A trailing label applies only when the line contains one date and one label.
            if not preceding and len(labels) == len(readings) == 1:
                kind = labels[0].lastgroup
            found[kind].update(candidates)
        for partial in MONTH_DAY.finditer(line):
            if overlaps(partial, spans):
                continue
            preceding = [label for label in labels if label.end() <= partial.start()]
            kind = preceding[-1].lastgroup if preceding else next_label
            if kind == "made" or (kind == "unknown" and manufacture_photo and not labels):
                try:
                    found["partial_made"].add(date(2000, *map(int, partial.groups())).strftime("%m-%d"))
                except ValueError:
                    continue
        next_label = labels[-1].lastgroup if labels and not readings else "unknown"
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


def rotate_image(image, angle, fill=255):
    return image.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=fill)


def date_alignment(image):
    # The best-aligned text forms rows with a stronger ink projection than its
    # tilted versions. Use a small image to estimate the angle before OCR.
    small = scaled(image, 480)
    ink = ImageChops.subtract(small.filter(ImageFilter.GaussianBlur(4)), small)
    ink = ink.point(lambda value: min(255, max(0, value - 10) * 3))

    def row_score(angle):
        rotated = ink.rotate(angle, expand=True, fillcolor=0)
        rows = list(rotated.resize((1, rotated.height), Image.Resampling.BOX).getdata())
        strength = sum(rows)
        return sum(value * value for value in rows) / max(1, strength)

    coarse = max(range(-85, 90, 10), key=row_score)
    return max((*range(coarse - 6, coarse + 7, 2), 0, 90), key=row_score)


def dot_print_images(image, tight=False):
    width, height = image.size
    # Try the central stamp area and likely text rows, including off-center ones.
    windows = (
        (0.15, 0.70, 0.48, 0.562, 24, 7),
        (0.15, 0.70, 0.48, 0.562, 29, 7),
        (0.15, 0.70, 0.48, 0.562, 33, 7),
        (0.19, 0.69, 0.485, 0.55, 22, 5),
        (0.16, 0.80, 0.45, 0.53, 23, 5),
        (0.16, 0.80, 0.54, 0.62, 23, 5),
    )
    if tight:
        # Rotating a photo leaves more surrounding area in the expanded frame.
        windows = ((0.26, 0.59, 0.49, 0.545, 30, 7),
                   (0.26, 0.59, 0.49, 0.55, 26, 5),
                   (0.24, 0.61, 0.49, 0.545, 30, 7))
    for left, right, top, bottom, threshold, bridge in windows:
        box = (int(width * left), int(height * top), int(width * right), int(height * bottom))
        strip = image.crop(box)
        detail = ImageChops.subtract(strip.filter(ImageFilter.GaussianBlur(15)), strip)
        ink = detail.point(lambda value: 0 if value > threshold else 255)
        if not tight:
            # Remove small reflection and compression artifacts before joining the dots.
            ink = ink.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
        ink = ink.filter(ImageFilter.MinFilter(bridge)).filter(ImageFilter.MaxFilter(3))
        yield ink


def recover_dot_dates(groups, manufacture_photo):
    for group in groups:
        texts = date_ocr(group, 12, "dot-batch")
        reads = []
        for text in texts:
            # On ink-dot dates a space or dot sometimes reads as a colon.
            if re.fullmatch(r"\s*20[0-9]{2}[ ./:\-]+[0-9]{2}[ ./:\-]+[0-9]{2}\s*", text):
                text = text.replace(":", " ")
            reading = classified_dates(text, manufacture_photo)
            if reading["unknown"]:
                reads.append(reading)
        if reads:
            return reads
    return []


def read_dates(image, retry=False, manufacture_photo=False):
    preview = scaled(image, 1050)
    reads = [classified_dates(text, manufacture_photo) for text in date_ocr((preview,), 14)]
    if retry and not any(read[kind] for read in reads for kind in ("expiry", "made", "unknown")):
        reads.extend(retry_date_reads(image, preview, manufacture_photo))
    return dates_result(reads, manufacture_photo)


def dates_result(reads, manufacture_photo):
    dates, quality = expiry_candidates(reads, manufacture_photo)
    made = set().union(*(read["made"] for read in reads))
    if manufacture_photo and not made:
        made = set().union(*(read["unknown"] for read in reads)) - set(dates)
    partial = set().union(*(read["partial_made"] for read in reads))
    labeled_expiry = set().union(*(read["expiry"] for read in reads))
    unlabeled = set().union(*(read["unknown"] for read in reads)) - made - labeled_expiry
    return dict(date_candidates=dates, date_quality=quality, manufacture_candidates=sorted(made),
                manufacture_month_days=sorted(partial), ocr_available=bool(reads),
                observed_dates=dict(expiry=sorted(labeled_expiry), manufacture=sorted(made),
                                    unlabeled=sorted(unlabeled), month_days=sorted(partial)))


DATE_KINDS = ("expiry", "manufacture")
DATE_REGIONS = ("full", "crop")


def boxed_date_image(image):
    # The phone sends only the area the user boxed: usually one or two short
    # rows. Enlarge small boxes so digits are tall enough for Tesseract and add
    # a margin in the background colour so edge glyphs are not cut off.
    width, height = image.size
    ratio = min(4.0, 1400 / max(width, height))
    if ratio < 1 and max(width, height) <= 2000:
        ratio = 1
    if ratio != 1:
        size = (max(1, round(width * ratio)), max(1, round(height * ratio)))
        image = image.resize(size, Image.Resampling.LANCZOS)
    image = ImageOps.autocontrast(image, cutoff=1)
    margin = max(12, image.height // 6)
    background = int(ImageStat.Stat(image).median[0])
    return ImageOps.expand(image, border=margin, fill=background)


def boxed_dot_images(image):
    # Inkjet date codes are rows of separate dots. Blur them into solid strokes,
    # then cut to black and white, at a few sizes because the dot pitch varies.
    for height, spread in ((130, 0.06), (130, 0.08), (130, 0.1), (90, 0.08), (60, 0.1)):
        ratio = height / image.height
        resized = image.resize((max(1, round(image.width * ratio)), height), Image.Resampling.LANCZOS)
        merged = ImageOps.autocontrast(resized.filter(ImageFilter.GaussianBlur(height * spread / 2)), cutoff=2)
        cut = ImageStat.Stat(merged).mean[0] * 0.85
        yield ImageOps.expand(merged.point(lambda value: 0 if value < cut else 255), border=20, fill=255)


def most_read(reads):
    # Each variant may misread a digit differently; keep the date read most often.
    counts = Counter(day for read in reads for kind in ("expiry", "made", "unknown") for day in read[kind])
    if not counts:
        return reads
    top = max(counts.values())
    keep = {day for day, count in counts.items() if count == top}
    return [read for read in reads if (read["expiry"] | read["made"] | read["unknown"]) & keep]


def read_boxed_dates(image, retry=False, manufacture_photo=False):
    boxed = boxed_date_image(image)
    variants = [boxed]
    if min(boxed.size) >= 60:
        roll = (date_alignment(boxed) + 45) % 90 - 45
        if abs(roll) >= 2:
            variants.append(rotate_image(boxed, roll, fill=int(ImageStat.Stat(boxed).median[0])))
    # A box may hold a label and a date ("有效日期 2027.03.15") or two rows, so
    # read it as one block first; then as a single line of digits only.
    reads = [classified_dates(text, manufacture_photo) for text in date_ocr(variants, 14, "line-batch")]
    found = lambda: any(read[kind] for read in reads for kind in ("expiry", "made", "unknown"))
    if not found():
        # Digits only, one line: plain first, then with ink dots joined.
        texts = date_ocr([boxed, *boxed_dot_images(image)], 24, "dot-batch")
        reads = most_read([classified_dates(text, manufacture_photo) for text in texts])
    if not found() and retry:
        # Fall back to the whole-photo reader, which also handles ink-dot prints.
        return read_dates(image, retry=True, manufacture_photo=manufacture_photo)
    return dates_result(reads, manufacture_photo)


def retry_date_reads(image, preview, manufacture_photo):
    angle = date_alignment(image)
    straight = round(angle / 90) * 90
    near_straight = abs(angle - straight) < 4
    if near_straight:
        angle = straight
    angles = tuple((angle + turn) % 360 for turn in (0, 180, 90, 270))
    # Full-size phone photos of an upright dot print benefit from using the
    # original pixels when making the small line crops.
    if near_straight and max(image.size) >= 1600 and min(image.size) >= 200:
        turns = (0, (straight + 180) % 360) if straight == 0 else (straight % 360, (straight + 180) % 360)
        for turn in turns:
            oriented = scaled(rotate_image(image, turn), 2000)
            dot_reads = recover_dot_dates((islice(dot_print_images(oriented), 3),), manufacture_photo)
            if dot_reads:
                return dot_reads
    base = scaled(preview, 1100)
    variants = (ImageOps.autocontrast(rotate_image(base, rotation), cutoff=1) for rotation in angles)
    texts = date_ocr(variants, 18, "batch")
    reads = [classified_dates(value, manufacture_photo) for value in texts]
    if any(read[kind] for read in reads for kind in ("expiry", "made", "unknown")) or min(image.size) < 200:
        return reads
    stamp = scaled(image, 2400)
    if not near_straight:
        roll = (angle + 45) % 90 - 45
        # A short row of ink dots can still have a small residual slant.
        crops = (crop for correction in (-1, 0, 1)
                 for crop in dot_print_images(scaled(rotate_image(stamp, roll + correction), 2000), tight=True))
        dot_reads = recover_dot_dates((crops,), manufacture_photo)
        if dot_reads:
            return reads + dot_reads
    groups = (dot_print_images(scaled(rotate_image(stamp, rotation), 2000)) for rotation in angles)
    return reads + recover_dot_dates(groups, manufacture_photo)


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
@limit_scans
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
    result = dict(barcode=barcode, shelf_life=rule)
    if request.form.get("barcode_only") != "1":
        result.update(read_dates(image))
    if product is None:
        return jsonify(**result, error="product_not_found"), 404
    return jsonify(**result, name=product["name"])


@api.post("/scan-dates")
@limit_scans
def scan_dates():
    # Only fixed words are accepted; none of these fields are ever put into SQL text.
    kind = request.form.get("kind", "expiry")
    region = request.form.get("region", "full")
    if kind not in DATE_KINDS or region not in DATE_REGIONS:
        return error("invalid_field", 400)
    barcode = request.form.get("barcode", "")[:20]
    image, failure = read_photo()
    if failure is not None:
        return failure
    account_id = session["account_id"]
    image_hash = None
    saved = None
    if valid_barcode(barcode):
        fingerprint = hashlib.sha256(f"{image.width}x{image.height}:".encode())
        fingerprint.update(image.tobytes())
        image_hash = fingerprint.hexdigest()
        with database() as db:
            saved = db.execute(
                """SELECT feedback.corrected FROM operation_date_feedback AS feedback
                   JOIN operations AS op USING (operation_id)
                   WHERE feedback.image_hash = ? AND op.account_id = ? AND op.barcode = ?
                     AND op.status = 'confirmed' AND feedback.kind = ?
                   ORDER BY op.finished_at DESC, feedback.rowid DESC LIMIT 1""",
                (image_hash, account_id, barcode, kind),
            ).fetchone()
    if saved:
        value = saved["corrected"]
        read = {"expiry": [], "manufacture": [], "unlabeled": [], "month_days": []}
        read[kind] = [value]
        result = dict(observed_dates=read, date_candidates=read["expiry"],
                      manufacture_candidates=read["manufacture"], manufacture_month_days=[],
                      date_quality="review", ocr_available=True, from_correction=True)
    else:
        reader = read_boxed_dates if region == "crop" else read_dates
        result = reader(image, retry=True, manufacture_photo=kind == "manufacture")
    if not result["ocr_available"]:
        return error("ocr_unavailable", 503)
    if image_hash and any(result["observed_dates"][key] for key in ("expiry", "manufacture", "unlabeled")):
        if not saved:
            observed = result["observed_dates"]
            with database() as db:
                for date_kind in ("expiry", "manufacture"):
                    candidates = observed[date_kind] or observed["unlabeled"]
                    if len(candidates) != 1:
                        continue
                    match = db.execute(
                        """SELECT 1 FROM operation_date_feedback AS feedback
                           JOIN operations AS op USING (operation_id)
                           WHERE op.account_id = ? AND op.barcode = ? AND op.status = 'confirmed'
                             AND feedback.kind = ? AND feedback.recognized = ? LIMIT 1""",
                        (account_id, barcode, date_kind, candidates[0]),
                    ).fetchone()
                    if match:
                        result.setdefault("date_review_kinds", []).append(date_kind)
        result["date_scan_token"] = date_scan_signature().dumps(
            dict(account=account_id, barcode=barcode, image=image_hash, dates=result["observed_dates"])
        )
    return jsonify(result)


def create_app(db_path=None):
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.config.update(MAX_CONTENT_LENGTH=16 * 1024 * 1024, SESSION_COOKIE_SAMESITE="Strict",
                      SESSION_COOKIE_SECURE=os.environ.get("BARCODE_HTTPS_ONLY") == "1")
    db_path = db_path or os.environ.get("BARCODE_DB") or ROOT / "demo.sqlite3"
    app.config.update(DATABASE=db_path, SECRET_KEY=initialize(db_path))
    app.config["PASSKEY_ORIGIN"] = (
        os.environ.get("BARCODE_PASSKEY_ORIGIN", "https://carrotlsa.duckdns.org:8443") if passkeys else ""
    )
    app.register_blueprint(api)
    app.register_blueprint(admin)
    if passkeys:
        app.register_blueprint(passkeys)
    else:
        app.logger.warning("Passkey dependencies are unavailable; password login remains available.")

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

    @app.cli.command("backup")
    @click.option("--dir", "backup_dir", type=click.Path(file_okay=False, path_type=Path),
                  default=lambda: os.environ.get("BARCODE_BACKUP_DIR") or ROOT / "backups",
                  show_default="BARCODE_BACKUP_DIR or ./backups")
    @click.option("--keep", type=click.IntRange(min=1), default=14, show_default=True,
                  help="Number of newest backups to keep.")
    def backup(backup_dir, keep):
        """Copy the database while the website keeps running."""
        backup_dir.mkdir(parents=True, exist_ok=True)
        target = backup_dir / f"fridge-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
        partial = target.with_suffix(".partial")
        # The backup API includes writes still in the WAL file, which a plain file copy can miss.
        with closing(connect(db_path)) as source, closing(sqlite3.connect(partial)) as copy:
            source.backup(copy)
            copy.execute("PRAGMA journal_mode = DELETE")
            if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise click.ClickException(f"Integrity check failed; kept {partial} for inspection.")
        partial.replace(target)
        old_backups = sorted(backup_dir.glob("fridge-*.sqlite3"), reverse=True)[keep:]
        for old in old_backups:
            old.unlink()
        click.echo(f"Backup written to {target} ({len(old_backups)} old backups removed).")

    @app.get("/")
    def home():
        return render_template("mobile.html", storage_areas=STORAGE_AREAS, build_id=BUILD_ID,
                               passkey_origin=app.config["PASSKEY_ORIGIN"])

    @app.get("/camera-scanner/<asset>")
    def camera_scanner_asset(asset):
        if asset not in ZXING_ASSETS:
            abort(404)
        relative_path, media_type = ZXING_ASSETS[asset]
        path = ROOT / "node_modules" / "zxing-wasm" / "dist" / relative_path
        if not path.is_file():
            abort(404)
        return send_file(path, mimetype=media_type)

    @app.get("/api/health")
    def health():
        return jsonify(build=BUILD_ID), 200, {"Cache-Control": "no-store"}

    @app.errorhandler(413)
    def too_large(_exception):
        return error("upload_too_large", 413)

    @app.errorhandler(sqlite3.OperationalError)
    def database_busy(exception):
        # Still locked after the connection timeout: ask the phone to retry instead of a 500.
        if "locked" in str(exception) or "busy" in str(exception):
            return error("database_busy", 503)
        raise exception

    return app
