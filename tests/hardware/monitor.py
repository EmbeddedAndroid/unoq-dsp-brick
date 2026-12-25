# SPDX-License-Identifier: Apache-2.0
"""monitor.py FILE: wait for each picture that goes to the monitor until SIGTERM, then write to FILE what was missed. Needs root."""
import ctypes
import fcntl
import glob
import os
import signal
import statistics
import sys
import time

WAIT_VBLANK, RELATIVE = 0xC018643A, 1  # DRM_IOCTL_WAIT_VBLANK, _DRM_VBLANK_RELATIVE


class Vblank(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("sequence", ctypes.c_uint32), ("sec", ctypes.c_long), ("usec", ctypes.c_long)]


def underruns():
    """Pictures the display had to show without data, from the driver."""
    text = "".join(open(p).read() for p in glob.glob("/sys/kernel/debug/dri/*/encoder*/status"))
    return sum(int(w) for a, w in zip(text.split(), text.split()[1:]) if a.startswith("underrun"))


def say(text):
    with open(sys.argv[1], "w") as f:
        f.write(text + "\n")


def end(*_):
    if len(seen) < 100:
        say("a monitor is connected but shows no picture\nMONITOR FAIL")
        os._exit(0)
    steps = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(seen, seen[1:])]
    period = statistics.median(t / n for n, t in steps)
    off = [(abs(t - n * period), at[1]) for (n, t), at in zip(steps, seen)]
    worst, when = max(off)
    count, bad = seen[-1][0] - seen[0][0], underruns() - under
    good = worst < 0.001 and not bad and not failed
    say(f"{count} pictures in {seen[-1][1] - seen[0][1]:.0f} s, {1 / period:.2f} in a second, at most {worst * 1e6:.0f} us off "
        f"{when:.2f} s after the start of the board, {sum(o > 0.001 for o, _ in off)} times more than 1 ms, {bad} without data\nMONITOR {'OK' if good else 'FAIL'}")
    os._exit(0)


seen, failed, under = [], 0, underruns()  # (number of the picture, its time) as the display counts them
if not any(open(p).read().strip() == "connected" for p in glob.glob("/sys/class/drm/card*-*/status")):
    say("no monitor\nMONITOR OK")
    sys.exit()
card = os.open("/dev/dri/card0", os.O_RDWR)
signal.signal(signal.SIGTERM, end)
while True:
    v = Vblank(type=RELATIVE, sequence=1)
    try:
        fcntl.ioctl(card, WAIT_VBLANK, v)
        seen.append((v.sequence, v.sec + v.usec / 1e6))
    except OSError:
        failed += 1
        time.sleep(0.01)
