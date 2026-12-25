/* SPDX-License-Identifier: Apache-2.0 */
/* A frame as big as it can be. All words are the same, so a mix of two frames shows. */
#include <unoq_dsp.h>
int frame(void *out, int out_max, uint32_t ms)
{
	static uint32_t n;

	n++;
	for (int i = 0; i < out_max / 4; i++) ((uint32_t *)out)[i] = n;
	return out_max;
}
