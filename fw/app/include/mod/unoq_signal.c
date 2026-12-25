/* SPDX-License-Identifier: Apache-2.0 */
/* The larger functions of unoq_signal.h. The service has them compiled already. */
#include <unoq_signal.h>

/* One turn in SIG_FFT_MAX steps */
static struct sig_complex sig_turn[SIG_FFT_MAX];

static void sig_start(void)
{
	if (sig_turn[0].re == 1)
		return;
	for (int i = 0; i < SIG_FFT_MAX; i++) {
		sig_turn[i].re = cosf(i * (2 * SIG_PI / SIG_FFT_MAX));
		sig_turn[i].im = -sinf(i * (2 * SIG_PI / SIG_FFT_MAX));
	}
	sig_turn[0].re = 1;
}

static inline struct sig_complex sig_times(struct sig_complex a, struct sig_complex w)
{
	return (struct sig_complex){a.re * w.re - a.im * w.im, a.re * w.im + a.im * w.re};
}

/* A wrong n would write past the end of the tables. */
static int sig_fits(int n, int low)
{
	static uint8_t said;

	if (n >= low && n <= SIG_FFT_MAX && !(n & (n - 1)))
		return 1;
	if (!said)
		dsp_log("sig_fft() and sig_spectrum() need a power of two, at most 1024.");
	said = 1;
	return 0;
}

void sig_fft(struct sig_complex *data, int n)
{
	static struct sig_complex spare[SIG_FFT_MAX];
	struct sig_complex *from = data, *to = spare, *swap;
	int step = 1, size = n;

	if (!sig_fits(n, 4))
		return;
	sig_start();
	for (; size >= 4; size /= 4, step *= 4) {
		const int quarter = size / 4, turn = SIG_FFT_MAX / size;

		for (int p = 0; p < quarter; p++) {
			const struct sig_complex w1 = sig_turn[p * turn], w2 = sig_turn[2 * p * turn], w3 = sig_turn[3 * p * turn];
			const struct sig_complex *restrict a = &from[step * p], *restrict b = a + step * quarter;
			const struct sig_complex *restrict c = b + step * quarter, *restrict d = c + step * quarter;
			struct sig_complex *restrict o0 = &to[step * 4 * p], *restrict o1 = o0 + step;
			struct sig_complex *restrict o2 = o1 + step, *restrict o3 = o2 + step;

			for (int q = 0; q < step; q++) {
				struct sig_complex s = {a[q].re + c[q].re, a[q].im + c[q].im}, u = {a[q].re - c[q].re, a[q].im - c[q].im};
				struct sig_complex t = {b[q].re + d[q].re, b[q].im + d[q].im}, v = {b[q].im - d[q].im, d[q].re - b[q].re};

				o0[q] = (struct sig_complex){s.re + t.re, s.im + t.im};
				o1[q] = sig_times((struct sig_complex){u.re + v.re, u.im + v.im}, w1);
				o2[q] = sig_times((struct sig_complex){s.re - t.re, s.im - t.im}, w2);
				o3[q] = sig_times((struct sig_complex){u.re - v.re, u.im - v.im}, w3);
			}
		}
		swap = from;
		from = to;
		to = swap;
	}
	if (size == 2) {
		for (int q = 0; q < step; q++) {
			struct sig_complex a = from[q], b = from[q + step];

			to[q] = (struct sig_complex){a.re + b.re, a.im + b.im};
			to[q + step] = (struct sig_complex){a.re - b.re, a.im - b.im};
		}
		from = to;
	}
	if (from != data)
		memcpy(data, from, n * sizeof(*data));
}

void sig_spectrum(const float *in, float *out, int n)
{
	static struct sig_complex half[SIG_FFT_MAX / 2];
	const int turn = 2 * SIG_FFT_MAX / n;
	const float scale = 2.0f / n;

	if (!sig_fits(n, 8)) {
		memset(out, 0, n > 0 ? n / 2 * sizeof(*out) : 0);
		return;
	}
	sig_start();
	for (int i = 0; i < n / 2; i++) {
		/* Even samples are the real parts, odd ones the imaginary parts: half the work. */
		struct sig_complex w = sig_turn[(i * turn) & (SIG_FFT_MAX - 1)], w1 = sig_turn[((2 * i + 1) * turn / 2) & (SIG_FFT_MAX - 1)];

		half[i].re = in[2 * i] * (0.5f - 0.5f * w.re);
		half[i].im = in[2 * i + 1] * (0.5f - 0.5f * w1.re);
	}
	sig_fft(half, n / 2);
	for (int k = 0; k < n / 2; k++) {
		struct sig_complex a = half[k], b = half[(n / 2 - k) & (n / 2 - 1)], w = sig_turn[k * turn / 2];
		struct sig_complex even = {0.5f * (a.re + b.re), 0.5f * (a.im - b.im)}, odd = {0.5f * (a.im + b.im), 0.5f * (b.re - a.re)};
		struct sig_complex o = sig_times(odd, w);
		float re = even.re + o.re, im = even.im + o.im;

		out[k] = sig_sqrt(re * re + im * im) * scale * 2;
	}
}

float sig_tone(const float *in, int n, float pitch)
{
	float c = 2 * cosf(2 * SIG_PI * pitch), a = 0, b = 0;

	for (int i = 0; i < n; i++) {
		float s = in[i] + c * a - b;

		b = a;
		a = s;
	}
	return sqrtf(fmaxf(a * a + b * b - c * a * b, 0)) * 2 / n;
}

void sig_shape(struct sig_filter *f, int kind, float pitch, float q, float gain)
{
	float w = 2 * SIG_PI * fminf(fmaxf(pitch, 0.0002f), 0.49f), c = cosf(w), s = sinf(w) / (2 * fmaxf(q, 0.01f)), a0 = 1 + s;
	float b0 = 1 + s, b1 = -2 * c, b2 = 1 - s, a2 = 1 - s;

	if (kind == 0 || kind == 1) {
		b0 = b2 = kind ? (1 + c) / 2 : (1 - c) / 2;
		b1 = kind ? -(1 + c) : 1 - c;
	} else if (kind == 2) {
		b0 = s;
		b1 = 0;
		b2 = -s;
	} else if (kind == 3) {
		b0 = b2 = 1;
	} else {
		gain = fmaxf(gain, 0.01f);
		a0 = 1 + s / gain;
		a2 = 1 - s / gain;
		b0 = 1 + s * gain;
		b2 = 1 - s * gain;
	}
	f->b0 = b0 / a0;
	f->b1 = b1 / a0;
	f->b2 = b2 / a0;
	f->a1 = -2 * c / a0;
	f->a2 = a2 / a0;
}

void sig_run(struct sig_filter *f, float *x, int n)
{
	const float b0 = f->b0, b1 = f->b1, b2 = f->b2, a1 = -f->a1, a2 = -f->a2;
	float z1 = f->z1, z2 = f->z2;

	for (int i = 0; i < n; i++) {
		float in = x[i], out = b0 * in + z1;

		z1 = z2 + b1 * in + a1 * out; /* in this order the DSP waits less */
		z2 = b2 * in + a2 * out;
		x[i] = out;
	}
	f->z1 = z1;
	f->z2 = z2;
}

float sig_dot(const float *restrict a, const float *restrict b, int n)
{
	float s0 = 0, s1 = 0, s2 = 0, s3 = 0;
	int i;

	for (i = 0; i + 3 < n; i += 4) {
		s0 += a[i] * b[i];
		s1 += a[i + 1] * b[i + 1];
		s2 += a[i + 2] * b[i + 2];
		s3 += a[i + 3] * b[i + 3];
	}
	for (; i < n; i++)
		s0 += a[i] * b[i];
	return s0 + s1 + s2 + s3;
}

void sig_fir(const float *weights, int count, float *past, const float *in, float *out, int n)
{
	memcpy(past + count, in, n * sizeof(float));
	for (int i = 0; i < n; i++)
		out[i] = sig_dot(weights, past + i + 1, count);
	memmove(past, past + n, count * sizeof(float));
}

void sig_resample(const float *in, int n, float *out, int m)
{
	const float step = (float)n / m;

	for (int i = 0; i < m; i++) {
		float at = i * step, t;
		int k = (int)at;
		float a = in[k ? k - 1 : 0], b = in[k], c = in[k + 1 < n ? k + 1 : n - 1], d = in[k + 2 < n ? k + 2 : n - 1];

		t = at - k;
		out[i] = b + 0.5f * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)));
	}
}

float sig_mean(const float *x, int n)
{
	float s = 0;

	for (int i = 0; i < n; i++)
		s += x[i];
	return s / n;
}

float sig_rms(const float *x, int n)
{
	return sqrtf(sig_dot(x, x, n) / n);
}

float sig_peak(const float *x, int n)
{
	float m = 0;

	for (int i = 0; i < n; i++)
		m = fmaxf(m, fabsf(x[i]));
	return m;
}

int sig_find(const float *x, int n, const float *pattern, int count, float *score)
{
	float level = sig_mean(pattern, count), own = sig_dot(pattern, pattern, count) - level * level * count, best = -2;
	int at = 0;

	for (int i = 0; i + count <= n; i++) {
		float here = sig_mean(x + i, count), power = sig_dot(x + i, x + i, count) - here * here * count;
		float s = (sig_dot(x + i, pattern, count) - here * level * count) / sqrtf(fmaxf(own, 1e-30f) * fmaxf(power, 1e-30f));

		if (own > 1e-6f * level * level * count && power > 1e-6f * here * here * count && s > best) {
			best = s;
			at = i;
		}
	}
	if (score)
		*score = best < -1.5f ? 0 : best; /* a line without a shape is like nothing */
	return at;
}

void sig_dense(const float *in, int n, const float *weights, const float *bias, float *out, int m)
{
	for (int j = 0; j < m; j++)
		out[j] = bias[j] + sig_dot(in, weights + j * n, n);
}

void sig_relu(float *x, int n)
{
	for (int i = 0; i < n; i++)
		x[i] = fmaxf(x[i], 0);
}

int sig_softmax(float *x, int n)
{
	float sum = 0, most;
	int best = 0;

	for (int i = 1; i < n; i++)
		best = x[i] > x[best] ? i : best;
	most = x[best];
	for (int i = 0; i < n; i++)
		sum += x[i] = expf(x[i] - most);
	for (int i = 0; i < n; i++)
		x[i] /= sum;
	return best;
}

int sig_nearest(const float *x, const float *examples, int n, int count, float *distance)
{
	float best = 1e30f;
	int at = 0;

	for (int e = 0; e < count; e++, examples += n) {
		float s = 0;

		for (int i = 0; i < n; i++)
			s += (x[i] - examples[i]) * (x[i] - examples[i]);
		if (s < best) {
			best = s;
			at = e;
		}
	}
	if (distance)
		*distance = sqrtf(best);
	return at;
}

#ifdef __hexagon__
int64_t sig_dot16(const int16_t *a, const int16_t *b, int n)
{
	const int64_t *restrict p = (const int64_t *)a, *restrict q = (const int64_t *)b;
	int64_t s = 0;

	for (int i = 0; i < n / 4; i++)
		s = __builtin_HEXAGON_M2_vrmac_s0(s, p[i], q[i]);
	return s;
}

void sig_fir16(const int16_t *weights, int count, int16_t *past, const int16_t *in, int16_t *out, int n)
{
	memcpy(past + count, in, n * 2);
	for (int i = 0; i < n; i++) {
		const int64_t *restrict w = (const int64_t *)weights;
		const int16_t *restrict x = past + i + 1; /* aligned only every fourth time */
		int64_t s = 16384;

		for (int k = 0; k < count / 4; k++, x += 4)
			s = __builtin_HEXAGON_M2_vrmac_s0(s, w[k], __builtin_HEXAGON_A2_combinew(
				__builtin_HEXAGON_A2_combine_ll(x[3], x[2]), __builtin_HEXAGON_A2_combine_ll(x[1], x[0])));
		for (int k = count & ~3; k < count; k++)
			s += weights[k] * *x++;
		out[i] = (int16_t)__builtin_HEXAGON_A2_sath(__builtin_HEXAGON_A2_sat(s >> 15));
	}
	memmove(past, past + n, count * 2);
}
#endif
