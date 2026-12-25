# SPDX-License-Identifier: Apache-2.0
"""How busy the processors of the board are, from what Linux counts itself. Nothing here is estimated."""
import time
from pathlib import Path

GPU, VIDEO = "5900000.gpu", "5a00000.video-codec"


class Load:
    """Each look() tells what happened since the one before."""

    def __init__(self, proc="/proc", sys="/sys"):
        self._proc, self._sys = Path(proc), Path(sys)
        self._cores, self._heat = None, {}
        for zone in sorted(self._sys.glob("class/thermal/thermal_zone*")):
            self._heat[self._read(zone / "type")] = zone / "temp"
        self._awake, self._at = {}, 0.0
        self.look()

    @staticmethod
    def _read(path):
        try:
            return Path(path).read_text().strip()
        except OSError:
            return ""

    def _number(self, path):
        text = self._read(path)
        return int(text) if text.lstrip("-").isdigit() else None

    def look(self):
        now, before = time.monotonic(), self._at
        self._at = now
        cores, busy = self._times(), []
        for new, old in zip(cores, self._cores or cores):
            total = sum(new) - sum(old)
            idle = new[3] + new[4] - old[3] - old[4]  # waiting for the disk is no work
            busy.append(round(100 * (total - idle) / total) if total > 0 else 0)
        self._cores = cores
        return {"cpu": busy, "cpu_mhz": self._mhz("devices/system/cpu/cpufreq/policy0/scaling_cur_freq", 1000), "cpu_heat": self._degrees("cpuss0-thermal"),
                "gpu": self._time_awake(GPU, now - before), "gpu_mhz": self._mhz(f"class/devfreq/{GPU}/cur_freq", 1_000_000),
                "gpu_heat": self._degrees("gpu-thermal"), "video": self._time_awake(VIDEO, now - before)}

    def _times(self):
        """Of each core: user, nice, system, idle, iowait, irq, softirq, steal."""
        return [[int(n) for n in line.split()[1:9]] for line in self._read(self._proc / "stat").splitlines() if line.startswith("cpu") and line[3].isdigit()]

    def _time_awake(self, device, seconds):
        """Percent of the time that the device had power. Linux does not count how hard it works. None: there is no such device."""
        ms = self._number(self._sys / "bus/platform/devices" / device / "power/runtime_active_time")
        old, self._awake[device] = self._awake.get(device), ms
        if ms is None or old is None:
            return None
        return min(round((ms - old) / (10 * seconds)), 100)

    def _mhz(self, file, divisor):
        value = self._number(self._sys / file)
        return value and round(value / divisor)

    def _degrees(self, zone):
        value = zone in self._heat and self._number(self._heat[zone])
        return round(value / 1000) if value else None
