# SPDX-License-Identifier: Apache-2.0
"""When does the music stop because nobody is there?"""

import importlib.util
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("listeners", ROOT / "src/embeddedandroid/dsp/listeners.py")
listeners = importlib.util.module_from_spec(spec)
spec.loader.exec_module(listeners)


class Alone(unittest.TestCase):
    """With a clock of its own: seconds pass at once."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.said, self.rested, self.sounds = [], 0, True
        self.who = self.fresh(Path(folder.name))

    def fresh(self, folder):
        who = listeners.Listeners(lambda: self.sounds, self.rest, folder, self.said.append)
        who.close()  # the test looks, not the thread
        return who

    def rest(self):
        self.rested, self.sounds = self.rested + 1, False

    def after(self, seconds):
        """Whether nobody is there after so many seconds."""
        for _ in range(4 * seconds):
            alone = self.who._alone(0.25)
        return alone

    def test_closed(self):
        self.who.here("a")
        self.who.gone("a", goodbye=True)
        self.assertFalse(self.after(4))
        self.assertTrue(self.after(2))

    def test_loaded_again(self):
        self.who.here("a")
        self.who.gone("a", goodbye=True)
        self.assertFalse(self.after(3))
        self.who.here("b")
        self.assertFalse(self.after(3600))

    def test_the_last_of_two(self):
        self.who.here("a")
        self.who.here("b", phone=True)
        self.who.gone("b", goodbye=True)
        self.assertFalse(self.after(3600))
        self.who.gone("a", goodbye=True)
        self.assertTrue(self.after(6))

    def test_lost_without_a_goodbye(self):
        for phone in (False, True):
            with self.subTest(phone=phone):
                self.who.here("a", phone)
                self.who.gone("a", goodbye=False)
                self.assertFalse(self.after(118))
                self.assertTrue(self.after(4))

    def test_goodbye_after_the_end_of_the_socket(self):
        """The two take different ways."""
        self.who.here("a")
        self.who.gone("a", goodbye=False)
        self.assertFalse(self.after(1))
        self.who.gone("a", goodbye=True)
        self.assertTrue(self.after(6))
        self.who.gone("a", goodbye=True)  # and once more, when it is long forgotten
        self.assertTrue(self.after(1))

    def test_phone_that_sleeps(self):
        """Its connection stays open, but it says nothing any more."""
        self.who.here("a", phone=True)
        self.assertFalse(self.after(100))
        self.who.here("a", phone=True)
        self.assertFalse(self.after(118))
        self.assertTrue(self.after(4))
        self.who.here("a", phone=True)  # awake again
        self.assertFalse(self.after(1))

    def test_phone_that_sleeps_and_then_loses_its_connection(self):
        """That gives it no more time."""
        self.who.here("a", phone=True)
        self.after(100)
        self.who.gone("a", goodbye=False)
        self.assertTrue(self.after(22))

    def test_computer_in_the_background(self):
        self.who.here("a")
        self.assertFalse(self.after(3600))

    def test_all_of_linux_stood_still(self):
        """No page could say anything in that time."""
        self.who.here("a", phone=True)
        self.assertFalse(self.who._alone(600))

    def test_switch(self):
        self.assertFalse(self.who.keep)
        self.who.keep_playing(True)
        self.assertTrue(self.fresh(self.who._file.parent).keep)  # also after a restart
        self.who.keep_playing(False)
        self.assertFalse(self.who.keep)
        self.assertEqual(self.said, [{"type": "keep", "on": True}, {"type": "keep", "on": False}])


class Thread(unittest.TestCase):
    def test_it_rests_once_and_not_with_the_switch(self):
        with tempfile.TemporaryDirectory() as folder:
            sounds, rested = [True], []

            def rest():
                rested.append(1)
                sounds[0] = False

            Path(folder, "keep-playing").touch()
            who = listeners.Listeners(lambda: sounds[0], rest, Path(folder), lambda m: None)
            self.addCleanup(who.close)
            time.sleep(0.8)
            self.assertEqual(rested, [])
            who.keep_playing(False)
            time.sleep(0.8)
            self.assertEqual(rested, [1])
            who.here("a")
            sounds[0] = True
            time.sleep(0.8)
            self.assertEqual(rested, [1])


if __name__ == "__main__":
    unittest.main()
