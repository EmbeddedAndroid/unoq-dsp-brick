# SPDX-License-Identifier: Apache-2.0
"""Round trip of process() as Linux sees it and the time between frames as the DSP sees it, with Linux idle and busy."""
import os
import struct
import subprocess
import sys
import time

from common import boot, module

CALLS, SECONDS = 2000, 20
BUSY = ["while :; do :; done"] * 8 + ["while :; do head -c 200M /dev/zero | md5sum >/dev/null; done"] * 2


def main():
    d, _ = boot()
    echo, jitter = module("echo"), module("jitter")
    print("TIMING build", d.build, "clock", d.clock(), "kHz", flush=True)
    bad = 0
    for tag in ("idle", "busy", "busy, real-time caller"):
        load = [subprocess.Popen(["sh", "-c", c], start_new_session=True) for c in BUSY] if tag != "idle" else []
        if "real-time" in tag:
            os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(10))
        time.sleep(3 if load else 0)
        for size in (16, 1024, 16384):
            d.load(echo)
            data, times = struct.pack("f", 1.5) * (size // 4), []
            for _ in range(CALLS):
                t = time.monotonic()
                bad += d.call(data)[0] != data
                times.append((time.monotonic() - t) * 1e6)
            times.sort()
            print(f"CALL {tag}: {size} bytes, us median={times[CALLS // 2]:.0f} p99={times[CALLS * 99 // 100]:.0f} max={times[-1]:.0f}", flush=True)
        for period in (1000, 10000, 33333):
            params = d.load(jitter)
            d.set_param(params["period"][0], period)
            d.start(period, 96)
            time.sleep(SECONDS)
            n, out, _, missed = d.frame()
            d.stop()
            s = struct.unpack("24I", out)
            # The test runs for longer than 224 s: a clock that wraps too early shows up here.
            bad += missed + (s[1] < period - 2000) + (s[2] > period + 2000)
            print(f"FRAME {tag}: every {period} us, frames={n} missed={missed} us between two min={s[1]} max={s[2]}", flush=True)
        os.sched_setscheduler(0, os.SCHED_OTHER, os.sched_param(0))
        for p in load:
            os.killpg(p.pid, 9)
            p.wait()
    print("TIMING", "FAIL" if bad else "OK", bad, flush=True)
    sys.exit(bad != 0)


main()
