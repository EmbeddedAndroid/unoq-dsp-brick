/* SPDX-License-Identifier: Apache-2.0 */
/* Times small pieces of work on the DSP. In: kernel, size. Out: how many pieces, and the cycles of the fastest of 5 runs. */
#include <math.h>
#include <unoq_dsp.h>
#include <unoq_signal.h>

#define BLOCK 480

static float x[2048] __attribute__((aligned(8))), y[2048] __attribute__((aligned(8))), table[1025], past[64 + BLOCK], weights[64 * 32];
static uint8_t memory[768 * 1024] __attribute__((aligned(64)));
static struct sig_filter filter;
static volatile float sink;
static volatile int64_t isink;

static inline uint64_t cycles(void)
{
	uint64_t c;

	__asm__ volatile("%0 = c15:14" : "=r"(c));
	return c;
}

int setup(void)
{
	for (int i = 0; i < 64 * 32; i++)
		weights[i] = 1.0f / (64 + i);
	for (int i = 0; i < 2048; i++)
		x[i] = sinf(i * 0.1f);
	sig_lowpass(&filter, 0.05f, 0.7f);
	for (int i = 0; i <= 1024; i++)
		table[i] = sinf(i * 6.2831853f / 1024);
	return 0;
}

static int kernel(int k, int n)
{
	float a = 1.0001f, b = 0.5f, s = 0.3f;
	uint32_t u = 0;

	switch (k) {
	case 0: /* multiply and add, four chains */ {
		float s0 = 0, s1 = 1, s2 = 2, s3 = 3;

		for (int i = 0; i < n; i += 4) {
			s0 = s0 * a + b;
			s1 = s1 * a + b;
			s2 = s2 * a + b;
			s3 = s3 * a + b;
		}
		s = s0 + s1 + s2 + s3;
		break;
	}
	case 1:
		for (int i = 0; i < n; i++)
			s = a / (s + b);
		break;
	case 2:
		for (int i = 0; i < n; i++)
			s += sinf(i * 0.01f);
		break;
	case 3:
		for (int i = 0; i < n; i++)
			s += sqrtf(i + b);
		break;
	case 4:
		for (int i = 0; i < n; i++)
			s += sig_sqrt(i + b);
		break;
	case 5:
		for (int i = 0; i < n; i++)
			s += expf(-i * 0.001f);
		break;
	case 6:
		for (int i = 0; i < n; i++)
			s += powf(1.5f, i * 0.01f);
		break;
	case 7: /* a sine from a table */
		for (int i = 0; i < n; i++) {
			float at = i * (1024.0f / 512), part = at - (int)at;

			x[i] = table[(int)at] + (table[(int)at + 1] - table[(int)at]) * part;
		}
		break;
	case 8: /* read n bytes four times, 32 at a time */
		for (int r = 0; r < 4; r++)
			for (int i = 0; i < n; i += 32)
				u += *(volatile uint32_t *)&memory[i];
		isink = u;
		return n / 32 * 4;
	case 9:
		sig_fft((struct sig_complex *)x, n);
		return 1;
	case 10:
		sig_spectrum(x, y, n);
		return 1;
	case 11:
		sig_fir(weights, 64, past, x, y, n);
		return 1;
	case 12:
		sig_run(&filter, x, n);
		return 1;
	case 13:
		sink = sig_dot(x, y, n);
		return 1;
	case 14:
		isink = sig_dot16((int16_t *)x, (int16_t *)y, n);
		return 1;
	case 15:
		sig_dense(x, 64, weights, past, y, n);
		return 1;
	default:
		return 0;
	}
	sink = s;
	return n;
}

int process(const void *in, int in_len, void *out, int out_max)
{
	const int32_t *ask = in;
	uint32_t *o = out;

	o[1] = ~0u;
	for (int i = 0; i < 5; i++) {
		uint64_t start = cycles();

		o[0] = kernel(ask[0], ask[1]);
		o[1] = (uint32_t)fminf(o[1], cycles() - start);
	}
	return 8;
}
