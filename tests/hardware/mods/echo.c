/* SPDX-License-Identifier: Apache-2.0 */
#include <unoq_dsp.h>
#include <string.h>
DSP_PARAM(gain, 1.0f, 0.0f, 10.0f);
static int count;
int setup(void) { dsp_log("echo ready"); return 0; }
int process(const void *in, int in_len, void *out, int out_max)
{
	const float *a = in; float *b = out; int n = in_len / 4;
	for (int i = 0; i < n; i++)
		b[i] = a[i] * gain;
	count++;
	return n * 4;
}
int frame(void *out, int out_max, uint32_t ms) { uint32_t *o = out; o[0] = ms; o[1] = count; return 8; }
