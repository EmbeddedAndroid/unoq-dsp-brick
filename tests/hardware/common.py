# SPDX-License-Identifier: Apache-2.0
"""What the hardware tests share. They run inside the service image."""
import sys
import time
from pathlib import Path

import compiler
import uqd

LOCK = uqd.take_lock("/run/unoq-dsp/lock")  # for as long as the test runs
[IMAGE] = Path("/opt/unoq-dsp/firmware").glob("*.mbn")
MODS = Path(__file__).with_name("mods")


def module(name):
    return compiler.compile_c((MODS / f"{name}.c").read_text(), f"{name}.c")[0]


def boot():
    """Start the firmware of the image. Returns the connection and the seconds it took."""
    start = time.monotonic()
    uqd.start_firmware(IMAGE.read_bytes(), sysfs="/host/sys")
    end = time.monotonic() + 5
    while time.monotonic() < end:
        try:
            d = uqd.Dsp()
            if d.alive():
                return d, time.monotonic() - start
        except uqd.DspError:
            pass
        time.sleep(0.02)
    sys.exit("FAIL boot")
