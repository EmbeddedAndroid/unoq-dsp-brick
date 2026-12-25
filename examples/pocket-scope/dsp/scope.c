// Finds where a wave starts, measures it and draws it for the LED matrix.

#include <math.h>
#include <unoq_dsp.h>

#define ROWS 8
#define COLS 13

DSP_PARAM(waves, 2.0f, 0.5f, 10.0f); // how many waves fit on the matrix

struct request {
	float step_us; // time between two samples
	int count;
	uint8_t sample[]; // 0 to 255: 0 to 3.3 V
};

struct answer {
	float low, high, mean; // volts
	float hertz;           // 0: no wave found
	int start;             // the sample where a wave starts
	uint8_t leds[ROWS * COLS];
};

int process(const void *in, int in_len, void *out, int out_max)
{
	const struct request *r = in;
	struct answer *a = out;
	int low = 255, high = 0, sum = 0, first = -1, last = -1, starts = 0;

	if (in_len < (int)sizeof(*r) || r->count < COLS || r->count > in_len - (int)sizeof(*r)) {
		return 0;
	}
	for (int i = 0; i < r->count; i++) {
		int s = r->sample[i];

		low = s < low ? s : low;
		high = s > high ? s : high;
		sum += s;
	}

	// A wave starts where the signal passes the middle on its way up. It has to fall below
	// a lower line first, so noise at the middle does not count as many waves.
	int middle = (low + high) / 2, lower = middle - (high - low) / 8, armed = 0;

	for (int i = 0; high - low >= 8 && i < r->count; i++) {
		if (r->sample[i] < lower) {
			armed = 1;
		} else if (armed && r->sample[i] > middle) {
			armed = 0;
			first = first < 0 ? i : first;
			last = i;
			starts++;
		}
	}
	a->low = low * 3.3f / 255;
	a->high = high * 3.3f / 255;
	a->mean = sum * 3.3f / 255 / r->count;
	a->hertz = starts > 1 ? 1e6f * (starts - 1) / ((last - first) * r->step_us) : 0;
	a->start = first < 0 ? 0 : first;

	// Each column shows the average of its samples, each row an eighth of the way from low to high.
	float width = starts > 1 ? (float)(last - first) / (starts - 1) * waves / COLS
				 : (float)r->count / COLS;

	for (int col = 0; col < COLS; col++) {
		int from = a->start + (int)(col * width), to = a->start + (int)((col + 1) * width);
		int total = 0, n = 0, row = -1;

		for (int i = from; (i < to || i == from) && i < r->count; i++) {
			total += r->sample[i];
			n++;
		}
		if (n > 0) {
			row = high > low ? (high * n - total) * (ROWS - 1) / ((high - low) * n) : ROWS / 2;
		}
		for (int y = 0; y < ROWS; y++) {
			a->leds[y * COLS + col] = y == row ? 7 : 0;
		}
	}
	return sizeof(*a);
}
