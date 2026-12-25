import contextlib
# SPDX-License-Identifier: Apache-2.0
"""Live mode of the brick against the real server code with a fake DSP."""
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent / "src")]


class AppError(Exception):
    def __init__(self, *a, hint=None):
        super().__init__(*a)
        self.hint = hint


class Logger:
    lines = []

    def __init__(self, _name): pass
    def info(self, s): self.lines.append(("info", s))
    def warning(self, s): self.lines.append(("warning", s))
    def error(self, s): self.lines.append(("error", s))


errors = types.ModuleType("arduino.app_utils.errors")
errors.AppError = AppError
utils = types.ModuleType("arduino.app_utils")
utils.Logger, utils.brick, utils.errors = Logger, (lambda c: c), errors
sys.modules.update({"arduino": types.ModuleType("arduino"), "arduino.app_utils": utils, "arduino.app_utils.errors": errors})

from embeddedandroid import dsp
from test_server import Case, uqd


class Brick(Case):
    def setUp(self):
        super().setUp()
        Logger.lines.clear()
        p = mock.patch.multiple(dsp, HOST=self.server.server_address[0], PORT=self.server.server_address[1])
        p.start()
        self.addCleanup(p.stop)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file = Path(d.name, "p.c")
        self.frames, self.sources = [], []
        self.dsp_ = dsp.DSP()
        self.addCleanup(self.dsp_.stop)

    def compile_c(self, source, name, linux=False):
        if "bad" not in source:
            self.sources.append(source)
        return super().compile_c(source, name, linux)

    def until(self, f, s=3):
        end = time.monotonic() + s
        while not f():
            self.assertLess(time.monotonic(), end, Logger.lines)
            time.sleep(0.01)

    def text(self, kind):
        return [s for k, s in Logger.lines if k == kind]


class Live(Brick):
    def go(self, source="one", **params):
        self.file.write_text(source)
        self.live = self.dsp_.live(str(self.file), fps=30, size=5, on_frame=self.frames.append, **params)
        self.until(lambda: self.frames)

    def save(self, source):
        n = len(self.sources)
        self.file.write_text(source)
        return n

    def test_runs_and_reloads(self):
        self.go(zoom=2)
        self.assertEqual(self.frames[0], b"frame")
        self.live.set(zoom=3)
        self.save("two")
        self.until(lambda: self.sources == ["one", "two"])
        self.until(lambda: self.dsp.did.count(("set", 0, 3.0)) == 2)  # kept over the reload

    def test_mistake_keeps_the_old_code(self):
        self.go()
        before = self.dsp.did.count(("load",))
        self.save("bad")
        self.until(lambda: self.text("error") == ["line 1: bad"])
        n = len(self.frames)
        self.until(lambda: len(self.frames) > n + 3)
        self.assertEqual((self.sources, self.dsp.did.count(("load",))), (["one"], before))

    def test_crash_later_goes_back(self):
        self.go()
        self.save("two")
        self.until(lambda: self.sources == ["one", "two"])
        time.sleep(0.1)  # it has made frames
        self.dsp.fail["frame"] = uqd.DspError(110, "stopped: did not return within 1000 ms")
        self.until(lambda: self.sources == ["one", "two", "one"])
        n = len(self.frames)
        self.until(lambda: len(self.frames) > n)
        self.assertIn("The last working version is running again.", self.text("info"))
        self.save("three")
        self.until(lambda: self.sources[-1] == "three")

    def test_crash_at_load_goes_back(self):
        self.go()
        self.dsp.fail["load"] = uqd.DspError(14, "setup returned -1")
        self.save("two")
        self.until(lambda: self.sources == ["one", "two", "one"])
        self.until(lambda: any("setup() returned -1" in s for s in self.text("error")))

    def test_first_version_crashes(self):
        self.go()
        self.dsp.fail["frame"] = uqd.DspError(110, "stopped: did not return within 1000 ms")
        self.until(lambda: self.text("error"))
        time.sleep(0.3)
        self.assertEqual(self.sources, ["one"])  # not again and again
        self.save("two")
        self.until(lambda: self.sources == ["one", "two"])

    def test_dsp_gone(self):
        self.go()
        self.save("two")
        self.until(lambda: self.sources == ["one", "two"])
        time.sleep(0.1)
        self.dsp.dead = True
        self.until(lambda: self.sources == ["one", "two", "one"], 5)
        n = len(self.frames)
        self.until(lambda: len(self.frames) > n)
        self.assertEqual(self.started, 1)

    def test_dsp_gone_with_the_first_version(self):
        self.go()
        self.dsp.dead = True
        self.until(lambda: any("starts again" in s for s in self.text("error")), 5)
        time.sleep(0.3)
        self.assertEqual(self.sources, ["one"])  # not again and again
        self.save("two")
        self.until(lambda: self.sources == ["one", "two"])

    def test_dies_while_it_loads(self):
        self.go()
        self.save("two")
        self.until(lambda: self.sources == ["one", "two"])
        self.dsp.dead = True
        self.save("three")  # the watcher gets there first
        self.until(lambda: self.sources == ["one", "two", "three"])
        n = len(self.frames)
        self.until(lambda: len(self.frames) > n)

    def test_set_right_away(self):
        self.file.write_text("one")
        live = self.dsp_.live(str(self.file), fps=30, size=5, on_frame=self.frames.append, zoom=2)
        live.set(zoom=4)
        self.until(lambda: self.frames)
        self.until(lambda: [a for a in self.dsp.did if a[0] == "set"][-1:] == [("set", 0, 4.0)])

    def test_on_frame_fails(self):
        seen = []

        def on_frame(data):
            seen.append(data)
            if len(seen) < 5:
                raise ValueError("no")

        self.file.write_text("one")
        self.dsp_.live(str(self.file), fps=30, size=5, on_frame=on_frame)
        self.until(lambda: len(seen) > 6)
        self.assertEqual(self.text("error"), ["on_frame failed: ValueError('no')"])

    def test_not_utf8(self):
        self.file.write_bytes(b"one // \xe9")
        self.dsp_.live(str(self.file), fps=30, size=5, on_frame=self.frames.append)
        self.until(lambda: self.frames)

    def test_close_wakes_the_reader(self):
        self.go()
        self.dsp.dead = True
        time.sleep(0.2)  # it waits for a frame now
        self.live.close()
        self.until(lambda: not [t for t in threading.enumerate() if t.name == "DSP live"], 0.5)

    def test_let_go_just_in_time(self):
        """The last request from before a pause runs out right after it."""
        self.go()
        ask, asked, late = self.live._frames.ask, threading.Event(), threading.Event()

        def runs_out(*a, **k):
            if asked.is_set():
                return ask(*a, **k)
            asked.set()
            late.wait(3)
            raise dsp.DSPError("The DSP sends no frames.")

        with mock.patch.object(self.live._frames, "ask", runs_out):
            asked.wait(3)
            self.live.hold(True)
            self.live.hold(False)
            late.set()
            n = len(self.frames)
            self.until(lambda: len(self.frames) > n + 3)
        self.assertEqual((self.text("error"), self.sources), ([], ["one"]))

    def test_missing_file(self):
        self.dsp_.live(str(self.file), fps=30, size=5, on_frame=self.frames.append)
        self.until(lambda: any("Cannot read" in s for s in self.text("error")))
        self.file.write_text("one")
        self.until(lambda: self.frames)


class Array(bytes):
    """Like a NumPy array, which is neither true nor false."""

    def __bool__(self):
        raise ValueError("ambiguous")


class Plain(Brick):
    def test_load_call(self):
        code = self.dsp_.load("int x;\n{}", zoom=2)
        self.assertEqual(code.call(b"ab"), b"ba")
        self.assertEqual(code.call(Array(b"ab")), b"ba")
        self.assertEqual(code.call(memoryview(b"abcd")[::2]), b"ca")
        code.set(zoom=4)
        with self.assertRaisesRegex(dsp.DSPError, "between 0.5 and 8"):
            code.set(zoom=9)
        got = []
        for f in code.frames(30, 5):
            got.append(f)
            if len(got) == 3:
                break
        self.assertEqual(self.dsp.did[-1], ("stop",))
        code.unload()
        with self.assertRaisesRegex(dsp.DSPError, "No code is loaded"):
            code.call(b"")

    def test_stop_does_not_wait(self):
        self.dsp_.load("int x;\n{}")
        busy = threading.Thread(target=self.slow_frames)
        busy.start()
        time.sleep(0.3)
        began = time.monotonic()
        self.dsp_.stop()
        self.assertLess(time.monotonic() - began, 1.5)
        busy.join()

    def slow_frames(self):
        self.dsp.frame = lambda: None  # the next one is far away
        with contextlib.suppress(dsp.DSPError):
            next(dsp.Code(self.dsp_._link, "x", {}).frames(0.1, 5))

    def test_too_much_for_one_message(self):
        code = self.dsp_.load("int x;\n{}")
        with self.assertRaisesRegex(dsp.DSPError, "300000 bytes"):
            code.call(bytes(300_000))
        code.call(b"x")  # the connection is still there

    def test_frames_that_cannot_be(self):
        code = self.dsp_.load("int x;\n{}")
        for fps in (0, -1, 0.0001, 1001, float("nan")):
            with self.assertRaisesRegex(dsp.DSPError, "fps must be between 0.1 and 1000"):
                next(code.frames(fps, 5))
            with self.assertRaisesRegex(dsp.DSPError, "fps must be between 0.1 and 1000"):
                self.dsp_.live(str(self.file), fps=fps, size=5, on_frame=self.frames.append)
        for size in (-1, 1025):
            with self.assertRaisesRegex(dsp.DSPError, "of 0 to 1024 bytes"):
                next(code.frames(30, size))
        self.file.write_text("one")
        self.dsp_.live(str(self.file), fps=30, size=1025, on_frame=self.frames.append)
        self.until(lambda: any("of 0 to 1024 bytes" in s for s in self.text("error")))

    def test_file_not_there(self):
        with self.assertRaisesRegex(dsp.DSPError, "Cannot read /no/such.c"):
            self.dsp_.load("/no/such.c")


class Refusal(Case):
    sound, drivers = "ask", True

    def setUp(self):
        super().setUp()
        self.dsp.dead = True

    def test_hint_reaches_the_user(self):
        with mock.patch.multiple(dsp, HOST=self.server.server_address[0], PORT=self.server.server_address[1]):
            with self.assertRaises(dsp.DSPError) as e:
                dsp.DSP()
        self.assertIn("set ONBOARD_SOUND to off", e.exception.hint)

    def test_connection_is_closed(self):
        made, connect = [], socket.create_connection
        with mock.patch.multiple(dsp, HOST=self.server.server_address[0], PORT=self.server.server_address[1]), \
                mock.patch.object(dsp.socket, "create_connection", lambda *a, **k: made.append(connect(*a, **k)) or made[0]):
            with self.assertRaises(dsp.DSPError):
                dsp.DSP()
        self.assertEqual([s.fileno() for s in made], [-1])


class Cut(unittest.TestCase):
    """The service stops in the middle of an answer."""

    def test_cut_answers(self):
        for sent in (b"", b'{"ok": tr', b'{"ok": true, "size": 10}\nabc'):
            with socket.create_server(("127.0.0.1", 0)) as s, \
                    mock.patch.multiple(dsp, HOST="127.0.0.1", PORT=s.getsockname()[1]):
                link = dsp._Link()
                peer, _ = s.accept()
                with peer:
                    peer.sendall(sent)
                    peer.shutdown(socket.SHUT_WR)
                    with self.assertRaisesRegex(dsp.DSPError, "The DSP service has stopped"):
                        link.ask("hello")
                link.close()


if __name__ == "__main__":
    unittest.main()
