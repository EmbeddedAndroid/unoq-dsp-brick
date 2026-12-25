# SPDX-License-Identifier: Apache-2.0
"""Start the resident DSP firmware and talk to it through its shared memory item.

Linux maps SMEM as device memory: every access is an aligned word or a byte.
One process owns the DSP: take_lock() first.
"""

import errno
import fcntl
import mmap
import os
import struct
import threading
import time
import zlib
from pathlib import Path

SMEM_BASE, SMEM_SIZE = 0x46000000, 0x200000
ITEM, MAGIC, ABI = 511, 0x31445155, 1
CMD, RSP, PARAM, FRAME, LOG_HEAD, LOG, DATA = 128, 256, 512, 576, 596, 1024, 2048
LOG_SIZE, TEXT, PARAMS = 1024, 128, 16
PING, WRITE, LOAD, UNLOAD, CALL, START, STOP, CLOCK, INFO, PARAM_INFO, SPEAKER, FEED = range(1, 13)
IMAGE_MAX = 256 * 1024
REMOTEPROC = "ab00000.remoteproc"
# newlib numbers of the firmware that differ on Linux
ERRNO = {77: errno.EBADMSG, 88: errno.ENOSYS, 116: errno.ETIMEDOUT, 134: errno.ENOTSUP, 139: errno.EOVERFLOW}


class DspError(RuntimeError):
    """The DSP answered with an error. code is a positive errno."""

    plain, kind = "", "code"  # the same for the user, set while the code that failed is still known

    def __init__(self, code, text=""):
        self.code = code
        super().__init__(text or os.strerror(code))


class Gone(DspError):
    """The firmware does not answer."""

    def __init__(self, text):
        super().__init__(errno.ENODEV, text)


class Missing(Gone):
    """Linux has no DSP to offer. Starting again does not help."""


class Stuck(Missing):
    """Linux hangs in the change of the firmware. Neither a new start of the app nor a restart from the desktop helps while thread waits."""

    def __init__(self, thread):
        super().__init__("a sound driver of Linux has crashed. Unplug the board, wait a moment and plug it in again. A restart from the desktop would hang")
        self.thread = thread


class Torn(DspError):
    """The DSP wrote the next frame before this one was read."""

    def __init__(self):
        super().__init__(errno.EAGAIN)


def answer_error(status, text):
    """The exception for a negative status of the DSP."""
    if -status == errno.ENODEV:
        return Gone(text or "the DSP started again")
    return DspError(ERRNO.get(-status, -status), text)


def take_lock(path):
    """The lock file of the one process that uses the DSP. Keep it open for as long as that lasts."""
    file = open(path, "w")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        file.close()
        raise DspError(errno.EBUSY, "another program is using the DSP") from None
    return file


def sound_drivers_loaded():
    """Linux has the drivers of the onboard sound, so the sound works or starts soon."""
    return any(l.startswith("q6afe_clocks ") for l in Path("/proc/modules").read_text().splitlines())


def unbind(driver, device, timeout):
    """A driver of Linux can crash while it lets go (docs/reset.md). Then the write never returns, so it gets a thread of its own."""
    failed = []

    def write():
        try:
            (driver / "unbind").write_text(device)
        except OSError as e:
            failed.append(e)

    t = threading.Thread(target=write, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise Stuck(t)
    if failed:
        raise failed[0]


def start_firmware(image, sysfs="/sys", run="/run/unoq-dsp", host_run="/run/unoq-dsp", timeout=10):
    """Boot image on the DSP in place of whatever runs there now. The onboard sound stops until the board starts again.

    Restarting the DSP under the sound drivers crashes Linux (docs/reset.md). All of them depend on the remoteproc device:
    unbinding its driver makes Linux let go of them first, in order, while the old firmware still answers. Then it stops the
    DSP, and binding it again boots the first match in firmware_class.path.

    Nothing is written to disk: the next start of the board brings back the
    stock firmware. run is host_run as seen from a container.
    """
    bus = Path(sysfs, "bus/platform")
    dev = bus / "devices" / REMOTEPROC
    drv = bus / "drivers/qcom_q6v5_pas"
    search = Path(sysfs, "module/firmware_class/parameters/path")
    if not (dev / "of_node/firmware-name").exists():
        raise Missing(f"Linux does not know the DSP of this board ({REMOTEPROC})")
    if search.read_text().strip() not in ("", host_run):
        raise DspError(errno.EBUSY, "the firmware search path of Linux is already in use")
    name = (dev / "of_node/firmware-name").read_bytes().split(b"\0")[0].decode()
    file = Path(run, name)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.with_suffix(".new").write_bytes(image)
    file.with_suffix(".new").replace(file)
    # It stays set: should the DSP crash, remoteproc loads the same image again.
    search.write_text(host_run)
    # No runtime suspend may run while the SoundWire driver goes away: it would disable its clock twice.
    for control in bus.glob("drivers/qcom-soundwire/*.soundwire/power/control"):
        control.write_text("on")
    if (dev / "driver").exists():
        unbind(drv, REMOTEPROC, timeout)
    (drv / "bind").write_text(REMOTEPROC)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        state = [p.read_text().strip() for p in dev.glob("remoteproc/remoteproc*/state")]
        if state == ["running"]:
            return
        time.sleep(0.02)
    raise Gone("the DSP did not start")


def find_item(words, item, hosts=(0, 2)):
    """Offset and size of a private SMEM item, or None. words: 32-bit view of SMEM.

    Code on the DSP can overwrite all of it. Then only a new start may help, hence Gone.
    """
    toc = (SMEM_SIZE - 4096) // 4
    if words[toc] != 0x434F5424 or words[toc + 1] != 1 or words[toc + 2] > 32:
        raise Gone("no SMEM table")
    for i in range(words[toc + 2]):
        entry = toc + 8 + i * 12
        off, size, pair = words[entry], words[entry + 1], words[entry + 3]
        if {pair & 0xFFFF, pair >> 16} != set(hosts):
            continue
        if off % 4 or size < 32 or off + size > SMEM_SIZE or words[off // 4] != 0x54525024:
            raise Gone("bad SMEM partition")
        pos, end = off + 32, off + words[off // 4 + 3]
        if end > off + size:
            raise Gone("bad SMEM partition")
        while pos + 16 <= end:
            head, length, pads = words[pos // 4], words[pos // 4 + 1], words[pos // 4 + 2]
            if head & 0xFFFF != 0xA5A5:
                raise Gone("bad SMEM item")
            pos += 16 + (pads >> 16)
            if pos + length > end:
                raise Gone("bad SMEM item")
            if head >> 16 == item:
                return pos, length - (pads & 0xFFFF)
            pos += length
        return None
    raise Gone("no DSP partition")


class Dsp:
    def __init__(self, path="/dev/mem", base=SMEM_BASE):
        fd = os.open(path, os.O_RDWR | os.O_SYNC)
        try:
            self._map = mmap.mmap(fd, SMEM_SIZE, offset=base)
        finally:
            os.close(fd)
        self._smem = memoryview(self._map).cast("I")
        self._log_tail = 0
        self.attach()

    def attach(self):
        """Find the running firmware. Call it again after the DSP was restarted."""
        found = find_item(self._smem, ITEM)
        if found is None:
            raise Gone("the DSP firmware is not running")
        pos, end = (found[0] + 63) & ~63, found[0] + found[1]
        if end - pos <= DATA:
            raise Gone("bad SMEM item")
        self._w = self._smem[pos // 4 : end // 4]
        self._b = memoryview(self._map)[pos:end]
        magic, abi, size = self._w[0], self._w[1], self._w[2]
        if magic != MAGIC or abi != ABI:
            raise Gone("the DSP firmware does not match this software")
        if size == 0 or size % 32 or size > end - pos - DATA:
            raise Gone("the shared memory is damaged")
        self.half = size // 2
        self.build = bytes(self._b[i] for i in range(16, 80)).split(b"\0")[0].decode(errors="replace")
        self._log_tail = self._w[LOG_HEAD // 4]

    def _check(self, value, most):
        """A number from the DSP. If it cannot be right the firmware is damaged: attach() must not take it again."""
        if value > most:
            self._w[0] = 0
            raise Gone("the DSP sends damaged answers")
        return value

    def alive(self):
        before = self._w[3]
        time.sleep(0.05)
        return self._w[3] != before

    def command(self, op, *args, timeout=2.0):
        w = self._w
        seq = (w[CMD // 4] + 1) & 0xFFFFFFFF
        for i in range(6):
            w[CMD // 4 + 2 + i] = args[i] if i < len(args) else 0
        w[CMD // 4 + 1] = op
        w[CMD // 4] = seq
        spin = time.monotonic() + 0.002
        end = time.monotonic() + timeout
        while w[RSP // 4] != seq:
            now = time.monotonic()
            if now > end:
                raise Gone("the DSP does not answer")
            if now > spin:
                time.sleep(0.0002)
        status = struct.unpack("i", struct.pack("I", w[RSP // 4 + 1]))[0]
        text = bytes(self._b[RSP + 32 + i] for i in range(TEXT)).split(b"\0")[0].decode(errors="replace")
        if status < 0:
            raise answer_error(status, text)
        return [w[RSP // 4 + 2 + i] for i in range(6)], text

    def _put(self, data):
        words = memoryview(bytes(data) + bytes(-len(data) % 16)).cast("I")
        self._w[DATA // 4 : DATA // 4 + len(words)] = words

    def _get(self, length):
        start = (DATA + self.half) // 4
        return self._w[start : start + (length + 15) // 16 * 4].tobytes()[:length]

    def load(self, image, deadline_ms=1000):
        if not 0 < len(image) <= IMAGE_MAX:
            raise DspError(errno.EFBIG, "the program is larger than 256 KB")
        for off in range(0, len(image), self.half):
            part = image[off : off + self.half]
            self._put(part)
            self.command(WRITE, off, len(part))
        val, _ = self.command(LOAD, len(image), zlib.crc32(image), deadline_ms, timeout=3 + deadline_ms / 1000)
        params = {}
        for i in range(self._check(val[0], PARAMS)):
            bits, name = self.command(PARAM_INFO, i)
            params[name] = (i, *struct.unpack("3f", struct.pack("3I", *bits[:3])))
        return params

    def unload(self):
        self.command(UNLOAD)

    def call(self, data=b"", deadline_ms=1000):
        """Run process() on data. Returns the output and the time it took in us."""
        if len(data) > self.half:
            raise DspError(errno.EMSGSIZE, f"at most {self.half} bytes per call")
        self._put(data)
        val, _ = self.command(CALL, len(data), deadline_ms, timeout=3 + deadline_ms / 1000)
        return self._get(self._check(val[0], self.half)), val[1]

    def feed(self, data, deadline_ms=1000):
        """process() between two frames, for what a running program needs next. Returns at most 16 bytes and the time it took in us."""
        if len(data) > self.half:
            raise DspError(errno.EMSGSIZE, f"at most {self.half} bytes per call")
        self._put(data)
        val, _ = self.command(FEED, len(data), deadline_ms, timeout=3 + deadline_ms / 1000)
        return struct.pack("4I", *val[2:6])[:self._check(val[0], 16)], val[1]

    def set_param(self, index, value):
        self._w[PARAM // 4 + index] = struct.unpack("I", struct.pack("f", value))[0]

    def start(self, period_us, size):
        self.command(START, period_us, size)

    def stop(self):
        self.command(STOP)

    def frame(self):
        """The newest frame: (number, bytes, us, missed), or None before the first one.

        Raises Torn if the DSP was faster ten times in a row.
        """
        w = self._w
        status = struct.unpack("i", struct.pack("I", w[FRAME // 4 + 4]))[0]
        if status < 0:
            raise answer_error(status, self.command(INFO)[1])
        for _ in range(10):
            seq = w[FRAME // 4]
            if seq == 0:
                return None
            if seq % 2 == 0:
                length = w[FRAME // 4 + 1]
                out = (seq // 2, self._get(min(length, self.half)), w[FRAME // 4 + 2], w[FRAME // 4 + 3])
                if w[FRAME // 4] == seq:
                    self._check(length, self.half)
                    return out
            time.sleep(0.0001)
        raise Torn

    def clock(self, khz=0):
        return self.command(CLOCK, khz)[0][0]

    def speaker(self, loud=None):
        """Loudness of the sound for the display, 0 to 256. Returns what the DSP says about it."""
        val, _ = self.command(SPEAKER, 0xFFFFFFFF if loud is None else loud)
        return dict(zip(("loud", "blocks", "gaps", "ahead"), val))

    def info(self):
        val, _ = self.command(INFO)
        return dict(zip(("loads", "faults", "timeouts", "params", "period_us"), val))

    def log(self):
        """Lines the module printed since the last call."""
        head = self._w[LOG_HEAD // 4]
        # A DSP that started again counts from 0.
        tail = max(self._log_tail if head >= self._log_tail else 0, head - LOG_SIZE)
        self._log_tail = head
        return bytes(self._b[LOG + i % LOG_SIZE] for i in range(tail, head)).decode(errors="replace").splitlines()
