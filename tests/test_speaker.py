# SPDX-License-Identifier: Apache-2.0
"""The sound on the board itself: speakers of PipeWire, and what the display says."""
import importlib.util
import json
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np


def alone(name):
    """A module of the brick without the rest of it, that needs Arduino's packages."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent.parent / f"src/embeddedandroid/dsp/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


display, speaker = alone("display"), alone("speaker")


class Pcm:
    """A speaker with a clock of its own. rate: how fast that is."""

    def __init__(self, rate=1.0):
        self.got, self.rate, self.due, self.closed, self.fails = [], rate, time.monotonic(), False, False

    def write(self, data):
        if self.fails:
            raise OSError("unplugged")
        self.got.append(np.frombuffer(data, np.int16))
        self.due += len(data) / 2 / speaker.RATE / self.rate
        time.sleep(max(0, self.due - time.monotonic()))

    def close(self):
        self.closed = True


class Speaker(unittest.TestCase):
    def play(self, seconds, rate=1.0, late=()):
        pcm = Pcm(rate)
        s = speaker.Speaker("x", 1.0, lambda _: pcm)
        self.addCleanup(s.close)
        noise = np.random.default_rng(1).integers(1, 9000, int(seconds * 50) * 960).astype(np.int16)  # never 0
        start = time.monotonic()
        for i in range(len(noise) // 960):
            time.sleep(max(0, start + i * 0.02 + 0.03 * (i in late) - time.monotonic()))
            s.put(noise[i * 960:(i + 1) * 960].tobytes())
        self.most = s.waits_ms
        time.sleep(0.2)
        s.close()
        return s, pcm, noise, np.concatenate(pcm.got)

    def test_each_sample(self):
        s, _, noise, out = self.play(1)
        heard = out[np.flatnonzero(out)[0] // speaker.PERIOD * speaker.PERIOD:]  # the first ones are too soft to see
        same = len(noise) - speaker.PERIOD  # what does not fill a period at the end stays
        fade = speaker.FADE
        np.testing.assert_array_equal(heard[fade:same], noise[fade:same])

    def test_starts_softly(self):
        _, _, noise, out = self.play(0.6)
        heard = out[np.flatnonzero(out)[0]:]
        part = speaker.FADE // 10
        self.assertLess(np.abs(heard[:part]).max(), 0.12 * np.abs(noise).max())

    def test_a_late_frame_leaves_no_gap(self):
        s, *_ = self.play(1, late=(20, 30))
        self.assertLessEqual(s.gaps, 1)  # the end

    def test_a_clock_that_is_not_ours(self):
        for rate in (0.998, 1.002):
            with self.subTest(rate=rate):
                s, *_ = self.play(6, rate)
                self.assertLessEqual(s.gaps, 1)
                self.assertEqual(s.cut, 0)
                self.assertLess(abs(self.most - 60), 35)

    def test_unplugged(self):
        pcm = Pcm()
        s = speaker.Speaker("x", 1.0, lambda _: pcm)
        pcm.fails = True
        time.sleep(0.1)
        s.put(bytes(1920))
        self.assertIsInstance(s.error, OSError)
        self.assertTrue(pcm.closed)

    def test_list(self):
        def sink(name, text, kind="Audio/Sink"):
            return {"info": {"props": {"media.class": kind, "node.name": name, "node.description": text}}}

        things = [sink("auto_null", "Dummy Output"), sink("bluez_output.1", "My Box"), sink("alsa_input.usb", "Mic", "Audio/Source"),
                  sink("alsa_output.usb-1", "Headset"), {"info": None}, {}]
        with mock.patch.object(subprocess, "run", return_value=mock.Mock(stdout=json.dumps(things).encode())):
            self.assertEqual(speaker.outputs(), [("bluez_output.1", "My Box"), ("alsa_output.usb-1", "Headset")])
        for trouble in (FileNotFoundError(), subprocess.TimeoutExpired("pw-dump", 10), subprocess.CalledProcessError(1, "pw-dump")):
            with mock.patch.object(subprocess, "run", side_effect=trouble):
                self.assertEqual(speaker.outputs(), [])


class Display(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.drm, self.sound = Path(d.name, "drm"), Path(d.name, "sound")
        self.port = self.drm / "card0-DP-1"
        self.port.mkdir(parents=True)
        (self.sound / "card0").mkdir(parents=True)
        p = mock.patch.multiple(display, DRM=self.drm, SOUND=self.sound)
        p.start()
        self.addCleanup(p.stop)

    def edid(self, status, *blocks):
        (self.port / "status").write_text(status + "\n")
        (self.port / "edid").write_bytes(bytes(128) + b"".join(bytes(b).ljust(128, b"\0") for b in blocks))

    def test_takes_sound(self):
        for want, status, blocks in ((None, "disconnected", []), (False, "connected", []), (False, "connected", [(2, 3, 4, 0)]),
                                     (True, "connected", [(2, 3, 4, 0x40)]), (True, "connected", [(0x70, 0, 0, 0), (2, 3, 4, 0xC0)]),
                                     (False, "connected", [(0x70, 0, 0, 0x40)])):
            with self.subTest(want=want, blocks=blocks):
                self.edid(status, *blocks)
                self.assertIs(display.takes_sound(), want)

    def test_opened_once(self):
        ran = []

        def run(command, **_):
            ran.append(command)
            return mock.Mock(stdout="  : values=off", stderr="busy", returncode=0)

        self.edid("connected", (2, 3, 4, 0x40))
        with mock.patch.object(subprocess, "run", run):
            (self.sound / "card0/id").write_text("Headset\n")
            self.assertIn("taken before", display.open_once())
            self.assertEqual(ran, [])
            (self.sound / "card0/id").write_text(display.CARD + "\n")
            self.assertEqual(display.open_once(), "ready")
        self.assertEqual([c[-1] for c in ran], [display.ROUTE, "on", "/dev/zero", "off"])
        self.assertIn("S24_LE", ran[2])

    def test_a_newer_kernel(self):
        ran = []

        def run(command, **_):
            ran.append(command)
            return mock.Mock(stdout="", stderr="Sample format non available", returncode="S24_LE" in command)

        self.edid("connected", (2, 3, 4, 0x40))
        (self.sound / "card0/id").write_text(display.CARD)
        with mock.patch.object(subprocess, "run", run):
            self.assertEqual(display.open_once(), "ready")
        self.assertEqual([c[c.index("-f") + 1] for c in ran if c[0] == "aplay"], ["S24_LE", "S32_LE"])

    def test_never_in_the_way(self):
        self.edid("connected", (2, 3, 4, 0x40))
        (self.sound / "card0/id").write_text(display.CARD)
        for trouble in (FileNotFoundError("aplay"), subprocess.TimeoutExpired("aplay", 10)):
            with mock.patch.object(subprocess, "run", side_effect=trouble):
                self.assertIn(type(trouble).__name__, display.open_once())


if __name__ == "__main__":
    unittest.main()
