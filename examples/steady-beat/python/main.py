import multiprocessing
import subprocess
import threading
import time

from arduino.app_bricks.web_ui import WebUI
from arduino.app_utils import App
from embeddedandroid.dsp import DSP

PERIOD = 0.001  # seconds between two beats
worst = {"linux": 0, "dsp": 0}  # microseconds, over the last 100 beats
helpers = []


def linux_beat(result):
    """The same beat on Linux, in a process of its own so that nothing in this app holds it up."""
    errors, last, due = [0] * 100, time.monotonic(), time.monotonic()
    n = 0
    while True:
        due += PERIOD
        time.sleep(max(0, due - time.monotonic()))
        now = time.monotonic()
        errors[n % 100] = abs(now - last - PERIOD) * 1e6
        last = now
        n += 1
        if n % 100 == 0:
            result.value = int(max(errors))


def dsp_beat(code):
    for data in code.frames(fps=1 / PERIOD, size=4):
        worst["dsp"] = int.from_bytes(data, "little")
        time.sleep(0.05)


def busy(on: bool):
    """Two endless loops for each of the four cores."""
    while helpers:
        helper = helpers.pop()
        helper.terminate()
        helper.wait()
    if on:
        helpers.extend(subprocess.Popen(["sh", "-c", "while :; do :; done"]) for _ in range(8))
    return {"busy": on}


def state():
    worst["linux"] = linux.value
    return {**worst, "busy": bool(helpers)}


linux = multiprocessing.Value("i", 0)
multiprocessing.Process(target=linux_beat, args=(linux,), daemon=True).start()
code = DSP().load("dsp/beat.c", period=PERIOD * 1e6)
threading.Thread(target=dsp_beat, args=(code,), daemon=True).start()

ui = WebUI()
ui.expose_api("GET", "/state", state)
ui.expose_api("POST", "/busy/{on}", busy)

App.run()
