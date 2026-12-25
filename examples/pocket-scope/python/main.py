import struct
import threading

from arduino.app_bricks.web_ui import WebUI
from arduino.app_utils import App, Bridge
from embeddedandroid.dsp import DSP

code = DSP().load("dsp/scope.c", waves=2)
new = threading.Event()
newest = None  # (time for all samples in us, samples) from the sketch
screen = {}


def samples(took_us, data):
    global newest
    newest = took_us, bytes(data)
    new.set()


def work():
    new.wait(1)
    if not new.is_set():
        return
    new.clear()
    took_us, data = newest
    step_us = took_us / len(data)
    low, high, mean, hertz, start, leds = struct.unpack("4fi104s", code.call(struct.pack("fi", step_us, len(data)) + data))
    Bridge.notify("draw", leds)
    screen.update(low=low, high=high, mean=mean, hertz=hertz, start=start, step_us=step_us, samples=list(data))


def speed(us: int):
    Bridge.notify("set_interval", us)
    return {}


Bridge.provide("samples", samples)
ui = WebUI()
ui.expose_api("GET", "/screen", lambda: screen)
ui.expose_api("POST", "/speed/{us}", speed)

App.run(user_loop=work)
