#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A demo on a computer without a board: python3 tests/demo_server.py [PORT] [DEMO]. Linux plays the DSP."""
import importlib
import subprocess
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 7000
NAME = sys.argv[2] if len(sys.argv) > 2 else "beat"
sys.argv[1:] = [str(PORT)]
code = (HERE / "page_server.py").read_text()
exec(compile(code, str(HERE / "page_server.py"), "exec"), page := {"__name__": "page", "__file__": str(HERE / "page_server.py")})


def main():
    child = subprocess.Popen([sys.executable, str(HERE / "native_dsp.py"), str(PORT + 10000)])
    try:
        page["stubs"]()
        sys.modules["arduino.app_utils"].Bridge = types.SimpleNamespace(notify=lambda *_: None)
        from embeddedandroid import dsp

        dsp.HOST, dsp.PORT, dsp.APP = "127.0.0.1", PORT + 10000, Path(tempfile.gettempdir())
        from embeddedandroid.dsp.demos.alone import Alone

        Alone(importlib.import_module(f"embeddedandroid.dsp.demos.{NAME}").Demo)._ui.run()
    finally:
        child.terminate()


main()
