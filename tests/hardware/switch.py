# SPDX-License-Identifier: Apache-2.0
"""switch.py COUNT: restart the DSP COUNT times, in turn with Arduino's firmware and with ours."""
import sys
import time
from pathlib import Path

import uqd
from common import boot

BUS = Path("/host/sys/bus/platform")
SEARCH = Path("/host/sys/module/firmware_class/parameters/path")


def stock():
    """Start Arduino's firmware the way start_firmware() starts ours."""
    SEARCH.write_text("\n")
    for action in ("unbind", "bind"):
        (BUS / "drivers/qcom_q6v5_pas" / action).write_text(uqd.REMOTEPROC)
    end = time.monotonic() + 10
    while time.monotonic() < end:
        states = (BUS / "devices" / uqd.REMOTEPROC).glob("remoteproc/remoteproc*/state")
        if [p.read_text().strip() for p in states] == ["running"]:
            break
        time.sleep(0.02)
    else:
        sys.exit("FAIL Arduino's firmware does not start")
    time.sleep(3)  # its audio services come up now, that is when Linux used to crash
    try:
        d = uqd.Dsp()
    except uqd.Gone:
        return
    if d.alive():
        sys.exit("FAIL ours still runs instead of Arduino's firmware")


count = int(sys.argv[1])
for n in range(count // 2):
    stock()
    d, seconds = boot()
    print(f"SWITCH {2 * n + 2} of {count}: {d.build} after {seconds * 1000:.0f} ms", flush=True)
print("SWITCH OK", flush=True)
