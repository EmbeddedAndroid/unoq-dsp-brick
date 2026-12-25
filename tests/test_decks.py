# SPDX-License-Identifier: Apache-2.0
"""The mixer: its C program compiled for this computer, and what reads the music. Needs clang, NumPy and the FFmpeg libraries of the App Lab image."""
import ctypes
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

REPO = Path(__file__).resolve().parent.parent
DECKS = REPO / "src/embeddedandroid/dsp/demos/decks"
MOD = REPO / "fw/app/include/mod"
RATE, BLOCK, PIECE = 48000, 960, 4096
GAIN, HIGH, MID, LOW, FILTER, FADER, SPEED, LOCK, SYNC, ECHO, ROOM, GATE, B = range(13)
CROSS, CURVE, MASTER, CONTROLS = 24, 25, 26, 27
PLAY, STOP, JUMP, LOOP, MIX, PUSH, REST = range(1, 8)
WORK = Path(tempfile.mkdtemp(prefix="test-decks"))


def setUpModule():
    (WORK / "host.c").write_text("#include <stdint.h>\n#include <time.h>\n"
                                 "uint32_t dsp_micros(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000u + t.tv_nsec / 1000; }\n"
                                 "void dsp_log(const char *s) { }\nvoid dsp_speaker(const int16_t *s, int n, int c) { }\n")
    (WORK / "inc").mkdir()
    for name in ("unoq_dsp.h", "unoq_signal.h"):
        shutil.copy(MOD / name, WORK / "inc")
    subprocess.run([os.environ.get("CLANG", "clang-19"), "-O2", "-shared", "-fPIC", "-Wall", "-Werror", "-Wno-unused-function", "-Xclang", "-cl-single-precision-constant",
                    "-I", WORK / "inc", "-o", WORK / "decks.so", DECKS / "decks.c", MOD / "unoq_signal.c", WORK / "host.c", "-lm"], check=True)


def tearDownModule():
    shutil.rmtree(WORK)


def part(name):
    spec = importlib.util.spec_from_file_location(name, DECKS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Engine:
    """decks.c. Each one has its own memory."""

    def __init__(self):
        with tempfile.NamedTemporaryFile(dir=WORK, suffix=".so") as own:
            shutil.copy(WORK / "decks.so", own.name)
            self.lib = ctypes.CDLL(own.name)
        self.out, self.number = (ctypes.c_uint64 * 4096)(), 0
        assert self.lib.setup() == 0
        self.set({MASTER: 1})

    def send(self, data):
        words, answer = (ctypes.c_uint64 * (len(data) // 8 + 1)).from_buffer_copy(data.ljust(len(data) // 8 * 8 + 8, b"\0")), ctypes.c_int32()
        assert self.lib.process(words, len(data), ctypes.byref(answer), 32) == 4
        return answer.value

    def set(self, values):
        return self.send(struct.pack("<2I", 3, len(values)) + b"".join(struct.pack("<If", *pair) for pair in values.items()))

    def act(self, deck, what, value=0.0):
        return self.send(struct.pack("<3If", 4, deck, what, value))

    def track(self, deck, sound, beat=24000, first=0, without=()):
        data = np.round(np.clip(sound, -1, 1) * 32767).astype("<i2")
        self.number += 1
        done = self.send(struct.pack("<4I3f", 2, deck, self.number, len(data), beat, first, 1))
        for k in set(range(-(-len(data) // PIECE))) - set(without):
            self.piece(deck, k, data)
        return done

    def piece(self, deck, k, data):
        return self.send(struct.pack("<5I", 1, deck, k, k, self.number) + data[k * PIECE : (k + 1) * PIECE].tobytes().ljust(PIECE * 4, b"\0"))

    def frame(self, alone=False):
        if not alone:
            self.set({})  # Linux is there
        size = self.lib.frame(self.out, 32752, 0)
        data, at = bytes(self.out)[:size], 104 + 4 * CONTROLS
        self.block = struct.unpack_from("<I", data, 4)[0]
        self.decks = [dict(zip(("at", "track", "flags", "speed", "level", "peak", "start", "long", "missed", "drift"), struct.unpack_from("<qIIfffffIi", data, 8 + 48 * i))) for i in (0, 1)]
        self.control, (self.mix, _, self.limit, _) = struct.unpack_from(f"<{CONTROLS}f", data, 104), struct.unpack_from("<4f", data, at)
        return np.frombuffer(data, "<i2", BLOCK * 2, at + 280 + self.block % 8 * BLOCK * 4).reshape(-1, 2) / 32768

    def run(self, blocks):
        return np.concatenate([self.frame() for _ in range(blocks)])


def tone(hertz, seconds=8, strong=0.25):
    return np.repeat((strong * np.sin(2 * np.pi * hertz * np.arange(int(seconds * RATE)) / RATE))[:, None], 2, 1)


def noise(seconds=12, strong=0.1, seed=1):
    return np.repeat(np.random.default_rng(seed).normal(0, strong, (int(seconds * RATE), 1)), 2, 1)


def hits(beat, seconds=18, first=0):
    sound, t, at = np.zeros((int(seconds * RATE), 2)), np.arange(400), first
    while at + 400 < len(sound):
        sound[round(at) : round(at) + 400] += (0.5 * np.sin(2 * np.pi * 1000 * t / RATE) * np.exp(-t / 80))[:, None]
        at += beat
    return sound


def onsets(sound):
    loud, out, i = np.abs(sound[:, 0]) > 0.05, [], 0
    for i in np.flatnonzero(loud):
        if not out or i - last > 200:
            out.append(i)
        last = i
    return np.array(out)


def decibel(part):
    return 20 * np.log10(np.maximum(part, 1e-9))


def level(sound, hertz):
    window = np.hanning(len(sound))
    return decibel(2 * abs((sound[:, 0] * window * np.exp(-2j * np.pi * hertz * np.arange(len(sound)) / RATE)).sum()) / window.sum())


class Sound(unittest.TestCase):
    def level(self, hertz, values):
        e = Engine()
        e.track(0, tone(hertz, 3))
        e.set(values)
        e.act(0, PLAY)
        e.run(25)
        return level(e.run(50), hertz) - decibel(0.25)

    def test_flat_and_cuts(self):
        for hertz in (40, 250, 1000, 2500, 12000):
            self.assertAlmostEqual(self.level(hertz, {}), 0, delta=0.1)
        for control, hertz in ((LOW, 60), (MID, 1000), (HIGH, 10000)):
            self.assertLess(self.level(hertz, {control: 0}), -30)
            self.assertAlmostEqual(self.level(hertz, {control: 1}), 6, delta=0.2)

    def test_limiter(self):
        e = Engine()
        for i in (0, 1):
            e.track(i, noise(4, 0.5, i))
            e.set({i * B + c: 1 for c in (GAIN, LOW, MID, HIGH, FADER)} | {CROSS: 0.5, CURVE: 1})
            e.act(i, PLAY)
        self.assertLessEqual(np.abs(e.run(100)).max(), 0.8901)
        self.assertLess(e.limit, 0.5)

    def test_nothing_clicks(self):
        e, sound = Engine(), tone(100, 18, 0.5)
        usual = np.abs(np.diff(sound[:, 0], 2)).max()
        e.track(0, sound)
        for name, event in {"play": (PLAY, 0), "jump": (JUMP, 100123), "loop": (LOOP, 0.5), "end": (LOOP, 0), "push": (PUSH, 0.02), "cut": {LOW: 0}, "back": {LOW: 0.5}, "filter": {FILTER: 0.2},
                            "thrown": {FILTER: 1}, "back again": {FILTER: 0}, "open": {FILTER: 0.5}, "gate": {GATE: 1}, "gate off": {GATE: 0}, "echo": {ECHO: 1}, "echo off": {ECHO: 0}, "faster": {SPEED: 1.05}, "lock": {LOCK: 1}, "unlock": {LOCK: 0},
                            "fader": {FADER: 0}, "up": {FADER: 1}, "stop": (STOP, 0)}.items():
            before = e.frame()[-3:]
            e.set(event) if isinstance(event, dict) else e.act(0, *event)
            with self.subTest(name):
                self.assertLess(np.abs(np.diff(np.concatenate([before, e.run(30)])[:, 0], 2)).max(), 60 * usual)  # cut off hard it is 5800
        self.assertLess(np.abs(e.run(3)).max(), 1e-4)  # the last bit of the echo


class Overlap(unittest.TestCase):
    def test_a_jump_in_the_middle_of_another(self):
        """Every cross fade may be cut short by the next one: loops of half a beat, key lock and a hand meet all the time."""
        rng, sound = np.random.default_rng(4), tone(100, 18, 0.5)
        usual = np.abs(np.diff(sound[:, 0], 2)).max()
        for lock in (0, 1):
            e = Engine()
            self.assertEqual(e.track(0, sound, 6000), 0)  # beats of 125 ms: something happens all the time
            e.set({LOCK: lock, SPEED: 1.07})
            e.act(0, PLAY)
            e.run(5)
            out = []
            for i in range(150):
                if i % 3 == 0:
                    e.act(0, LOOP, float(rng.choice([0, 0.5, 1])))
                if i % 4 == 1:
                    e.act(0, JUMP, float(rng.integers(50000, 400000)))
                out.append(e.frame())
            with self.subTest(lock=lock):
                self.assertLess(np.abs(np.diff(np.concatenate(out)[:, 0], 2)).max(), 60 * usual)


    def test_random_hands(self):
        """All controls and buttons at random. The sound is smooth, so an edge was made by the mixer. A hard cut would be 0.3 or more."""
        n = 9 * RATE
        t = np.arange(n)
        soft = np.minimum(1, np.minimum(t, n - 1 - t) / 4800)[:, None]
        for seed in range(int(os.environ.get("SEEDS", 6))):
            rng, e, last = np.random.default_rng(seed), Engine(), np.zeros((2, 2))
            for i, hertz in enumerate((90, 130)):
                sound = np.stack([0.3 * np.sin(2 * np.pi * hertz * t / RATE), 0.3 * np.sin(2.6 * np.pi * hertz * t / RATE + 1)], 1)
                e.track(i, sound * soft, 24000 * rng.uniform(0.8, 1.2), rng.uniform(0, 9000))
            for k in range(600):
                done = []
                for _ in range(rng.integers(0, 3)):
                    side, kind = int(rng.integers(2)), rng.random()
                    if kind < 0.4:
                        done.append({side * B + int(rng.choice([GAIN, HIGH, MID, LOW, FILTER, FADER, ECHO, ROOM, GATE])): float(rng.choice([0, 0.5, 1, rng.random()]))})
                    elif kind < 0.57:
                        done.append({side * B + LOCK: float(rng.integers(2)), side * B + SYNC: float(rng.integers(2)), side * B + SPEED: float(rng.uniform(0.92, 1.08))})
                    elif kind < 0.64:
                        done.append({CROSS: float(rng.random()), CURVE: float(rng.integers(2))})
                    else:
                        done.append((side, *[(PLAY, 0), (PLAY, 0), (STOP, 0), (JUMP, float(rng.integers(0, 8 * RATE))), (LOOP, float(rng.choice([0, 0.5, 1, 2, 4]))), (PUSH, float(rng.uniform(-0.1, 0.1))), (MIX, 4)][rng.integers(7)]))
                for one in done:
                    e.set(one) if isinstance(one, dict) else e.act(*one)
                sound = np.concatenate([last, e.frame()])
                last = sound[-2:]
                self.assertLess(np.abs(np.diff(sound, 2, axis=0)).max(), 0.04, f"seed {seed}, block {k}: {done}")


class Time(unittest.TestCase):
    def test_loop(self):
        e, beat = Engine(), 60 / 124 * RATE
        e.track(0, hits(beat), beat)
        e.act(0, PLAY)
        e.run(5)
        e.act(0, LOOP, 1)
        turns = np.diff(onsets(e.run(500)))
        self.assertLessEqual(np.abs(turns - beat).max(), 1)

    def test_sync(self):
        for lock in (0, 1):
            for bpm in (114, 118, 122, 126, 128):
                heard, a, b = [], 60 / 121 * RATE, 60 / bpm * RATE
                for side in (0, 1):
                    e = Engine()
                    e.track(0, hits(a, first=311), a, 311)
                    e.track(1, hits(b, first=977), b, 977)
                    e.set({LOCK: lock, B + LOCK: lock, CROSS: side})
                    e.act(0, PLAY)
                    e.run(40)
                    e.act(1, PLAY)
                    heard.append(onsets(e.run(500)))
                with self.subTest(lock=lock, bpm=bpm):
                    self.assertEqual(len(heard[0]), len(heard[1]))  # and no hit twice
                    self.assertLess(max(np.abs(heard[0] - at).min() for at in heard[1]), 10)

    def test_sync_with_half_the_beats(self):
        for lead, follow in ((140, 70), (75, 150)):
            heard, a, b = [], 60 / lead * RATE, 60 / follow * RATE
            for side in (0, 1):
                e = Engine()
                e.track(0, hits(a, first=311), a, 311)
                late = np.round(np.clip(hits(b, first=977), -1, 1) * 32767).astype("<i2")
                e.track(1, late / 32767, b, 977, without=[30])
                e.set({CROSS: side})
                e.act(0, PLAY)
                e.run(33)
                e.act(1, PLAY)
                e.run(160)
                self.assertGreater(e.decks[1]["missed"], 5)  # it has to wait, and finds the beat again
                e.piece(1, 30, late)
                e.run(50)
                heard.append(onsets(e.run(400)))
            few, many = sorted(heard, key=len)
            with self.subTest(lead=lead):
                self.assertAlmostEqual(len(many) / len(few), 2, delta=0.2)
                self.assertLess(max(np.abs(many - at).min() for at in few), 10)

    def test_key_lock_after_a_wait(self):
        """A deck that had to wait finds the beat again once, and not again and again."""
        e, sound = Engine(), np.round(tone(440, 14) * 32767).astype("<i2")
        e.track(0, noise(14), 60 / 126 * RATE)
        e.track(1, sound / 32767, 24000, without=[30])
        e.set({LOCK: 1, B + LOCK: 1, CROSS: 1})
        e.act(0, PLAY)
        e.act(1, PLAY)
        e.run(150)
        self.assertGreater(e.decks[1]["missed"], 5)
        e.piece(1, 30, sound)
        e.run(30)
        heard = e.run(200)[:, 0]
        strong = np.abs(np.fft.rfft(heard * np.hanning(len(heard)), 1 << 19)) ** 2
        middle = round(440 * (1 << 19) / RATE)
        self.assertGreater(strong[middle - 60 : middle + 60].sum() / strong.sum(), 0.99)

    def test_never_faster_than_twice(self):
        """glide() has a buffer for that much, and sync adds a little to the speed."""
        e = Engine()
        e.track(0, noise(20), 24000)
        e.track(1, noise(20), 48000)
        e.set({SPEED: 2})
        e.act(0, PLAY)
        e.act(1, PLAY)
        fastest = 0
        for k in range(200):
            if k % 20 == 0:
                e.act(1, PUSH, 0.2)
            e.frame()
            fastest = max(fastest, e.decks[1]["speed"])
        self.assertGreater(fastest, 1.9)
        self.assertLessEqual(fastest, 2)

    def test_key_lock_keeps_the_pitch(self):
        for speed in (0.94, 1.06):
            e = Engine()
            e.track(0, tone(440, 12))
            e.set({LOCK: 1, SPEED: speed})
            e.act(0, PLAY)
            e.run(30)
            sound = e.run(200)[:, 0]
            strong = np.abs(np.fft.rfft(sound * np.hanning(len(sound)), 1 << 19))
            self.assertAlmostEqual(strong.argmax() * RATE / (1 << 19), 440, delta=0.5)
            self.assertAlmostEqual(e.decks[0]["at"] / 2**32, 229 * BLOCK * speed, delta=1)

    def test_alone_it_has_its_own_tempo(self):
        e = Engine()
        e.track(0, noise(3), 24000)
        e.track(1, noise(3), 26000)
        e.run(3)
        self.assertAlmostEqual(e.decks[1]["speed"], 26 / 24, places=3)
        e.act(1, PLAY)
        e.run(3)
        self.assertEqual(e.decks[1]["speed"], 1)
        self.assertAlmostEqual(e.decks[0]["speed"], 24 / 26, places=3)


class Mix(unittest.TestCase):
    def start(self):
        e = Engine()
        e.track(0, noise(14, seed=1))
        e.track(1, noise(14, seed=2))
        e.act(0, PLAY)
        e.run(10)
        self.assertEqual(e.act(0, MIX, 16), 0)
        return e

    def test_no_dip(self):
        e, sound = self.start(), []
        e.frame()
        while e.mix:
            sound.append(e.frame())
        sound = np.concatenate(sound)[:, 0]
        loud = decibel(np.sqrt([np.mean(sound[i : i + 24000] ** 2) for i in range(0, len(sound) - 24000, 4800)]))
        self.assertLess(np.ptp(loud), 1)
        self.assertEqual([d["flags"] & 1 for d in e.decks], [0, 1])
        self.assertEqual(e.control[CROSS], 1)

    def test_a_hand_takes_over(self):
        e = self.start()
        e.run(50)
        e.set({CROSS: 0.4})
        e.run(100)
        self.assertEqual(e.mix, 0)
        self.assertAlmostEqual(e.control[CROSS], 0.4, places=5)
        self.assertEqual([d["flags"] & 1 for d in e.decks], [1, 1])


class Alone(unittest.TestCase):
    def test_nobody_is_there(self):
        """The service was killed, or Linux hangs: the music must not go on when nobody can stop it."""
        e = Engine()
        e.track(0, tone(100, 14, 0.5))
        e.act(0, PLAY)
        e.run(20)
        heard = np.concatenate([e.frame(alone=True) for _ in range(140)])
        self.assertGreater(np.abs(heard[-4800:]).max(), 0.4)  # a short sleep of Linux does no harm
        heard = np.concatenate([e.frame(alone=True) for _ in range(20)])
        self.assertEqual(np.abs(heard[-960:]).max(), 0)
        self.assertLess(np.abs(np.diff(heard[:, 0], 2)).max(), 0.01)  # without a click
        place = e.decks[0]["at"]
        for k in range(100):
            e.piece(0, 5, np.round(tone(100, 14, 0.5) * 32767).astype("<i2"))  # music alone is no sign of somebody who can stop it
            self.assertEqual(np.abs(e.frame(alone=True)).max(), 0)
        self.assertEqual(e.decks[0]["at"], place)
        self.assertGreater(np.abs(e.run(5)).max(), 0.4)  # and on it goes
        self.assertGreater(e.decks[0]["at"], place)


    def test_rest_and_go_on(self):
        """No page is open: a second to fade out, then both decks and the mix wait where they are."""
        e = Engine()
        e.track(0, hits(24000), 24000)
        e.track(1, hits(24000, first=500), 24000, 500)
        e.act(0, PLAY)
        e.run(33)
        e.act(0, MIX, 16)
        e.run(150)
        e.act(0, REST, 1)
        e.run(60)
        self.assertEqual(np.abs(e.run(5)).max(), 0)
        places, mixed = [d["at"] for d in e.decks], e.control[CROSS]
        self.assertEqual(np.abs(e.run(300)).max(), 0)
        self.assertEqual([d["at"] for d in e.decks], places)
        self.assertEqual(e.control[CROSS], mixed)
        self.assertEqual([d["flags"] & 17 for d in e.decks], [17, 17])
        e.act(0, REST, 0)
        e.run(30)
        sound = e.run(60)
        self.assertGreater(np.abs(sound).max(), 0.1)
        self.assertGreater(e.control[CROSS], mixed)
        a, b = ((e.decks[i]["at"] >> 32) - (0, 500)[i] for i in (0, 1))
        self.assertLess(abs((a - b + 12000) % 24000 - 12000), 24)  # still on the beat

    def test_rest_makes_no_click(self):
        e = Engine()
        e.track(0, tone(100, 14, 0.5))
        e.act(0, PLAY)
        e.run(20)
        e.act(0, REST, 1)
        down = e.run(70)[:, 0]
        self.assertTrue(0.15 < np.abs(down[24000:24960]).max() < 0.35)  # half of it after half a second: a fade, not a cut
        self.assertEqual(np.abs(down[-4800:]).max(), 0)
        e.act(0, REST, 0)
        for sound in (down, e.run(20)[:, 0]):
            self.assertLess(np.abs(np.diff(sound, 2)).max(), 0.01)

    def test_play_after_the_end(self):
        """A track that has run out starts again. Without that Play does nothing."""
        e = Engine()
        e.track(0, tone(100, 3, 0.5), 24000, 1000)
        e.act(0, PLAY)
        e.run(170)
        self.assertEqual(e.decks[0]["flags"] & 1, 0)
        e.act(0, PLAY)
        self.assertGreater(np.abs(e.run(20)).max(), 0.3)
        self.assertLess(e.decks[0]["at"] >> 32, 1000 + 20 * BLOCK)

    def test_play_ends_the_rest(self):
        """Somebody comes back and presses Play before Linux knows that it rests."""
        for what in (PLAY, MIX):
            with self.subTest(what=what):
                e = Engine()
                e.track(0, tone(100, 14, 0.5))
                e.track(1, tone(100, 14, 0.5))
                e.act(0, PLAY)
                e.run(20)
                e.act(0, REST, 1)
                e.run(10)
                e.act(0, what, 16)
                self.assertGreater(np.abs(e.run(100)[-9600:]).max(), 0.3)

    def test_rest_of_nothing(self):
        """Nothing plays, so nothing rests: the next Play is heard."""
        e = Engine()
        e.track(0, tone(100, 14, 0.5))
        e.act(0, REST, 1)
        self.assertEqual(self.rests(e), 0)
        e.act(0, PLAY)
        self.assertGreater(np.abs(e.run(100)[-9600:]).max(), 0.3)
        e.act(0, REST, 1)
        self.assertEqual(self.rests(e), 16)
        e.act(0, STOP)
        self.assertEqual(self.rests(e), 0)

    @staticmethod
    def rests(e):
        e.frame()
        return e.decks[0]["flags"] & 16


class Pieces(unittest.TestCase):
    def test_a_missing_piece_is_waited_for(self):
        e, sound = Engine(), noise(6)
        e.track(0, sound, without=[10])
        e.act(0, PLAY)
        e.run(80)
        self.assertTrue(e.decks[0]["flags"] & 4)
        self.assertGreater(e.decks[0]["missed"], 0)
        place = e.decks[0]["at"]
        self.assertEqual(np.abs(e.run(5)).max(), 0)
        self.assertEqual(e.decks[0]["at"], place)
        e.piece(0, 10, np.round(np.clip(sound, -1, 1) * 32767).astype("<i2"))
        e.run(5)
        self.assertFalse(e.decks[0]["flags"] & 4)
        self.assertGreater(e.decks[0]["at"], place)

    def test_what_cannot_be(self):
        e = Engine()
        e.track(0, noise(2))
        for bad in (b"", b"\1\0\0\0", struct.pack("<5I", 1, 2, 0, 0, 1) + bytes(PIECE * 4), struct.pack("<5I", 1, 0, 8192, 0, 1) + bytes(PIECE * 4), struct.pack("<5I", 1, 0, 0, 320, 1) + bytes(PIECE * 4),
                    struct.pack("<5I", 1, 0, 0, 0, 9) + bytes(PIECE * 4), struct.pack("<2I", 3, 5), struct.pack("<2IIf", 3, 1, 27, 0), struct.pack("<2IIf", 3, 1, 0, float("nan")),
                    struct.pack("<3If", 4, 0, 99, 0), struct.pack("<4I3f", 2, 0, 1, 1 << 30, 1, 1, 1)):
            self.assertEqual(e.send(bad), -1, bad[:20])
        e.act(0, PLAY)
        e.run(3)
        self.assertEqual(e.track(0, noise(1)), -1)  # not while it plays
        for what, value in ((LOOP, 0.25), (LOOP, -1), (LOOP, 100), (MIX, 0), (MIX, 1e6), *((w, v) for w in (JUMP, LOOP, PUSH, MIX) for v in (float("nan"), float("inf")))):
            self.assertEqual(e.act(0, what, value), -1, (what, value))
        self.assertEqual(e.send(struct.pack("<2I", 3, 0x20000000)), -1)  # 8 + 8 times that is 8 again in 32 bits
        for control in (FILTER, GAIN, ECHO, B + FILTER, CROSS, MASTER):
            self.assertEqual(e.set({control: 1.15}), -1)
        self.assertEqual(e.set({SPEED: 0.4}), -1)
        self.assertEqual(e.set({SPEED: 1.15}), 0)
        for beat, first, trim in ((0, 0, 1), (100, 0, 1), (1e9, 0, 1), (float("nan"), 0, 1), (24000, float("nan"), 1), (24000, 1e9, 1)):
            other = Engine()
            self.assertEqual(other.send(struct.pack("<4I3f", 2, 0, 1, 48000, beat, first, trim)), -1, (beat, first))

    def test_no_number_gets_out(self):
        """A track whose loudness is no number is silent, and the other deck goes on."""
        e = Engine()
        data = np.round(np.clip(noise(6, 0.5), -1, 1) * 32767).astype("<i2")
        e.number = 1
        e.send(struct.pack("<4I3f", 2, 0, 1, len(data), 24000, 0, float("nan")))  # no loudness at all
        for k in range(len(data) // PIECE):
            e.piece(0, k, data)
        e.track(1, tone(200, 6))
        e.set({ROOM: 1, B + ROOM: 1, CROSS: 0.5, FILTER: 1})
        e.act(0, PLAY)
        e.act(1, PLAY)
        self.assertLessEqual(np.abs(e.run(60)).max(), 0.8901)
        self.assertGreater(np.abs(e.run(20)).max(), 0.01)

    def test_the_last_step(self):
        """Poison in the memory of the mixer itself: no number and endless numbers in each place where sound waits, and a sound that is only too loud at the last step."""
        source = (DECKS / "decks.c").read_text()
        for bad in ("0.0f / 0.0f", "1.0f / 0.0f", "-1.0f / 0.0f", "1e38f", "only too loud", "only sick"):
            poison = f"""
void poison(void) {{ volatile float zero = 0; float v = {bad.replace("/ 0.0f", "/ zero")};
    for (int i = 0; i < 2; i++) {{ deck[i].svf[0][0] = deck[i].svf[1][1] = deck[i].low = deck[i].out = deck[i].echo_in = deck[i].room_in = deck[i].gate = deck[i].door = v;
        for (int k = 0; k < 2; k++) deck[i].split[k].low[0].z1 = deck[i].split[k].high[1].z2 = v; }}
    for (int i = 0; i < STEP; i++) ahead[i].l = ahead[i].r = v;
    line[3][100] = damp[2] = gain_was = need_was = master_was = v; }}"""
            if bad == "only too loud":
                poison = "\nvoid poison(void) { for (int i = 0; i < STEP; i++) ahead[i].l = ahead[i].r = 2; gain_was = need_was = 1; }"
            elif bad == "only sick":
                poison = "\nvoid poison(void) { deck[0].split[0].low[0].z1 = 0.0f / 0.0f; }"
            (WORK / "poisoned.c").write_text(source + poison)
            subprocess.run([os.environ.get("CLANG", "clang-19"), "-O2", "-shared", "-fPIC", "-w", "-Xclang", "-cl-single-precision-constant", "-I", WORK / "inc", "-o", WORK / "poisoned.so",
                            WORK / "poisoned.c", MOD / "unoq_signal.c", WORK / "host.c", "-lm"], check=True)
            with mock.patch.object(shutil, "copy", lambda a, b: shutil.copyfile(WORK / "poisoned.so", b)):
                e = Engine()
            if bad == "only sick":  # it forgets everything, but not with a click
                e.track(0, tone(100, 4, 0.5))
                e.act(0, PLAY)
                e.run(20)
                before = e.frame()[-3:]
                e.lib.poison()
                sound = np.concatenate([before, e.run(30)])[:, 0]
                self.assertLess(np.abs(np.diff(sound, 2)).max(), 0.02)  # down within 1 ms. A hard cut is 0.5
                self.assertGreater(np.abs(sound[-5000:]).max(), 0.3)
                continue
            for i in (0, 1):
                e.track(i, noise(4, 0.3, i))
                e.set({i * B + ROOM: 0.5, i * B + ECHO: 0.5, i * B + FILTER: 0.3, i * B + GATE: 0.5})
                e.act(i, PLAY)
            e.run(10)
            e.lib.poison()
            if bad == "only too loud":
                loud = np.abs(e.frame()).max()
                self.assertTrue(0.8895 < loud <= 0.8901, loud)
            with self.subTest(bad):
                self.assertLessEqual(np.abs(e.run(100)).max(), 0.8901)
                self.assertGreater(np.abs(e.run(20)).max(), 0.02)  # and the music comes back

    def test_a_piece_moves_to_another_slot(self):
        e, sound = Engine(), np.round(np.clip(noise(4), -1, 1) * 32767).astype("<i2")
        e.track(0, noise(4))
        put = lambda k, slot: e.send(struct.pack("<5I", 1, 0, k, slot, e.number) + sound[k * PIECE : (k + 1) * PIECE].tobytes())  # noqa: E731
        self.assertEqual((put(2, 100), put(30, 2)), (0, 0))  # 2 goes to slot 100, then its old slot gets piece 30
        e.act(0, PLAY)
        e.run(40)
        self.assertEqual((e.decks[0]["missed"], e.decks[0]["flags"] & 4), (0, 0))


class Music(unittest.TestCase):
    def test_tempo_and_first_beat(self):
        analyse = part("analyse")
        for bpm, first in ((120, 5000), (97.5, 20000), (129, 300)):
            beat = 60 / bpm * RATE
            sound = hits(beat, 60, first) + noise(60, 0.01)
            facts, columns = analyse.analyse(np.round(np.clip(sound, -1, 1) * 32767).astype(np.int16))
            self.assertAlmostEqual(facts["bpm"], bpm, delta=0.02)
            off = (facts["first"] - first) % beat
            self.assertLess(min(off, beat - off), 200)  # 4 ms
            self.assertEqual(columns.shape, (60 * 150, 3))

    def test_no_beat(self):
        analyse = part("analyse")
        facts, _ = analyse.analyse(np.zeros((RATE * 20, 2), np.int16))
        self.assertEqual((facts["bpm"], facts["beat"], facts["full"]), (0, 0, None))
        self.assertEqual(facts["samples"], RATE * 20)

    def test_files(self):
        try:
            ctypes.CDLL("libavformat.so.61")
        except OSError:
            self.skipTest("no FFmpeg 7 here")
        sound = np.round(tone(440, 2)[: RATE * 2] * 32767).astype("<i2")
        with wave.open(str(WORK / "a.wav"), "wb") as file:
            file.setnchannels(2), file.setsampwidth(2), file.setframerate(RATE), file.writeframes(sound.tobytes())
        run = lambda name: subprocess.run([sys.executable, DECKS / "decode.py", WORK / name, WORK / "out"], capture_output=True, text=True)  # noqa: E731
        self.assertEqual(run("a.wav").returncode, 0)
        self.assertEqual((WORK / "out").read_bytes(), sound.tobytes())
        for name, data in {"noise.mp3": os.urandom(50000), "empty.mp3": b"", "text.mp3": b"hello"}.items():
            (WORK / name).write_bytes(data)
            done = run(name)
            self.assertEqual(done.returncode, 3, done.stderr)
            self.assertIn("file", done.stderr)


class Shelf(unittest.TestCase):
    """The library, with a stand-in for the two programs that read a file."""

    def setUp(self):
        self.library = part("library")
        self.folder = Path(tempfile.mkdtemp(dir=WORK))
        self.told = []

        def run(program, *args):
            if Path(program).name == "decode.py":
                if b"bad" in Path(args[0]).read_bytes():
                    raise self.library.Refused("This file is not a supported audio format.")
                Path(args[1]).write_bytes(bytes(4000))
            else:
                Path(f"{args[1]}.json").write_text(json.dumps({"bpm": 120, "first": -5, "beat": 24000, "full": None, "samples": 1000}))
                Path(f"{args[1]}.wave").write_bytes(b"123")

        self.library._run = run
        self.shelf = self.library.Library(self.folder, (), self.told.append)

    def add(self, name, data):
        place = self.shelf.adding(name)
        place.write_bytes(data)
        return self.shelf.add(place, name)["id"]

    def wait(self, ident, key):
        end = time.monotonic() + 5
        while key not in self.shelf.tracks[ident] or ident in self.shelf.doing or not any(key in t for t in list(self.told)):  # until it has put everything away
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)
        return self.shelf.tracks[ident][key]

    def test_add_and_come_back(self):
        ident = self.add("../../My Beat.MP3", b"music")
        self.assertEqual(self.wait(ident, "bpm"), 120)
        self.assertEqual(self.shelf.tracks[ident]["name"], "My Beat")
        self.assertEqual(self.shelf.tracks[ident]["cues"][0], 0)
        self.assertEqual({p.parent for p in self.folder.glob("*.mp3")}, {self.folder})
        self.assertEqual(self.add("again.mp3", b"music"), ident)
        self.assertIn(ident, self.library.Library(self.folder).tracks)
        self.shelf.used = {ident}
        with self.assertRaises(self.library.Refused):
            self.shelf.remove(ident)
        self.shelf.used = set()
        self.shelf.remove(ident)
        self.assertEqual([p.name for p in self.folder.iterdir()], ["sound"])

    def test_bad_ones(self):
        with self.assertRaises(self.library.Refused):
            self.shelf.adding("x.exe")
        self.assertIn("not a supported audio format", self.wait(self.add("x.mp3", b"bad"), "wrong"))
        self.library.KEEP_FREE = 1 << 60
        with self.assertRaises(self.library.Refused):
            self.shelf.adding("x.mp3")

    def test_the_reader_lives_on(self):
        """A track is removed in the moment in which reading it fails."""
        real = self.library._run

        def run(program, *args):
            self.shelf.remove(next(iter(self.shelf.tracks)))
            raise self.library.Refused("no")

        self.library._run = run
        self.add("x.mp3", b"first")
        time.sleep(0.3)
        self.library._run = real
        self.assertEqual(self.wait(self.add("y.mp3", b"second"), "bpm"), 120)

    def test_a_deck_waits_for_no_other_track(self):
        """Four tracks lose their decoded sound. Two decks want theirs while another one is read: both are read at once, and none twice."""
        idents = [self.add(f"{n}.mp3", bytes([n])) for n in range(4)]
        for ident in idents:
            self.wait(ident, "bpm")
            (self.shelf.sound / f"{ident}.pcm").unlink()
        real, now, most, read, lock = self.library._run, [0], [0], [], threading.Lock()

        def slow(program, *args):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
                read.append(Path(args[0]).stem)
            time.sleep(0.3)
            real(program, *args)
            with lock:
                now[0] -= 1

        self.library._run = slow
        start = time.monotonic()
        for ident in (idents[0], idents[1], idents[2], idents[2]):
            self.shelf.need(ident)
        while not all((self.shelf.sound / f"{i}.pcm").is_file() for i in idents[:3]):
            self.assertLess(time.monotonic() - start, 0.8)
            time.sleep(0.01)
        time.sleep(0.4)
        self.assertEqual(sorted(read), sorted(idents[:3]))
        self.assertEqual(most[0], 3)

    def test_a_good_track_stays_good(self):
        """Something goes wrong once while a known track is decoded again. That is said, and the next try works."""
        ident, real = self.add("a.mp3", b"a"), self.library._run
        self.wait(ident, "bpm")
        (self.shelf.sound / f"{ident}.pcm").unlink()

        def run(program, *args):
            raise OSError("no space")

        self.library._run = run
        self.told.clear()
        self.shelf.need(ident)
        time.sleep(0.3)
        self.assertEqual([t.get("wrong") for t in self.told], ["This file cannot be read."])
        self.assertNotIn("wrong", self.shelf.tracks[ident])
        self.library._run = real
        self.shelf.need(ident)
        time.sleep(0.3)
        self.assertTrue(self.shelf.ready(ident))
        self.assertNotIn("wrong", self.told[-1])

    def test_a_restart_tries_again(self):
        real = self.library._run

        def run(program, *args):
            raise self.library.Refused("There is not enough storage.")

        self.library._run = run
        ident = self.add("a.mp3", b"a")
        self.assertEqual(self.wait(ident, "wrong"), "There is not enough storage.")
        self.library._run = real
        self.shelf = self.library.Library(self.folder, (), self.told.append)
        self.assertEqual(self.wait(ident, "bpm"), 120)

    def test_no_room_but_not_what_is_read_now(self):
        one, two = self.add("1.mp3", b"1"), self.add("2.mp3", b"2")
        self.wait(one, "bpm"), self.wait(two, "bpm")
        part = self.shelf.sound / f"{one}.part.pcm"
        part.write_bytes(b"half of it")
        self.shelf.doing.add(one)
        self.library.SOUND_MAX = 0
        self.shelf.ready_for(self.shelf.tracks[two])
        self.assertTrue(part.is_file())

    def test_removed_while_it_is_read(self):
        ident, real = self.add("a.mp3", b"a"), self.library._run
        self.wait(ident, "bpm")
        (self.shelf.sound / f"{ident}.pcm").unlink()

        def run(program, *args):
            real(program, *args)
            if Path(program).name == "decode.py":
                self.shelf.remove(ident)

        self.library._run = run
        self.shelf.need(ident)
        time.sleep(0.4)
        self.assertEqual([p.name for p in self.folder.rglob("*") if p.is_file()], [])

    def test_given(self):
        for one in self.library.given():
            self.assertTrue(Path(one["from"]).is_file(), one["name"])
            self.assertEqual(one["credit"], "CC0 1.0")
            self.assertTrue(90 <= one["bpm"] <= 130.01)
        self.assertGreaterEqual(len(self.library.given()), 6)


if __name__ == "__main__":
    unittest.main()
