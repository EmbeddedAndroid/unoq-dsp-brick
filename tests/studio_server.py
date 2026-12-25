#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The whole app with all demos on a computer without a board: python3 tests/studio_server.py [PORT]

As page_server.py, and with a small App and Bridge in place of Arduino's. TROUBLE names a demo that does not start.
"""
import os
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import page_server as p


class App:
    """What Arduino's does: start the web server, wait, and stop everything on SIGTERM."""

    def __init__(self):
        self.bricks = []

    def run(self, user_loop=None):
        signal.signal(signal.SIGTERM, lambda *_: self.end())
        for brick in self.bricks:
            if isinstance(brick, p.WebUI):
                brick.start()
                threading.Thread(target=brick.run, daemon=True).start()
        while True:
            user_loop()

    def end(self):
        for brick in self.bricks:
            if hasattr(brick, "stop"):
                brick.stop()
        os._exit(143)


class Bridge:
    @staticmethod
    def notify(name, *what):
        if name != "draw":
            print("bridge:", name, *what, flush=True)


def main():
    p.stubs()
    app = App()

    def brick(cls):
        begin = cls.__init__
        cls.__init__ = lambda self, *a, **k: (begin(self, *a, **k), app.bricks.append(self))[0]
        return cls

    utils = sys.modules["arduino.app_utils"]
    utils.App, utils.Bridge, utils.brick = app, Bridge, brick
    p.WebUI = brick(p.WebUI)
    sys.modules["arduino.app_bricks.web_ui"].WebUI = p.WebUI
    sys.modules["arduino.app_bricks"].web_ui = sys.modules["arduino.app_bricks.web_ui"]
    service = subprocess.Popen([sys.executable, str(p.HERE / "native_dsp.py"), str(p.DSP_PORT)])
    try:
        run()
    finally:
        service.terminate()


def run():
    from embeddedandroid import dsp

    dsp.HOST, dsp.PORT = "127.0.0.1", p.DSP_PORT
    dsp.APP = Path(os.environ.get("APP") or tempfile.mkdtemp())
    from embeddedandroid.dsp import studio

    studio.PORT = p.PORT
    if trouble := os.environ.get("TROUBLE"):
        begin = studio._run
        studio._run = lambda now, *a: (_ for _ in ()).throw(dsp.DSPError("The test wants it so.")) if now == trouble else begin(now, *a)
    if os.environ.get("HANG"):  # a mixer that does not end
        studio.Mixer.stop = lambda self: threading.Event().wait()
    print("threads", len(os.listdir("/proc/self/task")), flush=True)
    studio.Studio().run()


if __name__ == "__main__":
    main()
