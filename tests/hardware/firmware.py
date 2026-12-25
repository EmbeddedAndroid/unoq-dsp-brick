# SPDX-License-Identifier: Apache-2.0
"""Firmware features and failure paths. Prints one line for each check."""
import math
import os
import struct
import sys
import threading
import time

import compiler
import server
import uqd
from common import IMAGE, LOCK, MODS, boot, module

failed = 0


def check(name, ok, *info):
    global failed
    failed += not ok
    print("PASS" if ok else "FAIL", name, *info, flush=True)


def fails(name, code, text, call, *args):
    try:
        got = call(*args)
    except uqd.DspError as e:
        check(name, (code is None or e.code == code) and text in str(e), e.code, repr(str(e)))
    else:
        check(name, False, "no error", got)


def test_first_loads(d):
    """Right after the start: nothing of a module exists yet, and these never get as far as a thread."""
    fails("no-entry-function", 8, "no process or frame", d.load, module("neither"))
    fails("too-many-parameters", 7, "more than 16 parameters", d.load, module("many"))
    fails("nothing-to-unload", 2, "", d.unload)


def test_math(d):
    d.load(module("math"))
    worst = 0
    for a, b, p, q in ((0.7, 0.3, 1234567, 89), (3.3, 0.9, -1234567, 89), (1000.5, -0.5, 7, -3),
                       (0.001, 0.999, 2**31 - 1, 2), (6.5, 0.25, -2**31, 3)):
        a, b = struct.unpack("2f", struct.pack("2f", a, b))
        out, _ = d.call(struct.pack("2f2i", a, b, p, q))
        y, z = struct.unpack("23f", out[:92]), struct.unpack("8I", out[92:])
        want = [math.sin(a), math.cos(a), math.tan(a), math.asin(b), math.acos(b), math.atan(a), math.atan2(a, b),
                math.sqrt(a), math.hypot(a, b), a**b, math.exp(b), math.log(a), math.log2(a), math.log10(a),
                math.floor(a), math.ceil(a), math.floor(a + 0.5), math.fmod(a, b), a / b, abs(a), min(a, b),
                max(a, b), b - 2 * b + 1]
        worst = max([worst] + [abs(g - w) / max(abs(w), 1e-3) for g, w in zip(y, want)])
        long, u, v = p * 1000003, 2**32, 2**64

        def div(x, y):
            return abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1)

        ints = [div(p, q), p - div(p, q) * q, p % u // (q % u), p % u % (q % u),
                div(long, q), long - div(long, q) * q, long % v // (q % v), long % v % (q % v)]
        check(f"integers {p} {q}", list(z) == [x % u for x in ints])
    check("math", worst < 2e-6, f"worst relative error {worst:.1e}")


def test_stream(d):
    d.load(module("jitter"))
    fails("call-without-process", 2, "no such function", d.call, b"1234")
    d.start(33333, 96)
    time.sleep(3.05)
    n, out, _, missed = d.frame()
    s = struct.unpack("24I", out)
    check("period-33333", 90 <= n <= 92 and missed == 0 and 33100 <= s[1] and s[2] <= 33500, "frames", n, "min", s[1], "max", s[2])
    fails("call-while-streaming", 16, "stop the stream", d.call, b"1234")
    d.stop()
    d.load(module("framecrash"))
    d.start(10000, 16)
    time.sleep(0.5)
    fails("crash-in-frame", None, "crashed: ", d.frame)
    d.load(module("math"))
    fails("stream-without-frame", 2, "no frame function", d.start, 10000, 16)
    fails("period-too-short", 22, "a period of 1 ms", d.start, 999, 16)


def test_bad_modules(d):
    fails("crash", None, "address=0x0 ", lambda: (d.load(module("crash")), d.call(b"")))
    fails("endless-loop", None, "stopped: ", lambda: (d.load(module("hang")), d.call(b"", 200)))
    fails("shortest-deadline", None, "within 1 ms", lambda: (d.load(module("hang")), d.call(b"", 0)))
    fails("stack-overflow", None, "reason=2 ", lambda: (d.load(module("stack")), d.call(b"")))
    fails("too-much-output", None, "fit", lambda: (d.load(module("big")), d.call(b"")))
    fails("setup-refuses", 5, "setup returned -5", d.load, module("refuse"))
    fails("negative-return", 5, "returned -7", lambda: (d.load(module("negative")), d.call(b"")))
    fails("unknown-function", None, "(-61)", d.load, module("undef"))
    fails("not-an-object", None, "", d.load, b"hello world, this is no ELF file" * 4)
    d.load(module("pieces"))
    out, _ = d.call(struct.pack("2i", 2, 4))
    check("jumps-start-value-and-text", out == struct.pack("f4s", 110, b"text") and "two!" in d.log(), out)
    for align in (16, 256):  # the loader rounds the start of the code down to the largest one
        source = (MODS / "pieces.c").read_text().replace("noinline", f"noinline, aligned({align})")
        obj, _ = compiler.compile_c(source)
        for function, what, wrote in (("process", 5, 1), ("rare", 2, 2)):
            d.load(obj)
            try:
                said = f"no crash: {d.call(struct.pack('2i', what, -100))}"
            except uqd.DspError as e:
                said = f"{e}: {compiler.explain_crash(str(e), obj, source, 'pieces.c')}"
            check(f"line-of-crash-in-{function}-{align}", f"*(volatile int *)0 = {wrote};" in said, repr(said))
    d.load(module("callback"))
    got = struct.unpack("f", d.call(struct.pack("f", 0.5))[0])[0]
    check("function-pointer", abs(got - math.sin(0.5) - math.cos(0.5)) < 1e-6, got)
    echo = module("echo")
    gain = d.load(echo)["gain"][0]
    wrong = 0
    for i in range(500):
        d.set_param(gain, 1 + i % 9)
        wrong += struct.unpack("2f", d.call(struct.pack("2f", 1, 2))[0]) != (1 + i % 9, 2 * (1 + i % 9))
    check("parameter-counts-for-the-next-call", wrong == 0, wrong, "of 500 wrong")
    wrong = 0
    for i in range(50):  # each time the value that the code before it had last
        d.load(echo)
        d.set_param(gain, 2.5)
        wrong += d.call(struct.pack("f", 1))[0] != struct.pack("f", 2.5)
    check("parameter-after-reload", wrong == 0, wrong, "of 50 wrong")
    check("log", "echo ready" in d.log())
    check("biggest-block", len(d.call(bytes(d.half))[0]) == d.half, d.half)


def test_bad_commands(d):
    fails("write-bad-offset", 22, "", d.command, uqd.WRITE, uqd.IMAGE_MAX, 16)
    fails("write-too-long", 22, "", d.command, uqd.WRITE, 0, d.half + 16)
    fails("write-unaligned", 22, "", d.command, uqd.WRITE, 2, 16)
    fails("call-too-long", 22, "", d.command, uqd.CALL, d.half + 4, 100)
    fails("text-of-setup", 5, "setup returned -5", d.load, module("refuse"))
    fails("bad-crc-without-old-text", 74, os.strerror(74), d.command, uqd.LOAD, 100, 1, 100)
    fails("load-too-long", 27, "", d.command, uqd.LOAD, uqd.IMAGE_MAX + 1, 1, 100)
    fails("bad-op", 95, "", d.command, 99)


def test_restart_under_a_call(d):
    """Whoever waits while the DSP starts again must hear that, not get old data."""
    d.load(module("hang"))
    heard = []

    def wait():
        try:
            heard.append(d.call(b"", 20000))
        except uqd.DspError as e:
            heard.append(e)

    t = threading.Thread(target=wait)
    t.start()
    time.sleep(0.2)
    again, _ = boot()
    t.join(5)
    check("restart-under-a-call", len(heard) == 1 and isinstance(heard[0], uqd.Gone), *map(repr, heard))
    fails("frames-after-restart", 19, "", again.frame)
    fails("call-after-restart", 19, "no module", again.call, b"")
    return again


def test_service(d):
    """The code of the service on the real DSP, with what a program can do to it."""
    server.check_consent = lambda _sound: None  # lifecycle.sh tests that
    owner = server.Owner("off")
    owner.taken = LOCK
    full, echo, hang = ((MODS / f"{name}.c").read_bytes() for name in ("full", "echo", "framehang"))
    for size in (96, 4096, 16384, d.half):
        for fps in (30, 200, 500, 1000):
            owner.handle({"op": "load", "period_us": round(1e6 / fps), "frame_size": size}, full)
            n, count, mixed, end = 0, 0, 0, time.monotonic() + 1
            while time.monotonic() < end:
                answer, data = owner.handle({"op": "frame", "after": n}, b"")
                if not answer["ok"]:
                    break
                n, count, mixed = answer["n"], count + 1, mixed + (data != data[:4] * (size // 4))
            # More than Linux can read has to be refused, and must not count as a crash.
            ok = answer["ok"] or fps * size > 8e6 and answer["kind"] == "refused" and "faster than Linux" in answer["error"]
            check(f"frames-{size}-bytes-{fps}-fps", ok and mixed == 0, f"read {count} of {n}, {mixed} mixed", answer.get("error", ""))
    for fps in (30, 200, 1000):
        said = []
        for _ in range(5):  # the DSP stops frame() at about the time when the service stops waiting
            owner.handle({"op": "load", "period_us": round(1e6 / fps), "frame_size": 4}, hang)
            answer = {"ok": True, "n": 0}
            while answer["ok"]:
                answer, _ = owner.handle({"op": "frame", "after": answer["n"], "wait_s": 1 + 1 / fps}, b"")
            said.append(answer["error"])
        check(f"hang-in-frame-{fps}-fps", all("within 1000 ms" in text for text in said), *sorted(set(said)))
    owner.handle({"op": "load"}, echo)
    ok = []

    def hello():
        for _ in range(50):
            ok.append(owner.handle({"op": "hello"}, b"")[0]["ok"])
            time.sleep(0.001)  # over TCP there is a gap between two requests too

    second = threading.Thread(target=hello)
    second.start()
    while second.is_alive():
        ok.append(owner.handle({"op": "call"}, struct.pack("f", 1.5))[1] == struct.pack("f", 1.5))
        time.sleep(0.001)
    check("two-clients-at-once", all(ok) and len(ok) > 80, ok.count(False), "of", len(ok), "wrong")
    for name, offset, value in (("size", 8, 0xFFFFFFF0), ("build", 16, 0xFFFFFFFF), ("magic", 0, 0)):
        owner.open()._w[offset // 4] = value
        owner.lost()
        answer, _ = owner.handle({"op": "load"}, echo)
        out = owner.handle({"op": "call"}, struct.pack("f", 1.5))[1]
        check(f"recovers-from-damaged-{name}", out == struct.pack("f", 1.5) and owner.dsp.info()["loads"] == 1, answer.get("error", ""))
    return owner.dsp


def main():
    d, s = boot()
    check("boot", d.build == IMAGE.stem, d.build, f"{s * 1e3:.0f} ms")
    check("clock-at-boot", abs(d.clock() - 403200) < 50, d.clock())
    fast = d.clock(595200)
    check("clock-change", abs(fast - 595200) < 50 and abs(d.clock(403200) - 403200) < 50, fast)
    test_first_loads(d)
    test_math(d)
    test_stream(d)
    test_bad_modules(d)
    test_bad_commands(d)
    d = test_restart_under_a_call(d)
    d = test_service(d)
    # Nothing protects the firmware from a module. A new start has to help.
    try:
        d.load(module("wipe"))
        d.call(b"x")
    except uqd.DspError as e:
        print("INFO wipe:", e)
    time.sleep(0.5)
    check("firmware-overwritten", not d.alive())
    d, s = boot()
    d.load(module("echo"))
    data = struct.pack("4f", 1, 2, 3, 4)
    check("recovers", d.build == IMAGE.stem and d.call(data)[0] == data, f"{s * 1e3:.0f} ms")
    print("FIRMWARE", "FAIL" if failed else "OK", failed, flush=True)
    sys.exit(failed != 0)


main()
