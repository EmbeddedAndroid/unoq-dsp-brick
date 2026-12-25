# SPDX-License-Identifier: Apache-2.0
"""Beat the Board without a board: beat.c compiled for this computer, and the Python half on top of it."""
import ctypes
import hashlib
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src/embeddedandroid/dsp/demos"))
import beat  # noqa: E402

CLANG = os.environ.get("CLANG", "clang-19")


@unittest.skipUnless(subprocess.run(["which", CLANG], capture_output=True).returncode == 0, "no clang")
class Game(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.dir.cleanup)
        so, stub = Path(cls.dir.name, "beat.so"), Path(cls.dir.name, "stub.c")
        stub.write_text("#include <stdint.h>\nuint32_t dsp_micros(void) { static uint32_t t; return t += 7; }\n")
        subprocess.run([CLANG, "-O2", "-Wall", "-Werror", "-fPIC", "-shared", "-Wl,-Bsymbolic", "-funsigned-char", "-Xclang", "-cl-single-precision-constant", "-idirafter", REPO / "fw/app/include/mod",
                        "-o", so, REPO / "src/embeddedandroid/dsp/demos/beat.c", stub, "-lm"], check=True)
        cls.dsp = ctypes.CDLL(str(so))

    def call(self, data):
        out = ctypes.create_string_buffer(32752)
        n = self.dsp.process(data, len(data), out, len(out))
        if n < 0:
            raise ValueError(n)
        return out.raw[:n]

    def tell(self, m):
        self.told.append(m)

    def lamps(self, led):
        self.led = led

    def setUp(self):
        self.told = []
        self.demo = beat.Demo(self)
        self.demo.loaded({"dsp": 1, "linux": 1})
        self.addCleanup(self.demo.stop)

    def rounds(self, n, player):
        """player gets what the page knows of the last round."""
        for _ in range(n):
            self.demo.play(player(self.demo.last), self.demo.now["lock"])
        return self.demo.now["hits"] / self.demo.now["rounds"]

    def test_the_lock_holds(self):
        rnd = random.Random(1)
        for _ in range(200):
            lock = self.demo.now["lock"]
            self.demo.play(rnd.randrange(3), lock)
            last = self.demo.last
            self.assertEqual(last["lock"], lock)
            self.assertEqual(hashlib.sha256(f"{beat.MOVES[last['board']]} {last['salt']}".encode()).hexdigest(), lock)
            self.assertEqual(last["result"], (last["you"] - last["board"]) % 3)
            self.assertEqual(last["board"], (last["guess"] + 1) % 3)

    def test_salts_do_not_repeat(self):
        self.assertEqual(len({(self.rounds(1, lambda _: 0), self.demo.last["salt"])[1] for _ in range(300)}), 300)

    def test_a_tap_needs_the_lock(self):
        lock = self.demo.now["lock"]
        for move, key in ((0, ""), (0, None), (0, "0" * 64), (3, lock), (-1, lock), ("0", lock), (None, lock), (True, lock), (1.0, lock)):
            self.demo.ask({"do": "beat_play", "move": move, "lock": key})
        self.assertEqual(self.demo.now["rounds"], 0)
        self.demo.ask({"do": "beat_play", "move": 1, "lock": lock})
        self.demo.ask({"do": "beat_play", "move": 1, "lock": lock})  # a second page, or a second tap
        self.assertEqual(self.demo.now["rounds"], 1)

    def test_an_old_lock_picture_does_not_come_late(self):
        self.rounds(1, lambda _: 0)
        of, _ = self.demo.now, self.rounds(1, lambda _: 1)
        self.demo._lock_again(of)
        self.assertEqual(self.led, self.demo.now["show"])
        self.demo._lock_again(self.demo.now)
        self.assertEqual(self.led, self.demo.now["wait"])

    def test_equal_guesses_are_drawn_by_lot(self):
        first = [0, 0, 0]
        for _ in range(3000):
            self.demo.new()
            self.demo.play(0, self.demo.now["lock"])
            first[self.demo.last["guess"]] += 1
        self.assertLess(max(first) - min(first), 200)

    def test_luck_stays_luck(self):
        rnd = random.Random(2)
        self.assertAlmostEqual(self.rounds(3000, lambda _: rnd.randrange(3)), 1 / 3, delta=0.03)

    def test_it_learns_habits(self):
        rnd = random.Random(3)

        def after_a_loss(last):  # 70 % of the time
            return (last["you"] + 1) % 3 if last and last["result"] == 2 and rnd.random() < 0.7 else rnd.randrange(3)

        for name, player, least in (("always rock", lambda _: 0, 0.9), ("in a circle", lambda last: (last["you"] + 1) % 3 if last else 0, 0.85), ("after a loss", after_a_loss, 0.38)):
            with self.subTest(name):
                self.demo.new()
                self.assertGreater(self.rounds(150, player), least)

    def test_it_says_what_it_noticed(self):
        self.rounds(30, lambda _: 0)
        self.assertRegex(self.demo.now["habit"], "^(After|You often).*(rock|same move).*of")
        self.demo.new()
        self.assertIsNone(self.demo.now["habit"])
        self.assertEqual((self.demo.now["rounds"], self.demo.past), (0, ""))

    def test_nonsense_for_the_dsp(self):
        for data in (b"", bytes(39), bytes(41), beat.ASK.pack(1, 3, bytes(32)), beat.ASK.pack(1, -1, bytes(32))):
            self.assertRaises(ValueError, self.call, data)


if __name__ == "__main__":
    unittest.main()
