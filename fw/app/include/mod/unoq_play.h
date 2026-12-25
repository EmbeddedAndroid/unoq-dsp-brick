/* SPDX-License-Identifier: Apache-2.0 */
/*
 * Light and sound in a few lines. Write one of these functions, or both:
 *
 *   float light(float x, float y, float t)
 *       How bright is the LED at column x (0 to 12), row y (0 to 7), t
 *       seconds after the program started? 0 is off, 1 is brightest.
 *
 *   float sound(float t)
 *       The next sample, -1 to 1. The DSP asks 48000 times a second. Make
 *       tones with sine(hz): after some minutes t is too coarse for sinf(t).
 *
 * KNOB(name, start, lowest, highest) makes a knob on the page and a number in
 * the code. finger.x, finger.y and finger.down say where somebody touches the
 * LEDs on the page, piano.hz and piano.down which key.
 *
 * Everything that sounds remembers where it was, for each place in the code.
 * In a loop each turn is a voice of its own, and in light() each lamp. hits()
 * and notes() know 8 texts in one place, echo() 4 voices.
 *
 * tune("E5-E5-F5-G5-") is a melody on a piano, chord("C3---x---") the chords
 * for it, and pluck(piano.hz, piano.hit) one note.
 *
 * song.now is the next sample of the file that somebody dropped on the page or
 * of the voice they recorded, song.on tells whether there is one.
 *
 * KEEP(variable) lets a variable outlive a change of the code. Without it a new
 * program starts from nothing. One in a program: it can be a struct.
 *
 * float many(int n, float x, float y, float t) draws 9 pictures side by
 * side, n is 0 to 8. They share one memory: use t there, not sine(hz).
 */
#ifndef UNOQ_PLAY_H_
#define UNOQ_PLAY_H_

#include <math.h>
#include <string.h>
#include <unoq_dsp.h>
#include <unoq_signal.h>

#define PLAY_RATE 48000
#define PLAY_COLS 13
#define PLAY_ROWS 8
#define PLAY_VOICES 128 /* more than lamps */
#define PLAY_BLOCK 960  /* samples in one frame: 20 ms */
#define PLAY_KEPT 4     /* blocks in each frame, so that a slow reader loses none */
#define PLAY_PROBES 6
#define PLAY_LINES 4    /* echoes in a program */
#define PLAY_POINTS 32  /* values of each probe in one block */
#define PLAY_MAGIC 0x31594c50u /* "PLY1" */

#define PLAY_KEEP 0x3150454bu  /* "KEP1" */

#define TAU 6.2831853f
#define PLAY_PICTURES 9
/* EACH_LAMP picture[i] = 0; */
#define EACH_LAMP _Pragma("clang loop unroll(disable)") for (int i = 0; i < PLAY_COLS * PLAY_ROWS; i++)
#define KNOB(name, start, low, high) DSP_PARAM(name, start, low, high)

/* hit is 1 when the touch starts: for one sample in sound(), for one picture in light(). */
struct play_finger {
	float x, y;
	int down, hit;
};

struct play_piano {
	float hz;
	int down, hit;
};

struct play_song {
	float now;
	int on;
};

float light(float x, float y, float t) __attribute__((weak));
float sound(float t) __attribute__((weak));
float many(int n, float x, float y, float t) __attribute__((weak));

/* What the program has. The address is 0 for what it has not. */
struct play_code {
	float (*light)(float x, float y, float t);
	float (*sound)(float t);
	float (*many)(int n, float x, float y, float t);
};

/* A variable that stays when the code changes */
struct play_kept {
	void *at;
	uint32_t size;
};

extern const struct play_kept play_kept __attribute__((weak));

#define KEEP(variable) \
	_Static_assert(sizeof(variable) <= 32000, "KEEP() has room for 32000 bytes"); \
	const struct play_kept play_kept = {&(variable), sizeof(variable)}

struct play_frame {
	uint32_t magic;
	uint32_t block;     /* number of the newest block */
	uint16_t samples;   /* in one block */
	uint8_t kept;       /* blocks in the sound, 0 without sound() */
	uint8_t probes;
	uint32_t step;      /* sixteenths since the DSP started */
	float level;
	int32_t late;       /* microseconds between this frame and the last one, less the 20 ms there should be */
	uint8_t led[PLAY_COLS * PLAY_ROWS];
	char probe_name[PLAY_PROBES][12];
	float probe[PLAY_PROBES][PLAY_POINTS];
	int16_t sound[];    /* oldest block first. After it: the pictures of many(), 104 bytes each */
};

extern struct play_finger finger;
extern struct play_piano piano;
extern struct play_song song;

/* What the helpers share. Names with play_ are not for user code. */
extern struct play_state {
	uint32_t now;       /* sample since the DSP started: how often sound() ran */
	uint32_t start;     /* where this program started */
	float dt;           /* seconds from one call of sound() or light() to the next */
	int lamp;           /* which one light() draws now, -1 in sound() */
	float pace;         /* how much of real time, and what is left of the last sample */
	float part;
	float before, newest;
	uint32_t music;     /* the sample where the music began */
	uint64_t beat;      /* 2^32 is one beat */
	uint32_t beat_step; /* for each sample */
	uint32_t step;      /* sixteenths */
	uint8_t stepped;    /* 1: a new sixteenth starts with this sample or picture */
	uint8_t tempo_set;
	float level;
	uint8_t cut[PLAY_COLS * PLAY_ROWS];
	uint32_t block;
	uint32_t bars_at;
	float bars[PLAY_COLS];
	float heard[512];   /* the newest samples, for the bars */
	uint32_t probe_at;
	uint8_t probes, probes_in_light;
	const char *probe_name[PLAY_PROBES];
	float probe[PLAY_PROBES][PLAY_POINTS];
	float arena[PLAY_LINES][PLAY_RATE / 2];
	uint8_t arenas;
	float table[1025];
	const int16_t *song;
	uint32_t song_length, song_used;
} play;

/* Which voice is it? In sound() it counts how often this place in the code ran in this sample. */
struct play_count {
	uint32_t at, n;
};

static inline uint32_t play_voice(struct play_count *c)
{
	if (play.lamp >= 0)
		return play.lamp;
	if (c->at != play.now) {
		c->at = play.now;
		c->n = 0;
	}
	return c->n++ % PLAY_VOICES;
}

/* What one place in the code remembers */
struct play_site {
	struct play_count count;
	float a[PLAY_VOICES], b[PLAY_VOICES], c[PLAY_VOICES];
};

#define PLAY_SITE(call) ({ static struct play_site site_; call; })

/* 1 if the lamp takes part, 0 if somebody cut it out on the page */
static inline int lamp(int x, int y)
{
	return x >= 0 && x < PLAY_COLS && y >= 0 && y < PLAY_ROWS && !play.cut[y * PLAY_COLS + x];
}

/* ---- small math ---- */

/* What is not a number becomes low. */
static inline float clamp(float v, float low, float high)
{
	return fminf(fmaxf(v, low), high);
}

static inline float mix(float a, float b, float part)
{
	return a + (b - a) * part;
}

/* From 0 to 1 and back, once for each 1 of v. Fast: a table. */
static inline float wave(float v)
{
	float x = (v - floorf(v)) * 1024;
	int i;

	if (x >= 1024) /* a little below a whole number */
		x = 0;
	i = (int)x & 1023; /* also if v is not a number */

	return 0.5f + 0.5f * (play.table[i] + (play.table[i + 1] - play.table[i]) * (x - i));
}

/* A random number from 0 to 1, always the same one for the same x and y. */
static inline float speckle(float x, float y)
{
	uint32_t h = (uint32_t)(int)x * 374761393u + (uint32_t)(int)y * 668265263u;

	h = (h ^ (h >> 13)) * 1274126177u;
	return ((h ^ (h >> 16)) & 0xffff) * (1.0f / 65536);
}

/* 1 at the point, fading to 0 at the distance size */
static inline float glow(float x, float y, float at_x, float at_y, float size)
{
	float dx = x - at_x, dy = y - at_y, d = (dx * dx + dy * dy) / (size * size);

	return d < 1 ? 1 - d : 0;
}

/* ---- things that sound ---- */

/* Infinity and what is not a number would stay in a memory for ever. */
static inline float play_sane(float v)
{
	return fabsf(v) < 1e9f ? v : 0;
}

static inline float play_phase(struct play_site *s, float hz)
{
	uint32_t v = play_voice(&s->count);
	float p = s->a[v] + hz * play.dt;

	p -= (int)p;
	if (p < 0)
		p += 1;
	return s->a[v] = p >= 0 && p < 1 ? p : 0; /* also if hz was not a number, or far too large */
}

static inline float play_sine(struct play_site *s, float hz)
{
	float x = play_phase(s, hz) * 1024;
	int i = (int)x;

	return play.table[i] + (play.table[i + 1] - play.table[i]) * (x - i);
}

float play_saw(struct play_site *s, float hz);

float play_square(struct play_site *s, float hz);

/* Two-pole filter that stays stable while cutoff and ring move. */
float play_filter(struct play_site *s, float in, float hz, float ring, int kind);

static inline float play_noise(void)
{
	static uint32_t r = 1;

	r = r * 1664525u + 1013904223u;
	return (int32_t)r * (1.0f / 2147483648.0f);
}

/* 1 when on, then falling to 0 in about seconds */
float play_fade(struct play_site *s, int on, float seconds);

static inline float play_smooth(struct play_site *s, float value, float seconds)
{
	uint32_t v = play_voice(&s->count);
	/* It keeps the distance that is left. The value itself would stop short of the end. */
	float left = (s->a[v] + (value - s->b[v])) * (1 - clamp(play.dt / seconds, 0, 1));

	s->b[v] = value;
	s->a[v] = play_sane(left);
	return value - s->a[v];
}

struct play_line {
	struct play_count count;
	struct {
		float *data;
		uint32_t at;
	} voice[PLAY_LINES];
};

float play_echo(struct play_line *l, float in, float seconds, float again);

#define sine(hz) PLAY_SITE(play_sine(&site_, hz))
#define saw(hz) PLAY_SITE(play_saw(&site_, hz))
#define square(hz) PLAY_SITE(play_square(&site_, hz))
#define noise() play_noise()
#define lowpass(in, hz, ring) PLAY_SITE(play_filter(&site_, in, hz, ring, 0))
#define highpass(in, hz, ring) PLAY_SITE(play_filter(&site_, in, hz, ring, 1))
#define bandpass(in, hz, ring) PLAY_SITE(play_filter(&site_, in, hz, ring, 2))
#define fade(on, seconds) PLAY_SITE(play_fade(&site_, (on) != 0, seconds))
#define smooth(value, seconds) PLAY_SITE(play_smooth(&site_, value, seconds))
#define echo(in, seconds, again) ({ static struct play_line line_; play_echo(&line_, in, seconds, again); })

/* Softly limits what is too loud. */
static inline float drive(float in, float amount)
{
	float v = in * amount;

	return v / (1 + fabsf(v));
}

/* ---- music ---- */

/* Hz of a key: 69 is the A of a tuning fork, 60 the middle C */
float key(float number);

/* Beats a minute. Four steps of a pattern are one beat. */
static inline void tempo(float bpm)
{
	play.beat_step = (uint32_t)(clamp(bpm, 20, 400) * (4294967296.0f / 60 / PLAY_RATE));
	if (!play.tempo_set) {
		/* New code goes on where the old code was in the music, if the tempo was always this one. */
		play.tempo_set = 1;
		play.beat = (uint64_t)(play.now - play.music) * play.beat_step;
		play.step = (uint32_t)(play.beat >> 30);
		play.stepped = play.beat == 0; /* the very first step */
	}
}

/* A pattern: "x..x" for beats, "C2 . Eb3 -" for notes. A dot is a rest, a dash holds. Up to 64 steps. */
struct play_text {
	struct play_count count;
	struct play_pattern {
		const char *text;
		uint32_t steps;
		float hz;
		int16_t note[64];
	} voice[8];
};

int play_hits(struct play_text *p, const char *s);

float play_notes(struct play_text *p, const char *s);

/* 1 when a step of the pattern starts: for one sample, or one picture in light() */
#define hits(pattern) ({ static struct play_text text_; play_hits(&text_, pattern); })
/* Hz of the note that plays now. In a rest it stays: fade(hits(pattern), 0.3) makes the loudness. */
#define notes(pattern) ({ static struct play_text text_; play_notes(&text_, pattern); })

/* ---- a piano ---- */

#define PLAY_NOTES 12 /* that ring at the same time, for each place in the code */
#define PLAY_TONES 7  /* in each of them */

/* Each tone is a swinging string that gets quieter: now and last are where it is and was. */
struct play_note {
	float now[PLAY_TONES], last[PLAY_TONES], turn[PLAY_TONES], lose[PLAY_TONES];
	float rise, loud, fall;
	uint32_t wait, left; /* samples until it starts, and from then on until nobody hears it */
};

struct play_strings {
	struct play_text text;
	struct play_note note[PLAY_NOTES];
	float knock, felt;
	uint32_t luck;
};

float play_tune(struct play_strings *p, const char *s, int chord);

float play_pluck(struct play_strings *p, float hz, int on);

/* Plays a pattern on the piano: tune("C4-E4-G4---"). A dash lets the note ring, a dot ends it, an x plays it again. For sound(). */
#define tune(pattern) ({ static struct play_strings strings_; play_tune(&strings_, pattern, 0); })
/* The same with a chord on each note, from the white keys: chord("C3-x-A2-x-"). At an x the low note stays silent. */
#define chord(pattern) ({ static struct play_strings strings_; play_tune(&strings_, pattern, 1); })
/* One note of the piano when on is not 0: pluck(piano.hz, piano.hit) */
#define pluck(hz, on) ({ static struct play_strings strings_; play_pluck(&strings_, hz, (on) != 0); })

struct play_walls {
	float *data;
	uint16_t at[6];
	float soft[4];
};

float play_room(struct play_walls *w, float in, float much);

/* Plays the sound in a room, much is 0 to 1. It takes the place of one echo(). */
#define room(in, much) ({ static struct play_walls walls_; play_room(&walls_, in, much); })

/* ---- drums: each one starts when its argument is not 0 ---- */

#define kick(on) ({ int on_ = (on) != 0; float e_ = fade(on_, 0.3f); sine(45 + 180 * e_ * e_ * e_) * e_; })
#define snare(on) ({ int on_ = (on) != 0; bandpass(noise(), 1800, 0.3f) * fade(on_, 0.18f) + sine(190) * 0.4f * fade(on_, 0.09f); })
#define hat(on) ({ int on_ = (on) != 0; highpass(noise(), 8000, 0.2f) * fade(on_, 0.05f); })

/* ---- watch a value on the page ---- */

static inline void play_watch(const char *name, float value, uint8_t *slot)
{
	if (!*slot) {
		if (play.probes == PLAY_PROBES)
			return;
		play.probe_name[play.probes++] = name;
		*slot = play.probes;
	}
	if (play.lamp >= 0) {
		play.probes_in_light |= 1 << (*slot - 1);
		play.probe[*slot - 1][PLAY_POINTS - 1] = value;
	}
	for (uint32_t i = play.probe_at; play.lamp < 0 && i < PLAY_POINTS; i++)
		play.probe[*slot - 1][i] = value;
}

/* Draws the value on the page and passes it on: watch(level()). In light() the page gets one value for each picture. */
#define watch(value) ({ static uint8_t slot_; float value_ = (value); play_watch(#value, value_, &slot_); value_; })

/* ---- what the lights can hear ---- */

/* How loud it is now, 0 to 1 */
static inline float level(void)
{
	return play.level;
}

/* How loud the tones of a column are, 0 to 1: low ones left, high ones right */
float bar(float x);

/*
 * Waits in song.now for somebody to speak and makes a picture of the word: 13
 * columns of 50 ms, 8 tones, high ones on top. Call it in sound(). It returns
 * how many columns there are when a new one is ready, else 0.
 */
int word(float *picture);

/* ---- the frame that carries all of it to Linux ---- */

int play_frame(void *out, uint32_t ms, const struct play_code *code);
int play_song(const int16_t *in, int in_len, void *out, int out_max);
int play_keep(const struct play_kept *kept, const uint32_t *in, int in_len, uint32_t *out);

#ifndef PLAY_ALONE
int frame(void *out, int out_max, uint32_t ms)
{
	static const struct play_code code = {light, sound, many};

	return play_frame(out, ms, &code);
}

/* The same with a piece of a song. Linux keeps the beat then, because the song comes from there. */
int process(const void *in, int in_len, void *out, int out_max)
{
	int n = play_keep(&play_kept, in, in_len, out);

	return n ? n : play_song(in, in_len, out, out_max);
}
#endif

#endif
