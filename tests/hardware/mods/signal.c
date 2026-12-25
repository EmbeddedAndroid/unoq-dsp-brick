/* SPDX-License-Identifier: Apache-2.0 */
/* Checks unoq_signal.h against the plainest way to compute the same. In: number of the check. Out: the largest error and the error allowed. */
#include <unoq_signal.h>

#define N 1024

static struct sig_complex a[N], b[N];
static float x[2 * N], y[2 * N], z[2 * N], past[64 + N], turn[N][2];

static float noise(void)
{
	static uint32_t r = 1;

	r = r * 1664525u + 1013904223u;
	return (int32_t)r * (1.0f / 2147483648.0f);
}

static void sine(float *to, int n, float pitch)
{
	for (int i = 0; i < n; i++)
		to[i] = sinf(2 * SIG_PI * pitch * i);
}

static float worst(float error, float got, float want)
{
	return fmaxf(error, got == got ? fabsf(got - want) : 1e9f);
}

int setup(void)
{
	for (int i = 0; i < N; i++) {
		turn[i][0] = cosf(i * (2 * SIG_PI / N));
		turn[i][1] = -sinf(i * (2 * SIG_PI / N));
	}
	return 0;
}

static float fourier(int n)
{
	float e = 0;

	for (int i = 0; i < n; i++)
		b[i] = a[i] = (struct sig_complex){noise(), noise()};
	sig_fft(a, n);
	for (int k = 0; k < n; k += n > 64 ? 37 : 1) {
		float re = 0, im = 0;

		for (int i = 0; i < n; i++) {
			const float *w = turn[i * k % n * (N / n)];

			re += b[i].re * w[0] - b[i].im * w[1];
			im += b[i].re * w[1] + b[i].im * w[0];
		}
		e = worst(worst(e, a[k].re, re), a[k].im, im);
	}
	return e / n;
}

/* How much of a tone comes through a filter */
static float through(struct sig_filter *f, float pitch)
{
	sine(x, 2 * N, pitch);
	sig_run(f, x, N);
	sig_run(f, x + N, N);
	return sig_rms(x + N, N) * sqrtf(2);
}

int process(const void *in, int in_len, void *out, int out_max)
{
	struct sig_filter f = {0};
	float e = 0, allowed = 1e-5f, score, *o = out;

	switch (*(const int *)in) {
	case 0:
		for (int n = 4; n <= 1024; n *= 2)
			e = fmaxf(e, fourier(n));
		break;
	case 1: /* a tone of 0.5 on a level of 0.25 */
		for (int n = 64; n <= 1024; n *= 2) {
			for (int i = 0; i < n; i++)
				x[i] = 0.25f + 0.5f * sinf(2 * SIG_PI * 10 * i / n);
			sig_spectrum(x, y, n);
			for (int k = 0; k < n / 2; k++) /* Hann: half of it on each side, and the level counts twice at 0 */
				e = worst(e, y[k], k == 10 ? 0.5f : k == 9 || k == 11 ? 0.25f : k == 0 ? 0.5f : k == 1 ? 0.25f : 0);
		}
		allowed = 1e-4f;
		break;
	case 2:
		sine(x, N, 20.0f / N);
		e = worst(worst(0, sig_tone(x, N, 20.0f / N), 1), sig_tone(x, N, 100.0f / N), 0);
		allowed = 1e-3f;
		break;
	case 3:
		sig_lowpass(&f, 0.02f, 0.7071f);
		e = worst(worst(e, through(&f, 0.001f), 1), through(&f, 0.02f), 0.7071f);
		e = worst(e, through(&f, 0.4f), 0);
		sig_highpass(&f, 0.02f, 0.7071f);
		e = worst(worst(e, through(&f, 0.4f), 1), through(&f, 0.02f), 0.7071f);
		sig_bandpass(&f, 0.0625f, 2);
		e = worst(worst(e, through(&f, 0.0625f), 1), through(&f, 0.002f), 0);
		sig_notch(&f, 0.0625f, 2);
		e = worst(worst(e, through(&f, 0.0625f), 0), through(&f, 0.4375f), 1);
		sig_boost(&f, 0.0625f, 2, 4);
		e = worst(worst(e, through(&f, 0.0625f) / 4, 1), through(&f, 0.4375f), 1);
		sig_lowpass(&f, 0, 0.7071f); /* as low as it goes: the level is right, and nothing runs away */
		for (int i = 0; i < 40; i++) {
			for (int k = 0; k < N; k++)
				x[k] = 1;
			sig_run(&f, x, N);
		}
		e = worst(e, x[N - 1], 1);
		allowed = 0.05f;
		break;
	case 4: /* in blocks of any length, and in place */
		for (int i = 0; i < N; i++)
			x[i] = z[i] = noise();
		for (int i = 0; i < 37; i++)
			y[i] = noise();
		for (int i = 0, n = 1; i < N; i += n, n = n * 3 % 101 + 1) {
			n = n < N - i ? n : N - i;
			sig_fir(y, 37, past, z + i, z + i, n);
		}
		for (int i = 0; i < N; i++) {
			float s = 0;

			for (int k = 0; k < 37; k++)
				s += i - 36 + k >= 0 ? y[k] * x[i - 36 + k] : 0;
			e = worst(e, z[i], s);
		}
		break;
	case 5:
		sine(x, 100, 0.03f);
		sig_resample(x, 100, y, 173);
		for (int i = 4; i < 165; i++)
			e = worst(e, y[i], sinf(2 * SIG_PI * 0.03f * i * 100 / 173));
		allowed = 1e-3f;
		break;
	case 6:
		for (int i = 0; i < N; i++)
			x[i] = noise();
		e = sig_find(x, N, x + 700, 60, &score) != 700;
		e = worst(e, score, 1);
		for (int i = 0; i < 60; i++)
			y[i] = -3 * x[300 + i];
		sig_find(x + 300, 60, y, 60, &score);
		e = worst(e, score, -1);
		for (int i = 500; i < N; i++)
			x[i] *= 0.001f; /* what was loud before does not count */
		e = fmaxf(e, sig_find(x, N, x + 800, 60, &score) != 800);
		e = worst(e, score, 1);
		for (int i = 0; i < 60; i++)
			y[i] = 512; /* nothing looks like a flat line, and silence like nothing */
		sig_find(x, N, y, 60, &score);
		e = worst(e, score, 0);
		memset(y, 0, sizeof(y));
		sig_find(y, N, x + 800, 60, &score);
		e = worst(e, score, 0);
		break;
	case 7: {
		static const float in3[3] = {1, 2, -1}, w[6] = {1, 0, 0, 0.5f, 0.5f, 1}, bias[2] = {0.5f, -2};
		static const float examples[6] = {0, 0, 1, 1, 5, 5}, me[2] = {1.5f, 1};

		sig_dense(in3, 3, w, bias, y, 2); /* 1.5 and -1.5 */
		e = worst(worst(0, y[0], 1.5f), y[1], -1.5f);
		e = fmaxf(e, sig_softmax(y, 2) != 0);
		e = worst(worst(e, y[0], 0.952574f), y[1], 0.047426f);
		y[0] = -1;
		y[1] = 1;
		sig_relu(y, 2);
		e = worst(worst(e, y[0], 0), y[1], 1);
		e = fmaxf(e, sig_nearest(me, examples, 2, 3, &score) != 1);
		e = worst(e, score, 0.5f);
		break;
	}
	case 8:
		x[0] = -4;
		x[1] = 3;
		e = worst(worst(worst(0, sig_mean(x, 2), -0.5f), sig_peak(x, 2), 4), sig_rms(x, 2), sqrtf(12.5f));
		for (float v = 1e-9f; v < 1e9f; v *= 1.37f)
			e = worst(e, sig_sqrt(v) / sqrtf(v), 1);
		e = worst(e, sig_sqrt(0), 0);
		break;
#ifdef __hexagon__
	case 9: {
		static int16_t p[N] __attribute__((aligned(8))), q[N] __attribute__((aligned(8))), r[N], before[64 + N];
		int64_t s = 0;

		for (int i = 0; i < N; i++) {
			p[i] = (int16_t)(noise() * 32767);
			q[i] = (int16_t)(noise() * 32767);
			s += p[i] * q[i];
		}
		e = sig_dot16(p, q, N) != s;
		sig_fir16(q, 64, before, p, r, 500);
		sig_fir16(q, 64, before, p + 500, r + 500, 524);
		for (int i = 0; i < N; i++) {
			s = 16384;
			for (int k = 0; k < 64; k++)
				s += i - 63 + k >= 0 ? q[k] * p[i - 63 + k] : 0;
			s >>= 15;
			e = fmaxf(e, r[i] != (s > 32767 ? 32767 : s < -32768 ? -32768 : s));
		}
		memset(before, 0, sizeof(before));
		for (int i = 0; i < 6; i++)
			q[i] = i < 4 ? 0 : 16384;
		sig_fir16(q, 6, before, p, r, 7);
		e = fmaxf(e, fabsf(r[6] - (p[6] + p[5]) * 0.5f) > 1);
		break;
	}
#endif
	default:
		return 0;
	}
	o[0] = e;
	o[1] = allowed;
	return 8;
}
