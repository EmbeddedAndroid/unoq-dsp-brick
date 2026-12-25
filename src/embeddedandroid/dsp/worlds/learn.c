// Learn: Draw a shape and give it a letter. Draw it again, and see whether the DSP recognizes it.
//
// The program learns how much each LED counts for A, for B and for C. It scores every example, and
// where the score is wrong it changes these numbers a little. The three lines between //[ and //] do
// that with the last six examples of each letter, 50 times a second at normal speed.

#include <unoq_play.h>

KNOB(quick, 0.3, 0, 2.5); // This is how quickly the program learns. Above 2 the scores never settle.
KNOB(teach, 0, 0, 5);     // The drawing is 1: an A, 2: a B, 3: a C. 4: forget all examples, 5: clear the drawing.

#define LAMPS (PLAY_COLS * PLAY_ROWS)
#define EXAMPLES 6 // of each letter. The next one replaces the oldest

static struct {
	int count[3];
	float example[3][EXAMPLES][LAMPS];
	float picture[LAMPS]; // what is on the LED matrix
	int spoken;           // it is a word, not a drawing
	int done;             // it is dim now, and the next stroke starts a new drawing
} here;
KEEP(here); // new code learns from the same examples

static float know[3][LAMPS], most[3]; // and the largest number in each
static float said, votes[3], wrong; // said: the last score
static float since;               // seconds since the picture changed
static int looked, answer, chime; // 1: the program says A, 2: B, 3: C, 0: it is not sure

static float rule(const float *me, float *know, float truth)
{
	float vote = 0, wrong;

	//[ the rule
	EACH_LAMP vote = vote + me[i] * know[i];
	wrong = truth - vote;
	EACH_LAMP know[i] = know[i] + quick * wrong * me[i];
	//]
	said = vote;
	return wrong;
}

// Once through all examples. In slow motion it waits in between.
static void practise(void)
{
	static float due;
	float worst = 0;

	due += play.pace;
	if (due < 1)
		return;
	due = 0;
	for (int n = 0; n < EXAMPLES; n++)
		for (int is = 0; is < 3; is++)
			for (int k = 0; k < 3 && n < here.count[is]; k++)
				worst = fmaxf(worst, fabsf(rule(here.example[is][n], know[k], k == is)));
	for (int k = 0; k < 3; k++) {
		most[k] = 0.01;
		EACH_LAMP {
			know[k][i] = clamp(know[k][i], -9, 9);
			most[k] = fmaxf(most[k], know[k][i]);
		}
	}
	wrong = clamp(worst, 0, 2);
}

// The same shape in another place, or the same word said louder, has to score the same: move the
// picture to the middle, and make the values of all LEDs add up to 0.
static int prepare(float *me)
{
	const float *picture = here.picture;
	float all = 0, x = 0, y = 0, size = 0;
	int right, down;

	EACH_LAMP {
		all += picture[i];
		x += picture[i] * (i % PLAY_COLS - 6);
		y += picture[i] * (i / PLAY_COLS - 3.5);
	}
	if (all < 0.5)
		return 0;
	right = roundf(x / all);
	down = here.spoken ? 0 : roundf(y / all); // the rows of a word are its tones: they stay where they are
	EACH_LAMP {
		int from_x = i % PLAY_COLS + right, from_y = i / PLAY_COLS + down;
		int inside = from_x >= 0 && from_x < PLAY_COLS && from_y >= 0 && from_y < PLAY_ROWS;

		me[i] = (inside ? picture[from_y * PLAY_COLS + from_x] : 0) - all / LAMPS;
		size += me[i] * me[i];
	}
	EACH_LAMP me[i] /= sqrtf(size + 1e-6);
	return 1;
}

// With examples of two letters, the program guesses when nothing has moved for a second.
static void look(void)
{
	static float me[LAMPS], copy[LAMPS];
	int best = 0, some = prepare(me), knows = !!here.count[0] + !!here.count[1] + !!here.count[2];

	for (int k = 0; k < 3; k++) {
		memcpy(copy, know[k], sizeof(copy)); // a guess must not change what the program has learned
		rule(me, copy, 0);
		votes[k] = some ? said : 0;
		if (votes[k] > 0.5 && (!best || votes[k] > votes[best - 1]))
			best = k + 1;
	}
	if (some && !looked && since > 1 && knows > 1) {
		answer = chime = best;
		looked = 1;
		since = 0;
	}
}

// A new drawing or a new word
static void begin(int word)
{
	if (!word)
		memset(here.picture, 0, sizeof(here.picture));
	here.spoken = word;
	looked = here.done = since = 0;
}

// Once for each picture
static void step(void)
{
	static int told;
	int is = (int)teach - 1;

	since += play.dt;
	if (looked && since > 0.6)
		here.done = 1;
	if (finger.down) {
		if (finger.hit && (here.done || here.spoken))
			begin(0);
		looked = since = 0; // one more stroke, and it waits again before it guesses
		EACH_LAMP here.picture[i] = fmaxf(here.picture[i], glow(i % PLAY_COLS, i / PLAY_COLS, finger.x, finger.y, 1.7));
	}
	if (is == 3) {
		memset(&here, 0, sizeof(here));
		memset(know, 0, sizeof(know));
		looked = 0;
	} else if (is == 4) {
		begin(0);
	} else if (is >= 0 && !told && prepare(here.example[is][here.count[is] % EXAMPLES])) {
		here.count[is]++;
		answer = is + 1;
		looked = here.done = 1;
		since = 0;
	}
	told = is >= 0;
	practise();
	look();
}

float sound(float t)
{
	static int deaf;
	static float note, pen;
	int now = chime, columns = song.on && !deaf ? word(here.picture) : 0;

	if (columns == 1)
		begin(1);
	if (columns)
		since = columns < PLAY_COLS ? 0 : 0.8;
	chime = 0;
	if (now) {
		note = key(57 + 5 * now);
		deaf = PLAY_RATE * 0.7; // else the microphone hears the answer
	}
	if (finger.hit)
		pen = key(76 - 2 * finger.y);
	deaf -= deaf > 0;
	return sine(note) * fade(now, 0.7) * 0.4 + sine(pen) * smooth(finger.down, 0.05) * 0.08;
}

float light(float x, float y, float t)
{
	static const uint8_t sign[4][PLAY_ROWS] = { // ? A B C, one number for each row
		{14, 17, 1, 2, 4, 0, 4}, {14, 17, 17, 31, 17, 17, 17}, {30, 17, 17, 30, 17, 17, 30}, {14, 17, 16, 16, 16, 17, 14},
	};

	if (play.lamp == 0) {
		step();
		watch(votes[0]);
		watch(votes[1]);
		watch(votes[2]);
		watch(wrong);
	}
	if (looked && since > 0.6 && since < 2)
		return x > 3 && x < 9 && sign[answer][(int)y] >> (8 - (int)x) & 1;
	return here.picture[play.lamp] * (here.done ? 0.4 : 1);
}

// For the page: what the program has learned for A, B and C. Then how many examples it has of each, and what it says.
float many(int n, float x, float y, float t)
{
	if (n < 3)
		return know[n][play.lamp] / most[n];
	return n == 3 && (y < 3 ? x < EXAMPLES && x < here.count[(int)y] : y == 3 && looked && x == answer);
}
