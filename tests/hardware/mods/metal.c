/* SPDX-License-Identifier: Apache-2.0 */
/* The DSP's own instructions against the same thing in plain C. In: number of the check. Out: 1 if both agree, microseconds of each. */
#include <hexagon_protos.h>
#include <string.h>
#include <unoq_dsp.h>

#define N 256

static int16_t a[2 * N] __attribute__((aligned(1024))), b[2 * N] __attribute__((aligned(1024)));
static int32_t w[N] __attribute__((aligned(1024)));
static float f[N];

static int16_t sat16(int32_t v)
{
	return v > 32767 ? 32767 : v < -32768 ? -32768 : v;
}

int setup(void)
{
	uint32_t r = 7;

	for (int i = 0; i < 2 * N; i++) {
		r = r * 1664525u + 1013904223u;
		a[i] = (int16_t)(r >> 16);
		b[i] = (int16_t)(r >> 5);
	}
	for (int i = 0; i < N; i++) {
		w[i] = i * 77;
		f[i] = i * 0.25f - 3;
	}
	return 0;
}

int process(const void *in, int in_len, void *out, int out_max)
{
	uint32_t *o = out, c0, c1, c2;
	int64_t x = 0, y = 0;

	switch (*(const int *)in) {
	case 0: /* four 16 bit products in one instruction */
		c0 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < N; i++)
				x += a[i] * b[i];
		c1 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < N; i += 4)
				y = Q6_P_vrmpyhacc_PP(y, *(int64_t *)&a[i], *(int64_t *)&b[i]);
		break;
	case 1: /* add four 16 bit numbers, held at the limits */
		c0 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < N; i++)
				x += sat16(a[i] + b[i]);
		c1 = dsp_micros();
		for (int r = 0; r < 100; r++) {
			int64_t s = 0;

			for (int i = 0; i < N; i += 4)
				s = Q6_P_vrmpyhacc_PP(s, Q6_P_vaddh_PP_sat(*(int64_t *)&a[i], *(int64_t *)&b[i]), 0x0001000100010001ll);
			y += s;
		}
		break;
	case 2: { /* a ring in memory: the address goes round by itself */
		void *at = &w[0];

		c0 = dsp_micros();
		for (int i = 0; i < 100 * N; i++)
			x = x * 3 + w[(i * 3) % 48];
		c1 = dsp_micros();
		for (int i = 0; i < 100 * N; i++)
			y = y * 3 + Q6_R_memw_IM_circ(&at, 12, 48 * 4, &w[0]);
		break;
	}
	case 3: { /* the order an FFT needs: the bits of the address in reverse */
		uint32_t low = Q6_R_brev_R((uint32_t)w) >> 16; /* the pointer holds its lower half in reverse */

		c0 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < N; i++) {
				int j = 0;

				for (int k = 0; k < 8; k++)
					j |= (i >> k & 1) << (7 - k);
				x = x * 3 + w[j];
			}
		c1 = dsp_micros();
		for (int r = 0; r < 100; r++) {
			void *at = (void *)(((uint32_t)w & 0xffff0000) | low);

			for (int i = 0; i < N; i++) {
				int v;

				at = __builtin_brev_ldw(at, &v, 1 << (16 - 10)); /* 1024 bytes */
				y = y * 3 + v;
			}
		}
		break;
	}
	case 4: /* complex numbers of 16 bit, rounded */
		c0 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < 2 * N; i += 2) {
				int32_t re = a[i] * b[i] - a[i + 1] * b[i + 1], im = a[i] * b[i + 1] + a[i + 1] * b[i];

				x += sat16((re + 16384) >> 15) + 3 * sat16((im + 16384) >> 15);
			}
		c1 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < 2 * N; i += 2) {
				int32_t v = Q6_R_cmpy_RR_s1_rnd_sat(*(int32_t *)&a[i], *(int32_t *)&b[i]);

				y += (int16_t)v + 3 * (v >> 16);
			}
		break;
	case 5: { /* float: multiply and add in one step, as C does it too */
		float s = 0, t = 0;

		c0 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < N; i++)
				s += f[i] * f[i];
		c1 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < N; i++)
				t = Q6_R_sfmpyacc_RR(t, f[i], f[i]);
		x = s;
		y = t;
		break;
	}
	case 6: /* how many bits are set */
		c0 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < N; i++)
				for (uint32_t v = w[i] * 40503u; v; v &= v - 1)
					x++;
		c1 = dsp_micros();
		for (int r = 0; r < 100; r++)
			for (int i = 0; i < N; i++)
				y += Q6_R_popcount_P((uint32_t)(w[i] * 40503u));
		break;
	default:
		return -1;
	}
	c2 = dsp_micros();
	o[0] = x == y;
	o[1] = c1 - c0;
	o[2] = c2 - c1;
	return 12;
}
