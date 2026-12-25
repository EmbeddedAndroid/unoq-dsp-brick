# SPDX-License-Identifier: Apache-2.0
"""The sound of the program on a speaker of the board: USB, Bluetooth, or what else PipeWire has."""

import json
import subprocess
import threading

np = None  # numpy starts threads, and the app with all demos has to fork before that. So a Speaker loads it
RATE = 48000
PERIOD = RATE // 100  # what goes out at once
READY = 6 * PERIOD  # so much waits before it starts: a frame has 2 of them and may be late
MOST = 20 * PERIOD
FADE = RATE // 5  # samples from silence to all of it: somebody may wear headphones


def outputs():
    """[(name for PipeWire, name for people)] of all speakers that Linux has now."""
    try:
        things = json.loads(subprocess.run(["pw-dump"], capture_output=True, timeout=10, check=True).stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    found = []
    for thing in things:
        props = (thing.get("info") or {}).get("props") or {}
        name = props.get("node.name")
        if props.get("media.class") == "Audio/Sink" and name and name != "auto_null":  # that one is no speaker
            found.append((name, props.get("node.description") or props.get("node.nick") or name))
    return found


def _device(name):
    import alsaaudio

    return alsaaudio.PCM(type=alsaaudio.PCM_PLAYBACK, mode=alsaaudio.PCM_NORMAL, device=f"pipewire:NODE={name}", rate=RATE, channels=1,
                         format=alsaaudio.PCM_FORMAT_S16_LE, periodsize=PERIOD, periods=3)


class Speaker:
    """Plays blocks as they come. The clock of the speaker sets the pace, so what waits is kept at the same length."""

    def __init__(self, name, loud=0.8, _open=_device):
        global np
        import numpy as np

        self.gaps = self.cut = 0  # how often it had nothing to play, and too much
        self.error = None  # why it plays no more
        self._loud, self._played = loud, 0
        self._waits, self._flows, self._mean = np.zeros(0, np.int16), False, READY
        self._lock, self._closed = threading.Lock(), threading.Event()
        self._pcm = _open(name)
        self._thread = threading.Thread(target=self._play, daemon=True, name="speaker")
        self._thread.start()

    @property
    def waits_ms(self):
        return len(self._waits) * 1000 / RATE

    def put(self, samples):
        """The next samples, 16 bit, as bytes."""
        with self._lock:
            self._waits = np.concatenate((self._waits, np.frombuffer(samples, np.int16)))
            if len(self._waits) > MOST:  # the speaker stood still
                self._waits = self._waits[-READY:]
                self.cut += 1

    def close(self):
        self._closed.set()
        self._thread.join(2)

    def _next(self):
        """One period. Its speed follows the clock of the speaker: a sample more or less, which nobody hears."""
        with self._lock:
            have, take = len(self._waits), PERIOD
            if self._flows:
                self._mean += (have - self._mean) / 100
                take += (self._mean > READY + PERIOD) - (self._mean < READY - PERIOD)
            if have < (take if self._flows else READY):
                self.gaps += self._flows
                self._flows, self._mean = False, READY
                return bytes(2 * PERIOD)
            self._flows = True
            piece, self._waits = self._waits[:take], self._waits[take:]
        if take != PERIOD:
            piece = np.interp(np.linspace(0, take - 1, PERIOD), np.arange(take), piece)
        loud = self._loud
        if self._played < FADE:
            loud = loud * np.minimum(np.arange(self._played, self._played + PERIOD) / FADE, 1)
            self._played += PERIOD
        return np.rint(piece * loud).astype(np.int16).tobytes()

    def _play(self):
        try:
            while not self._closed.is_set():
                self._pcm.write(self._next())
        except Exception as e:  # unplugged
            self.error = e
        finally:
            self._pcm.close()
