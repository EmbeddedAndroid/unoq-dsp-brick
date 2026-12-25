from arduino.app_utils import App
from embeddedandroid.dsp import DSP

code = DSP().load("""
#include <unoq_dsp.h>

int process(const void *in, int in_len, void *out, int out_max)
{
	const uint8_t *a = in;
	uint8_t *b = out;

	for (int i = 0; i < in_len; i++)
		b[i] = 255 - a[i];
	return in_len;
}
""")
data = bytes(range(256)) * 8
print("DSPCHECK", "ok" if code.call(data) == data[::-1] else "wrong", flush=True)
App.run()
