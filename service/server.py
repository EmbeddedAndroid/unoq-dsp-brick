#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The one owner of the DSP. Compiles user code, runs it and serves the brick over TCP.

A message is one line of JSON and then "size" bytes. Every request gets one
answer with "ok" true or false. Docker does not open the port to other computers,
but every program on the board can reach it.
"""

import ctypes
import errno
import json
import logging
import os
import re
import signal
import socketserver
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import compiler
import on_linux
import uqd

PORT = 5511
HEADER_MAX, BODY_MAX = 16 * 1024, compiler.SOURCE_MAX
HERE = Path(__file__).parent
FIRMWARE = HERE / "firmware"
SYSFS = os.environ.get("UNOQ_DSP_SYSFS", "/host/sys")
RUN = "/run/unoq-dsp"  # of the board, empty after each start
DISPLAY_LOUD = 64  # of 256: a quarter of full scale, somebody may wear headphones
NO_CODE = "No code is loaded on the DSP."
# Errors of the DSP that say what is wrong with the request, not with the code of the user
REFUSED = (errno.ENOENT, errno.EBUSY, errno.EINVAL, errno.EMSGSIZE)
GONE = "The DSP stopped working and starts again. Code that writes to memory it does not own can do that. Load your code again."
log = logging.getLogger("dsp")


class Refused(RuntimeError):
    """A request that cannot work. The text is meant for the user, hint says what to do."""

    def __init__(self, text, hint="", kind="refused"):
        self.hint, self.kind = hint, kind
        super().__init__(text)


class Owner:
    """Holds the DSP and the module that runs on it. One lock: the DSP does one thing at a time."""

    def __init__(self, sound):
        self.lock = threading.RLock()
        self.sound = sound
        [self.image] = FIRMWARE.glob("*.mbn")
        self.taken = None  # the lock file, from the first use of the DSP until this process ends
        self.dsp = None
        self.had = False  # it was ours, so the sound of the board went, also if the DSP has crashed since
        self.agreed = False  # somebody gave the DSP to the code, but it is not ours yet
        self.stuck = None  # the thread that waits for a crashed driver of Linux. A second try would hang too
        self.khz = 0  # measured once: that stops the DSP for 20 ms
        self.loud = 0  # of the display, 0 to DISPLAY_LOUD
        self.linux = None  # runs the module in place of the DSP, if somebody wants to compare the two
        self.module = None  # {"name", "source", "object", "params"}
        self.missing = NO_CODE  # why there is no module: whoever asks next may not have seen the error
        self.clients = 0
        self.begun = False  # the program has frames of its own. Before that the shared memory holds one of the program before, also of another app
        self.period, self.last = 0, (0, 0)  # seconds from frame to frame, and the newest one: its number, and when it was here

    @contextmanager
    def turn(self):
        """Whoever uses the DSP or the module does it in here. Errors too: after that the next client may change both."""
        with self.lock:
            try:
                yield
            except uqd.Gone as e:
                log.error("%s", e)
                if self.dsp is None:
                    raise Refused(f"The DSP does not start: {e}.", "" if isinstance(e, uqd.Missing) else "Stop the app and run it again.") from None
                self.lost()
                raise
            except uqd.DspError as e:
                if not e.plain:
                    e.plain, e.kind = self.explain(e), "refused" if e.code in REFUSED else "code"
                raise

    def open(self):
        """The running DSP. Starts the resident firmware if something else runs there."""
        if self.dsp is None:
            if self.sound not in ("ask", "off", "on"):
                raise Refused(f"ONBOARD_SOUND is set to '{self.sound}'. It can only be ask, off or on.",
                              "Open the settings of the DSP brick and correct it.")
            if self.sound == "on":
                raise Refused("ONBOARD_SOUND is on: this app leaves the DSP to the sound of the board.",
                              "Set it to ask or off in the settings of the DSP brick to run your code. If the sound is off now, "
                              "restart the board to get it back.")
            self.taken = self.taken or uqd.take_lock(f"{RUN}/lock")
            self.dsp = self._attach()
            if self.dsp is None:
                self._may_take_it()
                self.dsp = self._boot()
            self.had = True
            self.khz = self.dsp.clock()
            self.dsp.speaker(self.loud)
        return self.dsp

    def _may_take_it(self):
        """The DSP plays the sound of the board. It is taken only after somebody has agreed: once for each start of the board."""
        if self.sound == "ask" and not self.had and not self.agreed and uqd.sound_drivers_loaded() and not Path(RUN, "agreed").exists():
            raise Refused("The DSP plays the sound of your board now. To run your code it has to stop that. To get the sound back, restart the board.",
                          "If that is fine, set ONBOARD_SOUND to off in the settings of the DSP brick and run the app again.", "ask")

    def _attach(self):
        try:
            d = uqd.Dsp()
        except uqd.Gone:
            return None
        return d if d.build == self.image.stem and d.alive() else None

    def _boot(self):
        if self.stuck and self.stuck.is_alive():
            raise uqd.Stuck(self.stuck)
        log.info("starting the DSP firmware %s", self.image.stem)
        try:
            uqd.start_firmware(self.image.read_bytes(), sysfs=SYSFS, run=RUN)
        except uqd.Stuck as e:
            self.stuck = e.thread
            raise
        end = time.monotonic() + 5
        while time.monotonic() < end:
            d = self._attach()
            if d:
                log.info("the DSP is ready")
                if self.agreed:
                    Path(RUN, "agreed").touch()  # for the next app. Not before: a start that fails leaves the sound with the board
                return d
            time.sleep(0.02)
        raise uqd.Gone("the DSP firmware does not start")

    def lost(self):
        """The firmware is gone: only a new start helps, and that forgets the module."""
        self.dsp = None
        self._leave_linux()
        self.module = None
        self.missing = GONE

    def _leave_linux(self):
        if self.linux:
            self.linux.close()
            self.linux = None

    def runner(self):
        """What runs the module."""
        return self.linux or self.open()

    def drop(self):
        """The app went away: nothing of it keeps running. The firmware stays."""
        with self.lock:
            self.loud, self.agreed = 0, False
            if self.dsp:
                try:
                    self.dsp.stop()
                    self.dsp.speaker(0)
                    if self.module and not self.linux:
                        self.dsp.unload()
                except uqd.DspError:
                    self.lost()
            self._leave_linux()
            self.module, self.missing = None, NO_CODE

    def explain(self, error):
        m = self.module
        text = str(error)
        if m and text.startswith("crashed:"):
            return compiler.explain_crash(text, m["object"], m["source"], m["name"])
        if text.startswith("stopped:"):
            return f"Your code {text[9:]}. {'Linux' if self.linux else 'The DSP'} stopped it."
        if text.startswith("ended: "):
            return f"Your code ended on Linux: {text[7:]}"
        said = re.fullmatch(r"(setup )?returned (-\d+)", text)
        if said and said[1]:
            return f"Your setup() returned {said[2]}, so the code does not run."
        if said:
            return f"Your code returned {said[2]}. A negative number means that something is wrong."
        fit = re.fullmatch(r"returned (\d+) bytes, only (\d+) fit", text)
        if fit:
            return f"Your code returned {fit[1]}, but its output has room for {fit[2]} bytes."
        if "refused the object (-61)" in text:
            return "Your code uses a function or variable that exists nowhere."
        if "refused the object (-12)" in text:
            return "Your code needs more memory than the DSP has for it."
        return text[:1].upper() + text[1:]

    # One method for each request. Each returns (answer fields, bytes).

    def op_agree(self, _req, _body):
        """The user gives the DSP to the code."""
        self.agreed = True
        return {}, b""

    def op_hello(self, _req, _body):
        with self.turn():
            d = self.open()
            # The onboard sound is gone now, so a card that is left is a USB device.
            return {"firmware": d.build, "khz": self.khz, "block": d.half, "speaker": bool(self._cards()), "sound_off": self._sound_off()}, b""

    def op_display(self, req, _body):
        """The loudness of the sound for the display, 0 to 1."""
        loud = float(req["loud"])
        if not 0 <= loud <= 1:
            raise ValueError("loud must be 0 to 1")
        with self.turn():
            d, self.loud = self.open(), round(loud * DISPLAY_LOUD)
            return d.speaker(self.loud), b""

    @staticmethod
    def _cards():
        return [card.resolve() for card in Path(SYSFS, "class/sound").glob("card*")]

    def _sound_off(self):
        """If this service has taken the sound of the board, and Linux has not got it back."""
        return self.had and uqd.sound_drivers_loaded() and all("/usb" in str(card) for card in self._cards())

    @staticmethod
    def _worked(*groups):
        """How many seconds the processors have worked for these programs. None: Linux does not say it."""
        total = None
        for group in groups:
            try:
                total = (total or 0) + int(re.search(r"usage_usec (\d+)", Path(SYSFS, "fs/cgroup", group, "cpu.stat").read_text())[1]) / 1e6
            except (OSError, TypeError):
                pass
        return total

    def op_usage(self, _req, _body):
        """How long the processors of Linux have worked for this service, without the compiler and without code that runs on Linux."""
        desktop = self._worked("user.slice", "system.slice/lightdm.service")  # what the user has started on the monitor, and the monitor itself
        with self.lock:
            return {"cpu_s": time.process_time(), "desktop_s": desktop, "sound_off": self._sound_off()}, b""

    def _compile(self, req, body):
        name = Path(str(req.get("name", ""))).name[:60] or compiler.FILE
        source = body.decode(errors="replace")
        obj, warnings = compiler.compile_c(source, name, req.get("on") == "linux")
        if len(obj) > uqd.IMAGE_MAX:
            raise compiler.CompileError(f"{name} makes a program larger than {uqd.IMAGE_MAX // 1024} KB, the DSP has no room for that.")
        return name, source, obj, list(warnings)  # the compiler keeps its own

    def op_compile(self, req, body):
        """Look for mistakes while the old code runs. A load of the same code compiles nothing then."""
        return {"warnings": self._compile(req, body)[3]}, b""

    def op_load(self, req, body):
        """Compile, then replace the running code. With "period_us" frame() starts at once. With "on": "linux" Linux runs it."""
        name, source, obj, warnings = self._compile(req, body)
        params = dict(req.get("params", {}))
        with self.turn():
            d = self.open()
            frames = self._stream(req) if "period_us" in req else None  # refuses while the old code still runs
            try:
                d.stop()
                if req.get("on") == "linux" and self.module and not self.linux:
                    d.unload()
            except uqd.Gone:
                # The old code took the DSP down. The new code gets a fresh one.
                self.lost()
                d = self.open()
            self._leave_linux()
            if req.get("on") == "linux":
                d = self.linux = on_linux.Linux()
            self.missing, self.begun = NO_CODE, False
            self.module = {"name": name, "source": source, "object": obj, "params": {}}
            try:
                self.module["params"] = d.load(obj, self._ms(req))
            except uqd.Gone:
                raise
            except uqd.DspError as e:
                e.plain = self.explain(e)
                self.module = None
                raise
            for key, value in params.items():
                try:
                    self._set(d, key, value)
                except Refused as e:
                    warnings.append(str(e))
            if frames:
                self._begin(d, frames)
            return {"warnings": warnings, "sound_off": self._sound_off(), "params": {k: v[1:] for k, v in self.module["params"].items()}}, b""

    def _ms(self, req):
        return min(max(int(req.get("deadline_ms", 1000)), 1), 60000)

    def _stream(self, req):
        """Period and size of the frames."""
        period, size, most = int(req["period_us"]), int(req["frame_size"]), self.open().half
        if not 1000 <= period <= 10_000_000 or not 0 <= size <= most:
            raise Refused(f"The DSP can make 0.1 to 1000 frames a second of 0 to {most} bytes.")
        return period, size

    def _begin(self, d, frames):
        d.start(*frames)
        self.period, self.last, self.begun = frames[0] / 1e6, (0, 0), True

    def _need(self):
        if self.module is None:
            raise Refused(self.missing)

    def _set(self, d, name, value):
        params = self.module["params"]
        if name not in params:
            known = ", ".join(params) or "none"
            raise Refused(f"The code has no parameter '{name}'. It has: {known}.")
        index, _, low, high = params[name]
        try:
            # In the 32-bit floats of the DSP, where a limit of 0.1 is 0.100000001.
            value = ctypes.c_float(float(value)).value
        except (TypeError, ValueError):
            raise Refused(f"'{name}' must be a number.") from None
        if not low <= value <= high:
            raise Refused(f"'{name}' must be between {low:g} and {high:g}, not {value:g}.")
        d.set_param(index, value)

    def op_set(self, req, _body):
        with self.turn():
            self._need()
            for key, value in dict(req["params"]).items():
                self._set(self.runner(), key, value)
        return {}, b""

    def op_call(self, req, body):
        with self.turn():
            self._need()
            out, us = self.runner().call(body, self._ms(req))
            self.begun = False  # its answer is where the last frame was
            return {"us": us}, out

    def op_feed(self, req, body):
        """process() while frame() runs. Its output has room for 16 bytes."""
        with self.turn():
            self._need()
            if self.linux:
                raise Refused("Linux runs the program now and takes no input between two frames.")
            out, us = self.runner().feed(body, self._ms(req))
            return {"us": us}, out

    def op_start(self, req, _body):
        with self.turn():
            self._need()
            self._begin(self.runner(), self._stream(req))
        return {}, b""

    def op_stop(self, _req, _body):
        with self.turn():
            self.runner().stop()
        return {}, b""

    def op_frame(self, req, _body):
        """Wait for a frame newer than "after", at most a second longer than one period."""
        after, wait = int(req.get("after", 0)), float(req.get("wait_s", 1))
        if not wait >= 0:  # NaN too
            raise Refused("wait_s must be a number of seconds.")
        end, why = time.monotonic() + min(wait, 11), "The DSP sends no frames."
        while True:
            last = time.monotonic() > end
            with self.turn():
                self._need()
                if last:
                    # Raises Gone if the DSP does not answer. If frame() hangs, the answer comes after the DSP has stopped it.
                    self.runner().info()
                try:
                    got = self.runner().frame()  # raises what is wrong, also before the start
                    got = got if self.begun else None
                except uqd.Torn:
                    got, why = None, "The frames come faster than Linux can read them. Use fewer or smaller frames."
                if got and got[0] != self.last[0]:
                    self.last = got[0], time.monotonic()
                due = self.last[1] + self.period
            if got and got[0] != after:
                return {"n": got[0], "us": got[2], "missed": got[3]}, got[1]
            if last:
                raise Refused(why)
            time.sleep(min(max(due - time.monotonic() - 0.001, 0.001), 0.1))  # the DSP keeps its pace

    def op_unload(self, _req, _body):
        with self.turn():
            self._need()
            self.runner().stop()
            self.runner().unload()
            self._leave_linux()
            self.module = None
        return {}, b""

    def op_info(self, _req, _body):
        with self.turn():
            d = self.open()
            return {**d.info(), "alive": d.alive()}, b""

    def printed(self):
        """What the code printed since the last answer, as a part of an answer."""
        with self.lock:
            lines = (self.dsp.log() if self.dsp else []) + (self.linux.log() if self.linux else [])
        return {"log": lines} if lines else {}

    def handle(self, req, body):
        op = getattr(self, "op_" + re.sub(r"\W", "", str(req.get("op", ""))), None)
        if op is None:
            return {"ok": False, "error": "unknown request"}, b""
        try:
            fields, data = op(req, body)
            return {"ok": True, **fields, **self.printed()}, data
        except compiler.CompileError as e:
            return {"ok": False, "kind": "compile", "error": str(e)}, b""
        except Refused as e:
            return {"ok": False, "kind": e.kind, "error": str(e), "hint": e.hint}, b""
        except uqd.Gone:
            return {"ok": False, "kind": "gone", "error": GONE}, b""
        except uqd.DspError as e:
            return {"ok": False, "kind": e.kind, "error": e.plain, **self.printed()}, b""
        except (KeyError, TypeError, ValueError, OverflowError) as e:
            return {"ok": False, "kind": "refused", "error": f"bad request: {e}"}, b""
        except OSError as e:
            log.error("%s", e)
            return {"ok": False, "kind": "refused", "error": f"The DSP service cannot reach the DSP: {e}."}, b""


class Client(socketserver.StreamRequestHandler):
    disable_nagle_algorithm = True

    def handle(self):
        try:
            # A busy Linux must not hold up the DSP: 13 ms became 0.4 ms at the 99th
            # percentile. The compiler, a child of this thread, starts without it.
            os.sched_setscheduler(0, os.SCHED_FIFO | os.SCHED_RESET_ON_FORK, os.sched_param(10))
        except PermissionError:
            log.debug("no real-time priority")
        owner = self.server.owner
        with owner.lock:
            owner.clients += 1
        try:
            while self.one(owner):
                pass
        except (ConnectionError, TimeoutError):
            pass
        finally:
            with owner.lock:
                owner.clients -= 1
                if owner.clients == 0:
                    owner.drop()

    def one(self, owner):
        head = self.rfile.readline(HEADER_MAX)
        if not head.endswith(b"\n"):
            return False
        try:
            req = json.loads(head)
            size = int(req.get("size", 0))
        except (ValueError, AttributeError, TypeError, OverflowError, RecursionError):
            return False
        if not 0 <= size <= BODY_MAX:
            return False
        body = self.rfile.read(size)
        if len(body) != size:
            return False
        answer, data = owner.handle(req, body)
        self.wfile.write(json.dumps({**answer, "size": len(data)}).encode() + b"\n" + data)
        return True


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    owner = Owner(os.environ.get("ONBOARD_SOUND", "").strip().lower() or "ask")
    server = Server(("0.0.0.0", PORT), Client)
    server.owner = owner

    def stop(*_):
        owner.drop()
        os._exit(0)

    signal.signal(signal.SIGTERM, stop)
    build = HERE / "build"
    log.info("DSP service %s ready, firmware %s", build.read_text().strip() if build.exists() else "without a build", owner.image.stem)
    server.serve_forever()


if __name__ == "__main__":
    main()
