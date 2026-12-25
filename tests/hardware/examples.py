# SPDX-License-Identifier: Apache-2.0
"""The DSP code of every example, without App Lab: known input, known answer."""
import math
import random
import struct
import sys
import time
from pathlib import Path

import compiler
from common import boot

EXAMPLES = Path(__file__).parent.parent.parent / "examples"
failed = 0


def check(name, ok, *info):
    global failed
    failed += not ok
    print("PASS" if ok else "FAIL", name, *info, flush=True)


def load(d, file):
    obj, warnings = compiler.compile_c((EXAMPLES / file).read_text(), Path(file).name)
    check(f"{file} compiles", not warnings, *warnings)
    return d.load(obj)


def frames(d, period_us, size, seconds):
    d.start(period_us, size)
    time.sleep(seconds)
    got = d.frame()
    d.stop()
    return got


def live_leds(d):
    load(d, "live-leds/dsp/pattern.c")
    d.start(33333, 104)
    pictures = []
    for _ in range(10):
        time.sleep(0.2)
        pictures.append(d.frame()[1])
    d.stop()
    check("live-leds", all(len(p) == 104 and max(p) <= 7 for p in pictures) and len(set(pictures)) > 3, len(set(pictures)), "different pictures")


def steady_beat(d):
    load(d, "steady-beat/dsp/beat.c")
    n, out, _, missed = frames(d, 1000, 4, 1)
    worst = struct.unpack("i", out)[0]
    check("steady-beat", n > 900 and missed == 0 and worst < 100, "worst", worst, "us")


def teach_a_gesture(d):
    load(d, "teach-a-gesture/dsp/gesture.c")
    rnd = random.Random(1)

    def ask(teach, points):
        out, _ = d.call(struct.pack("2i", teach, len(points)) + b"".join(struct.pack("2f", *p) for p in points))
        return struct.unpack("8f", out) if len(out) == 32 else out

    def line(*corners):
        out = []
        for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
            m = rnd.randint(8, 60)
            out += [(x0 + (x1 - x0) * i / m + rnd.gauss(0, 0.008), y0 + (y1 - y0) * i / m + rnd.gauss(0, 0.008)) for i in range(m)]
        return out

    def circle():
        m = rnd.randint(15, 100)
        return [(0.5 + 0.3 * math.cos(math.tau * i / m), 0.5 + 0.3 * math.sin(math.tau * i / m) + rnd.gauss(0, 0.01)) for i in range(m)]

    shapes = [circle, lambda: line((0.2, 0.2), (0.8, 0.2), (0.2, 0.8), (0.8, 0.8)), lambda: line((0.2, 0.2), (0.5, 0.8), (0.8, 0.2))]
    check("gesture: nothing taught", min(ask(-1, circle())) > 1e8)
    learned = 0
    for i, shape in enumerate(shapes):
        for _ in range(3):
            learned += ask(i, shape()) == b"\1"
    check("gesture: learned", learned == 9, learned, "of 9")
    right = 0
    for _ in range(20):
        for i, shape in enumerate(shapes):
            scores = ask(-1, shape())
            right += scores.index(min(scores)) == i
    check("gesture: knows three shapes", right == 60, right, "of 60")
    check("gesture: too short", all(ask(n, [(0.1, 0.1)] * m) == b"" for n in (-1, 0) for m in (1, 50)))
    for name, data in (("no header", b"1234"), ("wrong count", struct.pack("2i2f", -1, 1 << 30, 0, 0)), ("wrong name", struct.pack("2i4f", 8, 2, 0, 0, 1, 1))):
        check(f"gesture: {name}", d.call(data)[0] == b"")


def pocket_scope(d):
    load(d, "pocket-scope/dsp/scope.c")

    def ask(samples, step=100.0, count=None):
        out, _ = d.call(struct.pack("fi", step, len(samples) if count is None else count) + bytes(samples))
        return struct.unpack("4fi104s", out) if out else None

    square = ask([200 if i // 20 % 2 else 20 for i in range(200)])
    check("scope: square wave", abs(square[3] - 250) < 0.1 and square[4] == 20 and abs(square[1] - 200 * 3.3 / 255) < 1e-3, square[:5])
    # two waves on 13 columns: every column has one LED on, at the top or at the bottom
    lit = [[square[5][r * 13 + c] for r in range(8)] for c in range(13)]
    check("scope: picture", all(sum(col) == 7 for col in lit) and lit[0][0] == 7 and lit[4][7] == 7)
    sine = ask([round(128 + 100 * math.sin(math.tau * i / 37.3) + random.Random(i).uniform(-4, 4)) for i in range(200)])
    check("scope: noisy sine", abs(sine[3] - 1e4 / 37.3) < 8, sine[3], "Hz")
    flat = ask([99] * 200)
    check("scope: flat line", flat[3] == 0 and sum(flat[5]) == 13 * 7)
    check("scope: bad input", ask([1] * 5) is None and ask([1] * 20, count=1 << 30) is None and d.call(b"")[0] == b"")


def main():
    d, _ = boot()
    live_leds(d)
    steady_beat(d)
    teach_a_gesture(d)
    pocket_scope(d)
    print("EXAMPLES", "FAIL" if failed else "OK", failed, flush=True)
    sys.exit(failed != 0)


main()
