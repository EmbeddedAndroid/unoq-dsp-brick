/* SPDX-License-Identifier: Apache-2.0 */
#include <unoq_dsp.h>
int frame(void *out, int out_max, uint32_t ms)
{
	static int n;
	if (++n > 20) *(volatile int *)0 = 1;
	*(int *)out = n;
	return 4;
}
