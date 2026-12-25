// Flame: Press and hold an LED to add heat. Then turn up `rain` and try to put the fire out.
//
// Each LED gets its heat from the row below it. The three lines between //[ and //]
// calculate how the heat rises and cools, 50 times a second at normal speed.

#include <unoq_play.h>

KNOB(cool, 0.16, 0.02, 0.4);  // Increase this to cool the flame faster and make it smaller.
KNOB(wild, 0.6, 0, 1);        // Increase this to make the flame move more from side to side.
KNOB(rain, 0, 0, 1);          // Increase this to make it rain. Each drop cools the LED it hits.

#define W 15

static float heat[10 * W];
static float roar;

static float chance(void)
{
	return noise() * 0.5 + 0.5;
}

static void rule(void)
{
	roar = 0;
	for (int x = 1; x <= PLAY_COLS; x++) // fresh heat, one row below the LEDs
		heat[9 * W + x] = glow(x - 1, 0, 6 + wave(play.now * (0.45 / PLAY_RATE)), 0, 6) * (0.75 + 0.5 * chance());
	for (int y = 1; y <= PLAY_ROWS; y++) {
		for (int x = 1; x <= PLAY_COLS; x++) {
			float *below = &heat[(y + 1) * W + x];
			float wind = (chance() - 0.5) * wild, me;

			//[ the rule
			me = below[0] * 0.5 + below[-1] * (0.25 + wind) + below[1] * (0.25 - wind);
			me = me - cool * chance();
			me = me + 0.8 * finger.down * glow(x - 1, y - 1, finger.x, finger.y, 2);
			//]

			if (chance() < rain * 0.3)
				me = me * 0.2;
			heat[y * W + x] = lamp(x - 1, y - 1) ? clamp(me, 0, 1.2) : 0;
			roar += heat[y * W + x] * (1.0 / 104);
		}
	}
}

float sound(float t)
{
	// Short bursts of noise crackle. The more heat, the more of them.
	float crack = fade(chance() < roar * 0.0006, 0.02);

	return lowpass(noise(), 180, 0.1) * roar * 0.9 + bandpass(noise() * crack, 2400, 0.5) * 0.7
		+ highpass(noise(), 5000, 0) * rain * 0.12;
}

float light(float x, float y, float t)
{
	static uint32_t done;

	if (play.now / PLAY_BLOCK != done) { // 50 times a second, less often in slow motion
		done = play.now / PLAY_BLOCK;
		rule();
	}
	return heat[((int)y + 1) * W + (int)x + 1];
}
