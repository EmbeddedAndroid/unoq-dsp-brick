# SPDX-License-Identifier: Apache-2.0
"""The page's side of Play: what a browser sends and gets. The C code runs on this computer.

Needs clang, lld, fastapi, uvicorn and websockets. With AT=PORT the same runs against an app on a board, whose port 7000 is
forwarded to PORT of this computer.
"""
import contextlib
import importlib.util
import json
import math
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import warnings
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
WORLDS = HERE.parent / "src/embeddedandroid/dsp/worlds"
AT = int(os.environ.get("AT", 0))
READY = AT or shutil.which(os.environ.get("CLANG", "clang-19")) and shutil.which("ld.lld-19") and all(importlib.util.find_spec(m) for m in ("fastapi", "uvicorn", "websockets"))
if READY:
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.client import connect

TONE = "#include <unoq_play.h>\nKNOB(hz, 480, 20, 9000);\nfloat sound(float t) { return sine(hz) * 0.5; }\n" \
       "float light(float x, float y, float t) { return x == 3; }\n"

NAME = re.search(r"^name: (.*)", (HERE.parent / "examples/live-leds/app.yaml").read_text())[1]  # it stands only there

class Page:
    """What a browser does."""

    def __init__(self, port, origin=None, **headers):
        # connect() is meant for "with". A page lives longer than that.
        warnings.simplefilter("ignore", DeprecationWarning)
        self.ws = connect(f"ws://127.0.0.1:{port}/dsp", origin=origin or f"http://127.0.0.1:{port}", max_size=None, additional_headers=headers,
                          ping_interval=None, close_timeout=1)
        self.said, self.frames = [], []

    def send(self, do, **fields):
        self.ws.send(json.dumps({"do": do, **fields}))

    def get(self, seconds=5):
        got = self.ws.recv(timeout=seconds)
        if isinstance(got, bytes):
            serial, us, missed, linux, magic, block, samples, new, probes, step, level, late = struct.unpack_from("<4IIIHBBIfi", got)
            sound = got[16 + 968:16 + 968 + 2 * samples * new]
            self.frames.append({"serial": serial, "block": block, "new": new, "level": level, "led": got[40:144], "magic": magic, "late": late,
                                "watched": [struct.unpack_from("<f", got, 16 + 200 + 124 + 128 * i)[0] for i in range(probes)],
                                "sound": struct.unpack(f"<{len(sound) // 2}h", sound), "pictures": got[16 + 968 + len(sound):]})
        else:
            self.said.append(json.loads(got))

    def hear(self, kind, seconds=10):
        """The next message of this kind."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            for i, m in enumerate(self.said):
                if m["type"] == kind:
                    del self.said[:i + 1]
                    return m
            self.get()
        raise AssertionError(f"no {kind}")

    def watch(self, frames):
        """This many frames from now on."""
        self.frames = []
        while len(self.frames) < frames:
            self.get()
        return self.frames

    def run(self, source):
        self.send("run", source=source)
        self.hear("ran")
        state = self.hear("state")
        self.watch(15)
        return state


def pitch(frames):
    """Hz, from the places where the sound goes up through zero"""
    sound = [s for f in frames for s in f["sound"]]
    ups = [i + a / (a - b) for i, (a, b) in enumerate(zip(sound, sound[1:])) if a < 0 <= b]
    return 48000 * (len(ups) - 1) / (ups[-1] - ups[0])


class Board:
    """The app that runs on a board."""

    port = AT


class Server:
    def __init__(self, *files, **env):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1] % 20000 + 20000
        self.dir = tempfile.TemporaryDirectory()
        self.matrix = Path(self.dir.name, "matrix")
        self.log = open(f"{self.dir.name}/log", "w+")
        shutil.copy(HERE.parent / "examples/live-leds/app.yaml", self.dir.name)
        for name, source in files:
            Path(self.dir.name, name).parent.mkdir(exist_ok=True)
            Path(self.dir.name, name).write_text(source)
        self.process = subprocess.Popen([sys.executable, HERE / "page_server.py", str(self.port), *(name for name, _ in files)],
                                        stdout=self.log, stderr=self.log,
                                        env={**os.environ, "APP": self.dir.name, "MATRIX": str(self.matrix), **env})
        end = time.monotonic() + 30
        while True:
            try:
                socket.create_connection(("127.0.0.1", self.port)).close()
                break
            except OSError:
                if time.monotonic() > end or self.process.poll() is not None:
                    raise AssertionError("no page server: " + Path(self.log.name).read_text()) from None
                time.sleep(0.1)

    def stop(self):
        """Like Stop in App Lab."""
        dsp = [int(child) for task in Path(f"/proc/{self.process.pid}/task").glob("*/children") for child in task.read_text().split()]
        self.process.send_signal(signal.SIGUSR2)
        self.process.wait(10)
        for pid in dsp:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)

    def kill(self):
        """The server and all that it started: the DSP, and Linux that keeps its own beat."""
        family = [self.process.pid]
        for pid in family:
            family += [int(child) for task in Path(f"/proc/{pid}/task").glob("*/children") for child in task.read_text().split()]
        for pid in family:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        self.process.wait()

    def close(self):
        self.kill()
        self.log.close()
        self.dir.cleanup()


@unittest.skipUnless(READY, "needs clang, fastapi, uvicorn and websockets")
class Play(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = Board() if AT else Server()
        if not AT:
            cls.addClassCleanup(cls.server.close)

    def setUp(self):
        self.page = Page(self.server.port)
        self.addCleanup(self.page.ws.close)
        self.state = self.page.hear("state")
        self.page.send("world", name="seeds")  # forgets the knobs of the test before
        while self.page.hear("state")["world"] != "seeds":  # of the first program
            pass

    def test_start(self):
        self.assertEqual(self.state["worlds"][:5], ["drum", "flame", "learn", "seeds", "song"])

    def test_no_sound_is_lost(self):
        self.page.run(TONE)
        frames = self.page.watch(60)
        for a, b in zip(frames, frames[1:]):
            self.assertEqual(b["block"] - a["block"], b["new"])
            self.assertEqual(len(b["sound"]), 960 * b["new"])
        self.assertAlmostEqual(pitch(frames), 480, delta=0.5)
        self.assertEqual({i % 13 for i, v in enumerate(frames[-1]["led"]) if v}, {3})
        self.assertEqual(frames[0]["magic"], 0x31594C50)

    def test_knob(self):
        self.assertEqual(self.page.run(TONE)["knobs"], {"hz": [480, 480, 20, 9000]})
        self.page.send("knob", name="hz", value=960, **{"from": "me"})
        self.assertEqual(self.page.hear("knob"), {"type": "knob", "name": "hz", "value": 960, "from": "me"})
        self.page.watch(10)
        self.assertAlmostEqual(pitch(self.page.watch(30)), 960, delta=1)
        self.page.send("knob", name="hz", value=1e9)  # too high: as high as it goes
        self.assertEqual(self.page.hear("knob")["value"], 9000)
        for value in (float("nan"), "x", None):
            self.page.send("knob", name="hz", value=value)
            self.page.send("pace", value=value)
        self.page.send("knob", name="play_pace", value=0.1)
        self.page.send("nothing")
        self.page.ws.send("no json")
        self.page.watch(10)
        self.assertEqual([m for m in self.page.said if m["type"] in ("knob", "pace")], [])
        self.assertEqual(self.page.run(TONE + "\n")["knobs"]["hz"][0], 9000)  # stays where it was
        self.assertEqual(self.page.run(TONE.replace("480", "500"))["knobs"]["hz"][0], 500)  # unless its line changed
        self.assertAlmostEqual(pitch(self.page.watch(30)), 500, delta=1)

    def test_moved_number(self):
        """The first step compiles, from then on the DSP follows while the program goes on. Whole numbers stay whole."""
        code = TONE.replace("sine(hz) * 0.5", "sine(480) * 0.5").replace("x == 3", "(int)x % 3 == 0") + "// 480 is a tone\n"
        self.page.run(code)
        self.page.run(code.replace("sine(480)", "sine(500.0)"))
        before = self.page.watch(1)[0]["block"]
        for hz in 600, 720, 960:
            self.page.send("run", source=code.replace("sine(480)", f"sine({hz}.0)"))
            self.assertEqual(self.page.hear("ran")["ms"], 0)
        frames = self.page.watch(20)
        self.assertGreater(frames[0]["block"], before)
        self.assertAlmostEqual(pitch(frames[-10:]), 960, delta=5)
        self.assertNotIn("play_number", json.dumps(self.page.said))
        code = code.replace("sine(480)", "sine(960.0)")
        self.page.run(code.replace("% 3", "% 4"))  # another number, and what it cost: one compilation
        self.page.send("run", source=code.replace("% 3", "% 5"))
        self.assertEqual(self.page.hear("ran")["ms"], 0)
        self.assertEqual([x for x in range(13) if self.page.watch(8)[-1]["led"][x]], [0, 5, 10])
        self.page.run(code.replace("float light", "static float list[2];\nfloat light"))
        self.page.run(code.replace("float light", "static float list[3];\nfloat light"))  # C wants a constant here

    def test_numbers_that_do_not_move(self):
        """setup() runs once, watch() shows its text, and C reads 010 and 5f in its own way."""
        for old, new, lit in (
            ("static float wide;\nint setup(void) { wide = 3; return 0; }\nfloat light(float x, float y, float t) { return x < wide; }", ("3", "5"), 5),
            ("float light(float x, float y, float t) { return x < watch(t * 0 + 2); }", ("2)", "4)"), 4),
            ("float light(float x, float y, float t) { return x < 6; }", ("6", "010"), 8),
        ):
            old = "#include <unoq_play.h>\n" + old
            self.page.run(old)
            self.page.send("run", source=old.replace(*new))
            self.assertGreater(self.page.hear("ran")["ms"], 0)
            self.assertEqual(sum(map(bool, self.page.watch(8)[-1]["led"][:13])), lit)
        self.page.send("run", source=TONE.replace("0.5", "5f"))
        self.assertEqual(self.page.hear("mistake")["line"], 3)

    def test_too_many_knobs(self):
        eight = TONE + "".join(f"KNOB(k{i}, 1, 0, 2);\n" for i in range(7))
        self.page.run(eight)
        self.page.run(eight.replace("0.5", "0.4"))  # no room for the number that moves: compiled each time
        self.page.run(eight.replace("0.5", "0.3"))
        self.page.run(TONE.replace("0.5", "0.4"))
        self.page.run(TONE.replace("0.5", "0.3"))
        self.page.send("hold", on=True)
        self.page.run(eight)  # the number that moved is forgotten
        self.page.send("run", source=eight + "KNOB(one_more, 1, 0, 2);\n")
        self.assertIn("more than 8 knobs", self.page.hear("mistake")["text"])
        self.assertEqual(self.page.watch(5)[-1]["led"][3], 7)

    def test_slow_motion(self):
        self.page.run(TONE)
        self.page.send("pace", value=0.5)
        self.assertEqual(self.page.hear("pace")["value"], 0.5)
        self.page.watch(30)
        self.assertAlmostEqual(pitch(self.page.watch(40)), 240, delta=1)

    def test_mistake(self):
        self.page.run(TONE)
        self.page.send("run", source=TONE.replace("* 0.5;", "* 0.5"))
        mistake = self.page.hear("mistake")
        self.assertEqual((mistake["kind"], mistake["line"], mistake["text"]), ("compile", 3, "A ';' is missing here."))
        self.assertAlmostEqual(pitch(self.page.watch(30)), 480, delta=1)  # the old one plays
        self.seen_by_others(line=3)

    def seen_by_others(self, **mistake):
        """Somebody who comes now sees it too."""
        late = Page(self.server.port)
        self.assertLessEqual(mistake.items(), late.hear("state")["mistake"].items())
        late.ws.close()

    def test_does_not_start(self):
        """The program before runs, and the page still knows why."""
        self.page.run(TONE)
        bad = TONE + "int setup(void) { return -1; }\n"
        self.page.send("run", source=bad)
        self.assertIn("setup() returned -1", self.page.hear("mistake")["text"])
        self.assertEqual(self.page.hear("ran")["source"], TONE)
        state = self.page.hear("state")
        self.assertEqual((state["source"], state["mistake"]["kind"]), (bad, "code"))
        self.seen_by_others(kind="code")
        self.assertIsNone(self.page.run(TONE)["mistake"])

    def test_playing_does_not_wait(self):
        """While the board compiles, the same page and others play. What they do counts for the new program too."""
        other = Page(self.server.port)
        self.addCleanup(other.ws.close)
        for who, hz in (other, 960), (self.page, 1200):
            self.page.run(TONE)
            new = TONE.replace("return x == 3", f"return x == {time.monotonic_ns() % 1000}")  # nothing that was compiled before
            new += "".join(f"float more{i}(float x) {{ return sinf(x * {i}.5) * cosf(x) + x / {i}.25; }}\n" for i in range(300))  # takes a while
            self.page.send("run", source=new)
            time.sleep(0.05)
            who.send("knob", name="hz", value=hz)
            who.send("touch", x=1, y=1, down=True)
            while not {m["type"] for m in self.page.said} & {"knob", "ran"}:
                self.page.get()
            self.assertNotIn("ran", {m["type"] for m in self.page.said})
            self.assertEqual(self.page.hear("state")["knobs"]["hz"][0], hz)
            self.page.watch(15)
            self.assertAlmostEqual(pitch(self.page.watch(30)), hz, delta=1)

    def test_code_changes_while_a_song_plays(self):
        song = "#include <unoq_play.h>\nfloat sound(float t) { return song.now * %d / 10; }\n"
        self.page.run(song % 1)
        self.page.send("song", name="hum.wav", samples=4800)
        self.page.ws.send(bytes(9600))
        self.page.hear("song")
        for n in range(2, 14):
            self.page.send("run", source=song % n + f"// {n}\n")
            self.assertEqual(self.page.hear("ran")["source"], song % n + f"// {n}\n")
            self.page.watch(3)
        self.assertNotIn("mistake", [m["type"] for m in self.page.said])

    @unittest.skipIf(AT, "the app there does nothing")
    def test_test_sound(self):
        """It starts at nothing, is never loud, and ends by itself. The piano does not move."""
        self.page.run("#include <unoq_play.h>\nfloat sound(float t) { return piano.down * 0.9; }\n")
        self.page.send("test_sound")
        loud = [max(map(abs, f["sound"]), default=0) for f in self.page.watch(160)]
        while loud and not loud[0]:
            loud.pop(0)
        self.assertLess(loud[0], 32767 * 0.02)
        self.assertTrue(all(b - a < 32767 * 0.03 for a, b in zip(loud, loud[1:])), loud)
        self.assertAlmostEqual(max(loud), 32767 / 4, delta=300)
        self.assertEqual(loud[-1], 0)

    def test_test_sound_of_a_program_with_lights_only(self):
        self.page.run("#include <unoq_play.h>\nfloat light(float x, float y, float t) { return 1; }\n")
        self.page.send("test_sound")
        self.assertAlmostEqual(max(max(map(abs, f["sound"]), default=0) for f in self.page.watch(160)), 32767 / 4, delta=300)
        self.assertEqual(len(self.page.watch(5)[-1]["sound"]), 0)

    @unittest.skipIf(AT, "the app there does nothing")
    def test_what_the_app_does(self):
        self.page.run(TONE)
        self.server.process.send_signal(signal.SIGUSR1)
        self.assertEqual(self.page.hear("pace")["value"], 0.5)
        said = self.page.hear("knob")
        self.assertEqual((said["name"], said["value"], said["from"]), ("hz", 960, None))
        self.assertEqual(self.page.hear("shape")["lamps"], "10" * 52)

    def test_smaller_range(self):
        self.page.run(TONE)
        self.page.send("knob", name="hz", value=9000)
        self.assertEqual(self.page.run(TONE.replace("9000", "960"))["knobs"]["hz"], [960, 480, 20, 960])
        self.assertAlmostEqual(pitch(self.page.watch(30)), 960, delta=1)

    def test_own_frame(self):
        """Code for DSP().live() has no light() and no sound()."""
        self.page.watch(5)  # so that it is one that worked
        self.page.send("run", source="#include <unoq_dsp.h>\nint frame(void *out, int max, uint32_t ms) { return 200; }\n")
        self.assertIn("own frame()", self.page.hear("mistake")["text"])
        self.assertEqual(len(self.page.watch(5)[-1]["pictures"]), 9 * 104)  # the program before is back

    def test_hold(self):
        self.page.run(TONE)
        self.page.send("hold", on=True)
        self.assertTrue(self.page.hear("held")["on"])
        with self.assertRaises(TimeoutError):
            for _ in range(10):  # what was on its way
                self.page.get(0.5)
        last = self.page.frames[-1]["block"]
        self.page.send("hold", on=False)
        frames = self.page.watch(3)
        self.assertEqual(frames[0]["block"], last + 1)
        self.assertLess(max(abs(f["late"]) for f in frames), 100_000)  # not the time it stood still

    def test_mistake_while_held(self):
        """What was held is still there after it."""
        self.page.run(TONE)
        self.page.run(TONE.replace("480", "720"))
        self.page.send("hold", on=True)
        self.page.hear("held")
        self.page.send("run", source=TONE.replace("* 0.5;", "* 0.5"))
        self.page.hear("mistake")
        self.assertTrue(self.page.hear("state")["held"])
        other = Page(self.server.port)  # it gets no frames, but it must not stay empty
        self.assertTrue(other.hear("state")["held"])
        other.send("hold", on=True)
        time.sleep(0.2)
        other.ws.close()  # it held last
        self.page.watch(15)
        self.assertAlmostEqual(pitch(self.page.watch(30)), 720, delta=1)

    def test_touch_and_repeat(self):
        self.page.send("world", name="drum")
        self.page.hear("state")
        self.assertLess(max(f["level"] for f in self.page.watch(20)), 0.001)
        self.page.send("touch", x=6, y=4, down=True)
        self.page.send("touch", x=6, y=4, down=False)
        self.page.watch(10)
        self.assertGreater(self.page.frames[-1]["level"], 0.05)
        source = (HERE.parent / "src/embeddedandroid/dsp/worlds/drum.c").read_text()
        self.page.run(source.replace("0.6);", "0.5);"))  # starts silent, then the same hit again
        self.assertGreater(max(f["level"] for f in self.page.watch(10)), 0.05)

    def test_one_touch_is_one_hit(self):
        code = "#include <unoq_play.h>\nstatic int hits;\nfloat sound(float t) { hits += finger.hit + piano.hit; return 0; }\n" \
               "float light(float x, float y, float t) { return x < hits; }\n"
        self.page.run(code)
        for n in (1, 2, 3):
            self.page.send("touch", x=6, y=4, down=True)
            self.page.send("touch", x=6, y=4, down=False)
            self.assertEqual(sum(map(bool, self.page.watch(8)[-1]["led"][:13])), n)
        self.page.run(code + "\n")
        self.assertEqual(sum(map(bool, self.page.frames[-1]["led"][:13])), 1)

    def test_scissors(self):
        self.page.run(TONE.replace("return x == 3", "return lamp(x, y)"))
        lamps = "".join(str(int((i * 7) % 3 > 0)) for i in range(104))
        self.page.send("shape", lamps=lamps)
        self.assertEqual(self.page.hear("shape")["lamps"], lamps)
        self.page.watch(5)
        self.assertEqual("".join("1" if v else "0" for v in self.page.watch(1)[0]["led"]), lamps)

    def test_pictures(self):
        self.page.send("world", name="seeds")
        self.page.hear("state")
        frame = self.page.watch(10)[-1]
        self.assertEqual((len(frame["pictures"]), frame["new"]), (9 * 104, 0))
        self.assertEqual(frame["pictures"][:104], frame["led"])
        self.assertGreater(len({frame["pictures"][i * 104:][:104] for i in range(9)}), 7)

    def test_linux_runs_it(self):
        """The same program, the same sound and light, and back again."""
        self.page.run(TONE)
        want = self.page.watch(30)[-1]
        for place in ("linux", "dsp", "linux", "dsp"):
            self.page.send("runner", name=place)
            self.assertEqual(self.page.hear("state")["runner"], place)
            got = self.page.watch(30)[-1]
            self.assertEqual((got["led"], got["new"]), (want["led"], 1))
            self.assertAlmostEqual(max(got["sound"]), max(want["sound"]), delta=3)

    def test_only_the_dsp_can(self):
        """Linux does not know the instructions of the DSP: it goes on there, and the page says why."""
        source = TONE.replace("float light", "#include <hexagon_protos.h>\nfloat light")
        self.page.run(source.replace("#include <hexagon_protos.h>", ""))
        self.page.send("runner", name="linux")
        self.assertEqual(self.page.hear("state")["runner"], "linux")
        self.page.send("run", source=source)
        self.assertIn("only the DSP has", self.page.hear("mistake")["text"])
        self.page.send("runner", name="nowhere")
        self.page.watch(5)

    def test_load(self):
        """Once a second: how busy the cores are, and how long the program needs."""
        self.page.run("#include <unoq_play.h>\nfloat light(float x, float y, float t) { uint32_t from = dsp_micros(); while (play.lamp == 0 && dsp_micros() - from < 5000) ; return 0; }\n")
        self.page.said.clear()
        self.page.hear("load")
        load = self.page.hear("load")
        self.assertTrue(load["runs"])
        self.assertAlmostEqual(load["busy"], 25, delta=1.5)  # 5 of 20 ms
        self.assertTrue(0 < load["mine"] < 50 and load["cpu"] and all(0 <= core <= 100 for core in load["cpu"]), load)
        self.page.send("hold", on=True)
        self.page.hear("load")
        self.page.hear("load")
        self.assertEqual({k: self.page.hear("load")[k] for k in ("runs", "busy")}, {"runs": False, "busy": 0})
        self.page.send("hold", on=False)

    def test_whistle(self):
        """In Song a finger on a bright column takes its tone away."""
        self.page.send("world", name="song")
        self.page.hear("ran")
        self.page.send("knob", name="whistle", value=0.3)

        def light(x, frames):
            return sum(sum(f["led"][x::13]) for f in frames)

        frames = self.page.watch(60)
        columns = [light(x, frames) for x in range(13)]
        loud = max(range(6, 13), key=columns.__getitem__)
        self.assertEqual(loud, 7)
        for x in (loud, loud - 0.4, loud + 0.4):  # anywhere on the lamp
            self.page.send("touch", x=x, y=4, down=True)
            self.page.watch(60)
            self.assertLess(light(loud, self.page.watch(60)), columns[loud] / 2)
        self.page.send("touch", x=loud, y=4, down=False)

    def test_a_song_is_for_one_program(self):
        self.page.send("song", name="hum.wav", samples=4800)
        self.page.ws.send(bytes(9600))
        self.assertEqual(self.page.hear("song")["name"], "hum.wav")
        self.page.send("world", name="drum")
        self.assertIsNone(self.page.hear("song")["name"])

    def test_song(self):
        self.page.run("#include <unoq_play.h>\nfloat sound(float t) { return song.on ? song.now : 0; }\n")
        self.assertEqual(max(self.page.watch(5)[-1]["sound"]), 0)
        samples = struct.pack("<4800h", *(round(9000 * math.sin(2 * math.pi * i / 80)) for i in range(4800)))  # 600 Hz, fits at its end
        self.page.send("song", name="hum.wav", samples=4800)
        for i in range(0, len(samples), 4000):
            self.page.ws.send(samples[i:i + 4000])
        self.assertEqual(self.page.hear("song")["name"], "hum.wav")
        self.page.watch(10)
        frames = self.page.watch(50)
        self.assertAlmostEqual(pitch(frames), 600, delta=0.5)
        sound = [s for f in frames for s in f["sound"]]
        self.assertLess(max(abs(a - b) for a, b in zip(sound, sound[1:])), 800)  # no steps between the pieces
        self.page.send("song", name=None)
        self.assertIsNone(self.page.hear("song")["name"])
        self.page.watch(10)
        self.assertEqual(max(self.page.watch(20)[-1]["sound"]), 0)
        self.page.ws.send(b"x" * 100)  # nobody asked for it
        self.page.watch(5)

    def test_live_voice(self):
        """Sound that comes in while it is played, with pauses as a network makes them."""
        self.page.run("#include <unoq_play.h>\nfloat sound(float t) { return song.on ? song.now : 0; }\n")
        samples = struct.pack("<96000h", *(round(9000 * math.sin(2 * math.pi * i / 80)) for i in range(96000)))  # 600 Hz
        other = Page(self.server.port)
        self.addCleanup(other.ws.close)
        other.send("song", name="microphone", live=True)
        for n in range(0, len(samples), 5760):  # what three frames need, in turns too early and too late
            other.ws.send(samples[n:n + 5760])
            other.watch(2 if n % 11520 else 4)
        said = self.page.hear("song")
        self.assertEqual((said["name"], said["live"]), ("microphone", True))
        frames = self.page.watch(60)
        self.assertAlmostEqual(pitch(frames), 600, delta=0.5)
        sound = [s for f in frames for s in f["sound"]]
        self.assertLess(max(abs(a - b) for a, b in zip(sound, sound[1:])), 800)
        self.page.watch(60)
        self.assertEqual(max(self.page.watch(20)[-1]["sound"]), 0, "nobody speaks")
        other.ws.socket.close()  # its microphone goes with it
        self.assertIsNone(self.page.hear("song")["name"])
        self.assertGreater(len(self.page.watch(20)), 0)

    def test_a_microphone_is_for_one_program(self):
        """A visitor may change the program. The next one must not play to everybody what the microphone hears."""
        voice, (mic, visitor) = bytes(5760), (Page(self.server.port), Page(self.server.port))
        self.addCleanup(mic.ws.close)
        self.addCleanup(visitor.ws.close)
        for heard in (True, False):
            mic.send("song", name="microphone", live=True)
            mic.watch(5)
            if heard:
                mic.ws.send(voice)
                self.assertTrue(self.page.hear("song")["live"])
            visitor.send("world", name="song")
            self.assertIsNone(self.page.hear("song")["name"])
            mic.ws.send(voice)  # it was on its way
            self.page.watch(20)
            self.assertNotIn("song", [m["type"] for m in self.page.said])

    COUNTS = "#include <unoq_play.h>\nstatic int hits[{size}];\nKEEP(hits);\n" \
             "float light(float x, float y, float t) {{ if (!play.lamp) hits[0] += finger.hit && finger.down; return x < hits[0] {more}; }}\n"

    def lamps_on(self):
        return sum(v > 0 for v in self.page.watch(10)[-1]["led"][:13])

    def test_what_a_program_keeps(self):
        page = self.page
        page.run(self.COUNTS.format(size=1, more=""))
        self.assertEqual(self.lamps_on(), 0)
        for n in range(3):
            page.send("touch", x=1, y=1, down=True)
            page.watch(5)
            page.send("touch", x=1, y=1, down=False)
        self.assertEqual(self.lamps_on(), 3)
        page.run(self.COUNTS.format(size=1, more="+ 2"))
        self.assertEqual(self.lamps_on(), 5, "new code")
        page.run(self.COUNTS.format(size=1, more="+ 4"))
        self.assertEqual(self.lamps_on(), 7, "a number that moves")
        page.send("world", name="flame")
        self.assertEqual(page.hear("state")["world"], "flame")
        page.send("world", name="seeds")
        page.run(self.COUNTS.format(size=1, more="+ 0"))
        self.assertEqual(self.lamps_on(), 3, "a different program was here")
        page.send("run", source=self.COUNTS.format(size=1, more="+ *(volatile int *)4"))
        self.assertEqual(page.hear("mistake")["kind"], "code")
        page.hear("ran")
        page.watch(15)
        self.assertEqual(self.lamps_on(), 3, "after a crash")
        page.send("keep", name="counts", source=self.COUNTS.format(size=1, more="+ 0"))
        self.assertEqual(page.hear("state")["world"], "counts")
        page.run(self.COUNTS.format(size=1, more="+ 1"))
        self.assertEqual(self.lamps_on(), 4, "it has a name now")
        if not AT:
            Path(self.server.dir.name, "dsp/counts.c").unlink()
        page.run(self.COUNTS.format(size=2, more=""))
        self.assertEqual(self.lamps_on(), 0, "another size: it starts from nothing")
        page.send("run", source=self.COUNTS.format(size=9000, more=""))
        self.assertIn("32000 bytes", page.hear("mistake")["text"])

    SHAPES = {"A": [(6, y) for y in range(8)], "B": [(x, 3) for x in range(2, 11)], "C": [(x, y) for x in (3, 9) for y in range(1, 7)]}

    def draw(self, points, x=0, y=0):
        for px, py in points:
            px, py = min(max(px + x, 0), 12), min(max(py + y, 0), 7)
            self.page.send("touch", x=px, y=py, down=True)
            for _ in range(50):  # frames may come in bunches: a lamp counts when it is lit, or the drawing gets too short
                if self.page.watch(1)[-1]["led"][13 * py + px] == 7:
                    break
        self.page.send("touch", x=points[-1][0] + x, y=min(max(points[-1][1] + y, 0), 7), down=False)

    def teach(self, letter):
        self.page.send("knob", name="teach", value=" ABC".index(letter), press=True)
        self.page.watch(10)

    def answer(self):
        """The letter with the most votes, when it has answered and the next touch starts a new drawing"""
        self.page.watch(85)
        votes = self.page.watch(5)[-1]["watched"][:3]
        return "ABC"[votes.index(max(votes))] if max(votes) > 0.5 else None

    def test_learns_drawings(self):
        self.page.send("world", name="learn")
        self.page.hear("state")
        self.page.send("knob", name="teach", value=4, press=True)  # forget what an earlier run has taught it
        self.page.watch(10)
        for letter, points in self.SHAPES.items():
            self.draw(points)
            self.teach(letter)
        self.page.watch(50)
        for letter in "CABACB":
            self.draw(self.SHAPES[letter], x=letter == "A", y=letter == "B")
            self.assertEqual(self.answer(), letter)
        self.assertLess(abs(self.page.watch(5)[-1]["watched"][3]), 0.1, "it does what it was shown")
        self.page.run((WORLDS / "learn.c").read_text().replace("//]", "\n//]"))
        self.draw(self.SHAPES["B"])
        self.assertEqual(self.answer(), "B", "with new code")
        self.assertEqual([sum(v > 0 for v in self.page.watch(1)[-1]["pictures"][312 + 13 * k:325 + 13 * k]) for k in range(3)], [1, 1, 1])

    def test_a_button_is_never_stuck(self):
        """The page that pressed it is closed at once. The board lets go."""
        self.page.run("#include <unoq_play.h>\nKNOB(push, 1, 0, 9);\nfloat light(float x, float y, float t) { return x < push; }\n")
        other = Page(self.server.port)
        other.send("knob", name="push", value=5, press=True)
        other.ws.close()
        lamps = [sum(v > 0 for v in f["led"][:13]) for f in self.page.watch(40)]
        self.assertEqual((max(lamps), lamps[-1]), (5, 1))
        late = Page(self.server.port)
        self.addCleanup(late.ws.close)
        self.assertEqual(late.hear("state")["knobs"]["push"][0], 1)

    def test_learns_words(self):
        """Words of whistles: up, down, and two short ones"""
        def word(hz):
            phase, out = 0.0, []
            for i in range(30000):
                f = hz(i / 30000)
                phase += 2 * math.pi * f / 48000
                out.append(round(8000 * math.sin(phase)) if f else 0)
            return struct.pack("<78000h", *[0] * 24000, *out, *[0] * 24000)

        words = {"A": word(lambda t: 300 + 1500 * t), "B": word(lambda t: 3000 - 2600 * t), "C": word(lambda t: 700 * (t < 0.2 or t > 0.7))}
        self.page.send("world", name="learn")
        self.page.hear("state")
        self.page.send("song", name="microphone", live=True)

        def say(letter):
            start = time.monotonic()
            for n in range(0, 156000, 3840):
                self.page.ws.send(words[letter][n:n + 3840])
                while time.monotonic() < start + n / 96000:
                    self.page.get()

        for letter in "ABC":
            say(letter)
            self.teach(letter)
        for letter in "BCAACB":
            say(letter)
            self.assertEqual(self.answer(), letter)

    def test_keep(self):
        self.page.run(TONE)
        self.page.send("keep", name="My tone!", source=TONE)
        state = self.page.hear("state")
        self.assertEqual((state["world"], "my-tone" in state["worlds"]), ("my-tone", True))
        if not AT:
            self.assertEqual(Path(self.server.dir.name, "dsp/my-tone.c").read_text(), TONE)
        for name in ("drum", "../../x", "", "!!"):
            self.page.send("keep", name=name, source=TONE)
        self.page.hear("mistake")
        self.page.run(TONE + "// mine\n")
        self.page.send("world", name="my-tone")
        self.page.hear("state")
        self.page.send("keep", name="My tone", source=TONE + "// mine\n")  # it is the open one
        self.assertTrue(self.page.hear("state")["original"].endswith("// mine\n"))
        self.page.send("world", name="drum")
        self.page.hear("state")
        self.page.said.clear()
        self.page.send("keep", name="my tone", source=TONE)  # and now it is not
        self.assertIn("another name", self.page.hear("mistake")["text"])
        if AT:
            return
        hand = Path(self.server.dir.name, "dsp/robot.c")
        hand.write_text("// not ours")
        self.page.send("keep", name="Robot!", source=TONE)
        self.page.hear("mistake")
        self.assertEqual(hand.read_text(), "// not ours")
        new = Path(self.server.dir.name, "dsp/new.c")
        self.page.send("keep", name="new", source=TONE + "// \ud83d\n")  # half of an emoji
        self.assertEqual(self.page.hear("state")["world"], "new")
        self.assertEqual(new.read_text(), TONE + "// ?\n")
        new.unlink()  # App Lab can do that too
        other = Page(self.server.port)
        self.assertEqual(other.hear("state")["world"], "new")
        other.ws.close()
        hand.unlink()
        self.assertEqual({p.name for p in Path(self.server.dir.name).rglob("*.c")} - {"x.c"}, {"my-tone.c"})
        self.assertFalse(Path(self.server.dir.name).with_name("x.c").exists())

    @unittest.skipUnless(AT, "only the DSP can stop a program")
    def test_crash_and_endless_loop(self):
        self.page.run(TONE)
        for line, text in (("*(int *)1 = 5;", "seeds.c, line 5"), ("while (1);", "did not return within 1000 ms")):
            self.page.send("run", source=TONE.replace("{ return x", "{\n\t" + line + "\n\treturn x"))
            mistake = self.page.hear("mistake")
            self.assertEqual(mistake["kind"], "code")
            self.assertIn(text, mistake["all"])
            self.page.watch(20)  # the program before is back
            self.assertAlmostEqual(pitch(self.page.watch(30)), 480, delta=1)

    def test_closed_in_the_middle(self):
        """Nobody is left who could lift the finger or let the DSP go."""
        self.page.run("#include <unoq_play.h>\nfloat light(float x, float y, float t) { return x == 0 ? finger.down : y == 0 ? piano.down : 0.5; }\n")
        self.page.send("touch", x=0, y=5, down=True)
        self.page.send("key", key=60, down=True)
        self.assertEqual([self.page.watch(10)[-1]["led"][i] for i in (13, 1)], [7, 7])
        self.page.send("hold", on=True)
        self.page.hear("held")
        self.page.ws.close()
        self.page = Page(self.server.port)
        self.assertEqual([self.page.watch(20)[-1]["led"][i] for i in (13, 1)], [0, 0])

    def test_two_pages(self):
        self.page.run(TONE)
        other = Page(self.server.port)
        self.assertEqual(other.hear("state")["source"], TONE)
        other.send("knob", name="hz", value=700, **{"from": "other"})
        self.assertEqual(self.page.hear("knob")["from"], "other")
        other.ws.socket.close()  # gone without a word
        self.page.watch(30)
        self.assertAlmostEqual(pitch(self.page.watch(30)), 700, delta=1)

    def test_a_page_ends_only_what_it_does(self):
        self.page.run("#include <unoq_play.h>\nfloat light(float x, float y, float t) { return finger.down; }\n")
        other = Page(self.server.port)
        other.send("touch", x=1, y=1, down=True)
        time.sleep(0.2)
        self.page.send("touch", x=2, y=2, down=True)
        self.page.watch(5)
        other.ws.close()
        self.assertEqual(self.page.watch(20)[-1]["led"][0], 7)
        other = Page(self.server.port)
        other.send("hold", on=True)
        self.assertTrue(self.page.hear("held")["on"])
        other.ws.close()
        self.assertFalse(self.page.hear("held")["on"])
        self.page.send("touch", x=2, y=2, down=False)
        self.page.watch(3)

    def test_other_sites(self):
        for origin in ("http://evil.example", "http://127.0.0.1:1", "null"):
            with self.assertRaises(ConnectionClosed) as e:
                Page(self.server.port, origin=origin).get()
            self.assertIn(".local", e.exception.rcvd.reason)

    def test_code_of_the_program_before(self):
        """Another page has chosen a program while this one sent its code."""
        other = Page(self.server.port)
        self.page.run(TONE)
        other.send("world", name="flame")
        flame = next(s for s in iter(lambda: self.page.hear("state"), None) if s["world"] == "flame")["source"]
        self.page.send("run", source=TONE, world="seeds")
        self.page.send("keep", name="lost", source=TONE, world="seeds")
        self.assertIn("a different program", self.page.hear("mistake")["text"])
        now = Page(self.server.port).hear("state")
        self.assertEqual((now["world"], now["source"], "lost" in now["worlds"]), ("flame", flame, False))

    @unittest.skipIf(AT, "needs the files of the app")
    def test_a_file_that_is_gone(self):
        self.page.run(TONE)
        self.page.send("keep", name="gone soon", source=TONE)
        self.page.hear("state")
        self.page.send("world", name="drum")
        self.page.hear("state")
        Path(self.server.dir.name, "dsp/gone-soon.c").unlink()
        self.page.send("world", name="gone-soon")
        self.assertEqual(self.page.hear("mistake")["kind"], "missing")

    def test_a_flood(self):
        """What a page asked for ends soon after it has gone, but its last wish counts."""
        flood = Page(self.server.port)
        for i in range(200):
            flood.send("world", name=("drum", "flame")[i % 2], pad="x" * 50_000)
        flood.ws.close()
        self.page.said.clear()
        end = time.monotonic() + 15
        while time.monotonic() < end:
            self.page.get()
        self.assertLess(sum(m["type"] == "ran" for m in self.page.said), 40)
        self.page.send("world", name="seeds")
        self.page.hear("ran")
        gone = Page(self.server.port)
        gone.send("world", name="flame")
        gone.send("world", name="song")
        gone.ws.close()
        while self.page.hear("state")["world"] != "song":
            pass

    @unittest.skipIf(AT, "needs the files of the app")
    def test_saved_and_gone(self):
        self.addCleanup(Path(self.server.dir.name, "dsp/last-words.c").unlink)
        gone = Page(self.server.port)
        for name in ("drum", "flame", "drum"):
            gone.send("world", name=name)
        gone.send("keep", name="last words", source=TONE)
        gone.send("world", name="song")
        gone.ws.close()
        while self.page.hear("state")["world"] != "song":
            pass
        self.assertEqual(Path(self.server.dir.name, "dsp/last-words.c").read_text(), TONE)

    @unittest.skipIf(AT, "needs the files of the app")
    def test_goes_on_after_a_save(self):
        """The page does not know the new name yet."""
        self.addCleanup(Path(self.server.dir.name, "dsp/goes-on.c").unlink)
        self.page.run(TONE)
        self.page.send("keep", name="goes on", source=TONE, world="seeds")
        self.page.send("run", source=TONE + "// more\n", world="seeds")
        self.page.send("keep", name="goes on", source=TONE + "// more\n", world="seeds")
        state = self.page.hear("state")
        while not state["original"].endswith("// more\n"):
            state = self.page.hear("state")
        self.assertEqual((state["world"], state["source"]), ("goes-on", TONE + "// more\n"))

    def test_two_choose_at_once(self):
        """While a program compiles. Each of them hears that its own was there."""
        busy, other = Page(self.server.port), Page(self.server.port)
        for i in range(6):
            busy.send("world", name="learn")
            while self.page.hear("state")["world"] != "learn":
                pass
            busy.send("run", source=TONE + f"// {time.time()}\n")
            time.sleep(0.03)
            self.page.send("world", name="flame")
            other.send("world", name="seeds")
            seen = set()
            while not seen >= {"flame", "seeds"}:
                seen.add(self.page.hear("state", 5)["world"])

    def test_too_much(self):
        self.page.run(TONE)
        self.page.send("run", source=TONE + "// a line of a table\n" * 4000)
        self.assertIn("longer than 64 KB", self.page.hear("mistake")["text"])
        self.page.ws.send("x" * 200_000)
        with self.assertRaises(ConnectionClosed):
            for _ in range(500):
                self.page.get()
        Page(self.server.port).hear("state")


@unittest.skipUnless(READY and not AT, "needs clang, fastapi, uvicorn and websockets")
class Start(unittest.TestCase):
    """The first minute of an app, each time with a server of its own."""

    def test_a_new_browser(self):
        """It changes and saves code at once, and so does a second one. Nobody has to prove anything. The LEDs show the program."""
        server = Server()
        self.addCleanup(server.close)
        pages = []
        for n in range(2):
            page = Page(server.port)
            pages.append(page)  # the first one stays open
            page.watch(5)
            page.said.clear()
            source = TONE + f"// {n}\n"
            self.assertEqual(page.run(source)["source"], source)
            page.send("keep", name=f"mine {n}", source=source)
            while page.hear("state")["world"] != f"mine-{n}":
                pass
            self.assertEqual(Path(server.dir.name, f"dsp/mine-{n}.c").read_text(), source)
        page.run("#include <unoq_play.h>\nfloat light(float x, float y, float t) { return x == 4; }\n")
        self.assertEqual([i % 13 for i, v in enumerate(server.matrix.read_bytes()) if v], [4] * 8)

    def test_nobody_is_there(self):
        """The sound of the board stops after the last page, not before, and waits. The switch lets it go on."""
        server = Server(SPEAKER="1")
        self.addCleanup(server.close)
        one, two = Page(server.port), Page(server.port)
        name = two.hear("hello")["you"]
        one.hear("state")
        one.send("run", source=TONE)
        one.hear("ran")
        one.hear("output")  # it has found the speaker
        one.send("leave")
        two.watch(350)  # 7 seconds
        self.assertFalse(two.hear("state")["held"])
        bye = urllib.request.Request(f"http://127.0.0.1:{server.port}/dsp/bye/{name}", b"", {"Origin": f"http://127.0.0.1:{server.port}"})
        self.assertEqual(urllib.request.urlopen(bye).status, 204)
        two.ws.close(1011)  # and its connection ends without a word
        time.sleep(2)
        three = Page(server.port)  # loaded again
        self.assertFalse(three.hear("state")["held"])
        three.watch(300)
        three.send("leave")
        time.sleep(7)
        four = Page(server.port)
        state = four.hear("state")
        self.assertTrue(state["held"])
        self.assertFalse(state["keep"])
        self.assertEqual(state["source"], TONE)
        four.send("hold", on=False)
        self.assertGreater(max(four.watch(60)[-1]["sound"]), 3000)
        four.send("keep_playing", on=True)
        self.assertTrue(four.hear("keep")["on"])
        four.send("leave")
        time.sleep(7)
        five = Page(server.port)
        state = five.hear("state")
        self.assertEqual((state["held"], state["keep"]), (False, True))

    def test_says_goodbye(self):
        """The page and the console say how to get the sound back, but only if this app has taken it."""
        for sound, agrees, back in (("off", False, True), ("ask", True, True), ("ask", False, False)):
            with self.subTest(sound, agrees=agrees):
                server = Server(ONBOARD_SOUND=sound)
                self.addCleanup(server.close)
                page = Page(server.port)
                hello = page.hear("hello")
                self.assertEqual(hello["name"], NAME)
                self.assertIn(f"This is version {hello['version']} of the DSP brick.", Path(server.log.name).read_text())
                if agrees:
                    page.hear("load")
                    page.send("agree")
                if back:
                    page.watch(5)
                else:
                    page.hear("load")
                server.stop()
                words = page.hear("bye")["text"]
                self.assertEqual(words, f"{NAME} has stopped." + " To bring back the headphone output, restart the board." * back + " To keep playing, click Run in App Lab.")
                self.assertTrue(Path(server.log.name).read_text().rstrip().endswith(words))

    def test_the_service_starts_again(self):
        """Its container may be updated or crash. The program that ran then runs again, nobody has to click."""
        server = Server()
        self.addCleanup(server.close)
        page = Page(server.port)
        page.watch(5)
        page.run("#include <unoq_play.h>\nfloat light(float x, float y, float t)\n{\n\treturn x < 5;\n}\n")
        lit = page.watch(3)[-1]["led"]
        for how in (signal.SIGKILL, signal.SIGTERM):
            self.service(server, how)
            time.sleep(1)
            self.service(server)
            page.said.clear()
            self.assertIn("x < 5", page.hear("ran", 20)["source"])
            self.assertEqual(page.watch(5)[-1]["led"], lit)
            late = Page(server.port)
            self.assertIsNone(late.hear("state")["mistake"])

    def service(self, server, how=None):
        """how: stop the service with this signal. Without: start a new one."""
        if how is None:
            process = subprocess.Popen([sys.executable, HERE / "native_dsp.py", str(server.port + 10000)])
            self.addCleanup(process.wait)
            self.addCleanup(process.terminate)
            return
        for proc in Path("/proc").glob("[0-9]*/cmdline"):
            with contextlib.suppress(OSError):
                if f"native_dsp.py\0{server.port + 10000}\0".encode() in proc.read_bytes():
                    os.kill(int(proc.parent.name), how)

    def test_nothing_is_lost_while_the_service_is_away(self):
        """What somebody writes, chooses or pauses in that moment is what runs afterwards."""
        light = "#include <unoq_play.h>\nfloat light(float x, float y, float t)\n{\n\treturn x < %d;\n}\n"
        server = Server()
        self.addCleanup(server.close)
        page = Page(server.port)
        page.watch(5)
        page.run(light % 5)

        def frames(page, wide):
            end = time.monotonic() + 30
            while sum(map(bool, page.watch(1)[-1]["led"][:13])) != wide:
                self.assertLess(time.monotonic(), end)

        for gone in (0, 3):  # seconds: it is back before anybody notices, or it takes a while
            self.service(server, signal.SIGKILL)
            page.send("run", source=light % (7 + gone))
            time.sleep(gone)
            self.service(server)
            frames(page, 7 + gone)
        page.send("hold", on=True)
        page.hear("held")
        self.service(server, signal.SIGKILL)
        time.sleep(1)
        self.service(server)
        page.send("hold", on=False)
        frames(page, 10)
        self.service(server, signal.SIGKILL)
        page.send("world", name="flame")
        time.sleep(2)
        self.service(server)
        end = time.monotonic() + 30
        while (state := Page(server.port).hear("state"))["mistake"] or not state["source"].startswith("// Flame"):
            self.assertLess(time.monotonic(), end)
            time.sleep(0.5)

    def test_a_mistake_while_the_service_is_away(self):
        """The last program that worked is back, and an open page knows the knobs of the one that runs."""
        server = Server()
        self.addCleanup(server.close)
        page = Page(server.port)
        page.watch(5)
        page.run(TONE)
        for held in (False, True):
            if held:
                page.send("hold", on=True)
                page.hear("held")
            self.service(server, signal.SIGKILL)
            time.sleep(1)
            self.service(server)
            time.sleep(1.5 if held else 0)
            page.said.clear()
            page.send("run", source=TONE.replace(";", "", 1))
            self.assertEqual(page.hear("mistake", 20)["kind"], "compile" if held else mock.ANY)
            page.send("hold", on=False)
            page.watch(20)
            self.assertEqual([i for i, on in enumerate(page.watch(1)[-1]["led"][:13]) if on], [3])
        self.service(server, signal.SIGKILL)
        time.sleep(1)
        page.send("world", name="flame")
        time.sleep(2)
        page.said.clear()
        self.service(server)
        page.hear("ran", 20)
        self.assertNotIn("hz", page.hear("state")["knobs"])

    def test_stop_while_the_service_is_away(self):
        server = Server()
        self.addCleanup(server.close)
        Page(server.port).watch(5)
        self.service(server, signal.SIGKILL)
        time.sleep(1.5)
        began = time.monotonic()
        server.stop()
        self.assertLess(time.monotonic() - began, 6)

    def test_may_it_have_the_dsp(self):
        """On a board that has just started the DSP plays its sound. The page asks, once until the next start of the board."""
        server = Server(ONBOARD_SOUND="ask")
        self.addCleanup(server.close)
        page = Page(server.port)
        mistake = page.hear("state")["mistake"] or page.hear("mistake")
        self.assertEqual(mistake["kind"], "ask")
        self.assertIn("Open the page of this App", Path(server.log.name).read_text())
        page.hear("load")
        self.assertFalse(page.hear("load")["runs"])  # nothing runs before somebody has agreed
        self.assertEqual(page.frames, [])
        page.send("agree")
        page.hear("ran")
        late = Page(server.port)
        self.assertIsNone(late.hear("state")["mistake"])

    def test_the_service_is_gone_at_the_yes(self):
        """The start cannot go on then. The pages must not say for ever that it does, and the question comes again."""
        server = Server(ONBOARD_SOUND="ask")
        self.addCleanup(server.close)
        page = Page(server.port)
        page.hear("load")
        self.service(server, signal.SIGKILL)
        page.send("agree")
        steps = [page.hear("begins")["step"]]
        while steps[-1] is not None:
            steps.append(page.hear("begins")["step"])
        self.assertEqual(steps[0], "dsp")
        self.assertIsNone(Page(server.port).hear("state")["begins"])
        self.service(server)
        end = time.monotonic() + 40
        while time.monotonic() < end:
            state = Page(server.port).hear("state")
            if not state["begins"] and state["mistake"] and state["mistake"]["kind"] == "ask":
                page = Page(server.port)
                page.hear("state")
                page.send("agree")
            if not state["mistake"] and state["knobs"] and not state["begins"]:
                break
            time.sleep(1)
        self.assertEqual((state["mistake"], state["begins"]), (None, None))

    def test_the_page_was_first(self):
        """It is open before the first program runs, and learns about its knobs."""
        server = Server()
        self.addCleanup(server.close)
        page = Page(server.port)
        said = page.hear("state")
        while not said["knobs"]:
            said = page.hear("state")
        self.assertIn("tight", said["knobs"])

    def test_first_program_does_not_compile(self):
        """The page opens, says why, and can repair it."""
        server = Server(("dsp/mine.c", TONE.replace("* 0.5;", "* 0.5")), LOAD_SECONDS="1")
        self.addCleanup(server.close)
        page = Page(server.port)
        state = page.hear("state")
        self.assertEqual((state["world"], (state["mistake"] or page.hear("mistake"))["line"]), ("mine", 3))
        self.assertIsNone(page.run(TONE)["mistake"])
        page.send("hold", on=True)
        page.hear("held")
        page.send("busy", on=True)
        self.assertTrue(page.hear("busy")["on"])
        self.assertFalse(page.hear("busy")["on"])  # ends by itself, also without frames



@unittest.skipIf(AT or not READY, "no app here")
class Output(unittest.TestCase):
    """Where the board plays by itself. Neither a monitor nor a speaker is needed."""

    CODE = """
import sys, threading, types
from unittest import mock
sys.argv = ["page_server.py"]
sys.path[:0] = [%r, %r]
import page_server
page_server.stubs()
from embeddedandroid.dsp import play
def app(speakers, monitor):
    p, asked, told = play.Play.__new__(play.Play), [], []
    p._speaker = p._output = p._loud = None
    p._chosen, p._choosing = False, threading.Lock()
    p._closed = mock.Mock()
    p._values = types.SimpleNamespace(ask=lambda op, **k: asked.append(k["loud"]) or ({}, b""))
    p._tell = told.append
    play.speaker.outputs, play.display.takes_sound = lambda: speakers, lambda: monitor
    play.speaker.Speaker = mock.Mock()
    return p, asked, told
usb = [("usb", "USB speaker")]
for speakers, monitor, name, loud, dsp in (usb, True, "usb", 0.3, 0), (usb, None, "usb", 0.3, 0), ([], True, "display", 1, 1), ([], False, None, None, None):
    p, asked, told = app(speakers, monitor)
    p._first_output()
    assert (p._output, p._loud) == (name, loud), (speakers, monitor, p._output, p._loud)
    assert asked == ([] if dsp is None else [dsp]), asked
    assert told == ([{"type": "output", "name": name, "loud": loud}] if name else []), told
p, asked, told = app(usb, True)
p.output(None)  # somebody was faster
p._first_output()
assert p._output is None and not play.speaker.Speaker.called
p.output("usb", 0.8)
speaker = p._speaker
p.output(None)
assert speaker.close.called and p._speaker is None
p.output("display")
del told[:]
try:
    p.output("gone")
except play.DSPError:
    pass
assert (p._output, told) == (None, [{"type": "output", "name": None}]), told  # the page must not show the old one
print("fine")
"""

    def test_by_itself(self):
        done = subprocess.run([sys.executable, "-c", self.CODE % (str(HERE), str(HERE.parent / "src"))], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.stdout.split()[-1:], ["fine"], done.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
