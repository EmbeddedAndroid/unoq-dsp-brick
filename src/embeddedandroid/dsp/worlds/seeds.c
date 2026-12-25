// Seeds: Select two pictures and mix them. Their code grows into seven new ones.
//
// x is the column, 0 to 12. y is the row, 0 to 7. t is the time in seconds.
// Return 0 for a dark LED and 1 for a bright one.

#include <unoq_play.h>

KNOB(chosen, 0, 0, 8); // the picture that your board shows

float many(int n, float x, float y, float t)
{
	switch (n) {
	//[ the seeds
	case 0: return wave(x / 9 + t * 0.3) * wave(y / 7 - t * 0.2);
	case 1: return wave(hypotf(x - 6, y - 3.5) / 5 - t * 0.5);
	case 2: return wave((x + y) / 6 + wave(t * 0.1) * 2);
	case 3: return glow(x, y, 6 + 5 * sinf(t), 3.5 + 3 * cosf(t * 1.3), 3);
	case 4: return speckle(x, y + (int)(t * 4)) > 0.8;
	case 5: return wave(atan2f(y - 3.5, x - 6) / TAU * 3 + t * 0.4);
	case 6: return wave(x * y / 30 - t * 0.3);
	case 7: return fabsf(y - 3.5 - 3 * sinf(x * 0.5 + t * 2)) < 0.8;
	case 8: return ((int)(x + t * 3) ^ (int)y) % 4 == 0;
	//]
	}
	return 0;
}

float light(float x, float y, float t)
{
	return many((int)chosen, x, y, t);
}
