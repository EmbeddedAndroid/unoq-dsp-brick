/* SPDX-License-Identifier: Apache-2.0 */
/*
 * Blocks of numbers: spectra, filters, measures and small classifiers.
 *
 * A block is an array of float. Where a pitch is asked for it is a part of the
 * sample rate: 440.0 / 48000. Filters remember, so give each its own struct,
 * static and zero at the start.
 *
 *   static struct sig_filter f;
 *   sig_lowpass(&f, 800.0 / 48000, 0.7);
 *   sig_run(&f, block, 480);
 */
#ifndef UNOQ_SIGNAL_H_
#define UNOQ_SIGNAL_H_

#include <math.h>
#include <string.h>
#include <unoq_dsp.h>

#define SIG_FFT_MAX 1024
#define SIG_PI 3.14159265f

struct sig_complex {
	float re, im;
} __attribute__((aligned(8)));

/* A square root 4 times as fast as sqrtf(), wrong by less than a part in 100000 */
static inline float sig_sqrt(float v)
{
	union {
		float f;
		uint32_t u;
	} y = {v};

	if (v < 1e-30f)
		return 0;
	y.u = 0x5f375a86 - (y.u >> 1);
	y.f *= 1.5f - 0.5f * v * y.f * y.f;
	y.f *= 1.5f - 0.5f * v * y.f * y.f;
	return v * y.f;
}

/* ---- spectra ---- */

/*
 * Fourier transform in place, n is a power of two from 4 to 1024. Each round
 * takes four numbers at once and puts them in order for the next (Stockham).
 */
void sig_fft(struct sig_complex *data, int n);

/*
 * How strong is each tone in n samples? n is a power of two from 8 to 1024,
 * out gets n / 2 values, out[k] belongs to the pitch k / n. A sine from -1 to 1
 * gives about 1. The ends are faded (Hann), so tones between two k do not smear.
 */
void sig_spectrum(const float *in, float *out, int n);

/* How strong is one tone in a block, without a spectrum (Goertzel)? A sine from -1 to 1 gives 1. */
float sig_tone(const float *in, int n, float pitch);

/* ---- filters ---- */

struct sig_filter {
	float b0, b1, b2, a1, a2; /* how it sounds */
	float z1, z2;             /* what it remembers */
};

void sig_shape(struct sig_filter *f, int kind, float pitch, float q, float gain);

/* pitch: at least 0.0002. q: 0.7 is smooth, 10 rings. You may call these while the filter runs. */
#define sig_lowpass(f, pitch, q)  sig_shape(f, 0, pitch, q, 1) /* keeps what is lower */
#define sig_highpass(f, pitch, q) sig_shape(f, 1, pitch, q, 1) /* keeps what is higher */
#define sig_bandpass(f, pitch, q) sig_shape(f, 2, pitch, q, 1) /* keeps this tone */
#define sig_notch(f, pitch, q)    sig_shape(f, 3, pitch, q, 1) /* takes this tone out */
#define sig_boost(f, pitch, q, gain) sig_shape(f, 4, pitch, q, sqrtf(gain)) /* this tone, gain times as strong */

/* One block through the filter, in place */
void sig_run(struct sig_filter *f, float *x, int n);

/* Sum of a[i] * b[i] */
float sig_dot(const float *restrict a, const float *restrict b, int n);

/*
 * A filter from your own list of weights (FIR). past must have room for
 * count + n floats and start at zero. The last weight is for the newest sample.
 * in and out may be the same block.
 */
void sig_fir(const float *weights, int count, float *past, const float *in, float *out, int n);

/*
 * Another number of samples for the same time: m from n, along a smooth curve.
 * If m is smaller, take out what is higher than half the new rate before.
 */
void sig_resample(const float *in, int n, float *out, int m);

/* ---- measures ---- */

float sig_mean(const float *x, int n);

/* Loudness: 0.71 for a sine from -1 to 1 */
float sig_rms(const float *x, int n);

float sig_peak(const float *x, int n);

/*
 * Where is the pattern in x? Tries every place, returns the best one, and in
 * score how alike they are: 1 is the same shape, 0 has nothing to do with it.
 * The level and the size do not count.
 */
int sig_find(const float *x, int n, const float *pattern, int count, float *score);

/* ---- small classifiers ---- */

/* One layer of a neural network: out[j] = bias[j] + sum of in[i] * weights[j * n + i] */
void sig_dense(const float *in, int n, const float *weights, const float *bias, float *out, int m);

void sig_relu(float *x, int n);

/* Turns the last layer into shares that add up to 1. Returns the largest. */
int sig_softmax(float *x, int n);

/* Which of count examples, each n numbers, is nearest to x? */
int sig_nearest(const float *x, const float *examples, int n, int count, float *distance);

#ifdef __hexagon__
/* ---- 16 bit: four products in one instruction. Arrays aligned to 8 bytes. ---- */

/* n a multiple of 4 */
int64_t sig_dot16(const int16_t *a, const int16_t *b, int n);

/* A FIR filter for int16_t, weights as parts of 32768. past and the order as in sig_fir(). */
void sig_fir16(const int16_t *weights, int count, int16_t *past, const int16_t *in, int16_t *out, int n);
#endif

#endif
