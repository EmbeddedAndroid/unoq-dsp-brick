# SPDX-License-Identifier: Apache-2.0
"""The signal library, the DSP's own instructions, and programs of any shape on the DSP. A few seconds."""
import struct
import sys
import time

import compiler
from common import boot, module

SIGNAL = ("fft", "spectrum", "tone", "filters", "fir", "resample", "find", "classifiers", "measures", "16-bit")
PLAY = ("time-from-the-start", "slow-motion", "one-touch", "slow-lights", "division-by-0", "voices", "smooth", "patterns", "watch", "each-lamp", "word", "keep", "infinity", "soft-start", "texts-in-light")
METAL = ("four-products-in-one", "four-sums-with-limits", "ring-in-memory", "bits-in-reverse", "complex-16-bit", "float-multiply-and-add", "count-bits")
# What the loader of the DSP is particular about: only one function, an initialised variable next to a text, zeroed memory after them.
SHAPES = {
    "only-light": "float light(float x, float y, float t) { return 1; }",
    "only-sound": "float sound(float t) { return sine(440); }",
    "only-pictures": "float many(int n, float x, float y, float t) { return n; }",
    "knob-and-text": 'KNOB(size, 3, 0, 9); float sound(float t) { return kick(hits("x...")) * size; }',
    **{f"zeroed-after-{n}-bytes": f'char text[] = "{"x" * n}"; double big[3]; float light(float x, float y, float t) {{ return text[0] && ((long)big & 7) == 0; }}' for n in range(1, 9)},
}


def main():
    d, _ = boot()
    bad = 0

    def check(name, ok, text=""):
        nonlocal bad
        bad += not ok
        print("PASS" if ok else "FAIL", name, text, flush=True)

    for file, names in (("signal", SIGNAL), ("play", PLAY)):
        d.load(module(file))
        for n, name in enumerate(names):
            error, allowed = struct.unpack("2f", d.call(struct.pack("i", n), 20000)[0])
            check(f"{file}-{name}", error <= allowed, f"off by {error:.2g}, {allowed:.2g} is allowed")
        check(f"{file}-no-more", d.call(struct.pack("i", len(names)))[0] == b"")
    d.load(module("metal"))
    for n, name in enumerate(METAL):
        same, c, own = struct.unpack("3I", d.call(struct.pack("i", n), 5000)[0])
        check(f"metal-{name}", same == 1, f"C {c} us, instruction {own} us")
    for name, code in SHAPES.items():
        d.load(compiler.compile_c("#include <unoq_play.h>\n" + code)[0])
        d.start(20000, 9584)
        frame, end = None, time.monotonic() + 2
        while (not frame or frame[0] < 5) and time.monotonic() < end:
            frame = d.frame() or frame
        d.stop()
        if not frame or frame[0] < 5:
            check(f"shape-{name}", False, "no frames")
            continue
        data = frame[1]
        kept = data[10]
        check(f"shape-{name}", struct.unpack_from("I", data)[0] == 0x31594C50 and bool(kept) == ("sound(" in code)
              and len(data) == 968 + kept * 1920 + (9 * 104 if "many" in code else 0) and ("light(" not in code or max(data[24:128]) == 7), f"{len(data)} bytes")
    print("LIBRARY", "FAIL" if bad else "OK", flush=True)
    sys.exit(bad != 0)


main()
