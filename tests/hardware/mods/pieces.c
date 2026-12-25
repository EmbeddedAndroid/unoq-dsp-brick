/* SPDX-License-Identifier: Apache-2.0 */
/* A table of jumps, rare code, a start value and text: clang mixes their sections. */
#include <unoq_dsp.h>
#include <string.h>
DSP_PARAM(gain, 2.5f, 0.0f, 10.0f);
static int start = 40;
__attribute__((cold, noinline)) static int rare(int x)
{
	if (x < 0) *(volatile int *)0 = 2;
	return x + start++;
}
int process(const void *in, int in_len, void *out, int out_max)
{
	int x = ((const int *)in)[1];
	float *o = out;

	switch (*(const int *)in) {
	case 0: x = x * 3; break;
	case 1: x = x / 7; break;
	case 2: x = rare(x); break;
	case 3: x = x ^ 5; break;
	case 4: x = x << 4; break;
	case 5: *(volatile int *)0 = 1; break;
	default: return 0;
	}
	dsp_log("two!");
	o[0] = x * gain;
	memcpy(o + 1, "text", 5);
	return 8;
}
