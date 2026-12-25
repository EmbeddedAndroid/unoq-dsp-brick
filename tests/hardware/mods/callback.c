/* SPDX-License-Identifier: Apache-2.0 */
/* Takes the address of functions the firmware exports: needs code that is not position independent. */
#include <math.h>
#include <unoq_dsp.h>
static float (*const table[])(float) = {sinf, cosf};
static float (*volatile pick)(float) = sinf;
int process(const void *in, int n, void *out, int max)
{
	float x = *(const float *)in;
	*(float *)out = pick(x) + table[1](x);
	return 4;
}
