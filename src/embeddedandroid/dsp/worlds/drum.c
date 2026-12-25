// Drum: Tap or click the LEDs to play. They show the vibration you hear, slowed down so that you can see it.
//
// Each LED is one point of the drum, and its four neighbours pull on it. The three
// lines between //[ and //] move every point, 48,000 times a second at normal speed.

#include <unoq_play.h>

KNOB(tight, 0.004, 0.0004, 0.04);     // Increase this to tighten the drum and raise its pitch.
KNOB(ring, 0.99988, 0.999, 0.99999);  // Increase this to make the sound last longer.

#define W 15 // one more column on each side: the rim of the drum, which never moves

struct skin {
	float me[10 * W], next[10 * W], speed[10 * W];
};

// The program has the drum twice, because the sound is too fast to see: the LEDs
// show one that moves 96 times slower. Drag `time` to make the sound as slow.
static struct skin heard, seen;
static int touched;

static void rule(struct skin *skin)
{
	for (int y = 1; y <= PLAY_ROWS; y++) {
		for (int x = 1; x <= PLAY_COLS; x++) {
			float *at = &skin->me[y * W + x];
			float me = at[0], left = at[-1], right = at[1], up = at[-W], down = at[W];
			float speed = skin->speed[y * W + x], pull;

			//[ the rule
			pull  = left + right + up + down - 4 * me;
			speed = speed * ring + tight * pull;
			me    = me + speed;
			//]

			skin->speed[y * W + x] = lamp(x - 1, y - 1) ? speed : 0;
			skin->next[y * W + x] = lamp(x - 1, y - 1) ? me : 0;
		}
	}
	memcpy(skin->me, skin->next, sizeof(skin->me));
}

static void hit(struct skin *skin)
{
	float far = 0;

	for (int i = 0; i < 10 * W; i++)
		far += fabsf(skin->me[i]) + fabsf(skin->speed[i]);
	if (!(far < 1000)) // the numbers have grown without end: the next hit gets a new drum
		memset(skin, 0, sizeof(*skin));
	for (int y = 1; y <= PLAY_ROWS; y++)
		for (int x = 1; x <= PLAY_COLS; x++)
			skin->speed[y * W + x] += 0.06 * glow(x - 1, y - 1, finger.x, finger.y, 2.2);
}

float sound(float t)
{
	static float turn;
	float slow = fmaxf(96 * play.pace, 1), s = 0;

	if (finger.hit) {
		hit(&heard);
		hit(&seen);
		touched = 1;
	}
	rule(&heard);
	turn += 1;
	if (turn >= slow) {
		turn = fminf(turn - slow, 1);
		if (!touched) // before the first hit the LEDs move a little, without a sound
			seen.speed[4 * W + 7] += 0.002 * wave(t / 4 - 0.25);
		rule(&seen);
	}
	for (int x = 1; x <= PLAY_COLS; x++) // the sound comes from the speed of the drum: one point of each column, in different rows
		s += heard.speed[(x * 3 % 8 + 1) * W + x] * (x & 1 ? 1 : 0.6);
	return drive(s, 40);
}

float light(float x, float y, float t)
{
	return fabsf(seen.me[((int)y + 1) * W + (int)x + 1]) * 1.6;
}
