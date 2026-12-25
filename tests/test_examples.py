# SPDX-License-Identifier: Apache-2.0
"""Python of the examples, with a stand-in for App Lab and the brick."""
import re
import runpy
import sys
import unittest
from pathlib import Path
from unittest import mock

APPS = Path(__file__).parent.parent / "examples"


class SteadyBeat(unittest.TestCase):
    def test_busy_leaves_no_process_behind(self):
        fakes = {name: mock.MagicMock() for name in (
            "arduino", "arduino.app_bricks", "arduino.app_bricks.web_ui", "arduino.app_utils", "embeddedandroid", "embeddedandroid.dsp")}
        with mock.patch.dict(sys.modules, fakes), mock.patch("multiprocessing.Process"), mock.patch("threading.Thread"):
            app = runpy.run_path(str(APPS / "steady-beat/python/main.py"))
        self.assertEqual(app["busy"](True), {"busy": True})
        started = list(app["helpers"])
        self.assertEqual(len(started), 8)
        app["busy"](False)
        self.assertEqual(app["helpers"], [])
        self.assertTrue(all(p.returncode is not None for p in started))  # None: a zombie that nobody waited for


class Libraries(unittest.TestCase):
    def test_all_come_with_the_example(self):
        """All that the platform of the UNO Q asks for. With one of them missing, App Lab looks into its index at each start, and that can fail. package/libraries.py looks at the versions."""
        sketches = sorted(APPS.glob("*/sketch"))
        self.assertEqual(len(sketches), 5)
        for sketch in sketches:
            with self.subTest(sketch.parent.name):
                dirs = re.findall(r"- dir: (\S+)", (sketch / "sketch.yaml").read_text())
                self.assertEqual({Path(d).name for d in dirs}, {"Arduino_RouterBridge", "Arduino_RPClite", "MsgPack", "DebugLog", "ArxTypeTraits", "ArxContainer"})
                for d in dirs:
                    self.assertIn(f"name={Path(d).name}\n", (sketch / d / "library.properties").read_text())
                    self.assertTrue((sketch / d / "LICENSE").is_file())
                for file in (APPS / "studio/libraries").rglob("*"):  # all examples have the same
                    if file.is_file():
                        self.assertEqual(file.read_bytes(), (sketch.parent / "libraries" / file.relative_to(APPS / "studio/libraries")).read_bytes(), file)


if __name__ == "__main__":
    unittest.main()
