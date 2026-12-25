/* SPDX-License-Identifier: Apache-2.0 */
/*
 * Write code for the DSP of the UNO Q. Define any of these three functions:
 *
 *   setup    runs once after loading. Return 0, or a negative number to refuse.
 *   process  gets one block of data and returns how many bytes it wrote to out.
 *   frame    runs again and again and returns how many bytes it wrote to out.
 *
 * None of them may wait. Values made with DSP_PARAM can be changed from
 * Python while the code runs.
 */
#ifndef UNOQ_DSP_H_
#define UNOQ_DSP_H_

#include <stddef.h>
#include <stdint.h>

int setup(void);
int process(const void *in, int in_len, void *out, int out_max);
int frame(void *out, int out_max, uint32_t ms);

struct dsp_param {
	volatile float *value;
	float min, max;
};

/* DSP_PARAM(zoom, 1.0f, 0.5f, 8.0f): a float named zoom, its start and limits */
#define DSP_PARAM(name, start, low, high)                                      \
	volatile float name = (start);                                         \
	const struct dsp_param dsp_param_##name = { &name, (low), (high) }

/* Time since the DSP started */
uint32_t dsp_micros(void);
/* Print a line in the console of the app. Long lines are cut. */
void dsp_log(const char *text);
/*
 * Play sound on the display at the USB-C port, 48000 samples a second for each
 * of 1 or 2 channels (left, right, left ...). count is for one channel. Bring
 * 20 ms of it every 20 ms: it is heard 20 to 40 ms later, what comes too late
 * leaves a gap. The user sets the loudness.
 */
void dsp_speaker(const int16_t *samples, int count, int channels);

#endif
