/* SPDX-License-Identifier: Apache-2.0 */
/* Overwrites the firmware itself: there is no memory protection between a module and the firmware. */
#include <unoq_dsp.h>
int process(const void *in, int n, void *out, int max)
{
	uint32_t p = (uint32_t)&dsp_micros & ~0xfffffu;
	for (uint32_t i = 0; i < 0x180000; i += 4) *(volatile uint32_t *)(p + i) = 0;
	return 0;
}
