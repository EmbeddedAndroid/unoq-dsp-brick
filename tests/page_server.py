#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The page of Play on a computer without a board: python3 tests/page_server.py [PORT] [FILE.c]

Needs clang, lld, fastapi, uvicorn and websockets. native_dsp.py stands in for the DSP and small classes for Arduino's.
"""
import os
import signal
import subprocess
import sys
import tempfile
import threading
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 7000
DSP_PORT = PORT + 10000


class AppError(Exception):
    def __init__(self, *a, hint=None):
        super().__init__(*a)
        self.hint = hint


class Logger:
    handlers = []

    def __init__(self, _name): pass
    def debug(self, s): print("debug:", s, flush=True)
    def info(self, s): print("info:", s, flush=True)
    def warning(self, s): print("warning:", s, flush=True)
    def error(self, s): print("error:", s, flush=True)


class WebUI:
    def __init__(self, assets_dir_path):
        from fastapi import FastAPI

        self.app, self.assets = FastAPI(), os.environ.get("PAGE", assets_dir_path)
        self.url = f"http://{os.environ.get('HOST_IP')}:{PORT}"

    def start(self):
        pass

    def run(self):
        import uvicorn
        from fastapi.responses import HTMLResponse
        from fastapi.staticfiles import StaticFiles

        note = "<small aria-hidden=true style='position:fixed;right:8px;bottom:50px;z-index:9;pointer-events:none'>no board: Linux plays the DSP</small>"
        self.app.get("/")(lambda: HTMLResponse((Path(self.assets) / "index.html").read_text() + note))
        self.app.mount("/", StaticFiles(directory=self.assets, html=True))
        uvicorn.run(self.app, host="0.0.0.0", port=PORT, log_level="warning")


def stubs():
    errors = types.ModuleType("arduino.app_utils.errors")
    errors.AppError = AppError
    utils = types.ModuleType("arduino.app_utils")
    utils.Logger, utils.brick, utils.errors = Logger, (lambda c: c), errors
    bricks, web = types.ModuleType("arduino.app_bricks"), types.ModuleType("arduino.app_bricks.web_ui")
    web.WebUI = WebUI
    sys.modules.update({"arduino": types.ModuleType("arduino"), "arduino.app_utils": utils, "arduino.app_utils.errors": errors,
                        "arduino.app_bricks": bricks, "arduino.app_bricks.web_ui": web})
    sys.path.insert(0, str(HERE.parent / "src"))


def sleeping_board():
    """What Linux says about the GPU and the video unit of a board where both are asleep."""
    sys_ = Path(tempfile.mkdtemp(prefix="sys"))
    for name, text in {"bus/platform/devices/5900000.gpu/power/runtime_active_time": "6068", "class/devfreq/5900000.gpu/cur_freq": "355200000",
                       "bus/platform/devices/5a00000.video-codec/power/runtime_active_time": "4726", "class/thermal/thermal_zone3/type": "cpuss0-thermal",
                       "class/thermal/thermal_zone3/temp": "41100", "devices/system/cpu/cpufreq/policy0/scaling_cur_freq": "2016000"}.items():
        (sys_ / name).parent.mkdir(parents=True, exist_ok=True)
        (sys_ / name).write_text(text)
    return sys_


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    service = subprocess.Popen([sys.executable, str(HERE / "native_dsp.py"), str(DSP_PORT)])
    try:
        stubs()
        from embeddedandroid import dsp

        dsp.HOST, dsp.PORT = "127.0.0.1", DSP_PORT
        dsp.APP = Path(os.environ.get("APP", tempfile.gettempdir()))
        import embeddedandroid.dsp.play  # noqa: F401, it takes APP from there

        class Load(dsp.play.Load):
            def _times(self):
                return super()._times()[:4]  # a board has four cores

        dsp.play.Load = lambda: Load(sys=sleeping_board())
        dsp.play.LOAD_SECONDS = float(os.environ.get("LOAD_SECONDS", 20))
        if "SPEAKER" in os.environ:  # the board has one
            dsp.play.speaker.outputs = lambda: [("usb", "Speaker")]
            dsp.play.speaker.Speaker = lambda name, loud: types.SimpleNamespace(put=lambda _: None, close=lambda: None, error=None)
        play = dsp.Play(sys.argv[2] if len(sys.argv) > 2 else None, draw=Path(os.environ.get("MATRIX", os.devnull)).write_bytes)
        signal.signal(signal.SIGUSR1, lambda *_: (play.pace(0.5), play.set(hz=960), play.shape([1, 0] * 52)))  # what an app may do
        signal.signal(signal.SIGUSR2, lambda *_: threading.Thread(target=lambda: (play.stop(), os.kill(os.getpid(), signal.SIGKILL))).start())  # like Stop in App Lab
        play._ui.run()
    finally:
        service.terminate()


if __name__ == "__main__":
    main()
