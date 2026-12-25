/* SPDX-License-Identifier: Apache-2.0 */
/* One value per math function and helper, compared with Python in firmware.py. */
#include <math.h>
#include <unoq_dsp.h>
int process(const void *in, int n, void *out, int max)
{
	const float *x = in;
	const int32_t *i = in;
	float *y = out;
	float a = x[0], b = x[1];
	int32_t p = i[2], q = i[3];
	int64_t l = (int64_t)p * 1000003, m = q;
	double d = (double)a * b;
	*y++ = sinf(a); *y++ = cosf(a); *y++ = tanf(a); *y++ = asinf(b); *y++ = acosf(b); *y++ = atanf(a);
	*y++ = atan2f(a, b); *y++ = sqrtf(a); *y++ = hypotf(a, b); *y++ = powf(a, b); *y++ = expf(b); *y++ = logf(a);
	*y++ = log2f(a); *y++ = log10f(a); *y++ = floorf(a); *y++ = ceilf(a); *y++ = roundf(a); *y++ = fmodf(a, b);
	*y++ = a / b; *y++ = fabsf(-a); *y++ = fminf(a, b); *y++ = fmaxf(a, b); *y++ = (float)(d / a - b * 2.0 + 1.0);
	int32_t *z = (int32_t *)y;
	*z++ = p / q; *z++ = p % q; *z++ = (uint32_t)p / (uint32_t)q; *z++ = (uint32_t)p % (uint32_t)q;
	*z++ = l / m; *z++ = l % m; *z++ = (uint64_t)l / (uint64_t)m; *z++ = (uint64_t)l % (uint64_t)m;
	return (char *)z - (char *)out;
}
