# SPDX-License-Identifier: Apache-2.0
"""Two decks and a mixer. The DSP does everything that has to be in time (decks.c), this side brings the music."""

import logging
import math
import os
import struct
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from ...listeners import Listeners
from .library import KEEP_FREE, Library, Refused

logger = logging.getLogger("embeddedandroid.dsp")
HERE = Path(__file__).parent
SOURCE = HERE / "decks.c"

# As in decks.c
RATE, BLOCK, PIECE, SLOTS, HISTORY, MAGIC = 48000, 960, 4096, 320, 8, 0x314A4455
DO_PIECE, DO_TRACK, DO_SET, DO_ACT = range(1, 5)
ACTS = {name: i + 1 for i, name in enumerate(("play", "stop", "jump", "loop", "mix", "push", "rest"))}
OF_DECK = ("gain", "high", "mid", "low", "filter", "fader", "speed", "lock", "sync", "echo", "room", "gate")
CONTROLS = [f"{d}.{n}" for d in "ab" for n in OF_DECK] + ["cross", "curve", "master"]
NUMBER = {name: i for i, name in enumerate(CONTROLS)}
DECK = struct.Struct("<qIIfffffIi4x")
SOUND = 8 + 2 * DECK.size + 4 * len(CONTROLS) + 16 + 32 + 104 + 128
SIZE = (SOUND + HISTORY * BLOCK * 4 + 7) // 8 * 8
PLAYS, LOOPS, WAITS, LEADS, RESTS = 1, 2, 4, 8, 16

BACK, AHEAD, AT_CUE = 24, 188, 20  # pieces that the DSP holds: 2 s behind, 16 s ahead, 1.7 s from each mark
MIX_BEATS = 16


class Deck:
    def __init__(self):
        self.track = None  # what the library knows about it
        self.number = 0  # of the loading, the DSP ignores pieces of an older one
        self.at, self.flags, self.loop = 0, 0, (0, 0)
        self.holds = {}  # number of the piece: slot
        self.goal, self.sound = None, None  # a place it is going to, and its decoded file

    def wants(self):
        """The pieces that the DSP should have, the most urgent first."""
        last = (self.track["samples"] - 1) // PIECE
        now, start, long = max(self.at, 0) // PIECE, int(self.loop[0]) // PIECE, int(self.loop[1]) // PIECE
        order = [range(self.goal // PIECE - 5, self.goal // PIECE + 14)] if self.goal is not None else []
        order += [range(now, now + 1), range(now - 1, now), range(now + 1, now + 24)]  # key lock looks a little behind too
        if long:
            order += [range(start - 1, start + long + 3)]
        order += [range(int(c) // PIECE - 1, int(c) // PIECE + AT_CUE) for c in self.track["cues"] if c is not None]
        order += [range(now + 24, now + (AHEAD if not long else 48)), range(now - 1, now - BACK, -1)]
        seen = {}
        for part in order:
            for p in part:
                if 0 <= p <= last and len(seen) < SLOTS:
                    seen[p] = None
        return list(seen)


class Decks:
    """link: makes a connection to the DSP service. tell(message): JSON to all pages. show(state, sound): bytes to all pages."""

    def __init__(self, link, folder, tell, show, given=(), on_board=False, begins=lambda step: None):
        self.on_board = on_board  # the monitor of the board plays the sound
        self.tell, self.show = tell, show
        self.control, self.feeder, self.frames = link(), link(), link()
        self.decks = {"a": Deck(), "b": Deck()}
        self.state = {name: 0.0 for name in CONTROLS}
        self.lock, self.closed, self.hungry = threading.RLock(), threading.Event(), threading.Event()
        self.block, self.lost, self.us, self.late = None, 0, 0, 0
        self.record, self.mixing, self.busy_until, self.helpers = None, False, 0.0, []
        self.recordings, self.saved = Path(folder).parent / "recordings", None  # saved: the recording that ended while nobody was there
        self.listeners = Listeners(self._sounds, self._rest, Path(folder).parent, tell)
        self.library = Library(folder, given, lambda track: self.tell({"type": "decks_track", "track": self._public(track)}))
        begins("compile")
        self.start()
        begins("music")
        threading.Thread(target=self._run, daemon=True, name="decks frames").start()
        threading.Thread(target=self._feed, daemon=True, name="decks music").start()
        threading.Thread(target=self._pulse, daemon=True, name="decks pulse").start()
        threading.Thread(target=self._watch, daemon=True, name="decks load").start()
        threading.Thread(target=self._first, daemon=True, name="decks start").start()

    def start(self):
        answer, _ = self.control.ask("load", SOURCE.read_bytes(), name="decks.c", period_us=20000, frame_size=SIZE)
        for warning in answer["warnings"]:
            logger.warning(warning)
        self.set({"a.lock": 1, "b.lock": 1, "master": 0.5})

    def _first(self):
        """Two tracks are there and fit together before anybody touches anything."""
        end = time.monotonic() + 120
        while time.monotonic() < end and not self.closed.is_set():
            good = [t for t in self.library.all() if t.get("bpm")]
            if len(good) >= 2 or (good and time.monotonic() > end - 60):
                self._try(self.load, "a", good[0]["id"])
                if len(good) > 1:
                    self._try(self.load, "b", self._fitting(good[0], {good[0]["id"]})["id"], True)
                return
            time.sleep(0.3)

    def _try(self, what, *args):
        try:
            return what(*args)
        except Refused as e:
            self.tell({"type": "decks_note", "text": str(e)})

    def fade(self):
        """Both decks stop softly."""
        for number in range(2):
            try:
                self._ask(self.control, struct.pack("<3If", DO_ACT, number, ACTS["stop"], 0))
            except Exception:  # the DSP is gone already
                pass
        time.sleep(0.05)

    def close(self):
        self.listeners.close()
        self.closed.set()
        self.hungry.set()
        self.stop_record()
        with self.lock:
            for helper in self.helpers:
                helper.kill()
                helper.wait()
        for link in (self.control, self.feeder, self.frames):
            link.close()

    # ---- when nobody is there ----

    @property
    def resting(self):
        return any(d.flags & RESTS for d in self.decks.values())

    def _sounds(self):
        return bool(self.record) or (any(d.flags & PLAYS for d in self.decks.values()) and not self.resting)

    def _rest(self):
        record, plays = self.record, any(d.flags & PLAYS for d in self.decks.values())
        if plays:
            self._ask(self.control, struct.pack("<3If", DO_ACT, 0, ACTS["rest"], 1))
            self.closed.wait(1.3)  # it fades for a second, and that belongs to the recording
        if record and record is self.record and (self.resting or not plays):  # else somebody has come back meanwhile
            self.saved = self.stop_record()

    def _go_on(self):
        self._ask(self.control, struct.pack("<3If", DO_ACT, 0, ACTS["rest"], 0))

    # ---- what a page can do ----

    def message(self, m):
        """{do: "decks_...", ...}. Returns nothing: the page sees the result in the next frame, like all others."""
        do = str(m.get("do", ""))[6:]
        try:
            if do == "set":
                self.set({str(k): float(v) for k, v in dict(m["values"]).items()})
            elif do in ("play", "stop", "loop", "push"):
                self.act(m["deck"], do, float(m.get("value", 0)))
            elif do == "jump":
                self.jump(m["deck"], float(m["value"]))
            elif do == "cue":
                self.cue(m["deck"], int(m["number"]), m.get("place", "here"))
            elif do == "load":
                other = self.decks["b" if m["deck"] == "a" else "a"]
                self.load(m["deck"], str(m["track"]), bool(other.flags & PLAYS))
            elif do == "mix":
                self.mix()
            elif do == "remove":
                self.library.remove(str(m["track"]))
                self.tell({"type": "decks_gone", "track": str(m["track"]), "more": self.library.more()})
            elif do == "name":
                self.library.change(str(m["track"]), name=str(m["name"])[:80])
            elif do == "record":
                self.start_record() if m.get("on") else self.stop_record()
            elif do == "busy":
                self.busy()
            elif do == "keep":
                self.listeners.keep_playing(bool(m.get("on")))
        except Refused as e:
            self.tell({"type": "decks_note", "text": str(e)})
        except (KeyError, TypeError, ValueError):
            logger.debug("a page sent %r", m)

    def set(self, values):
        good = []
        for name, value in values.items():
            low, high = (0.5, 2.0) if name.endswith(".speed") else (0.0, 1.0)
            if name in NUMBER and math.isfinite(value):
                good.append((NUMBER[name], min(max(value, low), high)))
        if good:
            self._ask(self.control, struct.pack("<2I", DO_SET, len(good)) + b"".join(struct.pack("<If", *pair) for pair in good))

    def act(self, deck, what, value=0.0):
        if self.decks[deck].track is None:
            raise Refused(f"Deck {deck.upper()} is empty. Select a track below.")
        if not math.isfinite(value):
            return False
        return self._ask(self.control, struct.pack("<3If", DO_ACT, "ab".index(deck), ACTS[what], value)) == 0

    def jump(self, deck, place):
        """The sound of the new place goes to the DSP first, with half a beat around it for sync. Until then the deck plays on."""
        d = self.decks[deck]
        if d.track is None:
            raise Refused(f"Deck {deck.upper()} is empty. Select a track below.")
        if not math.isfinite(place):
            return
        place = max(min(place, d.track["samples"] - BLOCK), 0)
        d.goal, end = int(place), time.monotonic() + 1.5
        need = {p for p in range(max(d.goal // PIECE - 5, 0), min(d.goal // PIECE + 12, (d.track["samples"] - 1) // PIECE + 1))}
        while not need <= d.holds.keys() and time.monotonic() < end:
            self.hungry.set()
            time.sleep(0.003)
        if d.flags & PLAYS and not need <= d.holds.keys():
            d.goal = None
            raise Refused("The board is too busy to load that position in time. The music keeps playing.")
        self.act(deck, "jump", place)
        d.at, d.goal = int(place), None

    def cue(self, deck, number, place):
        """place: here, go or clear"""
        d = self.decks[deck]
        if d.track is None or not 0 <= number < 4:
            return
        cues = list(d.track["cues"])
        if place == "go" and cues[number] is not None:
            return self.jump(deck, cues[number])
        beat, first = d.track["beat"], d.track["first"]
        cues[number] = None if place == "clear" else max(first + round((d.at - first) / beat) * beat, 0) if beat else max(d.at, 0)
        self.library.change(d.track["id"], cues=cues)
        self.hungry.set()

    def load(self, deck, ident, going=False):
        """Puts a track on a deck. What played there fades out first. going: it waits where the track gets going, for the next mix."""
        d, number = self.decks[deck], "ab".index(deck)
        with self.lock:
            with self.library.lock:  # nobody removes it from now on
                track = self.library.tracks.get(ident)
                if track is None or "samples" not in track:
                    raise Refused(track.get("wrong", "This track is not ready yet. Try again in a moment.") if track else "This track is no longer on the board.")
                self.library.used.add(ident)
            try:
                self._load(d, deck, number, track, going)
            finally:
                self._used()
        self.hungry.set()
        self.tell({"type": "decks_loaded", "deck": deck, "track": ident})

    def _load(self, d, deck, number, track, going):
        with self.lock:
            self._ask(self.control, struct.pack("<3If", DO_ACT, number, ACTS["stop"], 0))
            order = struct.pack("<4I3f", DO_TRACK, number, d.number + 1, track["samples"], track["beat"] or 24000, track["first"], track["trim"])
            for _ in range(50):
                if self._ask(self.control, order) == 0:
                    break
                time.sleep(0.01)
            else:
                raise Refused("The deck did not stop. Try again.")
            d.number, d.holds, d.goal, d.sound = d.number + 1, {}, None, None  # the file closes itself when the feeder lets go of it
            start = (going and track.get("full")) or next((c for c in track["cues"] if c is not None), 0)
            d.track, d.at, d.loop = track, int(start), (0, 0)
            self.library.need(track["id"])
            other = self.decks["b" if deck == "a" else "a"]
            self.set({f"{deck}.{n}": v for n, v in (("high", .5), ("mid", .5), ("low", .5), ("filter", .5), ("gain", .5), ("echo", 0), ("room", 0), ("gate", 0))})
            if not other.flags & PLAYS:
                self.set({f"{deck}.speed": 1})
            self.act(deck, "jump", start)

    def _used(self):
        with self.library.lock:
            self.library.used = {x.track["id"] for x in self.decks.values() if x.track}

    def mix(self):
        """The big button: starts the music, or goes over to the other deck. Pressed during a mix it gives the mix to the hand."""
        if self.resting:
            return self._go_on()
        if self.mixing:
            return self.set({"cross": self.state["cross"]})
        playing = [n for n, d in self.decks.items() if d.flags & PLAYS]
        side = "a" if self.state["cross"] < 0.5 else "b"
        if not playing:
            return self.act(side, "play")
        here = next((n for n in playing if self.decks[n].flags & LEADS), playing[0])
        there = "b" if here == "a" else "a"
        if self.decks[there].track is None:
            raise Refused(f"Deck {there.upper()} is empty. Select a track below.")
        if self.decks[there].flags & PLAYS:
            self.act(there, "stop")
            time.sleep(0.05)
        self.act(here, "mix", MIX_BEATS)

    def _fitting(self, track, without):
        """The next track for a mix: the nearest tempo, and not always the same one."""
        good = [t for t in self.library.all() if t.get("bpm") and t["id"] not in without]
        if not good:
            return track
        def far(t):
            r = t["bpm"] / (track["bpm"] or 120)
            return abs((r if 0.71 < r < 1.42 else r * 2 if r <= 0.71 else r / 2) - 1)
        return min(good, key=lambda t: (far(t) > 0.045, t.get("played", 0), far(t)))

    def _after_mix(self):
        """The free deck gets the next track, so that the button works again."""
        here = next((n for n, d in self.decks.items() if d.flags & PLAYS), None)
        if here is None:
            return
        there = "b" if here == "a" else "a"
        now, old = self.decks[here].track, self.decks[there].track
        if old:
            old["played"] = time.time()
        track = self._fitting(now, {now["id"], old["id"] if old else ""})
        if track is not now:
            self._try(self.load, there, track["id"], True)

    # ---- the DSP ----

    def _ask(self, link, order):
        _, data = link.ask("feed", order)
        return struct.unpack("<i", data[:4])[0]

    def _pulse(self):
        """Says to the DSP that somebody is here who can stop the music. Without that it falls silent after 3 seconds."""
        while not self.closed.wait(0.7):
            try:
                self._ask(self.control, struct.pack("<2I", DO_SET, 0))
            except Exception as e:  # the others say what is wrong
                if getattr(e, "hint", None):
                    return

    def _feed(self):
        """Brings the DSP the music long before it is needed."""
        while not self.closed.is_set():
            try:
                sent = sum(self._feed_one(i, d) for i, d in enumerate(self.decks.values()))
            except Exception as e:
                if self.closed.is_set():
                    return
                logger.error("feeding: %s", e)
                if getattr(e, "hint", None):
                    return
                sent = 0
                time.sleep(0.5)
            if not sent:
                self.hungry.wait(0.2)
                self.hungry.clear()

    def _feed_one(self, number, d, most=6):
        with self.lock:
            track, loading = d.track, d.number
            if track is None:
                return 0
            if d.sound is None or not d.sound[1]:
                file = self.library.ready(track["id"])
                if file is None:
                    return 0
                try:
                    sound = open(file, "rb", buffering=0)
                except FileNotFoundError:  # it was complete in this moment and has its last name now
                    return 0
                d.sound = sound, not file.name.endswith(".part.pcm")
            sound, whole = d.sound
            missing, holds = [p for p in d.wants() if p not in d.holds], dict(d.holds)
            if not missing:
                return 0
            used, leaves = set(holds.values()), {}
            free = [s for s in range(SLOTS) if s not in used]
            if not free:
                here, wanted = max(d.at, 0) // PIECE, set(d.wants())
                leaves = {holds[p]: p for p in sorted((p for p in holds if p not in wanted), key=lambda p: -abs(p - here))[:most]}
                free = list(leaves)
        sent = 0
        for p, slot in zip(missing[:most], free):
            data = os.pread(sound.fileno(), PIECE * 4, p * PIECE * 4)  # not mmap: a slow disk would stop all threads of Python
            if len(data) < PIECE * 4:
                if not whole:
                    continue  # it is not decoded yet
                data = data.ljust(PIECE * 4, b"\0")
            if self._ask(self.feeder, struct.pack("<5I", DO_PIECE, number, p, slot, loading) + data) != 0:
                break
            with self.lock:
                if d.number != loading:
                    break
                d.holds.pop(leaves.get(slot), None)
                d.holds[p] = slot
            sent += 1
        return sent

    def _run(self):
        newest = 0
        while not self.closed.is_set():
            try:
                answer, frame = self.frames.ask("frame", after=newest, wait_s=1)
            except Exception as e:
                if self.closed.is_set():
                    return
                logger.error("frames: %s", e)
                if getattr(e, "hint", None):  # the service is gone, and with it every way to the DSP. The DSP notices that too and falls silent
                    self.tell({"type": "decks_bye", "text": "The DSP service has stopped. Stop the app and run it again."})
                    return
                self.tell({"type": "decks_note", "text": "The DSP is restarting. The sound returns in a moment."})
                time.sleep(1)
                self._again()
                newest = 0
                continue
            newest, due = answer["n"], time.monotonic() + 0.038
            if len(frame) == SIZE and struct.unpack_from("<I", frame)[0] == MAGIC:
                self._frame(frame, answer["us"])
            time.sleep(max(due - time.monotonic(), 0))  # every second frame: each one has the last eight blocks of sound

    def _again(self):
        """After a new start of the DSP: the same tracks at the same places, but nothing plays by itself."""
        try:
            self.start()
            with self.lock:
                was = {n: (d.track, d.at) for n, d in self.decks.items() if d.track}
                for d in self.decks.values():
                    d.flags = 0
                self.block = None
            for name, (track, at) in was.items():
                self.load(name, track["id"])
                self.jump(name, at)
        except Exception as e:
            logger.error("starting again: %s", e)

    def _frame(self, frame, us):
        block = struct.unpack_from("<I", frame, 4)[0]
        for i, d in enumerate(self.decks.values()):
            at, number, flags, _speed, _level, _peak, start, long, _missed, _off = DECK.unpack_from(frame, 8 + i * DECK.size)
            if number == d.number:
                d.at, d.flags, d.loop = at >> 32, flags, (start, long)
        values = struct.unpack_from(f"<{len(CONTROLS)}f", frame, 8 + 2 * DECK.size)
        self.state = dict(zip(CONTROLS, values))
        mixing = struct.unpack_from("<f", frame, 8 + 2 * DECK.size + 4 * len(CONTROLS))[0] > 0
        if self.mixing and not mixing and sum(bool(d.flags & PLAYS) for d in self.decks.values()) == 1:
            threading.Thread(target=self._after_mix, daemon=True, name="decks next").start()
        self.mixing, self.us = mixing, us
        new = 1 if self.block is None else (block - self.block) & 0xFFFFFFFF
        if new > HISTORY:
            self.lost += new - HISTORY
            new = HISTORY
        self.block = block
        blocks = [frame[SOUND + (block - k) % HISTORY * BLOCK * 4 :][: BLOCK * 4] for k in reversed(range(new))]
        record = self.record
        if record:
            try:
                record.write(blocks, block)
                if record.size % (RATE * 4 * 5) < len(blocks) * BLOCK * 4 and self.library.free() < KEEP_FREE // 2:
                    raise OSError("the disk is nearly full")
            except OSError as e:
                logger.warning("recording: %s", e)
                self.stop_record()
                self.tell({"type": "decks_note", "text": "The storage is full, so the recording ends here."})
        # held: how far ahead of the play line the DSP has the sound, for the blue on the waveform
        held = []
        for d in self.decks.values():
            here = p = max(d.at, 0) // PIECE
            while p in d.holds:
                p += 1
            back = here
            while back - 1 in d.holds:
                back -= 1
            held += [back * PIECE, p * PIECE]
        self.show(struct.pack("<4I4I", us, self.lost, new, bool(self.record), *held) + frame[:SOUND], b"".join(blocks))

    # ---- too much work for Linux, on purpose ----

    def busy(self, seconds=20):
        with self.lock:
            if time.monotonic() < self.busy_until:
                return
            self.busy_until = time.monotonic() + seconds
        code = f"import time; end = time.monotonic() + {seconds}\nwhile time.monotonic() < end: pass"
        with self.lock:
            self.helpers += [subprocess.Popen([sys.executable, "-c", code]) for _ in range(2 * (os.cpu_count() or 4))]

    def _watch(self):
        """How busy Linux is, once a second. It costs less than a thousandth of the board."""
        was = None
        while not self.closed.wait(1):
            with self.lock:
                self.helpers = [h for h in self.helpers if h.poll() is None]
            line = [int(v) for v in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]]
            now = sum(line), line[3] + line[4]
            if was and now[0] > was[0]:
                part = 1 - (now[1] - was[1]) / (now[0] - was[0])
                self.tell({"type": "decks_load", "linux": round(100 * part), "dsp": round(self.us / 200), "busy": max(round(self.busy_until - time.monotonic()), 0)})
            was = now

    # ---- recording ----

    def start_record(self):
        with self.lock:
            if self.record is not None:
                return
            if self.library.room() < 100 * 1024 * 1024:
                raise Refused("There is not enough storage for a recording. Remove a track first.")
            self.recordings.mkdir(parents=True, exist_ok=True)
            self.saved = None
            self.record = Recording(self.recordings / f"mix-{datetime.now():%Y-%m-%d-%H%M%S}.wav")
        self.tell({"type": "decks_record", "on": True})

    def stop_record(self):
        with self.lock:
            record, self.record = self.record, None
        if record:
            seconds, gaps = record.close()
            done = {"type": "decks_record", "on": False, "file": record.path.name, "seconds": seconds, "gaps": gaps}
            self.tell(done)
            return done

    # ---- for the pages ----

    @staticmethod
    def _public(track):
        return {k: track.get(k) for k in ("id", "name", "by", "bpm", "first", "beat", "key", "seconds", "samples", "cues", "wrong", "sure", "credit")}

    def hello(self):
        """What a page needs that has just come."""
        return {"type": "decks_hello", "controls": CONTROLS, "tracks": [self._public(t) for t in self.library.all()], "more": self.library.more(),
                "decks": {n: d.track["id"] if d.track else None for n, d in self.decks.items()}, "recording": bool(self.record), "saved": self.saved, "keep": self.listeners.keep, "sound": self.on_board,
                "recordings": sorted((p.name for p in self.recordings.glob("*.wav")), reverse=True)[:20] if self.recordings.is_dir() else []}


class Recording:
    """A WAV file that grows. What Linux could not read in time is silence, and is counted."""

    LIMIT = 2 * 3600 * RATE * 4

    def __init__(self, path):
        self.path, self.size, self.gaps, self.last, self.lock = path, 0, 0, None, threading.Lock()
        self.file = open(path, "wb")
        self.file.write(self._head(0))

    @staticmethod
    def _head(size):
        return b"RIFF" + struct.pack("<I", 36 + size) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, RATE, RATE * 4, 4, 16) + b"data" + struct.pack("<I", size)

    def write(self, blocks, newest):
        with self.lock:
            if self.file.closed or self.size > self.LIMIT:
                return
            if self.last is not None and newest - self.last > len(blocks):
                lost = min(newest - self.last - len(blocks), 500)
                self.gaps += lost
                blocks = [bytes(BLOCK * 4)] * lost + blocks
            self.last = newest
            data = b"".join(blocks)
            self.file.write(data)
            self.size += len(data)

    def close(self):
        with self.lock:
            try:
                self.file.seek(0)
                self.file.write(self._head(self.size))
                self.file.close()
            except OSError as e:  # what it holds is there, players read it to the end
                logger.warning("recording: %s", e)
            return self.size / RATE / 4, self.gaps
