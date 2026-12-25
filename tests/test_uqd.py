# SPDX-License-Identifier: Apache-2.0
"""SMEM parsing against good and damaged tables, and the firmware swap on a fake sysfs."""
import errno
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, "/opt/unoq-dsp" if Path("/opt/unoq-dsp").is_dir() else str(Path(__file__).parent.parent / "service"))  # never both: the image has to be complete
import uqd


def smem(items=((511, 4096),), hosts=(0, 2), magic=0x434F5424):
    b = bytearray(uqd.SMEM_SIZE)
    toc = uqd.SMEM_SIZE - 4096
    struct.pack_into("<3I", b, toc, magic, 1, 1)
    part = 0x10000
    struct.pack_into("<4I", b, toc + 32, part, 0x20000, 0, hosts[0] | hosts[1] << 16)
    pos = part + 32
    for item, size in items:
        struct.pack_into("<HHIHH", b, pos, 0xA5A5, item, size, 0, 0)
        pos += 16 + size
    struct.pack_into("<IHHII", b, part, 0x54525024, *hosts, 0x20000, pos - part)
    return b, part


class FindItem(unittest.TestCase):
    def find(self, b, item=511):
        return uqd.find_item(memoryview(b).cast("I"), item)

    def test_found_behind_another(self):
        b, part = smem(((510, 64), (511, 4096)))
        self.assertEqual(self.find(b), (part + 32 + 16 + 64 + 16, 4096))

    def test_absent(self):
        self.assertIsNone(self.find(smem(((510, 64),))[0]))

    def test_no_table(self):
        with self.assertRaisesRegex(uqd.Gone, "no SMEM table"):
            self.find(smem(magic=0)[0])

    def test_no_partition(self):
        with self.assertRaisesRegex(uqd.Gone, "no DSP partition"):
            self.find(smem(hosts=(0, 1))[0])

    def test_damaged(self):
        for offset, value in ((0, 0), (12, 0x30000)):  # partition magic, end beyond the partition
            b, part = smem()
            struct.pack_into("<I", b, part + offset, value)
            with self.assertRaises(uqd.Gone):
                self.find(b)
        b, part = smem()
        struct.pack_into("<I", b, part + 32 + 4, 0x7FFFFFF0)  # item longer than the partition
        with self.assertRaises(uqd.Gone):
            self.find(b)
        b, part = smem()
        struct.pack_into("<H", b, part + 32, 0)  # item magic
        with self.assertRaises(uqd.Gone):
            self.find(b)
        b, _ = smem()
        struct.pack_into("<2I", b, uqd.SMEM_SIZE - 4096 + 32, uqd.SMEM_SIZE, 0)  # an empty partition behind the end
        with self.assertRaises(uqd.Gone):
            self.find(b)


class Mailbox(unittest.TestCase):
    """The shared memory in a file, with the test in the place of the DSP."""

    def setUp(self):
        b, part = smem(((511, 8192),))
        self.pos = (part + 32 + 16 + 63) & ~63
        struct.pack_into("<3I", b, self.pos, uqd.MAGIC, uqd.ABI, 4096)
        self.file = tempfile.NamedTemporaryFile()
        self.addCleanup(self.file.close)
        self.file.write(b)
        self.file.flush()
        self.dsp = uqd.Dsp(self.file.name, base=0)

    def put(self, offset, data):
        self.dsp._b[offset : offset + len(data)] = data

    def printed(self, head, text=b""):
        self.put(uqd.LOG, text)
        self.put(uqd.LOG_HEAD, struct.pack("<I", head))
        return self.dsp.log()

    def test_log(self):
        self.assertEqual(self.printed(3, b"hi\n"), ["hi"])
        self.assertEqual(self.printed(3), [])
        self.assertEqual(len("".join(self.printed(900000, b"x" * uqd.LOG_SIZE))), uqd.LOG_SIZE)
        self.assertEqual(self.printed(3, b"yo\n"), ["yo"])  # the DSP started again
        self.dsp._log_tail = 900000
        self.assertEqual(len("".join(self.printed(800000, b"x" * uqd.LOG_SIZE))), uqd.LOG_SIZE)

    def answer(self, status, text=b"", times=1):
        def dsp():
            done = bytes(4)
            for _ in range(times):
                end = time.monotonic() + 1
                while bytes(self.dsp._b[uqd.CMD : uqd.CMD + 4]) == done and time.monotonic() < end:
                    time.sleep(0.001)
                self.put(uqd.RSP + 4, struct.pack("<i", status))
                self.put(uqd.RSP + 32, text + b"\0")
                done = bytes(self.dsp._b[uqd.CMD : uqd.CMD + 4])
                self.put(uqd.RSP, done)

        t = threading.Thread(target=dsp)
        t.start()
        self.addCleanup(t.join)

    def test_answers(self):
        self.answer(0)
        self.dsp.stop()

    def test_error(self):
        self.answer(-116, b"stopped")
        with self.assertRaisesRegex(uqd.DspError, "stopped") as e:
            self.dsp.call(b"")
        self.assertEqual(e.exception.code, errno.ETIMEDOUT)
        self.assertNotIsInstance(e.exception, uqd.Gone)

    def test_started_again_under_a_call(self):
        self.answer(-19)
        with self.assertRaisesRegex(uqd.Gone, "started again"):
            self.dsp.call(b"")

    def test_started_again_under_the_frames(self):
        self.put(uqd.FRAME + 16, struct.pack("<i", -19))
        self.answer(0)
        with self.assertRaisesRegex(uqd.Gone, "started again"):
            self.dsp.frame()

    def test_damaged_header(self):
        for size in (0, 33, 4096 + 16, 8192, 0xFFFFFFE0):
            self.put(8, struct.pack("<I", size))
            with self.assertRaisesRegex(uqd.Gone, "damaged", msg=size):
                self.dsp.attach()
        self.put(8, struct.pack("<I", 4096))
        self.put(16, b"\xff\xfe")
        self.dsp.attach()  # the caller compares the name of the build
        self.assertNotEqual(self.dsp.build, "")

    def test_item_too_small(self):
        b, _ = smem(((511, 1024),))
        self.file.seek(0)
        self.file.write(b)
        self.file.flush()
        with self.assertRaises(uqd.Gone):
            uqd.Dsp(self.file.name, base=0)

    def test_answer_that_cannot_be_right(self):
        for ask in (lambda: self.dsp.call(b""), lambda: self.dsp.load(b"1234")):
            self.put(0, struct.pack("<I", uqd.MAGIC))
            self.put(uqd.RSP + 8, struct.pack("<I", 1 << 30))
            self.put(uqd.CMD, bytes(4))
            self.answer(0, times=2)
            with self.assertRaisesRegex(uqd.Gone, "damaged"):
                ask()
            with self.assertRaises(uqd.Gone):  # until the DSP has started again
                self.dsp.attach()

    def frame(self, seq, length):
        self.put(uqd.FRAME, struct.pack("<2I", seq, length))
        self.put(uqd.FRAME + 16, bytes(4))
        return self.dsp.frame()

    def test_frames(self):
        self.put(uqd.DATA + self.dsp.half, b"abcd")
        self.assertIsNone(self.frame(0, 4))
        self.assertEqual(self.frame(6, 4)[:2], (3, b"abcd"))
        with self.assertRaises(uqd.Torn):
            self.frame(7, 4)
        with self.assertRaisesRegex(uqd.Gone, "damaged"):
            self.frame(8, self.dsp.half + 1)

    def test_frame_replaced_while_it_is_read(self):
        get = self.dsp._get

        def slow(length):
            out = get(length)
            self.dsp._w[uqd.FRAME // 4] += 2
            return out

        with mock.patch.object(self.dsp, "_get", slow), self.assertRaises(uqd.Torn):
            self.frame(6, 4)

    def test_no_answer(self):
        with self.assertRaisesRegex(uqd.Gone, "does not answer"):
            self.dsp.command(uqd.PING, timeout=0.05)


class FakeSysfs:
    """Plays the kernel: records what is written to unbind and bind, in order, and reacts to it."""

    def __init__(self, d, starts=True):
        self.root, self.run = Path(d, "sys"), Path(d, "run")
        self.dev = self.root / "bus/platform/devices" / uqd.REMOTEPROC
        self.drv = self.root / "bus/platform/drivers/qcom_q6v5_pas"
        self.path = self.root / "module/firmware_class/parameters/path"
        for f, text in ((self.dev / "of_node/firmware-name", "qcom/qcm2290/adsp.mbn\0"), (self.drv / "unbind", ""),
                        (self.drv / "bind", ""), (self.path, "\n"),
                        (self.dev / "remoteproc/remoteproc1/state", "running")):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        (self.dev / "driver").symlink_to(self.drv)
        self.seen, self.starts = [], starts
        self.write = Path.write_text

    def write_text(self, path, text):
        """In place of Path.write_text()."""
        self.write(path, text)
        state = self.dev / "remoteproc/remoteproc1/state"
        if path == self.path:
            self.seen.append(f"path {text}")
        elif path.name == "control":
            self.seen.append(f"control {text}")
        elif path.name in ("unbind", "bind"):
            self.seen.append(f"{path.name} {text}")
            if path.name == "unbind":
                self.write(state, "offline")
            elif self.starts:
                threading.Timer(0.1, self.write, (state, "running")).start()


class StartFirmware(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = d.name

    def start(self, fs, **kw):
        with mock.patch.object(Path, "write_text", lambda p, text: fs.write_text(p, text)):
            uqd.start_firmware(b"IMAGE", sysfs=fs.root, run=fs.run, host_run="/run/unoq-dsp", **kw)

    def test_order(self):
        fs = FakeSysfs(self.d)
        began = time.monotonic()
        self.start(fs)
        self.assertGreater(time.monotonic() - began, 0.09)  # it has waited for "running"
        self.assertEqual(fs.seen, ["path /run/unoq-dsp", f"unbind {uqd.REMOTEPROC}", f"bind {uqd.REMOTEPROC}"])
        self.assertEqual((fs.run / "qcom/qcm2290/adsp.mbn").read_bytes(), b"IMAGE")

    def test_does_not_start(self):
        fs = FakeSysfs(self.d, starts=False)
        with self.assertRaisesRegex(uqd.Gone, "did not start"):
            self.start(fs, timeout=0.3)

    def test_driver_crashes(self):
        """The write to unbind never returns: say so in time, and do not touch the driver again."""
        fs, go = FakeSysfs(self.d), threading.Event()
        self.addCleanup(go.set)
        write = fs.write_text
        fs.write_text = lambda p, text: go.wait() if p.name == "unbind" else write(p, text)
        with self.assertRaisesRegex(uqd.Stuck, "Unplug the board") as e:
            self.start(fs, timeout=0.1)
        self.assertEqual(fs.seen, ["path /run/unoq-dsp"])
        self.assertTrue(e.exception.thread.is_alive())

    def test_unbind_fails(self):
        fs = FakeSysfs(self.d)
        write = fs.write_text

        def refuse(p, text):
            if p.name == "unbind":
                raise PermissionError("no")
            write(p, text)
        fs.write_text = refuse
        with self.assertRaises(PermissionError):
            self.start(fs)

    def test_sound_drivers_go_first(self):
        fs = FakeSysfs(self.d)
        control = fs.root / "bus/platform/drivers/qcom-soundwire/a740000.soundwire/power/control"
        control.parent.mkdir(parents=True)
        control.write_text("auto")
        self.start(fs)
        self.assertEqual(control.read_text(), "on")  # before the unbind, or its clock goes off twice
        self.assertEqual(fs.seen[1:], ["control on", f"unbind {uqd.REMOTEPROC}", f"bind {uqd.REMOTEPROC}"])

    def test_what_is_missing(self):
        """Another kernel: without the SoundWire driver it works, without the DSP it says so."""
        fs = FakeSysfs(self.d)
        self.assertFalse((fs.root / "bus/platform/drivers/qcom-soundwire").exists())
        self.start(fs)
        dev = fs.root / "bus/platform/devices" / uqd.REMOTEPROC
        dev.rename(dev.with_name("gone"))
        with self.assertRaisesRegex(uqd.Missing, "does not know the DSP"):
            self.start(fs)

    def test_search_path_in_use(self):
        fs = FakeSysfs(self.d)
        fs.path.write_text("/opt/mine\n")
        with self.assertRaises(uqd.DspError) as e:
            self.start(fs)
        self.assertEqual(e.exception.code, errno.EBUSY)
        self.assertEqual(fs.seen, [])


if __name__ == "__main__":
    unittest.main()
