// One beat: how late or early did it come? Keeps the worst one until Python has seen it.

#include <unoq_dsp.h>

DSP_PARAM(period, 1000.0f, 1000.0f, 1000000.0f); // microseconds between two beats

#define HISTORY 100 // beats

int frame(void *out, int out_max, uint32_t ms)
{
	static uint32_t last, beat;
	static int error[HISTORY];
	uint32_t now = dsp_micros();
	int worst = 0;

	if (beat > 0) {
		error[beat % HISTORY] = (int)(now - last) - (int)period;
	}
	last = now;
	beat++;

	for (int i = 0; i < HISTORY; i++) {
		int e = error[i] < 0 ? -error[i] : error[i];

		if (e > worst) {
			worst = e;
		}
	}
	*(int *)out = worst;
	return sizeof(int);
}
