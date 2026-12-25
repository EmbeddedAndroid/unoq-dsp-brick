/* SPDX-License-Identifier: Apache-2.0 */
/* Checks the engine of unoq_play.h: time, touch and memory. In: number of the check. Out: how far it is off and what is allowed. */
#define PLAY_ALONE /* frame() and process() are not those of a page */
#include <unoq_play.h>

extern volatile float play_finger_at, play_pace;

static uint8_t out[968 + 4 * 1920 + 9 * 104] __attribute__((aligned(8)));
static uint32_t ms = 3600000; /* the DSP has been on for an hour */
static float a[2], sum[2], size;
static int calls, seen;

static void frames(const struct play_code *code, int n)
{
	for (; n; n--, ms += 20)
		play_frame(out, ms, code);
}

static float off(float got, float want)
{
	return got == got ? fabsf(got - want) : 1e9f;
}

static int named(const char *name, const char *want)
{
	while (*name && *name == *want)
		name++, want++;
	return *name == *want;
}

static float count(float t)
{
	calls++;
	a[0] = t;
	return finger.hit ? sum[0]++, 0 : 0;
}

static float hits_in_light(float x, float y, float t)
{
	a[1] = t;
	sum[1] += finger.hit;
	return 0;
}

static float broken(float t) /* size is 0 for a while */
{
	return clamp(lowpass(saw(110) / size, 800, 0.5) + bandpass(square(440 / size), 800, 0.5) + sine(220 / size) + sine(-1 / size) + sine(-1e15f) + smooth(1 / size, 0.01)
		+ echo(1 / size, 0.01, 0.5), -9, 9) * 0.02;
}

static float infinite(float t)
{
	return calls++ % 100 == 50 ? 1 / size : 0.1;
}

/* A soft kick, a softer light: any number above 0 is a start */
static float soft(float t)
{
	sum[0] = fmaxf(sum[0], fabsf(kick(hits("x...") * 0.5)));
	sum[1] += notes("A9") > 14000;
	return 0;
}

static float halves(float x, float y, float t)
{
	float hz = notes(y < 4 ? "C4 ." : "C5 .");

	sum[0] += off(hz, y < 4 ? 261.63 : 523.25) > 0.1;
	return lowpass(1, 2, 0);
}

static float voices(float t)
{
	static const char *const tune[] = {"C4 . . .", "G4 . . ."};

	for (int i = 0; i < 2; i++) {
		a[i] = notes(tune[i]);
		if (fabsf(echo(calls == 0 && i == 0, 0.1, 0)) > 0.5 && calls)
			sum[i] = calls;
	}
	calls++;
	return 0;
}

static float glide(float t)
{
	a[0] = smooth(440, 2);
	return 0;
}

static float patterns(float t)
{
	sum[0] += hits("1000");
	sum[1] += hits("x_ . -|\t...");
	return 0;
}

static const char *melody = "A4", *harmony = ".";

static float pianist(float t)
{
	return (tune(melody) + chord(harmony) + pluck(1 / size, 1)) * 0.5;
}

/* How loud was this tone in the last 80 ms? */
static float heard(float hz)
{
	static float last[4 * PLAY_BLOCK];

	for (int i = 0; i < 4 * PLAY_BLOCK; i++)
		last[i] = ((const struct play_frame *)out)->sound[i] * (1.0f / 32768);
	return sig_tone(last, 4 * PLAY_BLOCK, hz / PLAY_RATE);
}

/* A word of 0.4 s with one tone, every 1.5 s */
static float speaks(float t)
{
	static float picture[PLAY_COLS * PLAY_ROWS];
	int i = (calls++ + 24000) % 72000, columns; /* quiet at first */

	song.now = i < 19200 ? 0.3 * sine(1000) : 0;
	columns = word(picture);
	if (columns) {
		sum[0]++;
		sum[1] += columns != seen++ % PLAY_COLS + 1;
	}
	if (columns == PLAY_COLS)
		for (i = 0; i < PLAY_COLS * PLAY_ROWS; i++)
			a[i / PLAY_COLS == 4 && i % PLAY_COLS < 8] += picture[i]; /* 1000 Hz is in this row */
	return 0;
}

static float ramp(float t)
{
	watch(++calls);
	return 0;
}

static float after_a_touch(float x, float y, float t)
{
	float v = fade(finger.down && x == 3, 1), beat = hits("x...");

	if (x == 3)
		a[0] = v;
	if (x == 4) {
		a[1] = v;
		sum[0] += beat;
	}
	watch(x + /* time */ 100   * t);
	return v;
}

int frame(void *to, int out_max, uint32_t at) /* play_song() wants one */
{
	return 0;
}

static void touch(int down)
{
	static int count;

	count += down;
	play_finger_at = count << 16 | 48 << 8 | down;
}

int process(const void *in, int in_len, void *to, int out_max)
{
	const struct play_code counting = {hits_in_light, count}, dark = {hits_in_light}, bad = {.sound = broken}, tunes = {.sound = voices};
	const struct play_code slow = {.sound = glide}, beats = {.sound = patterns}, curve = {.sound = ramp}, glowing = {after_a_touch};
	const struct play_code speaking = {.sound = speaks}, piano_plays = {.sound = pianist}, endless = {.sound = infinite}, softly = {.sound = soft}, two = {halves};
	const struct play_frame *f = (const struct play_frame *)out;
	uint32_t kept[3] = {5, 6, 7}, message[5] = {PLAY_KEEP};
	const struct play_kept all = {kept, sizeof(kept)};
	float *o = to, e = 0, allowed = 0;

	a[0] = a[1] = sum[0] = sum[1] = 0;
	calls = seen = 0;
	play_pace = 1;
	switch (*(const int *)in) {
	case 0: /* the time starts with the program */
		play_frame(out, ms, &counting);
		e = off(a[1], 0) + off(a[0], 959.0 / 48000);
		frames(&counting, 50);
		e += off(a[1], 1);
		allowed = 1e-4;
		break;
	case 1: /* 96 times slower, and back to exactly real time */
		play_pace = 1.0 / 96;
		frames(&counting, 100);
		calls = 0;
		frames(&counting, 50);
		e = off(calls, 500);
		play_pace = 1;
		frames(&counting, 100);
		calls = 0;
		frames(&counting, 50);
		e += off(calls, 48000) + off(play.part, 0);
		allowed = 1;
		break;
	case 2: /* a touch starts once, for a sample and for a picture */
		touch(1);
		frames(&counting, 5);
		e = off(sum[0], 1) + off(sum[1], 104);
		touch(0);
		frames(&dark, 1);
		touch(1);
		frames(&dark, 5);
		e += off(sum[1], 208);
		touch(0);
		break;
	case 3: /* slow motion without sound */
		frames(&dark, 1);
		e = a[1];
		play_pace = 0.001;
		frames(&dark, 3000);
		e = off(a[1] - e, 0.06 + 0.02);
		allowed = 0.002;
		break;
	case 4: /* a division by 0 is over when the number is a good one again */
		size = 1;
		frames(&bad, 5);
		size = 0;
		frames(&bad, 1);
		size = 1;
		frames(&bad, 100);
		e = off(play.level, 0.08);
		allowed = 0.05;
		break;
	case 5: /* each turn of a loop is a voice */
		frames(&tunes, 10);
		e = off(a[0], 261.63) + off(a[1], 392) + off(sum[0], 4799) + sum[1];
		allowed = 1.1;
		break;
	case 6: /* smooth() arrives */
		frames(&slow, 1000);
		e = off(a[0], 440 * (1 - expf(-10)));
		allowed = 0.01;
		break;
	case 7: /* patterns: 8 sixteenths in a second. On the piano A minor has a C and no C#, a black key a major chord, and a dot ends all */
		frames(&beats, 400);
		e = off(sum[0], 16) + off(sum[1], 8);
		allowed = 2;
		size = 0;
		frames(&piano_plays, 25);
		e += 9 * (heard(440) < 0.05) + 9 * (heard(440) < 2 * heard(466.16));
		melody = ".";
		harmony = "A2";
		frames(&piano_plays, 60);
		e += 9 * (heard(261.63) < 2 * heard(277.18)) + 9 * (heard(220) < 0.02);
		harmony = "Bb2";
		frames(&piano_plays, 60);
		e += 9 * (heard(293.66) < 2 * heard(277.18));
		harmony = "."; /* and nothing at all is a rest too */
		melody = "";
		frames(&piano_plays, 60);
		e += 9 * (play.level > 0.001);
		break;
	case 8: /* watch() in slow motion has no holes */
		play_pace = 0.01;
		frames(&curve, 100);
		for (int i = 1; i < PLAY_POINTS; i++)
			e += play.probe[0][i] < play.probe[0][i - 1];
		e += off(play.probe[0][PLAY_POINTS - 1], calls);
		break;
	case 9: /* fade(), hits() and watch() in light(): each lamp for itself, seconds are seconds */
		touch(1);
		frames(&glowing, 2);
		e = off(a[0], 1);
		touch(0);
		frames(&glowing, 50);
		e += off(a[0], 0.01) + a[1];
		sum[0] = 0;
		frames(&glowing, 200);
		e += off(sum[0], 8 * 8) / 8 > 1;
		e += play.probe[1][0] >= play.probe[1][PLAY_POINTS - 1];
		e += f->probes != 2 || !named(f->probe_name[0], "++calls") || !named(f->probe_name[1], "x + 100 * t");
		allowed = 0.01;
		break;
	case 10: /* word(): 13 columns for each of three words, the tone in its row */
		frames(&speaking, 250);
		e = 10 * off(sum[0], 3 * PLAY_COLS) + 10 * sum[1] + off(a[1], 3 * 8) + a[0];
		allowed = 3;
		break;
	case 11: /* KEEP(): out, in again, and only if the size is the same */
		e = play_keep(&all, message, 3, message) != 0;
		e += play_keep(&all, message, 4, message) != 16 || message[1] != 5 || message[3] != 7;
		message[3] = 8;
		e += play_keep(&all, message, 12, message + 4) != 4 || kept[2] != 7;
		e += play_keep(&all, message, 16, message + 4) != 4 || kept[2] != 8;
		e += play_keep(0, message, 16, message + 4) != 4 || play_keep(0, message, 4, message) != 4;
		message[0]++;
		e += play_keep(&all, message, 16, message + 4) != 0;
		break;
	case 12: /* infinity is silence too, and wave() stays in its table */
		size = 0;
		frames(&endless, 5);
		for (int i = 0; i < f->kept * f->samples; i++)
			e += f->sound[i] < 0 || f->sound[i] > 3300;
		e += off(wave(-1e-9f), wave(0)) + (wave(size / size) == wave(size / size));
		break;
	case 13: /* a drum is hit by 0.5 too, and the highest notes are notes */
		frames(&softly, 50);
		e = (sum[0] < 0.5) + (sum[1] != 50 * PLAY_BLOCK);
		break;
	case 14: /* two texts in one place of light(), and a filter that is there at once */
		frames(&two, 25);
		e = sum[0] + off(out[24], 7);
		break;
	default:
		return 0;
	}
	o[0] = e;
	o[1] = allowed;
	return 8;
}
