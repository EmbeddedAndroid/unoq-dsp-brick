# SPDX-License-Identifier: Apache-2.0
"""A loop that needs what it stored two turns ago. clang 19 to 23 get it wrong for the DSP when the software pipeliner is on."""
import hashlib
import sys

from common import boot, module

dsp, _ = boot()
dsp.load(module("loops"))
wrong = [n for n in range(56) for _ in range(4) if dsp.call(bytes(range(n)))[0] != hashlib.sha256(bytes(range(n))).digest()]
print("LOOPS", "FAIL" if wrong else "OK", f"{len(wrong)} of 224 wrong")
sys.exit(bool(wrong))
