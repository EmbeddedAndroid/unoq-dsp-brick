# SPDX-License-Identifier: Apache-2.0
"""unoq_signal.h and unoq_play.h on this computer. tests/hardware/library.py does the same on the DSP. Needs clang and a C library."""
import ctypes
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
MODS, HEADERS = ROOT / "tests/hardware/mods", ROOT / "fw/app/include/mod"
CLANG = os.environ.get("CLANG", "clang-19")
FIRMWARE = "#include <stdint.h>\nuint32_t dsp_micros(void) { return 0; }\nvoid dsp_log(const char *text) { }\nvoid dsp_speaker(const int16_t *samples, int count, int channels) { }\n" \
           "__attribute__((weak)) int frame(void *out, int out_max, uint32_t ms) { return 0; }\n"
# At 96 times slower the drum moves its two skins together.
SKINS = """#define PLAY_ALONE
#include "%s"
extern volatile float play_finger_at, play_pace;
static uint8_t out[968 + 4 * 1920 + 9 * 104];
int process(const void *in, int in_len, void *to, int out_max)
{
	const struct play_code code = {light, sound};
	float *o = to;

	if (*(const int *)in > 0)
		return 0;
	play_pace = 1.0 / 96;
	play_finger_at = 1 << 16 | 96 << 8 | 64 << 1 | 1;
	for (int i = 0; i < 100; i++)
		play_frame(out, i * 20, &code);
	o[0] = 0;
	o[1] = 0.1;
	for (int i = 0; i < 10 * W; i++)
		o[0] += fabsf(heard.me[i] - seen.me[i]);
	return fabsf(heard.me[5 * W + 7]) > 0.001 ? 8 : -1;
}
"""

DRUM = """
extern volatile float play_finger_at, play_cut_0, play_cut_1;
static uint8_t out[968 + 4 * 1920 + 9 * 104] __attribute__((aligned(8)));
int process(const void *in, int in_len, void *to, int out_max)
{
	const struct play_code code = {light, sound};
	const struct play_frame *f = (const struct play_frame *)out;
	int n = *(const int *)in + %d;
	float *o = to, sum = 0, all = 0;
	static int touches;

	if (n > %d)
		return 0;
	memset(&heard, n == 9 ? 0xff : 0, sizeof(heard)); /* 9: not a number, everywhere */
	if (n == 9)
		memset(heard.me, 0, sizeof(heard.me));
	play_cut_0 = play_cut_1 = n == 10 ? 4194303 : 0; /* 10: the upper 44 lamps are cut out */
	play_finger_at = ++touches << 16 | 6 << 12 | (n < 8 ? n : 3) << 5 | 1;
	for (int i = 0; i < 4; i++)
		play_frame(out, touches * 1000 + i * 20, &code);
	for (int i = 0; i < f->kept * f->samples; i++) {
		sum += f->sound[i] / 32768.0f;
		all += f->sound[i] / 32768.0f * f->sound[i] / 32768.0f;
	}
	sum /= f->kept * f->samples;
	all = sqrtf(all / (f->kept * f->samples) - sum * sum);
	o[0] = fabsf(sum) / all; /* how much it leans to one side */
	o[1] = all > 0.3 ? 0.4 : -1;
	return 8;
}
"""


# Frames 0 to 249 with a number that changes each second, 500 without, 50 with one again. And a program that nobody watches.
LEFT = """
extern volatile float play_cut_4;
static uint8_t out[968 + 4 * 1920 + 9 * 104] __attribute__((aligned(8)));
int process(const void *in, int in_len, void *to, int out_max)
{
	const struct play_code code = {light, sound};
	const struct play_frame *f = (const struct play_frame *)out;
	float *o = to, loud[800], jump = 0;
	int n = *(const int *)in, last = 0;

	if (n > 3)
		return 0;
	for (int i = 0; i < 800; i++) {
		play_cut_4 = n == 3 ? 0 : 5 + ((i < 250 ? i / 50 + 1 : i < 750 ? 5 : 6) << 16);
		play_frame(out, i * 20, &code);
		const int16_t *s = f->sound + (f->kept - 1) * f->samples;
		loud[i] = 0;
		for (int k = 0; k < f->samples; k++) {
			loud[i] = fmaxf(loud[i], abs(s[k]) / 32768.0f);
			if (i)
				jump = fmaxf(jump, abs(s[k] - last) / 32768.0f);
			last = s[k];
		}
	}
	o[0] = n == 0 ? fabsf(loud[445] - 0.5f) : n == 1 ? loud[460] + loud[700] : n == 2 ? fabsf(loud[799] - 0.5f) : fabsf(loud[799] - 0.5f);
	o[1] = 0.01;
	if (jump > 0.04) /* a click */
		o[0] = 9;
	return 8;
}
"""


@unittest.skipIf(Path("/opt/unoq-dsp").is_dir(), "the service image can only build for the DSP")
class Library(unittest.TestCase):
    def checks(self, source):
        """The program says for each number how far it is off, and what is allowed. Returns how many there are."""
        with tempfile.TemporaryDirectory() as d:
            Path(d, "firmware.c").write_text(FIRMWARE)
            subprocess.run([CLANG, "-O2", "-shared", "-fPIC", "-Wall", "-Wno-unused-variable", "-Werror", "-funsigned-char", "-Xclang", "-cl-single-precision-constant", "-isystem", HEADERS,
                            source, *HEADERS.glob("*.c"), f"{d}/firmware.c", "-o", f"{d}/s.so", "-lm"], check=True)
            code, out, count = ctypes.CDLL(f"{d}/s.so"), ctypes.create_string_buffer(8), 0
            if hasattr(code, "setup"):
                code.setup()
            while size := code.process(ctypes.byref(ctypes.c_int(count)), 4, out, 8):
                self.assertEqual(size, 8)
                error, allowed = struct.unpack("2f", out.raw)
                with self.subTest(source=source.name, check=count):
                    self.assertLessEqual(error, allowed)
                count += 1
            return count

    def test_signal(self):
        self.assertEqual(self.checks(MODS / "signal.c"), 9)

    def test_play(self):
        self.assertEqual(self.checks(MODS / "play.c"), 15)

    def test_skins(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d, "skins.c")
            source.write_text(SKINS % (ROOT / "src/embeddedandroid/dsp/worlds/drum.c"))
            self.assertEqual(self.checks(source), 1)

    def test_drum(self):
        """Each string is heard wherever somebody touches it, a hole in the skin adds nothing, and a torn skin is whole after the next touch."""
        drum = (ROOT / "src/embeddedandroid/dsp/worlds/drum.c").read_text()
        skin, strings = "left + right + up + down - 4 * me", "left + right - 2 * me"
        self.assertIn(skin, drum)
        with tempfile.TemporaryDirectory() as d:
            for name, text, first, last in (("strings", drum.replace(skin, strings), 0, 7), ("skin", drum, 8, 10)):
                source = Path(d, f"{name}.c")
                source.write_text("#define PLAY_ALONE\n" + text + DRUM % (first, last))
                with self.subTest(name):
                    self.assertEqual(self.checks(source), last - first + 1)

    def test_nobody_left(self):
        """5 seconds after the last sign of life from Linux the sound goes down softly, and it comes back the same way."""
        with tempfile.TemporaryDirectory() as d:
            source = Path(d, "left.c")
            source.write_text("#define PLAY_ALONE\n#include <stdlib.h>\n#include <unoq_play.h>\nfloat light(float x, float y, float t) { return 0; }\nfloat sound(float t) { return sine(440) * 0.5; }\n" + LEFT)
            self.assertEqual(self.checks(source), 4)


if __name__ == "__main__":
    unittest.main()
