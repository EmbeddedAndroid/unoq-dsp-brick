# SPDX-License-Identifier: Apache-2.0
"""beat.c on the DSP and on Linux: the lock, the learning, and how long a round takes."""
import hashlib
import os
import random
import struct
import sys
from pathlib import Path

import compiler
import on_linux
from common import boot

SOURCE = Path("/repo/src/embeddedandroid/dsp/demos/beat.c").read_text()
ASK, ANSWER = struct.Struct("<2i32s"), struct.Struct("<3I4i3f4i16s32s104s104s")


def measure(name, d, linux):
    d.load(compiler.compile_c(SOURCE, "beat.c", linux)[0])
    rnd, last, inside, around = random.Random(1), 0, [], []
    a = ANSWER.unpack(d.call(ASK.pack(0, 0, bytes(32)))[0])
    for i in range(300):
        last = (last + 1) % 3 if rnd.random() < 0.6 else rnd.randrange(3)
        lock = a[15]
        out, us = d.call(ASK.pack(1, last, os.urandom(32)))
        a = ANSWER.unpack(out)
        assert hashlib.sha256(f"{('rock', 'paper', 'scissors')[a[4]]} {a[14].hex()}".encode()).digest() == lock, "the lock does not fit"
        inside.append(a[2])
        around.append(us)
    inside.sort(), around.sort()
    print(f"BEAT {name}: hits {100 * a[1] / a[0]:.0f} %, learning and guessing {inside[150]} us, longest {inside[-1]}; the whole round with the lock {around[150]} us", flush=True)
    return a[1] / a[0]


dsp, _ = boot()
one = measure("DSP", dsp, False)
dsp.unload()
two = measure("Linux", on_linux.Linux(), True)
print("BEAT", "OK" if min(one, two) > 0.5 else "FAIL")  # luck decides between equal guesses, so the two games are not the same
sys.exit(min(one, two) <= 0.5)
