#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The real DSP service with this computer in place of the DSP, to work on pages and programs without a board.

    python3 tests/native_dsp.py [PORT]

Needs clang and lld. The same C code runs, compiled for this computer. Times and crashes are not those of the DSP.
In the image of the service the compiler, its settings and the runner are those of the image.
"""
import errno
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "service"))
WORK = Path(tempfile.mkdtemp(prefix="native-dsp"))
CLANG = os.environ.get("CLANG", "clang-19")
IMAGE = Path("/opt/unoq-dsp")
if not IMAGE.is_dir():
    WRAPPER = WORK / "cc"
    # The service calls the compiler with "@cflags" first. Only the flags for the DSP are left out.
    WRAPPER.write_text(f'#!/bin/sh\nshift\nexec {CLANG} -O2 -fPIC -fno-finite-loops -Wall -funsigned-char '
                       f'-Xclang -cl-single-precision-constant "$@"\n')
    WRAPPER.chmod(WRAPPER.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    subprocess.run(f"{WRAPPER} @ -isystem . -c *.c", shell=True, cwd=shutil.copytree(REPO / "fw/app/include/mod", WORK / "include"), check=True)
    os.environ["UNOQ_DSP_CC"] = str(WRAPPER)
WORK.chmod(0o755)

import compiler  # noqa: E402
import on_linux  # noqa: E402
import server  # noqa: E402
import uqd  # noqa: E402

compiler.fit_loader = bytes  # only the loader on the DSP needs it
if IMAGE.is_dir():
    compiler.HERE, on_linux.RUNNER = IMAGE, IMAGE / "linux"
    compile_c = compiler.compile_c
    compiler.compile_c = lambda source, name, linux: compile_c(source, name, True)
else:
    compiler.HERE, on_linux.RUNNER = WORK, WORK / "linux"
    subprocess.run([CLANG, "-O2", "-rdynamic", "-Wl,--no-as-needed", "-o", on_linux.RUNNER, REPO / "service/linux.c", "-lm"], check=True)
    os.symlink(".", WORK / "include/linux")


class NativeDsp(on_linux.Linux):
    """Looks like uqd.Dsp. Another process runs the code, so that a crash ends only that one."""

    build = "native"

    def clock(self, khz=0):
        return 403200

    def alive(self):
        return True

    def feed(self, data, deadline_ms=1000):
        """process() between two frames. Here the frames wait for it."""
        period, size = self.shared.period, self.shared.size
        if period:
            self.stop()
        try:
            return self.call(data, deadline_ms)
        finally:
            if period:
                self.start(period, size)

    def speaker(self, loud=None):
        return {"loud": loud or 0, "blocks": 0, "gaps": 0, "ahead": 0}

    def load(self, obj, deadline_ms=1000):
        if IMAGE.is_dir():
            return super().load(obj, deadline_ms)
        (WORK / "m.o").write_bytes(obj)
        subprocess.run([compiler.LD, "-shared", "-Bsymbolic", "-o", WORK / "m.so", WORK / "m.o"], check=True)
        return super().load((WORK / "m.so").read_bytes(), deadline_ms)

    def _crashed(self):
        self._over = self._over or (errno.EFAULT, "crashed: reason=0 address=0x0 code=-1 caller=-1 pc=0x0")
        super()._crashed()


class NativeOwner(server.Owner):
    def __init__(self):
        server.FIRMWARE = server.RUN = WORK
        (WORK / "native.mbn").write_bytes(b"")
        uqd.sound_drivers_loaded = lambda: True  # like a board that has just started
        super().__init__(os.environ.get("ONBOARD_SOUND", "off"))
        self.native, self.runs = NativeDsp(), False

    def _attach(self):
        return self.native if self.runs else None

    def _boot(self):
        self.runs = True
        return self.native

    def lost(self):
        self.module, self.missing = None, server.GONE


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    server.Server.request_queue_size = 32
    srv = server.Server(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else server.PORT), server.Client)
    srv.owner = NativeOwner()
    print("native DSP ready", flush=True)
    try:
        srv.serve_forever()
    finally:
        srv.owner.drop()
        shutil.rmtree(WORK)


if __name__ == "__main__":
    main()
