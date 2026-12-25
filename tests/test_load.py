# SPDX-License-Identifier: Apache-2.0
"""load.py with the files of a board that does not exist."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("load", Path(__file__).resolve().parent.parent / "src/embeddedandroid/dsp/load.py")
load = importlib.util.module_from_spec(spec)
spec.loader.exec_module(load)

GPU, VIDEO = (f"bus/platform/devices/{name}/power/runtime_active_time" for name in (load.GPU, load.VIDEO))


class LoadTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.at, self.now = Path(d.name), 100.0
        clock = mock.patch.object(load.time, "monotonic", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def put(self, **files):
        for name, text in files.items():
            file = self.at / name.replace("__", "/")
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(f"{text}\n")

    def cores(self, *times):
        self.put(stat="cpu 9 9 9 9 9 9 9 9 0 0\n" + "\n".join(f"cpu{i} {' '.join(map(str, t))} 0 0" for i, t in enumerate(times)) + "\nintr 5\nctxt 7")

    def test_cores(self):
        """user nice system idle iowait irq softirq steal, in hundredths of a second"""
        self.cores([10, 0, 5, 100, 50, 0, 0, 0], [0] * 8)
        look = load.Load(self.at, self.at).look
        self.cores([35, 5, 15, 140, 70, 0, 0, 0], [0, 0, 0, 100, 0, 0, 0, 0])
        self.assertEqual(look()["cpu"], [40, 0])  # 40 of 100. Waiting for the disk is no work
        self.assertEqual(look()["cpu"], [0, 0])  # no time has gone by
        self.cores([35, 5, 15, 140, 70, 0, 0, 0], [0, 0, 50, 100, 0, 25, 25, 0])
        self.assertEqual(look()["cpu"], [0, 100])

    def test_time_awake(self):
        self.put(**{GPU: 6000, VIDEO: 40})
        look = load.Load(self.at, self.at).look
        self.now += 2
        self.put(**{GPU: 6500})
        got = look()
        self.assertEqual((got["gpu"], got["video"]), (25, 0))
        self.now += 1
        self.put(**{GPU: 7510})  # two clocks are never the same
        self.assertEqual(look()["gpu"], 100)

    def test_clock_and_heat(self):
        self.put(**{"devices/system/cpu/cpufreq/policy0/scaling_cur_freq": 2016000, f"class/devfreq/{load.GPU}/cur_freq": 355200000,
                    "class/thermal/thermal_zone4/type": "cpuss0-thermal", "class/thermal/thermal_zone4/temp": 41600,
                    "class/thermal/thermal_zone10/type": "gpu-thermal", "class/thermal/thermal_zone10/temp": 39400})
        got = load.Load(self.at, self.at).look()
        self.assertEqual([got[k] for k in ("cpu_mhz", "gpu_mhz", "cpu_heat", "gpu_heat")], [2016, 355, 42, 39])

    def test_another_board(self):
        """What Linux does not say stays unknown. Nothing is made up."""
        look = load.Load(self.at, self.at).look
        self.now += 1
        self.assertEqual(look(), {"cpu": [], **dict.fromkeys(("cpu_mhz", "cpu_heat", "gpu", "gpu_mhz", "gpu_heat", "video"))})


if __name__ == "__main__":
    unittest.main()
