# SPDX-License-Identifier: Apache-2.0
"""The sound of the display at the USB-C port."""

import re
import subprocess
from pathlib import Path

CARD, ROUTE = "ArduinoImolaHPH", "name='SEC_MI2S_RX Audio Mixer MultiMedia4'"
SOUND, DRM = Path("/sys/class/sound"), Path("/sys/class/drm")


def takes_sound():
    """What the display says about itself: True, False, or None without a display. It does not say if it has a speaker."""
    for status in DRM.glob("card*-DP-*/status"):
        try:
            if status.read_text().strip() == "connected":
                edid = (status.parent / "edid").read_bytes()
                return any(edid[at] == 2 and bool(edid[at + 3] & 0x40) for at in range(128, len(edid) - 127, 128))
        except OSError:  # pulled in this moment
            pass
    return None


def open_once():
    """Prepare the display bridge before the DSP is taken. Returns "ready", or why it is not. The app goes on without it."""
    try:
        return _open()
    except (OSError, subprocess.SubprocessError) as e:
        return repr(e)


def _open():
    """The driver of the bridge sets up its sound when somebody opens the output of the sound card. The card goes away when the DSP is taken,
    the bridge keeps its settings. So the output is opened once before that, with silence."""
    if CARD not in [p.read_text().strip() for p in SOUND.glob("card*/id")]:
        return "the DSP was taken before"
    if takes_sound() is None:
        return "no display is connected"

    def run(*command):
        return subprocess.run(command, capture_output=True, text=True, timeout=10)

    before = re.search(r": values=(\w+)", run("amixer", "-c", CARD, "cget", ROUTE).stdout)
    run("amixer", "-c", CARD, "cset", ROUTE, "on")
    # Kernels have S24_LE or, from f29b683543cc on, S32_LE. Never S16_LE: with anything but silence the bridge of the first kind makes loud noise of it.
    for form in "S24_LE", "S32_LE":
        done = run("aplay", "-q", "-D", f"hw:{CARD},3", "-t", "raw", "-f", form, "-r", "48000", "-c", "2", "--samples=24000", "/dev/zero")
        if done.returncode == 0:
            break
    if before and before[1] == "off":
        run("amixer", "-c", CARD, "cset", ROUTE, "off")
    return "ready" if done.returncode == 0 else done.stderr.strip()[-200:]
