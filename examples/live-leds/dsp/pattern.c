// The Mandelbrot set on the LED matrix, zooming in and out for ever.
//
// Change something and save: the picture changes while the app runs.
// If you make a mistake, the console tells you where, and the old picture goes on.

#include <math.h>
#include <unoq_dsp.h>

#define ROWS 8
#define COLS 13
#define MAX_STEPS 48

// Numbers you can also change from Python. DSP_PARAM(name, start, lowest, highest)
DSP_PARAM(speed, 0.4f, 0.0f, 5.0f);

// The point we zoom in on. Try -0.7453, 0.1127 or 0.001643, 0.822467.
static const float center_x = -0.743644f;
static const float center_y = 0.131826f;

// How many steps until the point escapes. MAX_STEPS means never.
static int steps(float cx, float cy)
{
	float x = 0, y = 0;
	int n = 0;

	while (n < MAX_STEPS && x * x + y * y < 4) {
		float t = x * x - y * y + cx;

		y = 2 * x * y + cy;
		x = t;
		n++;
	}
	return n;
}

// Called for each picture. leds is one byte per LED, row by row: 0 is off, 7 is brightest.
int frame(void *leds, int size, uint32_t ms)
{
	uint8_t *led = leds;
	float zoom = powf(2.0f, 5.0f - 5.0f * cosf(ms * 0.001f * speed));

	for (int row = 0; row < ROWS; row++) {
		for (int col = 0; col < COLS; col++) {
			float cx = center_x + (col - 6) * 0.25f / zoom;
			float cy = center_y + (row - 3.5f) * 0.25f / zoom;
			int n = steps(cx, cy);

			led[row * COLS + col] = n == MAX_STEPS ? 0 : 1 + n % 7;
		}
	}
	return ROWS * COLS;
}
