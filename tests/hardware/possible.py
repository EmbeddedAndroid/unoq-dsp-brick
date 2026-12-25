# SPDX-License-Identifier: Apache-2.0
"""What the DSP can do: speed of small pieces of work, time for a frame, memory, sound in blocks, and the clock of Linux next to it.

possible.py [speed|budget|memory|blocks|linux ...]: about a minute for all of them.
"""
import multiprocessing
import os
import struct
import subprocess
import sys
import time

import compiler
import uqd
from common import boot, module

BUSY = ["while :; do :; done"] * 8 + ["while :; do head -c 200M /dev/zero | md5sum >/dev/null; done"] * 2
KERNELS = [
    ("multiply and add", 0, 4096), ("divide", 1, 1024), ("sinf", 2, 512), ("sqrtf", 3, 512), ("sig_sqrt", 4, 512),
    ("expf", 5, 512), ("powf", 6, 512), ("sine from a table", 7, 480),
    *[(f"read a 32 byte line again, {kb} KB in use", 8, kb * 1024) for kb in (8, 16, 32, 64, 128, 256, 512, 768)],
    ("sig_fft 1024", 9, 1024), ("sig_fft 256", 9, 256), ("sig_spectrum 1024", 10, 1024), ("sig_fir 64 weights", 11, 480),
    ("sig_run 480", 12, 480), ("sig_dot 1024", 13, 1024), ("sig_dot16 1024", 14, 1024), ("sig_dense 64 to 32", 15, 32),
]


def busy():
    return [subprocess.Popen(["sh", "-c", c], start_new_session=True) for c in BUSY]


def calm(load):
    for p in load:
        os.killpg(p.pid, 9)
        p.wait()


def speed(d):
    d.load(module("speed"))
    mhz = d.clock() / 1000
    for name, kernel, size in KERNELS:
        items, cycles = struct.unpack("2I", d.call(struct.pack("2i", kernel, size), 5000)[0])
        print(f"SPEED {name}: {cycles / items:.1f} cycles each, {cycles / mhz:.1f} us for {items}", flush=True)


def budget(d):
    """How long may frame() take at a rate before the DSP skips one?"""
    params = d.load(module("work"))
    for fps in (1000, 500, 100, 30):
        period, good = round(1e6 / fps), 0
        for part in (50, 70, 80, 85, 90, 95, 98):
            work = period * part // 100
            d.set_param(params["work"][0], work)
            d.start(period, 64)
            time.sleep(1.5)
            _, _, us, missed = d.frame()
            d.stop()
            if missed:
                print(f"BUDGET {fps} frames a second: {missed} skipped with {work} us of work", flush=True)
                break
            good = us
        print(f"BUDGET {fps} frames a second: {good} us of work with nothing skipped", flush=True)
    d.set_param(params["work"][0], 0)


def memory(d):
    """The largest array a program can have."""
    good = 0
    for kb in (128, 256, 512, 768, 896, 960, 992, 1008, 1024, 1536, 2048, 4096, 8192, 10240, 11264, 12000, 12200, 12272, 12288):
        code = f"#include <unoq_dsp.h>\nstatic uint8_t a[{kb} * 1024];\nint process(const void *in, int n, void *out, int m)\n" \
               "{ int bad = 0; for (unsigned i = 0; i < sizeof(a); i += 64) a[i] = i >> 6; " \
               "for (unsigned i = 0; i < sizeof(a); i += 64) bad += a[i] != (uint8_t)(i >> 6); *(int *)out = bad; return 4; }\n"
        obj, _ = compiler.compile_c(code, "big.c")
        try:
            d.load(obj)
            bad = struct.unpack("i", d.call()[0])[0]
            good = kb if not bad else good
            print(f"MEMORY {kb} KB: {'ok' if not bad else f'{bad} wrong'}", flush=True)
        except uqd.DspError as e:
            print(f"MEMORY {kb} KB: refused, {e}", flush=True)
            break
    print(f"MEMORY largest array that worked: {good} KB", flush=True)


def blocks(d):
    """Sound as blocks: does a reader on Linux get every one of them, idle and busy, with and without real-time priority?"""
    params = d.load(module("work"))
    for load_name, load in (("idle", False), ("busy", True)):
        procs = busy() if load else []
        time.sleep(2 if load else 0)
        for prio in ("normal", "real-time"):
            if prio == "real-time":
                os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(10))
            for fps, size in ((100, 1920), (100, 7680), (50, 3840), (50, 15360)):
                d.set_param(params["size"][0], size)
                d.start(round(1e6 / fps), size)
                seen, lost, gap, last, t_last = 0, 0, 0.0, None, None
                end = time.monotonic() + 3
                while time.monotonic() < end:
                    try:
                        got = d.frame()
                    except uqd.Torn:
                        got = None
                    if got and got[0] != last:
                        now = time.monotonic()
                        number = struct.unpack_from("I", got[1])[0]
                        if number != struct.unpack_from("I", got[1], len(got[1]) - 4)[0]:
                            print("BLOCKS torn block")
                        if last is not None:
                            lost += got[0] - last - 1
                            gap = max(gap, now - t_last)
                        last, t_last, seen = got[0], now, seen + 1
                    time.sleep(0.001)
                d.stop()
                print(f"BLOCKS {load_name}, {prio}: {fps} blocks of {size} bytes a second, got {seen}, lost {lost}, longest wait {gap * 1000:.1f} ms", flush=True)
            os.sched_setscheduler(0, os.SCHED_OTHER, os.sched_param(0))
        calm(procs)


def _ticks(priority, seconds, q):
    if priority:
        os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(priority))
    due, late, end = time.monotonic(), [], time.monotonic() + seconds
    while due < end:
        due += 0.001
        time.sleep(max(0, due - time.monotonic()))
        late.append(time.monotonic() - due)
    q.put(late)


def linux(d):
    """The same 1 ms beat on both sides at once: how late is each one?"""
    obj = module("jitter")
    for load in (False, True):
        params = d.load(obj)
        d.set_param(params["period"][0], 1000)
        procs = busy() if load else []
        time.sleep(2 if load else 0)
        d.start(1000, 96)
        q = multiprocessing.Queue()
        for name, priority in (("Linux, normal program", 0), ("Linux, real-time priority", 50)):
            p = multiprocessing.Process(target=_ticks, args=(priority, 6, q))
            p.start()
            late = sorted(q.get())
            p.join()
            print(f"BEAT {'busy' if load else 'idle'}: {name}, {len(late)} beats of 1 ms, us late median={late[len(late) // 2] * 1e6:.0f} "
                  f"p99={late[len(late) * 99 // 100] * 1e6:.0f} max={late[-1] * 1e6:.0f}", flush=True)
        for _ in range(200):
            try:
                _, out, _, missed = d.frame()
                break
            except uqd.Torn:
                time.sleep(0.001)
        d.stop()
        s = struct.unpack("24I", out)
        print(f"BEAT {'busy' if load else 'idle'}: DSP, {s[0]} beats of 1 ms, us between two min={s[1]} max={s[2]}, skipped {missed}, "
              f"within 50 us {100 * s[3] / s[0]:.3f} %", flush=True)
        calm(procs)


def main():
    d, seconds = boot()
    print(f"POSSIBLE build {d.build}, clock {d.clock()} kHz, block {d.half} bytes, start {seconds:.1f} s", flush=True)
    for name in sys.argv[1:] or ("speed", "budget", "memory", "blocks", "linux"):
        globals()[name](d)
        try:
            d.unload()
        except uqd.DspError:
            pass
    print("POSSIBLE done", flush=True)


main()
