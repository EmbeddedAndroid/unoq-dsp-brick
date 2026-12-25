/* SPDX-License-Identifier: Apache-2.0 */
/* Measures the time between two frames. Frame output: count, min, max, histogram of |error| in 50 us steps. */
#include <unoq_dsp.h>
DSP_PARAM(period, 10000.0f, 1000.0f, 1000000.0f);
static uint32_t s[24], last;
int frame(void *out, int out_max, uint32_t ms)
{
	uint32_t now = dsp_micros(), d = now - last;
	if (last != 0) {
		int32_t e = (int32_t)d - (int32_t)period;
		uint32_t a = e < 0 ? -e : e;
		if (s[0]++ == 0 || d < s[1]) s[1] = d;
		if (d > s[2]) s[2] = d;
		s[3 + (a / 50 > 20 ? 20 : a / 50)]++;
	}
	last = now;
	for (int i = 0; i < 24; i++) ((uint32_t *)out)[i] = s[i];
	return sizeof(s);
}
