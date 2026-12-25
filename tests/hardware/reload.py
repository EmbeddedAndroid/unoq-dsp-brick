# SPDX-License-Identifier: Apache-2.0
"""reload.py MODULES ROUNDS: load, call twice and unload many different programs in turn.

They have other constants, another order of steps and other lengths, and they
land at the same address. An old instruction left in the cache of the DSP gives
a wrong answer or a crash.
"""
import random
import struct
import sys
import time

import compiler
import uqd
from common import boot

M = 0xFFFFFFFF
STEPS = {
    "x = x * {k}u + {c}u;": lambda x, k, c: (x * k + c) & M,
    "x ^= (x >> {s}) ^ {c}u;": lambda x, k, c: x ^ (x >> (k % 31 + 1)) ^ c,
    "x += y ^ {c}u; y = x * {k}u;": None,
    "x = (x << {s}) | (x >> (32 - {s}));": lambda x, k, c: ((x << (k % 31 + 1)) | (x >> (31 - k % 31))) & M,
    "if (x & 0x{b:x}u) x -= {c}u; else x += {k}u;": lambda x, k, c: (x - c if x & (1 << (k % 32)) else x + k) & M,
}
INPUT = (0, 1, 0xDEADBEEF, 12345)


def make(seed):
    """C code and the answer it has to give for INPUT."""
    r = random.Random(seed)
    steps = [(r.choice(list(STEPS)), r.getrandbits(32) | 1, r.getrandbits(32)) for _ in range(r.randint(6, 90))]
    body = "\n\t\t".join(t.format(k=k, c=c, s=k % 31 + 1, b=1 << (k % 32)) for t, k, c in steps)
    source = f"""#include <unoq_dsp.h>
int process(const void *in, int in_len, void *out, int out_max)
{{
	const uint32_t *a = in;
	uint32_t *b = out;

	for (int i = 0; i < in_len / 4; i++) {{
		uint32_t x = a[i], y = {seed}u;
		{body}
		b[i] = x ^ y;
	}}
	return in_len;
}}
"""
    want = []
    for x in INPUT:
        y = seed
        for t, k, c in steps:
            if STEPS[t] is None:
                x = (x + (y ^ c)) & M
                y = (x * k) & M
            else:
                x = STEPS[t](x, k, c)
        want.append(x ^ y)
    return source, tuple(want)


def main():
    count, rounds = int(sys.argv[1]), int(sys.argv[2])
    programs = [(compiler.compile_c(source)[0], want) for source, want in map(make, range(1, count + 1))]
    d, _ = boot()
    data = struct.pack("4I", *INPUT)
    wrong, loads, start = [], [], time.monotonic()
    for n in range(count * rounds):
        obj, want = programs[n % count]
        t = time.monotonic()
        try:
            d.load(obj)
            loads.append(time.monotonic() - t)
            got = [struct.unpack("4I", d.call(data)[0]) for _ in range(2)]
            d.unload()
            if got != [want] * 2:
                wrong.append((n, got, want))
        except uqd.Gone as e:
            sys.exit(f"RELOAD FAIL the DSP died after {n} programs: {e}")
        except uqd.DspError as e:
            wrong.append((n, str(e), want))
    for w in wrong[:5]:
        print("WRONG", *w)
    loads.sort()
    print(f"RELOAD {'FAIL' if wrong else 'OK'} build={d.build} programs={count * rounds} wrong={len(wrong)} "
          f"load_ms median={loads[len(loads) // 2] * 1e3:.2f} max={loads[-1] * 1e3:.2f} "
          f"seconds={time.monotonic() - start:.0f} {d.info()}", flush=True)
    sys.exit(bool(wrong))


main()
