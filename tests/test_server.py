# SPDX-License-Identifier: Apache-2.0
"""The TCP service with a fake DSP: consent, bounds, errors, and what stays after the app has gone."""
import errno
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, "/opt/unoq-dsp" if Path("/opt/unoq-dsp").is_dir() else str(Path(__file__).parent.parent / "service"))  # never both: the image has to be complete
import server
import uqd


class FakeDsp:
    half = 1024
    build = "uqd-test"

    def __init__(self, **_):
        self.did, self.fail, self.n = [], {}, 0
        self.dead = False  # like the real one: the last frame stays, nothing answers
        self.mailbox = threading.Lock()

    def _do(self, name, *a):
        if not self.mailbox.acquire(blocking=False):
            raise uqd.Gone("two commands at once")  # the real one loses an answer then
        try:
            self.did.append((name, *a))
            if name == "clock":
                time.sleep(0.02)  # it measures for that long
            if name in self.fail:
                raise self.fail.pop(name)
            if self.dead and name not in ("set", "frame"):
                raise uqd.Gone("the DSP does not answer")
        finally:
            self.mailbox.release()

    def alive(self):
        return True

    def clock(self):
        self._do("clock")
        return 403200

    def speaker(self, loud=None):
        self._do("speaker", loud)
        return {"loud": loud, "blocks": 0, "gaps": 0, "ahead": 0}

    def load(self, obj, ms):
        self._do("load")
        return {"zoom": (0, 1.0, 0.5, 8.0)}

    def unload(self): self._do("unload")
    def stop(self): self._do("stop")
    def start(self, period, size): self._do("start", period, size)
    def set_param(self, i, v): self._do("set", i, v)

    def call(self, data, ms):
        self._do("call", len(data), ms)
        return data[::-1], 5

    def frame(self):
        self._do("frame")
        self.n += not self.dead
        return self.n, b"frame", 7, 0

    def log(self):
        return ["hi"] if ("call", 2, 1000) in self.did[-1:] else []

    def info(self):
        self._do("info")
        return {"loads": 1}


class Case(unittest.TestCase):
    sound = "off"
    drivers = False

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        Path(d.name, "uqd-test.mbn").write_bytes(b"IMAGE")
        self.dsp = FakeDsp()
        for p in (mock.patch.multiple(server, FIRMWARE=Path(d.name), RUN=d.name),
                  mock.patch.object(server.uqd, "sound_drivers_loaded", lambda: self.drivers),
                  mock.patch.object(server.uqd, "start_firmware", self.start_firmware),
                  mock.patch.object(server.Owner, "_attach", lambda o: None if self.dsp.dead else self.dsp),
                  mock.patch.object(server.compiler, "compile_c", self.compile_c)):
            p.start()
            self.addCleanup(p.stop)
        self.started, self.warned = 0, []  # one list, like that of the compiler, which remembers its results
        self.owner = server.Owner(self.sound)
        self.addCleanup(lambda: self.owner.taken and self.owner.taken.close())
        self.server = server.Server(("127.0.0.1", 0), server.Client)
        self.server.owner = self.owner
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.sock = self.connect()

    def start_firmware(self, *a, **k):
        self.started += 1
        self.dsp.dead = False

    def compile_c(self, source, name, linux=False):
        self.compiled = name
        if "bad" in source:
            raise server.compiler.CompileError("line 1: bad")
        return bytes(uqd.IMAGE_MAX + 1) if "big" in source else b"OBJ", self.warned

    def connect(self):
        s = socket.create_connection(self.server.server_address, timeout=30)
        self.addCleanup(s.close)
        return s

    def ask(self, op, body=b"", sock=None, **fields):
        s = sock or self.sock
        s.sendall(json.dumps({"op": op, "size": len(body), **fields}).encode() + b"\n" + body)
        f = s.makefile("rb")
        head = json.loads(f.readline())
        return head, f.read(head["size"])


class Display(Case):
    def test_loudness(self):
        self.assertEqual(self.ask("display", loud=0.5)[0]["loud"], 32)
        self.assertEqual(self.ask("display", loud=1)[0]["loud"], 64)  # never more than a quarter
        for bad in (1.01, -0.1, float("nan"), "x", None):
            self.assertFalse(self.ask("display", loud=bad)[0]["ok"], bad)
        self.owner.drop()  # the next app starts silent
        self.assertEqual((self.dsp.did[-1], self.owner.loud), (("speaker", 0), 0))
        self.assertNotIn(True, [name == "speaker" and loud > 64 for name, loud, *_ in (d + (0,) for d in self.dsp.did)])


class Requests(Case):
    def test_flow(self):
        self.assertEqual(self.ask("hello")[0]["block"], 1024)
        head, _ = self.ask("load", b"code", params={"zoom": 2, "speed": 1})
        self.assertTrue(head["ok"])
        self.assertIn("no parameter 'speed'. It has: zoom", head["warnings"][0])
        self.assertEqual(self.ask("load", b"code")[0]["warnings"], [])  # it belonged to the load before
        self.assertIn(("set", 0, 2.0), self.dsp.did)
        head, out = self.ask("call", b"ab")
        self.assertEqual((out, head["log"]), (b"ba", ["hi"]))
        self.assertTrue(self.ask("start", period_us=1000, frame_size=5)[0]["ok"])
        self.assertEqual(self.ask("frame", after=0)[1], b"frame")

    def test_load_and_start(self):
        self.assertTrue(self.ask("load", b"code", period_us=33333, frame_size=104)[0]["ok"])
        self.assertEqual(self.dsp.did[-1], ("start", 33333, 104))

    def test_compile_error_keeps_the_old_code(self):
        self.ask("load", b"code", period_us=33333, frame_size=104)
        before = list(self.dsp.did)
        head, _ = self.ask("load", b"bad", period_us=33333, frame_size=104)
        self.assertEqual((head["ok"], head["kind"], head["error"]), (False, "compile", "line 1: bad"))
        self.assertEqual(self.dsp.did, before)
        self.assertTrue(self.ask("frame", after=0)[0]["ok"])

    def test_compile_only(self):
        self.ask("load", b"code", period_us=33333, frame_size=104)
        before = list(self.dsp.did)
        self.warned.append("p.c, line 1: hm")
        self.assertEqual(self.ask("compile", b"code", name="p.c")[0]["warnings"], self.warned)
        for code in (b"bad", b"big"):
            self.assertEqual(self.ask("compile", code)[0]["kind"], "compile")
        self.assertEqual(self.dsp.did, before)

    def test_what_cannot_run_keeps_the_old_code(self):
        self.ask("load", b"code", period_us=33333, frame_size=104)
        before = list(self.dsp.did)
        head, _ = self.ask("load", b"big", name="p.c", period_us=33333, frame_size=104)
        self.assertEqual(head["kind"], "compile")
        self.assertIn("p.c makes a program larger than 256 KB", head["error"])
        for period, size in ((999, 4), (10_000_001, 4), (1000, -1), (1000, 1025), (-(1 << 40), 4)):
            for op in ("load", "start"):
                head, _ = self.ask(op, b"code", period_us=period, frame_size=size)
                self.assertEqual(head["kind"], "refused")
                self.assertIn("0.1 to 1000 frames a second of 0 to 1024 bytes", head["error"])
        self.assertFalse(self.ask("load", b"code", params=[1])[0]["ok"])
        self.assertEqual(self.dsp.did, before)
        self.assertTrue(self.ask("frame", after=0)[0]["ok"])

    def test_file_name(self):
        for name, shown in (("dsp/my pattern.c", "my pattern.c"), ("", "code.c"), ("x" * 99, "x" * 60)):
            self.dsp.fail["load"] = uqd.DspError(14, "crashed: setup")
            with mock.patch.object(server.compiler, "explain_crash", lambda _text, _obj, _source, name: name):
                self.assertEqual((self.ask("load", b"code", name=name)[0]["error"], self.compiled), (shown, shown))

    def test_no_code(self):
        for op, f in (("call", {}), ("frame", {}), ("unload", {}), ("set", {"params": {"a": 1}}), ("start", {"period_us": 1, "frame_size": 1})):
            self.assertEqual(self.ask(op, **f)[0]["error"], "No code is loaded on the DSP.")

    def test_parameter_limits(self):
        self.ask("load", b"code")
        self.assertIn("between 0.5 and 8, not 9", self.ask("set", params={"zoom": 9})[0]["error"])
        self.assertFalse(self.ask("set", params={"zoom": float("nan")})[0]["ok"])
        self.assertEqual(self.ask("set", params={"zoom": "x"})[0]["error"], "'zoom' must be a number.")
        self.assertEqual(self.ask("load", b"code", params={"zoom": None})[0]["warnings"], ["'zoom' must be a number."])
        self.assertFalse(self.ask("set")[0]["ok"])

    def test_parameter_at_its_limit(self):
        limits = struct.unpack("2f", struct.pack("2f", 0.1, 0.7))
        with mock.patch.object(self.dsp, "load", lambda *_: {"zoom": (0, 0.5, *limits)}):
            self.ask("load", b"code")
        for value in (0.1, 0.7):
            self.assertTrue(self.ask("set", params={"zoom": value})[0]["ok"], value)
        self.assertFalse(self.ask("set", params={"zoom": 0.70001})[0]["ok"])

    def test_code_errors(self):
        self.ask("load", b"code")
        self.dsp.fail["call"] = uqd.DspError(110, "stopped: did not return within 1000 ms")
        head, _ = self.ask("call")
        self.assertEqual((head["kind"], head["error"]), ("code", "Your code did not return within 1000 ms. The DSP stopped it."))
        self.dsp.fail["call"] = uqd.DspError(75, "returned 200 bytes, only 104 fit")
        self.assertEqual(self.ask("call")[0]["error"], "Your code returned 200, but its output has room for 104 bytes.")
        self.dsp.fail["load"] = uqd.DspError(61, "the DSP refused the object (-61)")
        self.assertIn("exists nowhere", self.ask("load", b"code")[0]["error"])
        self.dsp.fail["load"] = uqd.DspError(5, "setup returned -3")
        self.assertEqual(self.ask("load", b"code")[0]["error"], "Your setup() returned -3, so the code does not run.")
        self.dsp.fail["load"] = uqd.DspError(14, "crashed: setup")
        with mock.patch.object(server.compiler, "explain_crash", lambda *_: "pattern.c, line 3: oh"):
            self.assertEqual(self.ask("load", b"code")[0]["error"], "pattern.c, line 3: oh")
        self.assertEqual(self.ask("call")[0]["error"], "No code is loaded on the DSP.")

    def test_negative_return_and_what_it_printed(self):
        self.ask("load", b"code")
        self.dsp.fail["call"] = uqd.DspError(5, "returned -7")
        head, _ = self.ask("call", b"ab")
        self.assertIn("Your code returned -7.", head["error"])
        self.assertEqual(head["log"], ["hi"])

    def test_load_on_a_dead_dsp(self):
        self.ask("load", b"code")
        self.dsp.dead = True
        self.assertTrue(self.ask("load", b"code", period_us=33333, frame_size=5)[0]["ok"])
        self.assertEqual(self.started, 1)
        self.assertTrue(self.ask("frame", after=0)[0]["ok"])

    def test_frames_of_a_dead_dsp(self):
        self.ask("load", b"code", period_us=33333, frame_size=5)
        n = self.ask("frame", after=0)[0]["n"]
        self.dsp.dead = True
        self.assertEqual(self.ask("frame", after=n, wait_s=0.05)[0]["kind"], "gone")
        self.assertIsNone(self.owner.dsp)

    def test_no_frame_of_another_program(self):
        """The last frame of the program before stays in the shared memory, also that of another app. The new one has none until it starts."""
        self.ask("load", b"code", period_us=33333, frame_size=5)
        self.assertTrue(self.ask("frame", after=0)[0]["ok"])
        self.ask("load", b"code")
        self.assertEqual(self.ask("frame", after=0, wait_s=0.05)[0].get("error"), "The DSP sends no frames.")
        self.ask("start", period_us=33333, frame_size=5)
        self.assertTrue(self.ask("frame", after=0)[0]["ok"])

    def test_no_frame_out_of_a_call(self):
        """A call writes its answer to the place where the last frame was."""
        self.ask("load", b"code", period_us=33333, frame_size=5)
        self.ask("stop")
        self.assertTrue(self.ask("frame", after=0)[0]["ok"])  # the last one is still there
        self.assertTrue(self.ask("call", b"abc")[0]["ok"])
        self.assertEqual(self.ask("frame", after=0, wait_s=0.05)[0].get("error"), "The DSP sends no frames.")

    def test_no_new_frame(self):
        self.ask("load", b"code", period_us=33333, frame_size=5)
        with mock.patch.object(self.dsp, "frame", lambda: None):
            self.assertEqual(self.ask("frame", after=0, wait_s=0.05)[0]["error"], "The DSP sends no frames.")

    def test_last_look_for_a_frame(self):
        """The DSP stops a frame() that hangs just after wait_s is over, and answers nothing before that."""
        self.ask("load", b"code", period_us=33333, frame_size=5)
        frame = mock.Mock()
        for late, want in ((uqd.DspError(110, "stopped: did not return within 1000 ms"),
                            {"kind": "code", "error": "Your code did not return within 1000 ms. The DSP stopped it."}),
                           ([(4, b"new", 7, 0)], {"ok": True, "n": 4})):
            frame.configure_mock(return_value=(3, b"old", 7, 0), side_effect=None)
            with mock.patch.multiple(self.dsp, frame=frame, info=lambda: frame.configure_mock(side_effect=late)):
                head, _ = self.ask("frame", after=3, wait_s=0.05)
            self.assertEqual({k: head.get(k) for k in want}, want)

    def test_wait_that_is_no_time(self):
        self.ask("load", b"code")
        with mock.patch.object(self.dsp, "frame", lambda: None):
            for wait in (float("nan"), -1):
                self.assertIn("wait_s", self.ask("frame", after=0, wait_s=wait)[0]["error"])

    def test_frames_too_fast_to_read(self):
        self.ask("load", b"code", period_us=33333, frame_size=5)
        with mock.patch.object(self.dsp, "frame", mock.Mock(side_effect=uqd.Torn)):
            head, _ = self.ask("frame", after=0, wait_s=0.05)
        self.assertEqual((head["kind"], head["error"]), ("refused", "The frames come faster than Linux can read them. Use fewer or smaller frames."))
        self.assertTrue(self.ask("frame", after=0)[0]["ok"])  # the code is still there

    def test_refused_or_wrong_code(self):
        self.ask("load", b"code")
        self.dsp.fail["call"] = uqd.DspError(errno.EBUSY, "stop the stream first")
        self.assertEqual(self.ask("call")[0]["kind"], "refused")
        self.dsp.fail["load"] = uqd.DspError(errno.ENOENT, "the DSP refused the object (-2)")
        self.assertEqual(self.ask("load", b"code")[0]["kind"], "code")

    def test_dsp_in_use(self):
        with uqd.take_lock(f"{server.RUN}/lock"):
            head, _ = self.ask("hello")
        self.assertEqual((head["kind"], head["error"]), ("refused", "Another program is using the DSP"))

    def test_one_image(self):
        Path(server.FIRMWARE, "uqd-other.mbn").write_bytes(b"IMAGE")
        with self.assertRaises(ValueError):
            server.Owner("off")

    def test_one_owner(self):
        self.ask("hello")
        self.owner.lost()
        with self.assertRaisesRegex(uqd.DspError, "another program"):  # nobody gets in while it starts again
            uqd.take_lock(f"{server.RUN}/lock")

    def test_app_gone_with_a_dead_dsp(self):
        self.ask("load", b"code")
        self.dsp.dead = True
        self.sock.shutdown(socket.SHUT_RDWR)
        time.sleep(0.1)
        self.assertEqual((self.owner.dsp, self.owner.module, self.owner.clients), (None, None, 0))
        self.sock = self.connect()
        self.assertTrue(self.ask("load", b"code")[0]["ok"])

    def test_dsp_gone(self):
        self.ask("load", b"code")
        self.dsp.fail["call"] = uqd.Gone("no answer")
        self.assertEqual(self.ask("call")[0]["kind"], "gone")
        self.assertEqual(self.ask("frame", after=0)[0]["error"], server.GONE)  # another thread of the app hears it too
        self.assertTrue(self.ask("load", b"code")[0]["ok"])

    def test_bad_requests(self):
        self.assertEqual(self.ask("nonsense")[0]["error"], "unknown request")
        self.assertEqual(self.ask("__class__")[0]["error"], "unknown request")
        for raw in (b"not json\n", b"[]\n", b'{"op":"hello","size":-1}\n', b'{"op":"hello","size":999999999}\n',
                    b'{"op":"hello","size":Infinity}\n', b"[" * 9999 + b"\n", b"x" * 20000):
            s = self.connect()
            s.sendall(raw)
            try:
                self.assertEqual(s.recv(10), b"", raw[:30])
            except ConnectionResetError:
                pass
        self.assertTrue(self.ask("hello")[0]["ok"])

    def test_app_gone(self):
        second = self.connect()
        self.ask("load", b"code", period_us=33333, frame_size=104)
        self.ask("hello", sock=second)
        self.sock.shutdown(socket.SHUT_RDWR)
        time.sleep(0.1)
        self.assertNotIn(("unload",), self.dsp.did)
        second.shutdown(socket.SHUT_RDWR)
        time.sleep(0.1)
        self.assertEqual(self.dsp.did[-3:], [("stop",), ("speaker", 0), ("unload",)])
        self.assertIsNone(self.owner.module)


class SoundOff(Case):
    drivers = True

    def setUp(self):
        super().setUp()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.sys = Path(d.name)
        p = mock.patch.object(server, "SYSFS", d.name)
        p.start()
        self.addCleanup(p.stop)

    def card(self, n, device):
        (self.sys / device).mkdir(parents=True)
        (self.sys / "class/sound").mkdir(parents=True, exist_ok=True)
        (self.sys / f"class/sound/card{n}").symlink_to(self.sys / device)

    def test_only_what_it_has_taken(self):
        self.assertFalse(self.ask("usage")[0]["sound_off"])
        self.assertEqual({k: self.ask("hello")[0][k] for k in ("sound_off", "speaker")}, {"sound_off": True, "speaker": False})
        self.card(1, "devices/platform/soc/usb1/1-1/sound/card1")
        self.assertEqual({k: self.ask("hello")[0][k] for k in ("sound_off", "speaker")}, {"sound_off": True, "speaker": True})
        self.assertTrue(self.ask("load", b"code")[0]["sound_off"])
        self.card(0, "devices/platform/soc/sound/sound/card0")  # a Linux that gets it back without a restart
        self.assertFalse(self.ask("usage")[0]["sound_off"])

    def test_after_a_crash(self):
        self.ask("load", b"code")
        self.dsp.dead = True
        self.assertEqual(self.ask("call")[0]["kind"], "gone")
        self.assertTrue(self.ask("usage")[0]["sound_off"])

    def test_a_board_without_sound(self):
        self.drivers = False
        self.assertFalse(self.ask("hello")[0]["sound_off"])

    def test_browser_and_screen(self):
        self.assertIsNone(self.ask("usage")[0]["desktop_s"])
        for group, us in (("user.slice", 2_500_000), ("system.slice/lightdm.service", 1_000_000)):
            (self.sys / "fs/cgroup" / group).mkdir(parents=True)
            (self.sys / "fs/cgroup" / group / "cpu.stat").write_text(f"usage_usec {us}\nuser_usec 1\n")
        self.assertEqual(self.ask("usage")[0]["desktop_s"], 3.5)


class Clock(Case):
    def test_measured_once(self):
        """A measurement stops the program for 20 ms, and each page that opens asks for the clock."""
        for _ in range(3):
            self.assertEqual(self.ask("hello")[0]["khz"], 403200)
        self.assertEqual(self.dsp.did.count(("clock",)), 1)


class TwoClients(Case):
    def setUp(self):
        super().setUp()
        self.second, self.heard = self.connect(), None
        self.ask("load", b"code", name="old.c")

    def meanwhile(self, function, *request, **fields):
        """function, but the second client asks for something first. It has to wait if it is not its turn."""
        def ask():
            self.heard = self.ask(*request, sock=self.second, **fields)[0]

        def wrapper(*a):
            self.other = threading.Thread(target=ask)
            self.other.start()
            self.other.join(0.2)
            return function(*a)

        return wrapper

    def test_hello_during_calls(self):
        ok = []
        t = threading.Thread(target=lambda: ok.extend(self.ask("hello", sock=self.second)[0]["ok"] for _ in range(10)))
        t.start()
        while t.is_alive():
            ok.append(self.ask("call", b"ab")[0]["ok"])
        t.join()
        self.assertGreater(len(ok), 10)
        self.assertEqual(ok.count(False), 0)
        self.assertEqual((self.owner.module["name"], self.started), ("old.c", 0))

    def test_crash_is_explained_with_the_code_that_crashed(self):
        for op in ("call", "frame"):
            self.ask("load", b"code", name="old.c")
            self.dsp.fail[op] = uqd.DspError(14, "crashed: ")
            explain = self.meanwhile(server.Owner.explain, "load", b"code", name="new.c")
            with mock.patch.object(server.Owner, "explain", lambda *a: explain(*a)), \
                 mock.patch.object(server.compiler, "explain_crash", lambda _text, _obj, _source, name: name):
                self.assertEqual(self.ask(op)[0]["error"], "old.c")
            self.other.join()
            self.assertEqual((self.heard["ok"], self.owner.module["name"]), (True, "new.c"))

    def test_new_code_survives_the_end_of_the_old(self):
        self.dsp.fail["call"] = uqd.Gone("no answer")
        with mock.patch.object(server.log, "error", self.meanwhile(lambda *_: None, "load", b"code", name="new.c")):
            self.assertEqual(self.ask("call")[0]["kind"], "gone")
        self.other.join()
        self.assertEqual((self.heard["ok"], self.owner.module["name"]), (True, "new.c"))

    def test_both_hear_that_the_dsp_is_gone(self):
        self.dsp.dead = True
        first = self.meanwhile(lambda *_: None, "call")
        with mock.patch.object(server.log, "error") as error:
            error.side_effect = lambda *_: error.call_count == 1 and first()
            self.assertEqual(self.ask("call")[0]["error"], server.GONE)
        self.other.join()
        self.assertEqual(self.heard["error"], server.GONE)


class NotAgreed(Case):
    sound, drivers = "ask", True

    def test_asks_first_and_once(self):
        self.dsp.dead = True
        for op in "hello", "load":
            head, _ = self.ask(op, b"code")
            self.assertEqual((head["ok"], head["kind"]), (False, "ask"))
        self.assertIn("plays the sound of your board", head["error"])
        self.assertIn("set ONBOARD_SOUND to off", head["hint"])
        self.assertEqual(self.ask("display", loud=1)[0]["kind"], "ask")
        self.assertEqual((self.started, self.dsp.did, self.owner.loud), (0, [], 0))
        self.assertTrue(self.ask("agree")[0]["ok"])
        mark = Path(server.RUN, "agreed")
        with mock.patch.object(server.uqd, "start_firmware", side_effect=server.uqd.Gone("no answer")):
            self.assertFalse(self.ask("hello")[0]["ok"])
        self.assertFalse(mark.exists())  # the board still has its sound, so the next app has to ask
        self.owner.drop()
        self.assertEqual(self.ask("hello")[0]["kind"], "ask")
        self.assertTrue(self.ask("agree")[0]["ok"])
        self.assertTrue(self.ask("hello")[0]["ok"])
        self.assertTrue(mark.exists())
        self.assertEqual(self.started, 1)
        self.dsp.dead = True  # another app, or a DSP that has to start again
        self.owner.lost()
        self.assertTrue(self.ask("hello")[0]["ok"])

    def test_our_firmware_runs_already(self):
        self.assertTrue(self.ask("hello")[0]["ok"])
        self.assertEqual(self.started, 0)
        self.dsp.dead = True  # the sound is off already, so nobody asks after a crash
        self.owner.lost()
        self.assertTrue(self.ask("hello")[0]["ok"])


class NoSoundToLose(Case):
    sound, drivers = "ask", False

    def test_takes_it(self):
        self.dsp.dead = True
        self.assertTrue(self.ask("hello")[0]["ok"])
        self.assertEqual(self.started, 1)


class AgreedInTheSettings(Case):
    drivers = True

    def test_takes_it(self):
        self.dsp.dead = True
        self.assertTrue(self.ask("hello")[0]["ok"])
        self.assertEqual(self.started, 1)


class SoundOn(Case):
    sound = "on"

    def test_leaves_the_dsp_alone(self):
        for dead in False, True:
            self.dsp.dead = dead
            head, _ = self.ask("hello")
            self.assertIn("leaves the DSP to the sound of the board", head["error"])
            self.assertIn("restart the board to get it back", head["hint"])
        self.assertEqual((self.started, self.dsp.did), (0, []))


class SoundMisspelled(Case):
    sound = "yes"

    def test_asks_to_correct_it(self):
        self.assertIn("ONBOARD_SOUND is set to 'yes'. It can only be ask, off or on.", self.ask("hello")[0]["error"])
        self.assertEqual((self.started, self.dsp.did), (0, []))


class Boots(Case):
    def test_starts_the_firmware(self):
        answers = [None, None, self.dsp]
        with mock.patch.object(server.Owner, "_attach", lambda o: answers.pop(0)):
            self.assertTrue(self.ask("hello")[0]["ok"])
        self.assertEqual(self.started, 1)

    def test_never_starts(self):
        with mock.patch.object(server.Owner, "_attach", lambda o: None), mock.patch.object(server.time, "monotonic", iter(range(0, 9999, 3)).__next__):
            head, _ = self.ask("hello")
        self.assertEqual(head["hint"], "Stop the app and run it again.")

    def test_no_driver(self):
        """Starting the app again would not help, so it does not say that."""
        with mock.patch.object(server.Owner, "_attach", lambda o: None), \
                mock.patch.object(server.uqd, "start_firmware", side_effect=server.uqd.Missing("no driver")):
            head, _ = self.ask("hello")
        self.assertEqual((head["error"], head["hint"]), ("The DSP does not start: no driver.", ""))

    def test_driver_crashed(self):
        """Linux hangs in the change. The second request must not run into it again."""
        thread = mock.Mock()
        with mock.patch.object(server.Owner, "_attach", lambda o: None), \
                mock.patch.object(server.uqd, "start_firmware", side_effect=server.uqd.Stuck(thread)) as start:
            for _ in range(2):
                head, _ = self.ask("hello")
                self.assertIn("Unplug the board", head["error"])
                self.assertEqual(head["hint"], "")
            self.assertEqual(start.call_count, 1)
            thread.is_alive.return_value = False  # it was only slow
            self.ask("hello")
            self.assertEqual(start.call_count, 2)

    def test_no_device(self):
        with mock.patch.object(server.Owner, "_attach", mock.Mock(side_effect=PermissionError("no"))):
            self.assertIn("cannot reach the DSP", self.ask("hello")[0]["error"])


if __name__ == "__main__":
    unittest.main()
