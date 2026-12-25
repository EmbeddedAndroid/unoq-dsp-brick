"""Prints LEDCHECK lines: pictures made by the DSP, sent, and drawn by the microcontroller."""
import os
import subprocess
import time

from arduino.app_utils import App, Bridge
from embeddedandroid.dsp import DSP

sent, last = 0, b""


def draw(picture):
    global sent, last
    Bridge.notify("draw", picture)
    sent, last = sent + 1, picture


dsp = DSP()
live = dsp.live("dsp/pattern.c", fps=30, size=104, on_frame=draw)


def measure(name, seconds):
    s0, d0, t0 = sent, Bridge.call("drawn"), time.monotonic()
    Bridge.call("gap")
    time.sleep(seconds)
    s1, d1, t = sent, Bridge.call("drawn"), time.monotonic() - t0
    print(f"LEDCHECK {name}: sent {(s1 - s0) / t:.2f}/s, drawn {(d1 - d0) / t:.2f}/s, longest gap on the matrix {Bridge.call('gap') / 1000:.0f} ms", flush=True)


def loop():
    time.sleep(3)
    measure("idle", 20)
    busy = [subprocess.Popen(["sh", "-c", "while :; do :; done"]) for _ in range(8)]
    time.sleep(1)
    measure("8 busy loops", 20)
    for p in busy:
        p.kill()
    live.set(speed=0)
    time.sleep(0.5)
    shown = bytes(Bridge.call("shown"))
    print(f"LEDCHECK same picture on both sides: {shown == last}, {len(set(last))} brightness levels", flush=True)
    for row in range(8):
        print("LEDCHECK " + "".join(" .:-=+*#"[v] for v in shown[row * 13 : row * 13 + 13]), flush=True)
    live.set(speed=0.4)
    print("LEDCHECK done", flush=True)
    time.sleep(3600)


App.run(user_loop=loop)
