/* SPDX-License-Identifier: Apache-2.0 */
#ifndef SPEAKER_H_
#define SPEAKER_H_

#include <stdint.h>

struct speaker_state {
	uint32_t gain;
	uint32_t blocks;  /* taken since the DSP started */
	uint32_t gaps;    /* how often the sound ran dry or was cut */
	uint32_t ahead;   /* samples that wait to be played now */
	uint32_t played;  /* samples since the I2S started, wraps */
};

/* Loudness of dsp_speaker(), 256 is full. 0, as after the start, sends nothing. */
int speaker_gain(uint32_t gain);
void speaker_get(struct speaker_state *state);

#endif
