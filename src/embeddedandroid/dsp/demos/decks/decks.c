/* SPDX-License-Identifier: Apache-2.0 */
/*
 * Two decks and a mixer. Linux brings pieces of the tracks long before they are
 * needed and says what somebody has moved. Everything that must be in time is here.
 */
#include <string.h>
#include <unoq_signal.h>

/* ---- what Linux sends, and what comes back 50 times a second ---- */

/* Sound is 48000 a second, two channels, 16 bit. A place in a track is a number of samples from its start. */
#define BLOCK 960           /* 20 ms */
#define PIECE 4096          /* samples of a track in one message, 85 ms */
#define PIECES_MAX 8192     /* of one track: 11 minutes */
#ifndef SLOTS
#define SLOTS 320           /* pieces that the DSP holds for each deck: 27 s */
#endif
#define HISTORY 8           /* blocks of finished sound in each frame */

enum { DO_PIECE = 1, DO_TRACK, DO_SET, DO_ACT };

/* DO_PIECE: deck, number of the piece, slot, track; then PIECE * 2 int16_t */
/* DO_TRACK: deck, track, samples, then float: samples of one beat, place of the first beat, loudness */
/* DO_SET: count, then count times {control, float value}. With a count of 0 it only says that Linux is there: the music waits when it hears nothing for 3 s */
/* DO_ACT: deck, what, float value. ACT_REST is for both decks: 1 fades out and waits, 0 goes on */
enum { ACT_PLAY = 1, ACT_STOP, ACT_JUMP, ACT_LOOP, ACT_MIX, ACT_PUSH, ACT_REST };

/* 0 to 1, for tones and the filter 0.5 is the middle. SPEED is 0.5 to 2, LOCK and SYNC are 0 or 1. Deck B has the same ones after A. */
enum control { GAIN, HIGH, MID, LOW, FILTER, FADER, SPEED, LOCK, SYNC, ECHO, ROOM, GATE, OF_DECK, CROSS = 2 * OF_DECK, CURVE, MASTER, CONTROLS };

struct deck_state {
	int64_t at;             /* place in the track at the start of the newest block, 32 bits after the point */
	uint32_t track, flags;  /* 1 plays, 2 loops, 4 waits for a piece, 8 leads, 16 rests: nobody listens */
	float speed;            /* with sync */
	float level, peak;
	float loop_from, loop_long;
	uint32_t missed;        /* blocks in which a piece was not there */
	int32_t drift, spare;   /* key lock: how far the sound is from its place now */
};

struct decks_frame {
	uint32_t magic, block;
	struct deck_state deck[2];
	float control[CONTROLS];
	float mix;              /* 0 to 1 while the DSP mixes by itself */
	float loud, limit;      /* the finished sound, and the least gain of the limiter */
	float off;              /* from frame to frame it was so many us off */
	uint32_t us[8];         /* reader, tone, effects, limiter, picture */
	uint8_t lamp[104];
	float tone[32];
	int16_t sound[HISTORY][BLOCK * 2]; /* block n is in sound[n % HISTORY] */
};

#define RATE 48000.0f
#define JOIN 192            /* short cross fade at each jump, 4 ms */
#define STEP 48             /* the filter follows a hand every ms, and the limiter looks 1 ms ahead */
#define ECHO_LONG 65536     /* power of two, 1.3 s */
#define LINES 8
#define GONE 4
#define WINDOW 480          /* key lock: this much sound has to look alike */
#define REACH 288           /* how far it looks for that */
#define DRIFT 480           /* and how far it lets the sound run away, 10 ms */
#define ONE (1LL << 32)
#define CEILING 0.89f       /* -1 dB */
#define FADE 50             /* blocks, 1 s */
#define ALONE 150           /* blocks, 3 s: without a sign of Linux for so long nobody could stop the sound */

struct stereo { float l, r; } __attribute__((aligned(8)));
struct pair { int16_t l, r; };

struct voice {
	int64_t at;             /* place in the track, 32 bits after the point */
	int32_t off;            /* with key lock the sound comes from here, seen from at */
	int on, lock;
};

struct split { struct sig_filter low[2], rest[2], mid[2], high[2], turn; };

struct deck {
	struct pair piece[SLOTS][PIECE];
	int16_t slot[PIECES_MAX]; /* where each piece is, or -1 */
	int16_t holds[SLOTS];
	struct pair echo[ECHO_LONG];
	uint32_t echo_at, echo_rings;
	float echo_long;
	uint32_t track, samples, missed;
	float beat, first, trim, speed, shift;
	int plays, waits, late, lock, up;
	struct voice now;
	struct gone {             /* what fades out after a jump. The next jump may come before that is over */
		struct voice v;
		int left;
		float loud, by;
	} gone[GONE];
	int fade;                 /* samples until all of them are silent */
	int64_t loop_from, loop_long;
	struct split split[2];
	float svf[2][2], cut, blend;
	float low, mid, high, out, echo_in, room_in, gate, door; /* as they are now, a block glides to the next value */
	float level, peak;
};

static struct deck deck[2];
static float control[CONTROLS];
static struct { int on, from; float t, step; } mix;
static int leader, unheard; /* blocks since Linux has said something */
static int rests;           /* nobody listens: the sound fades out, then both decks wait at their places */
static float calm = 1;      /* the loudness for that */

static struct stereo own[2][BLOCK], sum[BLOCK], ahead[STEP], room_in[BLOCK];
static float need_was = 1, gain_was = 1, master_was;
static float line[LINES][4096], damp[LINES];
static uint32_t line_at, room_rings, block, beat_us;
static float past[1024], power[512], band[32];
static struct decks_frame f __attribute__((aligned(8)));

static inline float within(float v, float a, float b) { return !(v >= a) ? a : v > b ? b : v; } /* a for what is no number */
/* A sample for the ear: never above most, and silent if it is no number */
static inline int16_t sample(float v, float most) { return (int16_t)(32767 * (v > most ? most : v < -most ? -most : v == v ? v : 0)); }
static inline int alone(void) { return unheard >= ALONE || (rests && calm == 0); }
static inline int64_t places(double samples) { return (int64_t)(samples * 256) * (1LL << 24); }

/* n samples from place at, silence where the track has none */
static void fetch(struct deck *d, int32_t at, int n, struct stereo *restrict to)
{
	while (n > 0) {
		int in = at & (PIECE - 1), m = PIECE - in < n ? PIECE - in : n, s = -1;

		if (at >= 0 && at < (int32_t)d->samples)
			s = d->slot[at / PIECE];
		if (s >= 0) {
			const struct pair *q = &d->piece[s][in];

			for (int i = 0; i < m; i++) {
				struct pair v = q[i];

				to[i].l = v.l * (1.0f / 32768);
				to[i].r = v.r * (1.0f / 32768);
			}
		} else {
			memset(to, 0, m * sizeof(*to));
		}
		to += m;
		at += m;
		n -= m;
	}
}

static int there(struct deck *d, int32_t from, int32_t to)
{
	from = from < 0 ? 0 : from;
	to = to > (int32_t)d->samples ? (int32_t)d->samples : to;
	for (int p = from / PIECE; p * PIECE < to; p++)
		if (d->slot[p] < 0)
			return 0;
	return 1;
}

/* Another speed changes the pitch too: along a smooth curve through four samples */
static void glide(struct deck *d, struct voice *v, struct stereo *restrict to, int n, int64_t step)
{
	static struct stereo near[2 * BLOCK + 64];
	uint64_t place = (uint32_t)v->at;

	fetch(d, (int32_t)(v->at >> 32) - 1, (int)((place + step * n) >> 32) + 4, near);
	for (int i = 0; i < n; i++, place += step) {
		const struct stereo *restrict s = &near[place >> 32];
		float t = (int32_t)((uint32_t)place >> 8) * (1.0f / 16777216);
		float al = 0.5f * (s[2].l - s[0].l), cl = 0.5f * (s[3].l - s[0].l) + 1.5f * (s[1].l - s[2].l);
		float ar = 0.5f * (s[2].r - s[0].r), cr = 0.5f * (s[3].r - s[0].r) + 1.5f * (s[1].r - s[2].r);
		float bl = s[2].l - s[1].l - al - cl, br = s[2].r - s[1].r - ar - cr;

		to[i].l = s[1].l + t * (al + t * (bl + t * cl));
		to[i].r = s[1].r + t * (ar + t * (br + t * cr));
	}
	v->at += step * n;
}

/* Where from place want on does the sound go on most like it does at place here? */
static int32_t alike(struct deck *d, int32_t here, int32_t want, int reach)
{
	static struct stereo raw[WINDOW + 2 * REACH + 8];
	static float mine[WINDOW], other[WINDOW + 2 * REACH + 8], thin[WINDOW / 4], thins[(WINDOW + 2 * REACH) / 4 + 2];
	float best, power;
	int at = reach, from, to;

	fetch(d, here, WINDOW, raw);
	for (int i = 0; i < WINDOW; i++)
		mine[i] = raw[i].l + raw[i].r;
	fetch(d, want - reach, WINDOW + 2 * reach + 4, raw);
	for (int i = 0; i < WINDOW + 2 * reach + 4; i++)
		other[i] = raw[i].l + raw[i].r;
	for (int i = 0; i < WINDOW / 4; i++)
		thin[i] = mine[4 * i] + mine[4 * i + 1] + mine[4 * i + 2] + mine[4 * i + 3];
	for (int i = 0; i < (WINDOW + 2 * reach) / 4; i++)
		thins[i] = other[4 * i] + other[4 * i + 1] + other[4 * i + 2] + other[4 * i + 3];
	/* Silence and long notes are alike everywhere: then the wanted place is the best one. */
	best = sig_dot(thin, thins + reach / 4, WINDOW / 4);
	best = best * fabsf(best) / (sig_dot(thins + reach / 4, thins + reach / 4, WINDOW / 4) + 1e-6f);
	best += 0.02f * fabsf(best) + 1e-5f;
	power = sig_dot(thins, thins, WINDOW / 4) + 1e-6f;
	for (int i = 0; i <= 2 * reach / 4; i++) {
		float s = sig_dot(thin, thins + i, WINDOW / 4);

		s = s * fabsf(s) / power;
		if (s > best) {
			best = s;
			at = 4 * i;
		}
		power += thins[i + WINDOW / 4] * thins[i + WINDOW / 4] - thins[i] * thins[i];
		power = fmaxf(power, 1e-6f);
	}
	from = at > 3 ? at - 3 : 0;
	to = at < 2 * reach - 3 ? at + 3 : 2 * reach;
	best = sig_dot(mine, other + at, WINDOW) + 1e-6f;
	for (int i = from; i <= to; i++) {
		float s = sig_dot(mine, other + i, WINDOW);

		if (s > best) {
			best = s;
			at = i;
		}
	}
	return want - reach + at;
}

/* Another speed and the same pitch: the sound runs as it is, and moves away from its place by a few samples each ms. splice() puts it back. */
static void voice(struct deck *d, struct voice *v, struct stereo *to, int n, int64_t step)
{
	int64_t was = v->at;

	if (!v->on) {
		memset(to, 0, n * sizeof(*to));
	} else if (v->lock || (step == ONE && (uint32_t)was == 0)) {
		fetch(d, (int32_t)(was >> 32) + v->off, n, to);
		v->at += step * n;
		v->off -= (int32_t)(v->at >> 32) - (int32_t)(was >> 32) - n;
	} else {
		glide(d, v, to, n, step);
	}
}

/* From now on the sound comes from another place, with a short cross fade */
static void go(struct deck *d, int64_t at, int32_t off, int on, int fade)
{
	struct gone *g = &d->gone[0];
	float rest = 1;

	for (int k = 0; k < GONE; k++) {
		if (d->gone[k].left == 0)
			d->gone[k].loud = 0;
		rest -= d->gone[k].loud;
		if (d->gone[k].loud < g->loud || d->gone[k].left == 0)
			g = &d->gone[k];
	}
	if (rest > 1e-4f) { /* else nobody has heard it yet, two jumps came at once */
		rest += g->loud; /* no place is free: the softest one ends here, its part goes to the newest */
		*g = (struct gone){d->now, fade, rest, rest / fade};
	}
	d->fade = d->fade > fade ? d->fade : fade;
	d->now = (struct voice){at, off, on, d->lock};
	if (!d->lock)
		d->now.off = 0;
}

static void splice(struct deck *d, int32_t off, int reach)
{
	int32_t place = (int32_t)(d->now.at >> 32);

	go(d, d->now.at, alike(d, place + d->now.off, place + off, reach) - place, 1, WINDOW);
}

static void read(struct deck *d, struct stereo *to, int n, int64_t step)
{
	static struct stereo own_part[WINDOW], old[WINDOW];
	int m = d->fade < n ? d->fade : n;

	voice(d, &d->now, to, n, step);
	if (m == 0)
		return;
	memcpy(own_part, to, m * sizeof(*to));
	for (int k = 0; k < GONE; k++) {
		struct gone *g = &d->gone[k];
		int l = g->left < m ? g->left : m;
		float t = g->loud;

		if (l == 0)
			continue;
		voice(d, &g->v, old, l, step);
		for (int i = 0; i < l; i++) {
			to[i].l += t * (old[i].l - own_part[i].l);
			to[i].r += t * (old[i].r - own_part[i].r);
			t -= g->by;
		}
		g->loud = t;
		g->left -= l;
	}
	d->fade -= m;
}

/* Samples of output until the next half beat of the track. A drum hit there must be in time and whole. */
static int to_hit(const struct deck *d)
{
	float half = d->beat * 0.5f, at = (float)((int32_t)(d->now.at >> 32) - (int32_t)d->first) , k = at / half;

	k = (k < 0 ? (int)k : (int)k + 1) * half - at;
	return (int)(k / d->speed);
}

/* 20 ms of a track. Loops and key lock change the place in the middle of it. */
static void play(struct deck *d, struct stereo *to, int lock)
{
	const int64_t step = (int64_t)(d->speed * 16777216.0f + 0.5f) << 8, end = d->loop_from + d->loop_long;
	int n = BLOCK;

	if (d->plays && (int32_t)(d->now.at >> 32) >= (int32_t)d->samples) {
		d->plays = 0;
		go(d, d->now.at, d->now.off, 0, JOIN);
	}
	if (d->plays) {
		int32_t at = d->now.at >> 32;
		int ok = there(d, at - DRIFT - 2 * REACH, at + 2 * BLOCK + WINDOW + DRIFT + 2 * REACH) && !alone();

		if (ok == d->waits) { /* a piece is missing or Linux is gone, or it is there again */
			d->waits = !ok;
			go(d, d->now.at, d->now.off, ok, JOIN);
			d->late |= ok; /* the other deck went on meanwhile */
		}
		d->missed += !ok;
	}
	if (lock != d->lock) {
		d->lock = lock;
		go(d, d->now.at, 0, d->now.on, JOIN);
	}
	while (n > 0) {
		int m = d->lock && d->fade && d->fade < n ? d->fade : n, what = 0, lead = 0; /* look again when the last cross fade is over */

		if (d->now.on && d->loop_long && d->now.at < end) {
			int64_t left = end - step * JOIN - d->now.at;

			if (left < step * m) {
				m = left > 0 ? (int)(left / step) : 0;
				what = 1;
			}
		}
		if (d->now.on && d->lock && d->fade == 0) {
			/* Sound that is ahead must go back before it reaches the hit, or the hit is heard twice. */
			int off = d->now.off, early = WINDOW + 48 + (off > 0 ? off : 0), hit = to_hit(d) - early;

			if (hit < m && (hit >= 0 ? off > 48 || off < -48 || step != ONE : off > 48 && hit + early > off)) {
				m = hit > 0 ? hit : 0; /* below 0: off has grown since the last block, now is just in time */
				what = 2;
				lead = early;
			} else if ((off > DRIFT || off < -DRIFT) && hit > WINDOW + DRIFT) {
				m = 0;
				what = 3;
			}
		}
		read(d, to, m, step);
		to += m;
		n -= m;
		if (what == 1)
			go(d, d->now.at - d->loop_long, 0, 1, JOIN);
		else if (what == 2) /* so that the place is right when the hit comes */
			splice(d, (int32_t)(lead * (d->speed - 1)), 64);
		else if (what == 3)
			splice(d, d->now.off > 0 ? -(DRIFT - REACH) : DRIFT - REACH, REACH);
	}
}

/* ---- sound of a deck ---- */

/* Two filters of the same kind in a row. With the two of the other kind they add up to a sound that is as loud everywhere. */
static void crossing(struct split *s)
{
	for (int i = 0; i < 2; i++) {
		sig_lowpass(&s->low[i], 250 / RATE, 0.70710678f);
		sig_highpass(&s->rest[i], 250 / RATE, 0.70710678f);
		sig_lowpass(&s->mid[i], 2500 / RATE, 0.70710678f);
		sig_highpass(&s->high[i], 2500 / RATE, 0.70710678f);
	}
	/* what mid and high together do to the phase, for low */
	float w = 2 * SIG_PI * 2500 / RATE, a = sinf(w) * 0.70710678f, c = cosf(w);

	s->turn.b0 = s->turn.a2 = (1 - a) / (1 + a);
	s->turn.b1 = s->turn.a1 = -2 * c / (1 + a);
	s->turn.b2 = 1;
}

static float strength(float v) { return v <= 0.5f ? 4 * v * v : 1 + 2 * (v - 0.5f); } /* silent, 1 in the middle, 2 */

static float knob_for(float strong) { return strong <= 1 ? 0.5f * sig_sqrt(strong) : fminf(0.5f + (strong - 1) / 2, 1); }

static void two(struct sig_filter *s, float *x, int n) { sig_run(&s[0], x, n); sig_run(&s[1], x, n); }

static void tone(struct deck *d, const float *c, struct stereo *x)
{
	static float low[BLOCK], mid[BLOCK], high[BLOCK];
	float all = d->trim * strength(c[GAIN]), to[3] = {all * strength(c[LOW]), all * strength(c[MID]), all * strength(c[HIGH])};

	for (int ch = 0; ch < 2; ch++) {
		struct split *s = &d->split[ch];
		float *p = &x[0].l + ch, l = d->low, m = d->mid, h = d->high;
		const float dl = (to[0] - l) / BLOCK, dm = (to[1] - m) / BLOCK, dh = (to[2] - h) / BLOCK;

		for (int i = 0; i < BLOCK; i++)
			low[i] = high[i] = p[2 * i];
		two(s->low, low, BLOCK);
		sig_run(&s->turn, low, BLOCK);
		two(s->rest, high, BLOCK);
		memcpy(mid, high, sizeof(mid));
		two(s->mid, mid, BLOCK);
		two(s->high, high, BLOCK);
		for (int i = 0; i < BLOCK; i++) {
			l += dl;
			m += dm;
			h += dh;
			p[2 * i] = low[i] * l + mid[i] * m + high[i] * h;
		}
	}
	d->low = to[0];
	d->mid = to[1];
	d->high = to[2];
}

/* Left of the middle it takes the high tones away, right of it the low ones */
static void sweep(struct deck *d, float knob, struct stereo *x)
{
	float away = fabsf(knob - 0.5f) * 2, blend = within(away * 20, 0, 1), aim = knob < 0.5f ? 18000 * expf(-5.2f * away) : 25 * expf(5.6f * away);
	int up = knob > 0.5f;

	if (blend == 0 && d->blend == 0) {
		d->cut = 0;
		return;
	}
	if (blend == 0 || (up != d->up && d->blend > 0)) { /* out with the old one first, also when the knob flies to the other side */
		aim = d->cut;
		up = d->up;
		blend = 0;
	}
	if (d->cut == 0 || d->blend == 0) {
		d->cut = aim;
		memset(d->svf, 0, sizeof(d->svf));
		d->up = up;
	}
	float by = expf(logf(aim / d->cut) / (BLOCK / STEP)), db = (blend - d->blend) / BLOCK, b = d->blend;

	for (int k = 0; k < BLOCK; k += STEP) {
		d->cut = within(d->cut * by, 20, 20000);
		float w = SIG_PI * d->cut / RATE, g = sinf(w) / cosf(w), a1 = 1 / (1 + g * (g + 1.0f)), a2 = g * a1, a3 = g * a2;

		for (int ch = 0; ch < 2; ch++) {
			float *p = &x[k].l + ch, i1 = d->svf[ch][0], i2 = d->svf[ch][1], bb = b;

			for (int i = 0; i < STEP; i++) {
				float in = p[2 * i], v3 = in - i2, v1 = a1 * i1 + a2 * v3, v2 = i2 + a2 * i1 + a3 * v3;

				i1 = 2 * v1 - i1;
				i2 = 2 * v2 - i2;
				bb += db;
				p[2 * i] = in + bb * ((up ? in - v1 - v2 : v2) - in);
			}
			if (!(fabsf(i1) < 1e4f && fabsf(i2) < 1e4f))
				i1 = i2 = 0;
			d->svf[ch][0] = i1;
			d->svf[ch][1] = i2;
		}
		b += db * STEP;
	}
	d->blend = blend;
}

/* Silent for the second half of each quarter of a beat. The door needs 2 ms to open or close, also when a jump changes the beat. */
static void gate(struct deck *d, float deep, struct stereo *x)
{
	if (deep == 0 && d->gate == 0) {
		d->door = 1;
		return;
	}
	float at = ((int32_t)(d->now.at >> 32) - d->speed * BLOCK - d->first) * 4 / d->beat, step = d->speed * 4 / d->beat, g = d->gate, dg = (deep - g) / BLOCK, door = d->door;

	at -= (int)at;
	at += at < 0;
	for (int i = 0; i < BLOCK; i++) {
		float v;

		door = within(at < 0.5f ? door + 1.0f / 96 : door - 1.0f / 96, 0, 1);
		g += dg;
		v = 1 - g * (1 - door * door * (3 - 2 * door));
		x[i].l *= v;
		x[i].r *= v;
		at += step;
		at -= at >= 1;
	}
	d->gate = deep;
	d->door = door;
}

static void echo(struct deck *d, float much, const struct stereo *in)
{
	float aim = within(d->beat * 0.75f / d->speed, 4800, ECHO_LONG - 2 * BLOCK), dg = (much - d->echo_in) / BLOCK, g = d->echo_in;

	if (much == 0 && d->echo_rings == 0)
		return;
	if (d->echo_rings == 0)
		d->echo_long = aim; /* nothing rings, so nobody hears the change */
	if (much > 0)
		d->echo_rings = 48000 * 8;

	float by = d->echo_long, dby = within(aim - by, -96, 96) / BLOCK; /* another tempo bends the echo, it does not tear it */
	uint32_t w = d->echo_at;

	for (int i = 0; i < BLOCK; i++, w++) {
		uint32_t back = (uint32_t)by;
		float t = by - back, l, r;
		struct pair p = d->echo[(w - back) & (ECHO_LONG - 1)], o = d->echo[(w - back - 1) & (ECHO_LONG - 1)], q;

		l = (p.l + t * (o.l - p.l)) * (1.0f / 32768);
		r = (p.r + t * (o.r - p.r)) * (1.0f / 32768);
		by += dby;

		g += dg;
		sum[i].l += l;
		sum[i].r += r;
		/* each turn changes sides */
		q.l = sample(in[i].l * g + r * 0.5f, 1);
		q.r = sample(in[i].r * g + l * 0.5f, 1);
		d->echo[w & (ECHO_LONG - 1)] = q;
	}
	d->echo_at = w;
	d->echo_long = by;
	d->echo_in = much;
	d->echo_rings -= BLOCK;
	if (d->echo_rings == 0)
		memset(d->echo, 0, sizeof(d->echo));
}

/* A hall: eight echoes that feed each other */
static void room(int fed)
{
	static const uint16_t longs[LINES] = {1129, 1367, 1597, 1867, 2153, 2467, 2801, 3163};

	if (fed)
		room_rings = 48000 * 4;
	if (room_rings == 0)
		return;
	for (int i = 0; i < BLOCK; i++, line_at++) {
		float v[LINES], all = 0, l = room_in[i].l * 0.25f, r = room_in[i].r * 0.25f;

		for (int k = 0; k < LINES; k++) {
			v[k] = damp[k] += 0.6f * (line[k][(line_at - longs[k]) & 4095] - damp[k]);
			all += v[k];
		}
		all *= 2.0f / LINES;
		for (int k = 0; k < LINES; k++)
			line[k][line_at & 4095] = (v[k] - all) * 0.86f + (k & 1 ? r : l);
		sum[i].l += v[0] - v[2] + v[4] - v[6];
		sum[i].r += v[1] - v[3] + v[5] - v[7];
	}
	room_rings -= BLOCK;
	if (room_rings == 0) {
		memset(line, 0, sizeof(line));
		memset(damp, 0, sizeof(damp));
	}
}

/* ---- the two together ---- */

/* The deck that follows takes the speed of the other one and stays on its beat */
static double beats(const struct deck *d) { return ((double)(d->now.at >> 32) + (uint32_t)d->now.at / 4294967296.0 - d->first) / d->beat; }

/* A track with half or double the beats fits too: so many beats of d for one of o */
static float share(const struct deck *d, const struct deck *o)
{
	float r = o->speed * d->beat / o->beat;

	return r > 1.42f ? 0.5f : r < 0.71f ? 2 : 1;
}

static float apart(const struct deck *d, const struct deck *o, float turn)
{
	double by = (beats(o) * share(d, o) + d->shift - beats(d)) / turn;
	float e = (float)(by - (int)by);

	return (e > 0.5f ? e - 1 : e < -0.5f ? e + 1 : e) * turn;
}

static float follow(const struct deck *d, const struct deck *o)
{
	return o->speed * d->beat / o->beat * share(d, o);
}

static void speeds(void)
{
	if (!deck[leader].plays && deck[!leader].plays) {
		leader = !leader;
		control[leader * OF_DECK + SPEED] = deck[leader].speed; /* it goes on as it is */
	}
	for (int k = 0; k < 2; k++) {
		int i = k ? !leader : leader;
		struct deck *d = &deck[i], *o = &deck[!i];
		const float *c = &control[i * OF_DECK];

		d->speed = within(c[SPEED], 0.5f, 2);
		if (i == leader || c[SYNC] == 0 || d->beat < 1000 || o->beat < 1000)
			continue;
		d->speed = within(follow(d, o), 0.5f, 2);
		control[i * OF_DECK + SPEED] = d->speed;
		if (d->plays && o->plays && !d->waits && !o->waits && fabsf(d->speed * o->beat / (o->speed * d->beat) - share(d, o)) < 0.01f) {
			int brief = (d->loop_long && d->loop_long < (int64_t)(d->beat * 0.9f) << 32) || (o->loop_long && o->loop_long < (int64_t)(o->beat * 0.9f) << 32);
			float e = apart(d, o, brief ? 0.5f : 1);

			if (d->late && d->fade == 0) {
				go(d, d->now.at + places(e * d->beat), 0, 1, JOIN);
				d->late = 0;
			}
			e = apart(d, o, brief ? 0.5f : 1);

			if (fabsf(e) * d->beat > 0.5f)
				d->speed = within(d->speed * (1 + within(e * d->beat / BLOCK * 0.1f, -0.02f, 0.02f)), 0.5f, 2); /* glide() has room for twice the speed, not more */
		}
	}
}

static void start_deck(int i, float turn)
{
	struct deck *d = &deck[i], *o = &deck[!i];
	int64_t at;

	if (d->plays)
		return;
	if ((int32_t)(d->now.at >> 32) >= (int32_t)d->samples - BLOCK) /* it has run out: once more from the start */
		d->now.at = places(within(d->first, 0, d->samples));
	at = d->now.at;
	if (o->plays && control[i * OF_DECK + SYNC] && d->beat >= 1000 && o->beat >= 1000) {
		d->shift = 0;
		at += places(apart(d, o, turn) * d->beat);
		if (at < 0)
			at += places(turn * d->beat);
	} else if (!o->plays && leader != i) {
		leader = i;
		if (control[i * OF_DECK + SYNC])
			control[i * OF_DECK + SPEED] = 1; /* nobody to follow: its own tempo, and the other one follows */
	}
	d->plays = 1;
	d->waits = 0;
	go(d, at, 0, 1, JOIN);
}

static void stop_deck(struct deck *d)
{
	if (d->plays)
		go(d, d->now.at, d->now.off, 0, JOIN);
	d->plays = d->waits = d->late = 0;
}

/*
 * A clean change to the other deck, with the same controls that a hand would use. The bass changes sides in the middle.
 * Only one deck has it, so it gets louder by what the bar takes away: it stays the same for the ear.
 */
static void mixing(void)
{
	if (!mix.on || alone())
		return;
	mix.t = fminf(mix.t + deck[mix.from].speed * BLOCK / deck[mix.from].beat * mix.step, 1);
	float t = mix.t, way = t * t * (3 - 2 * t), bass = within((t - 0.47f) / 0.06f, 0, 1);
	float *a = &control[mix.from * OF_DECK], *b = &control[!mix.from * OF_DECK];

	control[CROSS] = mix.from ? 1 - way : way;
	a[LOW] = knob_for(cosf(bass * SIG_PI / 2) / fmaxf(cosf(way * SIG_PI / 2), 0.5f));
	b[LOW] = knob_for(sinf(bass * SIG_PI / 2) / fmaxf(sinf(way * SIG_PI / 2), 0.5f));
	if (t == 1 || !deck[mix.from].plays) {
		control[CROSS] = !mix.from;
		b[LOW] = 0.5f;
		stop_deck(&deck[mix.from]);
		a[LOW] = 0.5f;
		mix.on = 0;
	}
}

static int sick; /* something in the sum was no number, or far too large */

/* All that remembers sound forgets it. The tracks play on. */
static void heal(void)
{
	for (int i = 0; i < 2; i++) {
		struct deck *d = &deck[i];

		for (int k = 0; k < 2; k++) {
			struct sig_filter *s = (struct sig_filter *)&d->split[k];

			for (unsigned int j = 0; j < sizeof(struct split) / sizeof(*s); j++)
				s[j].z1 = s[j].z2 = 0;
		}
		memset(d->svf, 0, sizeof(d->svf));
		memset(d->echo, 0, sizeof(d->echo));
		d->low = d->mid = d->high = d->out = d->echo_in = d->room_in = d->gate = d->blend = d->level = d->peak = 0;
		d->echo_long = 0;
		d->echo_rings = 0;
		d->door = 1;
	}
	memset(line, 0, sizeof(line));
	memset(damp, 0, sizeof(damp));
	gain_was = need_was = 1;
	master_was = 0;
	sick = 0;
}

/* Something is wrong. What is on its way goes down to silence within the ms that it lasts, so that this makes no click. */
static void hush(int16_t *restrict out, int from)
{
	for (int i = 0; i < STEP; i++) {
		float g = within(gain_was, 0, 1) * (STEP - 1 - i) / STEP;

		out[2 * (from + i)] = sample(ahead[i].l * g, CEILING);
		out[2 * (from + i) + 1] = sample(ahead[i].r * g, CEILING);
	}
	memset(&out[2 * (from + STEP)], 0, (BLOCK - STEP - from) * sizeof(struct pair));
	memset(ahead, 0, sizeof(ahead));
	sick = 1;
}

static void limiter(int16_t *restrict out)
{
	float master = control[MASTER] * control[MASTER] * calm, dm = (master - master_was) / BLOCK, m = master_was, least = 1;

	if (!(master_was >= 0 && master_was <= 1 && gain_was >= 0 && gain_was <= 1 && need_was >= 0 && need_was <= 1))
		return hush(out, 0);
	for (int k = 0; k < BLOCK; k += STEP) {
		struct stereo *x = &sum[k];
		float top = 0, need, aim, g = gain_was, dg;

		for (int i = 0; i < STEP; i++) {
			m += dm;
			if (!(fabsf(x[i].l) < 1e3f && fabsf(x[i].r) < 1e3f)) /* no sound is like that */
				return hush(out, k);
			x[i].l *= m;
			x[i].r *= m;
			top = fmaxf(top, fmaxf(fabsf(x[i].l), fabsf(x[i].r)));
		}
		need = top > CEILING ? CEILING / top : 1;
		/* The gain at the end of a piece fits this piece and the next, so on the straight line between it always fits. */
		aim = fminf(fminf(need, need_was), g + (1 - g) * 0.008f);
		dg = (aim - g) / STEP;
		for (int i = 0; i < STEP; i++) {
			struct stereo v = ahead[i];

			ahead[i] = x[i];
			g += dg;
			/* the last step before the sound leaves: whatever happened before, it ends here */
			out[2 * (k + i)] = sample(v.l * g, CEILING);
			out[2 * (k + i) + 1] = sample(v.r * g, CEILING);
		}
		gain_was = aim;
		need_was = need;
		least = fminf(least, aim);
	}
	master_was = master;
	f.limit = least;
}

static void picture(const int16_t *out)
{
	int k = 2, x, y;
	float loud = 0, hit;

	memmove(past, past + BLOCK, sizeof(past) - BLOCK * sizeof(float));
	for (int i = 0; i < BLOCK; i++) {
		float v = (out[2 * i] + out[2 * i + 1]) * (0.5f / 32768);

		past[1024 - BLOCK + i] = v;
		loud += v * v;
	}
	f.loud = sig_sqrt(loud / BLOCK);
	sig_spectrum(past, power, 1024);
	for (int i = 0; i < 32; i++) {
		int to = (int)(2.5f + expf(i * 0.1682f)), n;
		float v = 0;

		to = to > 512 ? 512 : to <= k ? k + 1 : to;
		for (n = k; n < to; n++)
			v = fmaxf(v, power[n]);
		k = to < 511 ? to : 511;
		v = within((8.6859f * logf(v + 1e-6f) + 58 + i * 0.6f) / 52, 0, 1);
		f.tone[i] = band[i] = fmaxf(v, band[i] - 0.045f);
	}
	hit = deck[leader].plays ? (float)beats(&deck[leader]) : 0.5f;
	hit -= (int)hit;
	hit = 4.4f + 2.6f * (1 - within(hit * 2.5f, 0, 1));
	for (x = 0; x < 13; x++) {
		float v = x < 2 ? f.deck[0].level * deck[0].out : x > 10 ? f.deck[1].level * deck[1].out : x == 2 || x == 10 ? 0
			: fmaxf(fmaxf(band[(x - 3) * 4], band[(x - 3) * 4 + 1]), fmaxf(band[(x - 3) * 4 + 2], band[(x - 3) * 4 + 3]));

		for (y = 0; y < 8; y++)
			f.lamp[y * 13 + x] = (uint8_t)(within(v * 8.6f - (7 - y), 0, 1) * hit + 0.5f);
	}
}

static void deck_out(int i, float side)
{
	struct deck *d = &deck[i];
	const float *c = &control[i * OF_DECK];
	struct stereo *x = own[i];
	float out = c[FADER] * c[FADER] * side, g = d->out, dg = (out - g) / BLOCK, wet = c[ROOM], w = d->room_in, dw = (wet - w) / BLOCK, top = 0;

	for (int k = 0; k < BLOCK; k++) {
		top = fmaxf(top, fmaxf(fabsf(x[k].l), fabsf(x[k].r)));
		g += dg;
		w += dw;
		x[k].l *= g;
		x[k].r *= g;
		sum[k].l += x[k].l;
		sum[k].r += x[k].r;
		room_in[k].l += x[k].l * w;
		room_in[k].r += x[k].r * w;
	}
	d->out = out;
	d->room_in = wet;
	d->level = fmaxf(top, d->level * 0.86f);
	d->peak = fmaxf(d->level, d->peak - 0.008f);
}

int setup(void)
{
	static const float start[OF_DECK] = {[GAIN] = 0.5f, [HIGH] = 0.5f, [MID] = 0.5f, [LOW] = 0.5f, [FILTER] = 0.5f, [FADER] = 1, [SPEED] = 1, [SYNC] = 1};

	for (int i = 0; i < 2; i++) {
		memcpy(&control[i * OF_DECK], start, sizeof(start));
		memset(deck[i].slot, 0xff, sizeof(deck[i].slot));
		memset(deck[i].holds, 0xff, sizeof(deck[i].holds));
		deck[i].speed = deck[i].trim = 1;
		deck[i].beat = 24000;
		crossing(&deck[i].split[0]);
		crossing(&deck[i].split[1]);
	}
	control[MASTER] = 0.5f;
	return 0;
}

/* A place not far outside of the track */
static int64_t held(const struct deck *d, int64_t at)
{
	int64_t first = -places(4 * d->beat), last = (int64_t)d->samples * ONE;

	return at < first ? first : at > last ? last : at;
}

static int act(uint32_t i, uint32_t what, float value)
{
	struct deck *d = &deck[i & 1];

	if (!(fabsf(value) < 1e9f))
		return -1;
	switch (what) {
	case ACT_PLAY:
		rests = 0;
		start_deck(i & 1, 1);
		return 0;
	case ACT_STOP:
		stop_deck(d);
		mix.on &= mix.from != (int)(i & 1);
		return 0;
	case ACT_JUMP:
		d->loop_long = 0;
		go(d, places(within(value, 0, d->samples)), 0, d->plays && !d->waits, JOIN);
		if (d->plays && deck[!(i & 1)].plays && leader != (int)(i & 1) && control[(i & 1) * OF_DECK + SYNC])
			d->now.at += places(apart(d, &deck[!(i & 1)], 1) * d->beat); /* it stays on the beat */
		return 0;
	case ACT_LOOP: { /* so many beats from the last beat on, 0 ends it */
		double at = beats(d) * 2;
		int half = (int)at - ((int)at > at);

		if (value != 0 && !(value >= 0.5f && value <= 64))
			return -1;
		d->loop_long = places(value * d->beat);
		d->loop_from = places(half * (double)d->beat / 2 + d->first);
		return 0;
	}
	case ACT_PUSH: /* parts of a beat */
		value = within(value, -4, 4);
		d->shift = within(d->shift + value, -4, 4);
		if (!control[(i & 1) * OF_DECK + SYNC] || leader == (int)(i & 1) || !deck[!(i & 1)].plays)
			go(d, held(d, d->now.at + places(value * d->beat)), 0, d->plays && !d->waits, JOIN);
		return 0;
	case ACT_REST:
		rests = value != 0;
		return 0;
	case ACT_MIX:
		if (!d->plays || mix.on || !(value >= 1 && value <= 128) || !deck[!(i & 1)].samples)
			return -1;
		rests = 0;
		leader = i & 1;
		control[!(i & 1) * OF_DECK + SYNC] = 1;
		control[!(i & 1) * OF_DECK + FADER] = fmaxf(control[!(i & 1) * OF_DECK + FADER], 0.8f);
		control[!(i & 1) * OF_DECK + LOW] = 0;
		control[CROSS] = i & 1;
		speeds();
		start_deck(!(i & 1), 4);
		mix.from = i & 1;
		mix.t = 0;
		mix.step = 1 / value;
		mix.on = 1;
		return 0;
	}
	return -1;
}

int process(const void *in, int in_len, void *out, int out_max)
{
	const uint32_t *w = in;
	const float *v = in;
	int32_t *answer = out;

	*answer = -1;
	if (in_len < 4 || w[0] != DO_PIECE)
		unheard = 0; /* music alone is no sign: a Stop comes on the way of the others */
	if (in_len >= 16 && w[0] == DO_PIECE && w[1] < 2 && w[2] < PIECES_MAX && in_len == 20 + PIECE * 4) {
		struct deck *d = &deck[w[1]];
		int32_t slot = w[3];

		if (w[4] == d->track && slot < SLOTS && slot >= 0) {
			if (d->holds[slot] >= 0)
				d->slot[d->holds[slot]] = -1;
			if (d->slot[w[2]] >= 0)
				d->holds[d->slot[w[2]]] = -1; /* it moves to another slot */
			memcpy(d->piece[slot], &w[5], PIECE * 4);
			d->holds[slot] = w[2];
			d->slot[w[2]] = slot;
			*answer = 0;
		}
	} else if (in_len == 28 && w[0] == DO_TRACK && w[1] < 2 && w[3] <= PIECES_MAX * PIECE && v[4] >= 6000 && v[4] <= 96000 && v[5] >= -96000 && v[5] <= 4 * 96000) {
		struct deck *d = &deck[w[1]];

		if (!d->plays && d->fade == 0) { /* else ACT_STOP comes first */
			d->track = w[2];
			d->samples = w[3];
			d->beat = v[4];
			d->first = v[5];
			d->trim = within(v[6], 0, 4);
			d->shift = 0;
			d->late = 0;
			d->loop_long = 0;
			d->now = (struct voice){0, 0, 0, d->lock};
			memset(d->slot, 0xff, sizeof(d->slot));
			memset(d->holds, 0xff, sizeof(d->holds));
			*answer = 0;
		}
	} else if (in_len >= 8 && w[0] == DO_SET && w[1] <= CONTROLS && in_len == 8 + 8 * (int)w[1]) {
		*answer = 0;
		for (uint32_t i = 0; i < w[1]; i++) {
			uint32_t c = w[2 + 2 * i];
			int speed = c < CROSS && c % OF_DECK == SPEED;

			if (c >= CONTROLS || !(v[3 + 2 * i] >= (speed ? 0.5f : 0) && v[3 + 2 * i] <= (speed ? 2 : 1))) {
				*answer = -1;
				continue;
			}
			control[c] = v[3 + 2 * i];
			if (c == CROSS || (c < CROSS && c % OF_DECK == LOW))
				mix.on = 0; /* a hand takes over */
		}
	} else if (in_len == 16 && w[0] == DO_ACT) {
		*answer = act(w[1], w[2], v[3]);
	}
	return 4;
}

int frame(void *out, int out_max, uint32_t ms)
{
	uint32_t t0 = dsp_micros(), t = t0, was;
	int16_t *sound = f.sound[block % HISTORY];
	float x, curve;

	if (out_max < (int)sizeof(f))
		return -1;
	f.off = beat_us ? (float)(int32_t)(t0 - beat_us - 20000) : 0;
	beat_us = t0;
	memset(f.us, 0, sizeof(f.us));
#define LAP(i) (was = t, t = dsp_micros(), f.us[i] += t - was)
	unheard += unheard < ALONE;
	rests &= deck[0].plays || deck[1].plays; /* what does not play needs no rest */
	calm = within(calm + (rests ? -1.0f / FADE : 0.2f), 0, 1);
	mixing();
	speeds();
	for (int i = 0; i < 2; i++)
		f.deck[i].at = deck[i].now.at;
	memset(sum, 0, sizeof(sum));
	memset(room_in, 0, sizeof(room_in));
	x = control[CROSS];
	curve = control[CURVE];
	for (int i = 0; i < 2; i++) {
		const float *c = &control[i * OF_DECK];
		float far = i ? 1 - x : x, side = cosf(far * SIG_PI / 2);

		side = far >= 1 ? 0 : side + curve * (within((1 - far) * 12, 0, 1) - side);
		play(&deck[i], own[i], c[LOCK] != 0);
		LAP(0);
		tone(&deck[i], c, own[i]);
		LAP(1);
		sweep(&deck[i], c[FILTER], own[i]);
		gate(&deck[i], c[GATE], own[i]);
		LAP(2);
		deck_out(i, side);
		echo(&deck[i], c[ECHO], own[i]);
		LAP(3);
	}
	room(control[ROOM] > 0 || control[OF_DECK + ROOM] > 0);
	LAP(4);
	limiter(sound);
	if (sick)
		heal();
	dsp_speaker(sound, BLOCK, 2);
	LAP(5);
	for (int i = 0; i < 2; i++) {
		struct deck *d = &deck[i];
		struct deck_state *s = &f.deck[i];

		s->track = d->track;
		s->flags = d->plays | (d->loop_long != 0) << 1 | d->waits << 2 | (leader == i) << 3 | rests << 4;
		s->speed = d->speed;
		s->level = d->level;
		s->peak = d->peak;
		s->loop_from = (float)(d->loop_from >> 32);
		s->loop_long = (float)(d->loop_long >> 32);
		s->missed = d->missed;
		s->drift = d->now.off;
	}
	picture(sound);
	memcpy(f.control, control, sizeof(control));
	f.mix = mix.on ? mix.t : 0;
	f.magic = 0x314a4455;
	f.block = block++;
	LAP(6);
	memcpy(out, &f, sizeof(f));
	LAP(7);
	return sizeof(f);
}
