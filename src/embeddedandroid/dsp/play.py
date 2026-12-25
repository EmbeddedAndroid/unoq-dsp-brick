# SPDX-License-Identifier: Apache-2.0
"""The page of the DSP: touch the lights, hear them, and change the code that makes them while it runs."""

import asyncio
import collections
import ipaddress
import itertools
import json
import multiprocessing
import os
import re
import secrets
import struct
import subprocess
import threading
import time
from pathlib import Path

from arduino.app_utils import brick
from fastapi import Request, Response, WebSocket, WebSocketDisconnect

from . import APP, BROKEN, DSPError, Live, display, speaker, _farewell, _name, logger
from .listeners import Listeners
from .load import Load

HERE = Path(__file__).parent
FPS, SOUND = 50, 968
SIZE = SOUND + 4 * 1920 + 9 * 104  # struct play_frame in unoq_play.h, with the pictures of many()
HEAD = struct.Struct("<IIHBBIfi104s")  # its start
MAGIC = 0x31594C50
SOURCE_MAX = 64 * 1024
COMPILES = ("run", "world", "keep", "runner")  # what a page may ask for that takes long
KNOBS_MAX = 16  # in the firmware
TEST_KEY = 127  # in unoq_play.c
QUIET = 63  # there too: the sound goes down
LOAD_SECONDS = 20
RATE, SONG_SECONDS = 48000, 300
PIECE = RATE // FPS * 2 + 4  # bytes of a song for one frame
LIVE_START, LIVE_MOST = 4 * PIECE, 12 * PIECE  # so much sound waits before it starts, and then at most
KEEP, KEEPS = b"KEP1", re.compile(r"\bKEEP\s*\(")  # PLAY_KEEP in unoq_play.h
LED_PERIOD = 1 / 30
# A number that can move is group 1. The rest is there to be left alone.
NUMBER = re.compile("|".join((
    r"\bwatch\s*\(" + r"(?:[^()]|\(" * 4 + "[^()]*" + r"\))*" * 4,  # the page shows its text
    r'"(?:\\.|[^"\\\n])*"', r"'(?:\\.|[^'\\\n])*'", r"//[^\n]*", r"/\*.*?\*/", r"^[ \t]*#[^\n]*", r"[A-Za-z_]\w*",
    r"((?!0\d)\d{1,7}(?![\w.])|(?:(?!0\d)\d{1,7}\.\d*|\.\d+)(?=f?(?![\w.])))f?",
    r"\.?\d(?:[eEpP][+-]|[\w.])*",  # 1e-3, 0x10, 010
)), re.S | re.M)


def _version():
    """Of the brick, with the name of the build if it has one."""
    build = HERE / "build"
    number = re.search(r"^version: (\S+)", (HERE / "brick_config.yaml").read_text(), re.M)[1]
    return f"{number}, {build.read_text().strip()}" if build.exists() else number


def _numbers(source):
    """The program without its numbers, and the numbers."""
    numbers = [m[1] for m in NUMBER.finditer(source) if m[1]]
    return NUMBER.sub(lambda m: "\0" if m[1] else m[0], source), numbers


def _with_knobs(source, which):
    """These numbers of the program as knobs. All lines keep their number."""
    knobs, count = [], itertools.count()

    def knob(m):
        if not m[1] or (n := next(count)) not in which:
            return m[0]
        knobs.append(f"DSP_PARAM(play_number_{n}, {m[1]}, -1e9, 1e9);\n")
        return f"play_number_{n}" if "." in m[1] else f"((int)play_number_{n})"

    code = NUMBER.sub(knob, source)
    return f"#include <unoq_dsp.h>\n{''.join(knobs)}#line 1\n{code}"


def _within(value, low, high):
    value = float(value)
    if value != value:
        raise ValueError("not a number")
    return min(max(value, low), high)


def _text(source):
    """A browser can send half of an emoji. No file and no compiler takes that."""
    data = str(source).encode(errors="replace")
    if len(data) > SOURCE_MAX:
        raise DSPError("The program is longer than 64 KB.")
    return data.decode()


def _linux_beat(result, seconds):
    """The beat of frame(), kept by a normal Linux program and measured in the same way: from one beat to the next."""
    due = last = time.monotonic()
    while True:
        due += seconds
        if due < last:  # a whole beat is lost
            due = last + seconds
        time.sleep(max(0, due - time.monotonic()))
        now = time.monotonic()
        with result.get_lock():
            result.value = max(result.value, abs(now - last - seconds) * 1e6)
        last = now


class _Client:
    """One open page."""

    def __init__(self, phone):
        self.name, self.goodbye = secrets.token_hex(8), False
        self.phone = phone  # it has to say again and again that it is there
        self.loop, self.wake = asyncio.get_running_loop(), asyncio.Event()
        self.said, self.frame = collections.deque(maxlen=100), 0
        self.song, self.samples = None, 0  # what it sends now: (name, bytes so far), and how many there will be
        self.live = None  # the name of its microphone
        self.pairs = False  # wants two frames at a time
        self.renamed = None  # (old, new) name of the program that it has saved


@brick
class Play(Live):
    """Runs a program with light() and sound() on the DSP and opens a page to play with it.

        from arduino.app_utils import App
        from embeddedandroid.dsp import Play

        Play()
        App.run()

    Args:
        file (str): a .c file of the app, like "dsp/mine.c". Without it the page starts with the drum.
        draw (callable): gets the 104 brightness values, 0 to 7, for the LED matrix, 30 times a second.
            Without it they go to the function "draw" of the sketch.
        program (str): the program that comes with the brick and runs first, if there is no file.
        **params: start values of knobs.
    """

    def __init__(self, file=None, draw=None, program="drum", **params):
        self._files = {p.stem: p for d in (HERE / "worlds", APP / "dsp") for p in sorted(d.glob("*.c"))}
        first = Path(file).stem if file else program
        if file:
            self._files[first] = APP / file
            if not self._files[first].is_file():
                raise DSPError(f"The file {file} does not exist.")
        self._clients, self._sent, self._serial = set(), collections.deque(maxlen=FPS // 2), 0
        self._block, self._knobs, self._mistake, self._world = None, {}, None, first
        self._finger = self._piano = self._shape = self._beat = 0
        self._touches, self._keys = (itertools.cycle(range(1, 64)) for _ in range(2))  # a new number is a new touch, 0 is none
        self._hands = {}  # the page that touches, plays or holds now
        self._pace = 1.0
        self._since = -1  # the block where the music began. -1: it begins now
        self._song, self._at, self._driven, self._due = None, 0, None, 0.0  # (name, samples), next sample, the load that gets it
        self._live, self._flows = bytearray(), False  # sound that comes in now, and whether enough of it is here
        self._kept, self._home = {}, first  # what the programs keep, and which of them is on the DSP
        self._moved = {}  # the number of the program that is a knob on the DSP: {which: has it a point}
        self._ears = threading.Lock()
        self._helpers = []
        self._waited = False  # the next frame comes after a pause
        self._sound_off = False  # this app has taken the sound of the board
        self._sounds = False  # the last frame had sound in it
        self._app = secrets.token_hex(4)  # another one after each start of the app
        self._linux = multiprocessing.Value("d", 0)
        self._runner = "dsp"  # who runs the program, or "linux"
        self._spent = collections.deque(maxlen=3 * FPS)  # the time that each of the last frames took, in us
        self._draw, self._new_picture, self._picture = draw or self._bridge(), threading.Event(), b""
        self._wanted = self._saved = self._read(first)
        logger.info(f"This is version {_version()} of the DSP brick.")
        self.listeners = Listeners(self._plays, self._rest, APP, self._tell)
        self.listeners.here(self, phone=True)  # the first page may take a while
        self._ui = self._server()
        self._ui.app.add_api_websocket_route("/dsp", self._page)
        self._ui.app.add_api_route("/dsp/bye/{name}", self._bye, methods=["POST"])
        self._speaker, self._output, self._choosing = None, None, threading.Lock()  # a speaker of Linux, and where the board plays the sound
        self._begun = None  # what the board does between "yes" and the first program
        self._loud, self._chosen, self._first = None, False, True  # how loud, whether anybody has said where, and whether to choose alone
        self._bridge_says = display.open_once()
        super().__init__(self._files[first], FPS, SIZE, self._frame, params)
        multiprocessing.Process(target=_linux_beat, args=(self._linux, 1 / FPS), daemon=True).start()
        threading.Thread(target=self._matrix, daemon=True, name="LED matrix").start()
        threading.Thread(target=self._watch_load, daemon=True, name="load").start()
        threading.Thread(target=self._here, daemon=True, name="here").start()

    def stop(self):
        """Called by the App framework, before the web server stops."""
        self.busy(False)
        self.listeners.close()
        try:
            self._sound_off = self._values.ask("usage", patience=0.5)[0]["sound_off"]
        except DSPError:  # the service stops too, and was faster
            pass
        with self._choosing:
            self._chosen = True
            if self._speaker:
                self._speaker.close()
            self._speaker = None
        words = _farewell(self._sound_off) + " To keep playing, click Run in App Lab."
        self._tell({"type": "bye", "text": words})
        end = time.monotonic() + 0.5
        while any(client.said for client in list(self._clients)) and time.monotonic() < end:
            time.sleep(0.02)
        self.close()
        logger.info(words)

    # What an app can do. The page does the same.

    def touch(self, x, y, down=True):
        """Touch the lights at column x (0 to 12) and row y (0 to 7)."""
        x, y = round(min(max(float(x), 0), 12) * 16), round(min(max(float(y), 0), 7) * 16)
        count = next(self._touches) if down and not self._finger & 1 else self._finger >> 16
        # One number, so that the DSP never sees half of it. 22 bits fit into a float.
        self._finger = count << 16 | x << 8 | y << 1 | bool(down)
        self._put(play_finger_at=self._finger)

    def key(self, number, down=True):
        """Press or release a key of the piano. 60 is the middle C."""
        count = next(self._keys) if down else self._piano >> 8
        self._piano = count << 8 | min(max(int(number), 0), 127) << 1 | bool(down)
        self._put(play_piano_at=self._piano)

    def test_sound(self):
        """A soft tone of two seconds where the sound plays now."""
        if "play_piano_at" not in self._knobs:
            raise DSPError("This program cannot play the test sound. Select another one first.")
        self.key(TEST_KEY)

    def press(self, **values):
        """Use knobs as buttons: the values are there for a tenth of a second."""
        with self._setting:
            before = {k: self._params.get(k, self._knobs[k][0]) for k in values if k in self._knobs}
            self._values.ask("set", params={k: values[k] for k in before})
        threading.Timer(0.1, self._let_go, kwargs=before).start()

    def _let_go(self, **values):
        try:
            self._put(**values)
        except DSPError as e:  # the program is gone, and its knobs with it
            logger.debug(str(e))

    def set(self, **knobs):
        """Turn knobs of the program: play.set(tight=0.1). The pages show it."""
        super().set(**knobs)
        for name in knobs:
            self._tell_knob(name)

    def _tell_knob(self, name, sender=None):
        if name in self._knobs and not name.startswith("play_"):
            self._tell({"type": "knob", "name": name, "value": _within(self._params[name], *self._knobs[name][1:]), "from": sender})

    def shape(self, leds, _from=None):
        """Which LEDs take part: 104 values, row by row. 0 cuts an LED out."""
        self._shape = sum(1 << i for i, on in enumerate(leds[:104]) if not on)  # 1 is cut, so that 0 is the whole skin
        self._put(**self._cuts())
        self._tell({"type": "shape", "lamps": self._lamps(), "from": _from})

    def _lamps(self):
        return "".join("01"[not self._shape >> i & 1] for i in range(104))

    def _cuts(self):
        cuts = {f"play_cut_{i}": self._shape >> 22 * i & 0x3FFFFF for i in range(5)}
        cuts["play_cut_4"] |= self._beat << 16  # 16 lamps are in this one
        return cuts

    def _here(self):
        """Tells the DSP each second that there is still somebody who can stop the sound. Without that it goes down after 5 seconds."""
        while not self._closed.wait(1):
            if self._beat != QUIET:
                self._beats(self._beat % (QUIET - 1) + 1)

    def _beats(self, number):
        self._beat = number
        try:
            self._put(play_cut_4=self._cuts()["play_cut_4"])
        except DSPError:  # the others say what is wrong
            pass

    def _plays(self):
        """The board itself makes sound now. What a page plays ends with the page."""
        return self._output is not None and self._loud and self._sounds and not self._held

    def _rest(self):
        """No page is open any more: down softly, and a pause."""
        self._beats(QUIET)
        time.sleep(0.1)
        try:
            self.hold()
        finally:
            self._beats(1)

    def pace(self, part, _from=None):
        """Slow motion for sound and light: 1 is real time, 0.01 is a hundred times slower."""
        self._pace = _within(part, 0.001, 1)
        self._put(play_pace=self._pace)
        self._tell({"type": "pace", "value": self._pace, "from": _from})

    def song(self, name, samples=None):
        """Send this through the program: 16 bit samples, 48000 a second, one channel. It repeats. None ends it."""
        data = b"" if samples is None else memoryview(samples).tobytes()
        self._at, self._song = 0, (str(name)[:80], data[:len(data) & ~1]) if len(data) > 1 else None
        with self._ears:
            self._live.clear()
        self._tell({"type": "song", "name": self._song and self._song[0]})

    def hear(self, samples, name="live"):
        """Send sound through the program while it comes in, from a microphone for example: the next samples, like those of song()."""
        data = memoryview(samples).tobytes()
        with self._ears:
            self._live += data[:len(data) & ~1]
            del self._live[:max(0, len(self._live) - LIVE_MOST)]
        if not self._song or self._song[1] is not None:
            self._song = (str(name)[:80], None)
            self._tell({"type": "song", "name": self._song[0], "live": True})

    def play(self, name):
        """Change to another program."""
        source = self._read(name)
        microphones = [client for client in list(self._clients) if client.live]
        for client in microphones:  # opened for the program until now. The next one could play it to everybody
            client.live = None
        if microphones or self._song:
            self.song(None)
        with self._lock:
            self._world, self._path, self._saved = name, self._files[name], source
            self._params, self._moved = {}, {}
            self._finger = self._piano = self._shape = 0
            self._pace, self._since = 1.0, -1
            self._change(source)

    def run(self, source, _world=None):
        """Compile and run source in place of the program that runs now. If it is wrong that one goes on."""
        with self._lock:
            if _world in (None, self._world):  # else another page has chosen another program meanwhile
                self._change(source)

    def _change(self, source):
        """Under the lock, with the news for the pages: who chooses a program at the same time comes before or after it."""
        self._wanted = source
        if self._follows(source):
            return
        self._load(source)
        self._load_good(source)
        self._tell(self._state())

    def _follows(self, source):
        """If only one number is new it is somebody who moves it: it becomes a knob, and the DSP follows without a new compilation."""
        if self._loaded is None or self._held or re.search(r"\bsetup\s*\(", source):  # setup() would not run again
            self._moved = {}
            return False
        (shape, new), (old_shape, old) = _numbers(source), _numbers(self._loaded)
        changed = {i: "." in a for i, (a, b) in enumerate(zip(new, old)) if a != b}
        if shape == old_shape and changed and changed.items() <= self._moved.items():
            self._control.ask("set", params={f"play_number_{i}": float(new[i]) for i in changed})
            self._loaded, self._mistake = source, None
            self._tell({"type": "ran", "source": source, "ms": 0, "warnings": []})
            return True
        room = sum(not k.startswith("play_number") for k in self._knobs) < KNOBS_MAX
        self._moved = changed if shape == old_shape and len(changed) == 1 and room else {}
        return False

    def _start(self, source):
        """Compile and load. _runs() sends the values, when it is known which ones the program has."""
        def load(code):
            if self._loaded and KEEPS.search(self._loaded):
                self._control.ask("compile", code.encode(), name=self._path.name, on=self._runner)  # with a mistake the old program plays on
                self._fetch_kept()
            return self._control.ask("load", code.encode(), name=self._path.name, on=self._runner)[0]

        if not source.strip():
            raise DSPError("This program is empty. Write or paste some code.", kind="compile")
        if self._moved:
            try:
                return load(_with_knobs(source, self._moved))
            except DSPError as e:
                if e.kind != "compile":
                    raise
                self._moved = {}  # C wants a constant there
        return load(source)

    def _fetch_kept(self):
        """What the program has in its KEEP(). The DSP answers only while no frames run."""
        try:
            self._control.ask("stop")
            self._kept[self._home] = self._control.ask("call", KEEP)[1]
        except DSPError as e:  # what it had at the last change has to do
            logger.debug(str(e))

    def keep(self, name, source, _world=None):
        """Save source as dsp/NAME.c in the app, where App Lab shows it. It joins the programs of the page."""
        def short(text):
            return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:40]

        with self._lock:
            if _world not in (None, self._world):
                raise DSPError("Another page has switched to a different program. Open yours again, then save it.")
            name, path = short(name), self._path
            if path.parent == HERE / "worlds" or name != short(path.stem):  # not the program that is open
                path = APP / "dsp" / f"{name}.c"
                if not name or name in map(short, self._files) or path.exists():
                    raise DSPError("Choose another name. Use letters and digits, and avoid the names of existing programs.")
            new = path.with_suffix(".new")
            try:
                path.parent.mkdir(exist_ok=True)
                new.write_text(source)
                new.replace(path)
            except OSError as e:
                raise DSPError(f"Cannot write {path.name} into the app: {e.strerror}.") from None
            self._world, self._path, self._saved = path.stem, path, source
            self._home = path.stem  # what runs now belongs to the new file
            self._files[path.stem] = path
        self._tell(self._state())

    def busy(self, on=True):
        """Keep all cores of Linux busy, for 20 seconds."""
        if on and not self._helpers:
            self._helpers = [subprocess.Popen(["timeout", f"{LOAD_SECONDS}", "sh", "-c", "while :; do :; done"]) for _ in range(8)]
            threading.Thread(target=self._busy_ends, daemon=True, name="end of the load").start()
            self._tell({"type": "busy", "on": True})
        elif not on:
            for helper in self._helpers:
                helper.terminate()

    def _busy_ends(self):
        for helper in self._helpers:
            helper.wait()
        self._helpers = []
        self._tell({"type": "busy", "on": False})

    def run_on(self, runner):
        """Let "linux" run the program in place of the "dsp", to see the difference, or bring it back."""
        with self._lock:
            old, loads = self._runner, self._loads
            if runner not in ("dsp", "linux") or runner == old:
                return
            self._runner, self._since = runner, -1
            self._load(self._wanted)
            if self._loads == loads:  # Linux cannot run every program. The DSP goes on with it
                self._runner = old
            else:
                self._load_good(self._wanted)
        self._tell(self._state())

    def _watch_load(self):
        """Tells the pages once a second how busy everything is. Without a page it does nothing."""
        load, cpu, screen, at = Load(), None, None, 0
        while not self._closed.wait(1):
            if not self._clients:
                cpu = None
                continue
            seen, now, before = load.look(), time.monotonic(), cpu
            try:  # the service and this app, that is what the page and the lights cost
                usage = self._values.ask("usage")[0]
                cpu, desktop, self._sound_off = time.process_time() + usage["cpu_s"], usage["desktop_s"], usage["sound_off"]
            except DSPError as e:
                logger.debug(str(e))
                continue
            spent = [self._spent.popleft() for _ in range(len(self._spent))]
            def part(seconds):
                return round(100 * max(seconds, 0) / (now - at) / max(len(seen["cpu"]), 1), 1)

            if before is not None:
                self._tell({"type": "load", **seen, "runs": bool(spent), "busy": round(100 * sum(spent) / len(spent) / self._period_us, 1) if spent else 0,
                            "mine": part(cpu - before), "desktop": None if desktop is None or screen is None else part(desktop - screen)})
            at, screen = now, desktop

    # The program

    def _read(self, name):
        try:
            return self._files[name].read_text(errors="replace")
        except (KeyError, OSError):
            raise DSPError(f"There is no program '{name}'.", kind="missing") from None

    def _next(self, n):
        """The next frame. With a song Linux keeps the beat and sends a piece of it each time."""
        song = self._song
        if not song:
            driven, self._driven = self._driven, None
            if driven == self._loads:
                self._waited = True
                self._frames.ask("start", period_us=self._period_us, frame_size=self._size)
            answer, data = super()._next(n)
            return answer, self._ours(data)
        if self._driven != self._loads:
            with self._setting:  # not between a load and its "start"
                self._driven, self._due = self._loads, time.monotonic()
                self._frames.ask("stop")
        self._closed.wait(max(0, self._due - time.monotonic()))
        self._due = max(self._due + 1 / FPS, time.monotonic() - 0.1)
        answer, data = self._frames.ask("call", self._live_piece() if song[1] is None else self._song_piece(song[1]))
        used = int.from_bytes(data[-4:], "little")
        self._at += used
        if song[1] is None and self._flows:
            with self._ears:
                del self._live[:2 * used]
        return {"n": 0, "us": answer["us"], "missed": 0}, self._ours(data[:-4])

    def _song_piece(self, samples):
        at = self._at * 2 % len(samples)
        piece = samples[at:at + PIECE]
        while len(piece) < PIECE:  # it starts again
            piece += samples[:PIECE - len(piece)]
        return piece

    def _live_piece(self):
        """Silence until enough is here: a network brings it in bursts."""
        with self._ears:
            self._flows = len(self._live) >= (PIECE if self._flows else LIVE_START)
            return bytes(self._live[:PIECE]) if self._flows else bytes(PIECE)

    @staticmethod
    def _ours(data):
        if len(data) < SOUND or HEAD.unpack_from(data)[0] != MAGIC:
            raise DSPError("This program defines its own frame(). The page needs light() or sound() from unoq_play.h.", kind="code")
        return data

    def outputs(self):
        """Where the board can play the sound now: [(name for output(), name for people)]."""
        return [("display", "Monitor")] * bool(display.takes_sound()) + speaker.outputs()

    def output(self, name=None, loud=None):
        """Plays the sound on the board: on "display", the monitor at the USB-C port, or on a speaker from outputs(). None: only the pages play it.

        loud is 0 to 1. The sound starts softly each time. On a monitor 1 is a quarter of what it could play, and the start. A speaker starts at 0.3.
        """
        loud = _within(loud, 0, 1) if loud is not None else 1 if name == "display" else 0.3
        with self._choosing:
            self._chosen = True
            self._plays_on(name, loud)

    def _plays_on(self, name, loud):
        old, self._speaker = self._speaker, None
        if old:
            old.close()
        self._output = None
        try:
            self._values.ask("display", loud=loud if name == "display" else 0)
            if name and name != "display":
                if name not in dict(speaker.outputs()):
                    raise DSPError("This speaker is no longer connected.")
                try:
                    self._speaker = speaker.Speaker(name, loud)
                except Exception as e:
                    raise DSPError(f"The speaker cannot play audio: {e}.") from None
        except DSPError:
            self._tell({"type": "output", "name": None})  # the old one is off already
            raise
        self._output, self._loud = name, loud
        self._tell({"type": "output", "name": name, "loud": loud})

    def hold(self, on=True):
        self._waited = True
        super().hold(on)
        self._driven = None
        self._tell({"type": "held", "on": self._held})

    def _put(self, **values):
        """Set what a program may have or not."""
        try:
            super().set(**{k: v for k, v in values.items() if k in self._knobs})
        except DSPError as e:
            if e.kind != "refused":
                raise

    def _watch(self):  # instead of the file: what the page or the app wants
        with self._lock:
            self._load(self._wanted)
        self._tell(self._state())

    def _come_back(self):
        if super()._come_back():
            self._tell(self._state())  # it may be another program with other knobs

    def _newest(self):
        return self._wanted

    def _failed(self, error):
        if error.kind == "ask":
            logger.info("The DSP is still handling the headphone output of your board. Open the page of this App and allow it to use the DSP.")
        else:
            super()._failed(error)
        text = self._own_words(error).replace(f"More than {KNOBS_MAX} parameters", "This program has more than 8 knobs. Remove one")
        where = re.search(r"line (\d+): (.*)", text)
        self._mistake = {"kind": error.kind, "text": where[2] if where else text.splitlines()[0],
                         "line": int(where[1]) if where else None, "all": text}
        self._tell({"type": "mistake", **self._mistake})

    def _own_words(self, error):
        """What went wrong and what to do, with the numbers that the user wrote."""
        numbers = dict(enumerate(_numbers(self._wanted)[1]))
        text = re.sub(r"\(\(int\)play_number_(\d+)\)|play_number_(\d+)", lambda m: numbers.get(int(m[1] or m[2]), "a number"), str(error))
        return f"{text} {error.hint}" if getattr(error, "hint", None) else text

    def _first_output(self):
        """The board plays by itself on a speaker, or on its monitor if that takes sound."""
        self._closed.wait(1)  # Linux still has to notice that the headphone sound is gone
        name = next((name for name, _ in speaker.outputs()), "display" if display.takes_sound() else None)
        with self._choosing:
            if name and not self._chosen:
                try:
                    self._plays_on(name, 1 if name == "display" else 0.3)
                except DSPError as e:
                    logger.warning(f"No sound on the board: {e}")

    def _runs(self, answer, ms):
        if self._first:
            self._first = False
            threading.Thread(target=self._first_output, daemon=True, name="first output").start()
        old, self._knobs = self._knobs, answer["params"]
        # If a start value was changed in the code, that counts, not where the knob was.
        self._params = {k: _within(v, *self._knobs[k][1:]) for k, v in self._params.items()
                        if k in self._knobs and not (k in old and old[k][0] != self._knobs[k][0])}
        # New code starts from nothing. The same touch again lets the user compare it with the old one.
        self._params |= {k: v for k, v in {"play_finger_at": self._finger, "play_piano_at": self._piano, "play_pace": self._pace, "play_since": self._since, **self._cuts()}.items()
                         if k in self._knobs}
        self._control.ask("set", params=self._params)
        self._sound_off = answer.get("sound_off", False)
        self._home = self._world
        if self._home in self._kept and KEEPS.search(self._loaded):
            self._control.ask("call", self._kept[self._home])
        self._control.ask("start", period_us=self._period_us, frame_size=self._size)
        if self._output == "display":  # a service that has started again is silent
            self._control.ask("display", loud=self._loud)
        if self._loaded == self._wanted:  # and not the one before it
            self._mistake = None
        self._tell({"type": "ran", "source": self._loaded, "ms": round(ms), "warnings": [self._own_words(w) for w in answer["warnings"]]})

    def _frame(self, data):
        _, block, samples, kept, _, _, _, _, led = HEAD.unpack_from(data)
        self._spent.append(self.us)
        self._sounds = samples * kept > 0
        new = block - self._block if self._block is not None and 0 < block - self._block <= kept else kept
        self._block = block
        if self._since < 0:
            self._since = block & 4194303  # an edit goes on at the same place of the tune
        with self._linux.get_lock():
            linux, self._linux.value = self._linux.value, 0
        # Only the sound the pages do not have yet
        late, self._waited = bytes(4) if self._waited else data[20:24], False  # the pause does not count
        body = data[:10] + bytes([new]) + data[11:20] + late + data[24:SOUND] + data[SOUND + 2 * samples * (kept - new):]
        if out := self._speaker:
            out.put(data[SOUND + 2 * samples * (kept - new):SOUND + 2 * samples * kept])
            if out.error:
                with self._choosing:
                    if self._speaker is out:
                        self._speaker = self._output = None
                        self._tell({"type": "output", "name": None, "lost": True})
        self._serial += 1
        self._sent.append((self._serial, struct.pack("<4I", self._serial, self.us, self.missed, round(linux)) + body))
        self._picture = led
        self._new_picture.set()
        for client in list(self._clients):
            self._wake(client)

    def _bridge(self):
        from arduino.app_utils import Bridge

        return lambda picture: Bridge.notify("draw", picture)

    def _matrix(self):
        trouble = ""
        while not self._closed.is_set():
            self._new_picture.wait(1)
            self._new_picture.clear()
            picture = self._picture
            if not picture:
                continue
            try:
                self._draw(picture)
                trouble = ""
            except Exception as e:
                if repr(e) != trouble:
                    logger.warning(f"The LED matrix receives no frames: {e!r}. The page works without it.")
                trouble = repr(e)
                self._closed.wait(2)
            self._closed.wait(LED_PERIOD)

    # The page

    def _server(self):
        from arduino.app_bricks.web_ui import WebUI

        return WebUI(assets_dir_path=str(HERE / "page"))

    def _original(self):
        """The file of the program. If somebody deleted it, what was in it."""
        try:
            self._saved = self._read(self._world)
        except DSPError:
            pass
        return self._saved

    def _state(self):
        knobs = {k: [self._params.get(k, v[0]), *v] for k, v in self._knobs.items() if not k.startswith("play_")}
        return {"type": "state", "worlds": list(self._files), "world": self._world, "source": self._wanted, "knobs": knobs,
                "mistake": self._mistake, "held": self._held, "busy": bool(self._helpers), "original": self._original(), "pace": self._pace,
                "song": self._song and self._song[0], "live": bool(self._song) and self._song[1] is None, "lamps": self._lamps(),
                "keep": self.listeners.keep, "begins": self._begun, "runner": self._runner, "file": os.path.relpath(self._path, APP)}

    def _about(self, client):
        """For the browser of the board itself: can anybody hear it there, and where else is the page?"""
        try:
            hello = self._values.ask("hello")[0]
        except DSPError:  # nothing plays yet
            return
        monitor, outputs = display.takes_sound(), self.outputs()
        with self._choosing:  # or an older state comes after a newer one
            self._tell({"type": "board", "khz": hello["khz"], "outputs": outputs, "output": self._output, "loud": self._loud,
                        "monitor": monitor, "address": self._ui.url if os.environ.get("HOST_IP") else ""}, client)

    def _wake(self, client):
        try:
            client.loop.call_soon_threadsafe(client.wake.set)
        except RuntimeError:  # its loop has ended
            self._clients.discard(client)

    def _tell(self, message, only=None):
        for client in [only] if only else list(self._clients):
            if len(client.said) == client.said.maxlen:  # its line is stuck. It goes on with what is true then
                client.said = collections.deque([self._state()], client.said.maxlen)
            client.said.append(message)
            self._wake(client)

    @staticmethod
    def _same_origin(ws):
        """Another web site that is open in the same browser must not get in here."""
        origin, host = ws.headers.get("origin", ""), ws.headers.get("host", "")
        name = host.rsplit(":", 1)[0].strip("[]")
        try:
            ipaddress.ip_address(name)
        except ValueError:
            if name != "localhost" and "." in name and not name.endswith(".local"):
                return False
        return re.sub(r"^https?://", "", origin) == host

    async def _page(self, ws: WebSocket):
        await ws.accept()
        if not self._same_origin(ws):
            await ws.close(1008, "Open this page with the address of the board, or with its name and .local")
            return
        client = _Client("phone" in ws.query_params)
        client.said.append({"type": "hello", "app": self._app, "name": _name(), "version": _version(), "you": client.name})
        client.frame, waiting = self._serial, asyncio.Queue()
        sender, compiles = asyncio.create_task(self._send(ws, client)), asyncio.create_task(self._compiles(client, waiting))
        try:
            self._clients.add(client)  # first, or it misses what changes meanwhile
            self._here_is(client)
            self._gone(ws.query_params.get("was", ""))  # the same page after a lost connection: its old name counts no more
            self.listeners.gone(self, goodbye=True)  # the start needs no more time
            self._tell(self._state(), client)
            asyncio.get_running_loop().run_in_executor(None, self._about, client)
            while True:
                got = await ws.receive()
                if got["type"] != "websocket.receive":
                    client.goodbye = client.goodbye or got.get("code") in (1000, 1001)  # said by the browser. A lost connection has another number
                    break
                self._here_is(client)
                if got.get("bytes") is not None:
                    self._more_song(client, got["bytes"])
                    continue
                if len(got["text"]) > 2 * SOURCE_MAX + 1024:  # a line end is two characters here
                    break
                try:
                    message = json.loads(got["text"])
                    slow = message["do"] in COMPILES
                    if message["do"] == "leave":  # closed or loaded again
                        client.goodbye = True
                        break
                except (KeyError, TypeError, ValueError) as e:
                    logger.debug(f"bad message from the page: {e!r}")
                    continue
                if slow:
                    if waiting.qsize() < 16:  # nobody taps so fast, only a program does
                        waiting.put_nowait(message)
                else:
                    await asyncio.get_running_loop().run_in_executor(None, self._ask, client, message)
        except (WebSocketDisconnect, RuntimeError, KeyError):
            pass
        finally:
            self._clients.discard(client)
            self.listeners.gone(client.name, client.goodbye)
            sender.cancel()
            wishes = [waiting.get_nowait() for _ in range(waiting.qsize())]
            for wish in wishes:  # of a page that is gone only the last one counts, and what it saves
                if wish["do"] == "keep" or wish is wishes[-1]:
                    waiting.put_nowait(wish)
            waiting.put_nowait(None)
            await asyncio.get_running_loop().run_in_executor(None, self._left, client)
            await compiles

    async def _bye(self, request: Request, name: str):
        """The goodbye once more, as a beacon: Safari throws away what a page that closes puts into its socket."""
        if self._same_origin(request):
            self._gone(name)
        return Response(status_code=204)

    def _gone(self, name):
        for client in list(self._clients):
            if client.name == name:
                client.goodbye = True
        self.listeners.gone(name, True)  # its socket may have ended before

    def _here_is(self, client):
        if not client.goodbye:  # what it has sent before that may still come in
            self.listeners.here(client.name, client.phone)

    async def _compiles(self, client, waiting):
        """One after the other. Touches and knobs do not wait for it."""
        while message := await waiting.get():
            await asyncio.get_running_loop().run_in_executor(None, self._ask, client, message)

    async def _send(self, ws, client):
        """A page that is slow gets fewer frames, not old ones."""
        try:
            while True:
                await client.wake.wait()
                client.wake.clear()
                while client.said:
                    await ws.send_text(json.dumps(client.said.popleft()))
                if self._serial - client.frame > FPS // 2:
                    client.frame = self._serial - 1
                frames = [f for f in list(self._sent) if f[0] > client.frame]
                for serial, frame in frames[:len(frames) & ~1] if client.pairs else frames:
                    client.frame = serial
                    await ws.send_bytes(frame)
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass

    def _ask(self, client, message):
        try:
            do = getattr(self, "_do_" + re.sub(r"\W", "", str(message["do"])), None)
            if do:
                do(client, message)
        except DSPError as e:
            text = self._own_words(e)
            self._tell({"type": "mistake", "kind": e.kind, "text": text, "line": None, "all": text}, client)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as e:
            logger.debug(f"bad message from the page: {e!r}")

    def _left(self, client):
        """A page was closed, perhaps in the middle of something."""
        try:
            if self._hands.get("touch") is client:
                self.touch((self._finger >> 8 & 255) / 16, (self._finger >> 1 & 127) / 16, False)
            if self._hands.get("key") is client:
                self.key(self._piano >> 1 & 127, False)
            if self._hands.get("hold") is client:
                self.hold(False)
            if self._hands.get("voice") is client:
                self.song(None)
        except DSPError as e:
            logger.debug(str(e))

    def _do_touch(self, client, m):
        self._hands["touch"] = client if m["down"] else None  # first: the page before may just be leaving
        self.touch(m["x"], m["y"], m["down"])

    def _do_key(self, client, m):
        self._hands["key"] = client if m["down"] else None
        self.key(m["key"], m["down"])

    def _do_shape(self, _, m):
        self.shape([int(c) for c in m["lamps"]], m.get("from"))

    def _do_pace(self, _, m):
        self.pace(m["value"], m.get("from"))

    def _do_knob(self, _, m):
        name = str(m["name"])
        if name in self._knobs and not name.startswith("play_"):
            value = _within(m["value"], *self._knobs[name][1:])
            if m.get("press"):
                self.press(**{name: value})
                return
            super().set(**{name: value})
            self._tell_knob(name, m.get("from"))

    def _do_song(self, client, m):
        """Starts a song: its bytes follow in binary messages. Without a name it ends. With live they are played as they come in."""
        for other in list(self._clients):
            other.song = None  # one at a time, they are large
            other.live = None
        self._hands["voice"] = client if m.get("live") else None
        if m.get("live"):
            client.live = str(m["name"])
            return
        client.samples = min(max(int(m.get("samples", 0)), 0), SONG_SECONDS * RATE)
        client.song = (str(m["name"]), bytearray()) if m.get("name") and client.samples else None
        if not client.song:
            self.song(None)

    def _more_song(self, client, data):
        if client.live:
            self.hear(data, client.live)
        if client.song:
            client.song[1].extend(data)
            if len(client.song[1]) >= 2 * client.samples:
                self.song(client.song[0], client.song[1][:2 * client.samples])
                client.song = None

    def _do_world(self, client, m):
        client.renamed = None
        self.play(str(m["name"]))

    def _do_keep_playing(self, _, m):
        self.listeners.keep_playing(bool(m["on"]))

    def _do_hold(self, client, m):
        self._hands["hold"] = client if m["on"] else None
        self.hold(bool(m["on"]))

    def _begins(self, step):
        """What the board does after somebody has agreed: "dsp", "compile", None when it is done."""
        self._begun = step
        self._tell({"type": "begins", "step": step})

    def _do_agree(self, _client, _m):
        """Somebody lets the app have the DSP."""
        self._begins("dsp")
        try:
            self._agree()
        finally:  # also when the service does not answer: then the pages say that, and not for ever that it starts
            self._begins(None)
        for client in list(self._clients):
            self._about(client)

    def _agree(self):
        self._bridge_says = display.open_once()
        logger.debug(f"sound of the display: {self._bridge_says}")
        with self._lock:
            try:
                self._control.ask("agree")
            except DSPError as e:
                if not str(e).startswith(BROKEN):
                    raise
                self._cut = True  # the service has started again while the page was asking
                self._connect()
                self._control.ask("agree")
            try:
                self._control.ask("hello")  # it takes the DSP now, and not in the middle of the compilation
            except DSPError as e:
                logger.debug(str(e))  # run() meets it again, and says it
        self._begins("compile")
        self.run(self._wanted)

    def _do_pairs(self, client, _):
        """The browser of the board, that nobody hears: with half as many messages it needs less of the CPU."""
        client.pairs = True

    def _do_output(self, _, m):
        self.output(m["name"] and str(m["name"]), m.get("loud"))

    def _do_sounds(self, client, _):
        """Where can it play now?"""
        self._about(client)

    def _do_test_sound(self, _client, _m):
        self.test_sound()

    def _do_busy(self, _, m):
        self.busy(bool(m["on"]))

    def _do_runner(self, _, m):
        self.run_on(str(m["name"]))

    def _do_run(self, client, m):
        self.run(_text(m["source"]), self._named(client, m))

    def _do_keep(self, client, m):
        self.keep(m["name"], _text(m["source"]), self._named(client, m))
        client.renamed = m.get("world"), self._world

    def _named(self, client, m):
        """The program that a page means. It may not know yet that its own save has given it a new name."""
        world = m.get("world")
        return self._world if (world, self._world) == client.renamed else world
