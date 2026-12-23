#!/usr/bin/env python3
import os
import socket
import subprocess
import time
from pathlib import Path

SOCKET = Path("/run/fridge-door/door.sock")
PWM_ROOT = Path("/sys/class/pwm")
PULSES = {"lock": int(os.environ.get("FRIDGE_LOCK_NS", "1000000")),
          "unlock": int(os.environ.get("FRIDGE_UNLOCK_NS", "2000000"))}
PERIOD = 20_000_000

def pwm_chip():
    def find():
        return next((p for p in PWM_ROOT.glob("pwmchip*") if "3f20c000.pwm" in str(p.resolve())), None)
    chip = find()
    if chip is None:
        subprocess.run(["/usr/bin/dtoverlay", "pwm", "pin=18", "func=2"], check=False, timeout=6)
        for _ in range(15):
            chip = find()
            if chip:
                break
            time.sleep(.1)
    if chip is None:
        raise RuntimeError("PWM controller missing")
    result = subprocess.run(["/usr/bin/pinctrl", "get", "18"], check=True,
                            capture_output=True, text=True, timeout=2)
    if "PWM0" not in result.stdout:
        raise RuntimeError("GPIO18 not mapped to PWM0")
    return chip

def move(action, find_chip=pwm_chip, pause=time.sleep):
    pulse = PULSES[action]
    if not 950_000 <= pulse <= 2_050_000:
        raise ValueError("Unsafe calibrated pulse")
    chip = find_chip()
    channel = chip / "pwm0"
    if channel.exists():
        raise RuntimeError("PWM channel busy")
    (chip / "export").write_text("0")
    try:
        for _ in range(20):
            if (channel / "enable").exists():
                break
            pause(.05)
        (channel / "period").write_text(str(PERIOD))
        (channel / "duty_cycle").write_text(str(pulse))
        (channel / "enable").write_text("1")
        pause(0.8)
    finally:
        try:
            if (channel / "enable").exists():
                (channel / "enable").write_text("0")
        finally:
            (chip / "unexport").write_text("0")

def serve():
    for value in PULSES.values():
        if not 950_000 <= value <= 2_050_000:
            raise ValueError("Invalid calibrated pulse")
    SOCKET.unlink(missing_ok=True)
    last = -100.0
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(SOCKET))
        SOCKET.chmod(0o660)
        listener.listen(2)
        while True:
            connection, _ = listener.accept()
            with connection:
                connection.settimeout(2)
                try:
                    with connection.makefile("rb") as stream:
                        action = stream.readline(32).decode("ascii").strip()
                    if action not in PULSES or time.monotonic() - last < 2:
                        connection.sendall(b"ERROR\n")
                        continue
                    last = time.monotonic()
                    move(action)
                    connection.sendall(b"OK\n")
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                    print(f"Door movement failed: {type(error).__name__}", flush=True)
                    try:
                        connection.sendall(b"ERROR\n")
                    except OSError:
                        pass

if __name__ == "__main__":
    serve()
