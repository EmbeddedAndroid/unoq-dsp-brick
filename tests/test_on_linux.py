# SPDX-License-Identifier: Apache-2.0
"""The same program on Linux: linux.c and on_linux.py, through the service."""
import gc
import os
import shutil
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "service")]

if not shutil.which(os.environ.get("CLANG", "clang-19")):
    raise unittest.SkipTest("needs clang")

import native_dsp  # noqa: E402

COUNTS = """#include <unoq_dsp.h>
#include <string.h>
DSP_PARAM(step, 1, 1, 5);
static int n;
int process(const void *in, int in_len, void *out, int out_max) { memcpy(out, in, in_len); return in_len; }
int frame(void *out, int out_max, uint32_t ms) { n += step; memcpy(out, &n, 4); return 4; }
"""


class OnLinux(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = native_dsp.NativeOwner()
        cls.addClassCleanup(shutil.rmtree, native_dsp.WORK)

    def setUp(self):
        self.addCleanup(self.owner.drop)

    def ask(self, op, body=b"", **fields):
        answer, data = self.owner.handle({"op": op, **fields}, body)
        if not answer["ok"]:
            raise AssertionError(answer["error"])
        return answer, data

    def load(self, source, on="linux", **fields):
        return self.ask("load", source.encode(), on=on, name="a.c", **fields)[0]

    def frames(self, count):
        n, got = 0, []
        for _ in range(count):
            answer, data = self.ask("frame", after=n)
            n = answer["n"]
            got.append((n, int.from_bytes(data, "little"), answer["us"]))
        return got

    def test_frames_and_parameters(self):
        self.assertEqual(self.load(COUNTS, period_us=5000, frame_size=4)["params"], {"step": (1, 1, 5)})
        self.assertIsNotNone(self.owner.linux)
        began = time.monotonic()
        got = self.frames(40)
        self.assertAlmostEqual((got[-1][0] - got[0][0]) * 0.005, time.monotonic() - began, delta=0.05)
        self.assertTrue(all(n == value for n, value, _ in got), got)
        self.ask("set", params={"step": 5})
        time.sleep(0.02)
        (n, a, _), (m, b, _) = self.frames(2)
        self.assertEqual(b - a, 5 * (m - n))
        with self.assertRaisesRegex(AssertionError, "between 1 and 5"):
            self.ask("set", params={"step": 6})

    def test_stops_and_goes_on(self):
        self.load(COUNTS, period_us=2000, frame_size=4)
        with self.assertRaisesRegex(AssertionError, "stop the stream first|Stop the stream first"):
            self.ask("call", b"x")
        self.ask("stop")
        self.assertEqual(self.ask("call", bytes(range(256)))[1], bytes(range(256)))
        time.sleep(0.02)
        before = self.owner.linux.shared.seq
        time.sleep(0.03)
        self.assertEqual(self.owner.linux.shared.seq, before)
        self.ask("start", period_us=2000, frame_size=4)
        self.frames(3)

    def test_there_and_back(self):
        """Only one of them runs the program, and it gives the same."""
        want = None
        for on in ("dsp", "linux", "dsp", "linux"):
            self.load(COUNTS, on=on, period_us=2000, frame_size=4)
            self.assertEqual((self.owner.linux is not None, self.owner.native.child is None), (on == "linux",) * 2)
            n, value, _ = self.frames(1)[0]
            self.assertEqual(value, n)
            self.ask("stop")
            out = self.ask("call", b"same")[1]
            self.assertEqual(out, want or out)
            want = out
        self.ask("unload")
        self.assertIsNone(self.owner.linux)
        with self.assertRaisesRegex(AssertionError, "No code"):
            self.ask("call")

    def test_what_goes_wrong(self):
        frame = "int frame(void *out, int out_max, uint32_t ms) { %s return 0; }"
        for code, says in (("*(volatile int *)out_max = 1;", "memory that does not exist"),
                           ("static volatile int on = 1; while (on) ;", "did not return within 1000 ms. Linux stopped it"),
                           ("return -7;", "returned -7"), ("return out_max + 1;", "room for 4 bytes")):
            with self.subTest(says):
                self.load("#include <unoq_dsp.h>\n" + frame % code, period_us=2000, frame_size=4)
                for _ in range(2):  # and who asks next gets the same answer
                    with self.assertRaisesRegex(AssertionError, says):
                        self.frames(3)
        with self.assertRaisesRegex(AssertionError, "exists nowhere"):
            self.load("int nobody(void); int setup(void) { return nobody(); }")
        with self.assertRaisesRegex(AssertionError, r"setup\(\) returned -3"):
            self.load("int setup(void) { return -3; }")
        with self.assertRaisesRegex(AssertionError, "only the DSP has"):
            self.load("#include <hexagon_protos.h>\nint setup(void) { return Q6_R_ct0_R(1); }")
        self.load(COUNTS, period_us=2000, frame_size=4)  # and the next one works
        self.frames(2)

    def test_has_no_rights(self):
        with self.assertRaisesRegex(AssertionError, "that the DSP does not have"):
            self.load("""#include <unoq_dsp.h>
int open(const char *path, int how, ...);
int process(const void *in, int in_len, void *out, int out_max) { return open("/etc/passwd", 0); }""")
            self.ask("call")
        with self.assertRaisesRegex(AssertionError, "that the DSP does not have"):  # nor before setup()
            self.load("""int socket(int, int, int);
__attribute__((constructor)) static void early(void) { socket(2, 1, 0); }""")
        path = Path(native_dsp.WORK, "made")
        with self.assertRaisesRegex(AssertionError, "that the DSP does not have"):
            self.load(f"""int open(const char *path, int how, ...);
__attribute__((constructor)) static void early(void) {{ open("{path}", 0x241, 0666); }}""")
        self.assertFalse(path.exists())

    def test_long_name(self):
        for length, works in ((100, True), (200, False)):
            source = f"#include <unoq_dsp.h>\nDSP_PARAM({'k' * length}, 1, 0, 2);\nint setup(void) {{ return 0; }}"
            if works:
                self.assertEqual(self.load(source)["params"], {"k" * length: (1, 0, 2)})
            else:
                with self.assertRaisesRegex(AssertionError, "name of a parameter is too long"):
                    self.load(source)

    def test_names_of_linux(self):
        """step and y1 are something else in the libraries of Linux."""
        self.load("""#include <unoq_dsp.h>
DSP_PARAM(y1, 2, 0, 9);
int step = 3;
int process(const void *in, int in_len, void *out, int out_max) { step++; *(uint8_t *)out = step * y1; return 1; }""")
        self.assertEqual(self.ask("call")[1], b"\x08")

    def test_prints(self):
        self.load('#include <unoq_dsp.h>\nint process(const void *in, int in_len, void *out, int out_max) { dsp_log("hello"); return 0; }')
        self.assertEqual(self.ask("call")[0]["log"], ["hello"])

    def test_nothing_is_left(self):
        self.load(COUNTS, period_us=2000, frame_size=4)
        child = self.owner.linux.child
        self.owner.drop()
        self.assertIsNotNone(child.returncode)
        self.assertIsNone(self.owner.linux)

    def test_no_file_stays_open(self):
        files = []
        for _ in range(8):
            self.load(COUNTS, period_us=2000, frame_size=4)
            gc.collect()
            files.append(len(os.listdir("/proc/self/fd")))
        self.assertEqual(files[-1], files[1], files)

    def test_same_flags(self):
        """Apart from the processor, Linux gets what the DSP gets."""
        ours, theirs = [set((HERE.parent / "service" / n).read_text().split()) for n in ("cflags", "cflags-linux")]
        self.assertLessEqual({"-O2", "-fno-finite-loops", "-ffreestanding"}, ours & theirs)
        self.assertEqual(theirs - ours, {"--target=aarch64-linux-gnu", "-mcpu=cortex-a53", "-fPIC"})

    def test_waits_without_work(self):
        """A frame every 20 ms does not need a thousand looks a second."""
        self.load(COUNTS, period_us=20000, frame_size=4)
        self.frames(3)
        runs, looks = self.owner.runner(), []
        with mock.patch.object(runs, "frame", side_effect=lambda get=runs.frame: looks.append(1) or get()):
            self.frames(10)
        self.assertLess(len(looks), 60)


if __name__ == "__main__":
    unittest.main()
