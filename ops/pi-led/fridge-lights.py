#!/usr/bin/env python3
"""Mirror the fridge website's expiry status onto GPIO17 and GPIO22."""
import logging
from pathlib import Path
import signal
import subprocess
import threading

UNIT = "fridge-inventory.service"
INTERVAL = 10
PINS = (17, 22)
COLORS = {"red", "yellow", "off"}
READER = r"""
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from workflow import fridge_day, light_status

proc = Path("/proc") / sys.argv[1]
variables = (proc / "environ").read_bytes().split(b"\0")
prefix = b"BARCODE_DB="
override = next((entry[len(prefix):] for entry in variables
                 if entry.startswith(prefix)), b"")
db = (Path.cwd() / (os.fsdecode(override) or "demo.sqlite3")).resolve()
with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=3)) as conn:
    conn.row_factory = sqlite3.Row
    items = conn.execute("SELECT expiry_date FROM active_inventory").fetchall()
    print(light_status(items, fridge_day())["color"])
"""


def website_runtime():
    output = subprocess.check_output(
        ["systemctl", "--user", "show", UNIT, "-p", "MainPID", "-p", "WorkingDirectory"],
        text=True, timeout=5,
    )
    values = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
    pid, folder = values.get("MainPID", ""), values.get("WorkingDirectory", "")
    if not pid.isdigit() or int(pid) <= 0 or not folder:
        raise RuntimeError("Fridge website is not running")
    return pid, Path(folder)


def read_color():
    pid, folder = website_runtime()
    color = subprocess.check_output(
        [str(folder / ".venv/bin/python"), "-c", READER, pid],
        cwd=folder, text=True, timeout=8,
    ).strip()
    if color not in COLORS:
        raise ValueError("Invalid fridge light color")
    return color


def apply_color(red, yellow, color):
    red.off()
    yellow.off()
    if color == "red":
        red.on()
    elif color == "yellow":
        yellow.on()


def main():
    from gpiozero import LED

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    with LED(PINS[0], initial_value=False) as red, LED(PINS[1], initial_value=False) as yellow:
        last = None
        while not stop.is_set():
            try:
                color = read_color()
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as error:
                if last != "unavailable":
                    apply_color(red, yellow, "off")
                    logging.warning("Expiry status unavailable: %s", error)
                last = "unavailable"
            else:
                if last != color:
                    apply_color(red, yellow, color)
                    logging.info("Expiry light: %s", color)
                    last = color
            stop.wait(INTERVAL)
        apply_color(red, yellow, "off")


if __name__ == "__main__":
    main()
