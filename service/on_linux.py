# SPDX-License-Identifier: Apache-2.0
"""Runs a program on Linux instead of the DSP, to compare the two. linux.c is the other half."""
import ctypes
import errno
import io
import mmap
import os
import signal
import subprocess
import time
from pathlib import Path

import uqd

RUNNER = Path(os.environ.get("UNOQ_DSP_LINUX", Path(__file__).parent / "linux"))
HALF, LOG, NAME = 32752, 4096, 128  # HALF is what the DSP has too


class _Param(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char * NAME), *((n, ctypes.c_float) for n in ("set", "start", "min", "max"))]


class _Shared(ctypes.Structure):  # struct shared
    _fields_ = [("status", ctypes.c_int32), *((n, ctypes.c_uint32) for n in ("seq", "length", "us", "missed", "period", "size", "call")),
                ("result", ctypes.c_int32), *((n, ctypes.c_uint32) for n in ("call_us", "logged", "frames", "params")),
                ("param", _Param * uqd.PARAMS), ("log", ctypes.c_ubyte * LOG),
                *((n, ctypes.c_ubyte * (HALF + 16)) for n in ("frame", "input", "out"))]


def _params(obj):
    from elftools.elf.elffile import ELFFile

    symbols = ELFFile(io.BytesIO(obj)).get_section_by_name(".dynsym").iter_symbols()
    return [s.name.encode() for s in symbols if s.name.startswith("dsp_param_") and s["st_shndx"] != "SHN_UNDEF"]


class Linux:
    """Has the methods of uqd.Dsp that a program needs. A process of its own runs the code, with no rights."""

    half = HALF

    def __init__(self):
        self.child = None
        self._new()

    def _new(self):
        self._fd = os.memfd_create("shared")
        os.ftruncate(self._fd, ctypes.sizeof(_Shared))
        self._map = mmap.mmap(self._fd, 0)
        self.shared, self._read, self._stuck = _Shared.from_buffer(self._map), 0, None
        self._over = None

    def load(self, obj, deadline_ms=1000):
        self.unload()
        s, names = self.shared, _params(obj)
        if len(names) > uqd.PARAMS:
            raise uqd.DspError(errno.E2BIG, f"more than {uqd.PARAMS} parameters")
        if any(len(name) >= NAME for name in names):
            raise uqd.DspError(errno.E2BIG, "the name of a parameter is too long for Linux")
        s.params = len(names)
        for p, name in zip(s.param, names):
            p.name = name
        code = os.memfd_create("code")
        try:
            os.write(code, obj)
            who = {"user": 65534, "group": 65534, "extra_groups": []} if os.getuid() == 0 else {}
            self.child = subprocess.Popen(["prlimit", f"--as={1 << 28}", "--core=0", "--nofile=16", RUNNER, str(self._fd), str(code)],
                                          pass_fds=(self._fd, code), stdin=subprocess.DEVNULL, env={}, cwd="/", **who)
        finally:
            os.close(code)
        self._wait(lambda: s.status == 0, deadline_ms + 1000)  # the process needs some time to start too
        if s.status < 0:
            raise uqd.DspError(-s.status, "refused the object (-61)" if s.status == -errno.ENODATA else f"setup returned {s.status}")
        return {n.decode()[10:]: (i, p.start, p.min, p.max) for i, (n, p) in enumerate(zip(names, s.param))}

    def _wait(self, goes_on, ms):
        """Raises when the code crashes or takes longer than ms."""
        end = time.monotonic() + ms / 1000
        while goes_on():
            if self.child is None or self.child.poll() is not None:
                if goes_on():  # and has not finished between the two looks
                    self._crashed()
                return
            if time.monotonic() > end:
                self._hangs(ms)
            time.sleep(0.0005)

    def _hangs(self, ms):
        self.unload()
        self._over = errno.ETIMEDOUT, f"stopped: did not return within {ms} ms"
        self._crashed()

    def _crashed(self):
        if not self._over:  # who asks next, before the next load, gets the same answer
            why = self.child.returncode if self.child else 0
            self._over = errno.EFAULT, "ended: " + {-signal.SIGSEGV: "it used memory that does not exist.", -signal.SIGFPE: "it divided by zero.",
                                                    -signal.SIGSYS: "it asked for something that the DSP does not have."}.get(why, "Linux stopped it.")
        self.child = None
        raise uqd.DspError(*self._over)

    def unload(self):
        self.close()
        self._new()

    def close(self):
        if self.child:
            self.child.kill()
            self.child.wait()
            self.child = None
        os.close(self._fd)

    def set_param(self, index, value):
        self.shared.param[index].set = value

    def start(self, period_us, size):
        if not self.shared.frames:
            raise uqd.DspError(errno.ENOENT, "the module has no frame function")
        self.shared.size, self.shared.period = size, period_us

    def stop(self):
        self.shared.period = 0

    def call(self, data=b"", deadline_ms=1000):
        s = self.shared
        if s.period:
            raise uqd.DspError(errno.EBUSY, "stop the stream first")
        if len(data) > HALF:
            raise uqd.DspError(errno.EMSGSIZE, f"at most {HALF} bytes per call")
        ctypes.memmove(s.input, bytes(data), len(data))
        s.call = len(data) + 1
        self._wait(lambda: s.call, deadline_ms)
        self._fits(s.result, HALF)
        return ctypes.string_at(s.out, s.result), s.call_us

    @staticmethod
    def _fits(length, room):
        if length < 0:
            raise uqd.DspError(-length, f"returned {length}")
        if length > room:
            raise uqd.DspError(errno.EOVERFLOW, f"returned {length} bytes, only {room} fit")

    def frame(self):
        """The newest frame like Dsp.frame()"""
        s = self.shared
        if s.status < 0:
            self._fits(s.status, 0)
        if self.child is None or self.child.poll() is not None:
            self._crashed()
        for _ in range(10):
            seq, now = s.seq, time.monotonic()
            if seq % 2 == 0:
                self._stuck = None
                if seq == 0:
                    return None
                length = s.length
                out = seq // 2, ctypes.string_at(s.frame, min(length, HALF)), s.us, s.missed
                if s.seq == seq:
                    self._fits(length, s.size)
                    return out
            elif self._stuck is None or self._stuck[0] != seq:
                self._stuck = seq, now
            elif now - self._stuck[1] > 1:
                self._hangs(1000)
            time.sleep(0.0001)
        raise uqd.Torn

    def info(self):
        """Like that of the DSP: if frame() hangs, the answer comes after it was stopped."""
        while self.shared.seq % 2:
            try:
                self.frame()
            except uqd.Torn:
                pass
        return {}

    def log(self):
        head, log = self.shared.logged, self.shared.log
        text = bytes(log[i % LOG] for i in range(max(self._read, head - LOG), head))
        self._read = head
        return text.decode(errors="replace").splitlines()
