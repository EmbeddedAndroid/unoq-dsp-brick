# SPDX-License-Identifier: Apache-2.0
"""Every program of the page on the DSP: does it start, make light and sound, and fit into its 20 ms? worlds.py [NAME...]"""
import struct
import sys
import time
from pathlib import Path

import compiler
from common import boot

WORLDS = Path(__file__).resolve().parents[2] / "src/embeddedandroid/dsp/worlds"
SIZE, PERIOD = 968 + 4 * 1920 + 9 * 104, 20000


def main():
    d, _ = boot()
    bad = run = 0
    for path in sorted(WORLDS.glob("*.c")):
        if sys.argv[1:] and path.stem not in sys.argv[1:]:
            continue
        source, t = path.read_text(), time.monotonic()
        obj, warnings = compiler.compile_c(source, path.name)
        compiled = time.monotonic() - t
        params = d.load(obj)
        d.start(PERIOD, SIZE)
        seen, lost, last, us, loud, bright, late, count = 0, 0, None, [], 0.0, 0, 0, 0
        end = time.monotonic() + 4
        while time.monotonic() < end:
            got = d.frame()
            if not got or got[0] == last:
                time.sleep(0.001)
                continue
            lost += got[0] - last - 1 if last else 0
            last, seen = got[0], seen + 1
            us.append(got[2])
            _, _, _, kept, _, _, level, off = struct.unpack_from("<IIHBBIfi", got[1])
            loud, bright, late = max(loud, level), max(bright, max(got[1][24:128])), max(late, abs(off))
            if seen % 25 == 0:  # touch somewhere, let go
                count += 1
                d.set_param(params["play_finger_at"][0], count << 16 | (count * 37 % 192) << 8 | (count * 23 % 112) << 1 | 1)
        missed = d.frame()[3]
        d.stop()
        us.sort()
        ok = seen > 190 and not missed and bright and not warnings and (loud > 0.01 or "float sound(" not in source)
        bad, run = bad + (not ok), run + 1
        print(f"WORLD {path.stem}: {'OK' if ok else 'FAIL'} compiled in {compiled * 1000:.0f} ms, {len(obj)} bytes, frames {seen}, lost {lost}, skipped {missed}, "
              f"us of 20000 median {us[len(us) // 2]} max {us[-1]}, level {loud:.2f}, brightest {bright}, late at most {late} us {warnings}", flush=True)
    print("WORLDS", "OK" if run and not bad else "FAIL", flush=True)
    sys.exit(bad > 0 or not run)


main()
