/* SPDX-License-Identifier: Apache-2.0 */
/* Works for a number of microseconds in each frame and returns size bytes that start with the frame number. */
#include <unoq_dsp.h>

DSP_PARAM(work, 0.0f, 0.0f, 100000.0f);
DSP_PARAM(size, 4.0f, 4.0f, 32752.0f);
static uint32_t n;

int frame(void *out, int out_max, uint32_t ms)
{
	uint32_t start = dsp_micros(), *o = out;

	n++;
	for (int i = 0; i < (int)size / 4; i++)
		o[i] = n;
	while (dsp_micros() - start < (uint32_t)work)
		;
	return (int)size & ~3;
}
