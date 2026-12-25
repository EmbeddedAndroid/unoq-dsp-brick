/* SPDX-License-Identifier: Apache-2.0 */
/* The larger functions of unoq_play.h. They are compiled when the service is built. */
#define PLAY_ALONE /* without frame() and process(): those belong to the program */
#include <unoq_play.h>

/* What the page sends. Each is one number, so that a frame never sees half of it. */
DSP_PARAM(play_finger_at, 0, 0, 4194303); /* count << 16 | 16 x << 8 | 16 y << 1 | down */
DSP_PARAM(play_piano_at, 0, 0, 4194303);  /* count << 8 | key << 1 | down */
DSP_PARAM(play_pace, 1, 0.001, 1);        /* slow motion: 0.1 is ten times slower, sound and light */
DSP_PARAM(play_since, 0, -1, 4194303);    /* the music began with this block. -1: it begins now */
DSP_PARAM(play_cut_0, 0, 0, 4194303);   /* the lamps that were cut out, 22 in each */
DSP_PARAM(play_cut_1, 0, 0, 4194303);
DSP_PARAM(play_cut_2, 0, 0, 4194303);
DSP_PARAM(play_cut_3, 0, 0, 4194303);
DSP_PARAM(play_cut_4, 0, 0, 4194303);   /* 16 lamps, and << 16 a number that Linux changes each second */

struct play_finger finger;
struct play_piano piano;
struct play_song song;
struct play_state play;

/* Rounds the edge of a saw over two samples, against the harsh tones that do not belong there. */
static inline float play_edge(float p, float step)
{
	if (p < step) {
		p = p / step - 1;
		return -p * p;
	}
	if (p > 1 - step) {
		p = (p - 1) / step + 1;
		return p * p;
	}
	return 0;
}

float play_saw(struct play_site *s, float hz)
{
	float p = play_phase(s, hz), step = fabsf(hz) * play.dt;

	return step > 0 ? 2 * p - 1 - play_edge(p, step) : 0;
}

float play_square(struct play_site *s, float hz)
{
	float p = play_phase(s, hz), step = fabsf(hz) * play.dt, half = p < 0.5f ? p + 0.5f : p - 0.5f;

	return step > 0 ? (p < 0.5f ? 1 : -1) + play_edge(p, step) - play_edge(half, step) : 0;
}

float play_filter(struct play_site *s, float in, float hz, float ring, int kind)
{
	uint32_t v = play_voice(&s->count);
	/* A knob moves in steps of 20 ms. Without this you would hear them. */
	float w = s->c[v] += (clamp(hz * play.dt, 0.0004f, 0.25f) * 3.14159265f - s->c[v]) * clamp(play.dt * 200, 0, 1);
	float g = w * (1 + w * w * 0.38f), k = 2 - 1.96f * clamp(ring, 0, 1);
	float h = 1 / (1 + g * (g + k)), high = (in - (g + k) * s->a[v] - s->b[v]) * h;
	float band = g * high + s->a[v], low = g * band + s->b[v];

	s->a[v] = play_sane(g * high + band);
	s->b[v] = play_sane(g * band + low);
	return kind == 0 ? low : kind == 1 ? high : band;
}

float play_fade(struct play_site *s, int on, float seconds)
{
	uint32_t v = play_voice(&s->count);

	if (on)
		s->a[v] = 1;
	else
		s->a[v] -= s->a[v] * clamp(4.6f * play.dt / seconds, 0, 1);
	return s->a[v];
}

float play_echo(struct play_line *l, float in, float seconds, float again)
{
	uint32_t length = (uint32_t)(clamp(seconds, 0.001f, 0.5f) * PLAY_RATE) - 1, from;
	uint32_t v = play_voice(&l->count) % PLAY_LINES, at = l->voice[v].at;
	float old;

	if (!l->voice[v].data) {
		if (play.arenas == PLAY_LINES)
			return in;
		l->voice[v].data = play.arena[play.arenas++];
	}
	from = at >= length ? at - length : at + PLAY_RATE / 2 - length;
	old = l->voice[v].data[from];
	l->voice[v].data[at] = play_sane(in + old * clamp(again, 0, 0.95f));
	l->voice[v].at = at + 1 < PLAY_RATE / 2 ? at + 1 : 0;
	return in + old;
}

float key(float number)
{
	return 440 * powf(2, (number - 69) * (1.0f / 12));
}

enum { PLAY_REST = -1, PLAY_HOLD = -2, PLAY_HIT = -3 };

static void play_read(struct play_pattern *p, const char *s)
{
	static const int8_t semitone[] = {9, 11, 0, 2, 4, 5, 7};

	p->text = s;
	p->steps = 0;
	if (play.lamp >= 0) /* the tone is that of another lamp */
		p->hz = 0;
	while (*s) {
		int c = *s++, n = PLAY_HIT;

		if (c <= ' ' || c > '~' || c == '|')
			continue;
		if (p->steps == sizeof(p->note) / sizeof(p->note[0])) {
			dsp_log("A pattern has more than 64 steps. The rest is not played.");
			return;
		}
		if (c == '.' || c == '_' || c == '0')
			n = PLAY_REST;
		else if (c == '-')
			n = PLAY_HOLD;
		else if ((c | 32) >= 'a' && (c | 32) <= 'g') {
			n = semitone[(c | 32) - 'a'];
			if (*s == '#' || *s == 'b')
				n += *s++ == '#' ? 1 : -1;
			n += 12 * (*s >= '0' && *s <= '9' ? *s++ - '0' + 1 : 5);
		}
		p->note[p->steps++] = n;
	}
}

static inline int play_step(struct play_text *t, const char *s, struct play_pattern **now)
{
	struct play_pattern *p = *now = &t->voice[play_voice(&t->count) % 8];

	if (p->text != s)
		play_read(p, s);
	return p->steps ? p->note[play.step % p->steps] : PLAY_REST;
}

int play_hits(struct play_text *t, const char *s)
{
	struct play_pattern *p;
	int n = play_step(t, s, &p);

	return play.stepped && n != PLAY_REST && n != PLAY_HOLD;
}

float play_notes(struct play_text *t, const char *s)
{
	struct play_pattern *p;
	int n = play_step(t, s, &p);

	if (n >= 0 && play.stepped)
		p->hz = key(n);
	for (uint32_t back = p->steps; back && p->hz == 0; back--) { /* new here: the last note before now */
		n = p->note[(play.step + back) % p->steps];
		if (n >= 0)
			p->hz = key(n);
	}
	return p->hz;
}

/* Strikes a string. loud is 0 to 1, wait is in samples. */
static void play_strike(struct play_strings *p, float hz, float loud, uint32_t wait)
{
	struct play_note *n = p->note;
	float dull = clamp(0.3f + 0.2f * log2f(hz * (1.0f / 131)), 0.25f, 2);

	if (!(hz > 0 && hz < 9000)) /* also what is not a number */
		return;
	for (int i = 1; i < PLAY_NOTES; i++) /* the one that is nearest to its end */
		if (p->note[i].left < n->left)
			n = &p->note[i];
	for (int i = 0; i < PLAY_TONES; i++) {
		/* The first two are the same tone on two strings that are not quite in tune. The second one rings on. */
		float k = i ? i : 1, tone = hz * k * (1 + 0.0002f * k * k) * (i ? 1 : 1.0012f);
		float swing = tone * (TAU / PLAY_RATE), rings = (i ? 0.75f : 2) * powf(330 / hz, 0.4f) / (0.6f + 0.4f * k);
		float keeps = expf(-1 / (rings * PLAY_RATE)), much = expf((1 - k) * dull * (1.4f - 0.4f * loud));

		n->turn[i] = 2 * keeps * cosf(swing);
		n->lose[i] = keeps * keeps;
		n->last[i] = 0;
		much *= tone * tone / (tone * tone + 200 * 200); /* small loudspeakers rattle with more, and play the bass by its upper tones */
		n->now[i] = tone < 12000 ? sinf(swing) * much * (i ? 0.5f : 0.15f) : 0;
	}
	n->rise = 0;
	n->loud = loud;
	n->fall = 1;
	n->wait = wait + 1;
	n->left = 5 * PLAY_RATE;
}

/* The felt comes down on the strings. */
static void play_damp(struct play_strings *p)
{
	for (int i = 0; i < PLAY_NOTES; i++)
		if (p->note[i].left && !p->note[i].wait) {
			p->note[i].fall = 1 - 1 / (0.14f * PLAY_RATE);
			if (p->note[i].left > PLAY_RATE * 3 / 4)
				p->note[i].left = PLAY_RATE * 3 / 4;
		}
}

static float play_ring(struct play_strings *p)
{
	float all;

	/* The hammers are of wood and felt: a dull knock. */
	p->knock *= 1 - 1 / (0.008f * PLAY_RATE);
	p->felt += (play_noise() * p->knock - p->felt) * 0.12f;
	all = p->felt;
	for (int i = 0; i < PLAY_NOTES; i++) {
		struct play_note *n = &p->note[i];
		float sum = 0;

		if (!n->left)
			continue;
		if (n->wait) {
			if (!--n->wait)
				p->knock = n->loud * 0.04f;
			continue;
		}
		for (int k = 0; k < PLAY_TONES; k++) {
			float now = n->now[k];

			sum += now;
			n->now[k] = n->turn[k] * now - n->lose[k] * n->last[k];
			n->last[k] = now;
		}
		n->rise += (1 - n->rise) * (1.0f / (0.004f * PLAY_RATE)); /* a soft hammer */
		n->loud *= n->fall;
		n->left--;
		all += sum * n->rise * n->loud;
	}
	return all;
}

/* From 0 to 1. Nobody plays two notes alike. */
static float play_luck(struct play_strings *p)
{
	p->luck = p->luck * 1664525u + 1013904223u;
	return (p->luck >> 16) * (1.0f / 65536);
}

float play_tune(struct play_strings *p, const char *s, int chord)
{
	struct play_pattern *now;
	int n = play_step(&p->text, s, &now);

	if (play.lamp >= 0)
		return 0;
	if (play.stepped && n != PLAY_HOLD && now->steps) {
		uint32_t at = play.step % now->steps, late = (uint32_t)(play_luck(p) * 0.012f * PLAY_RATE);
		/* Louder on the beat, and to the middle of a line of 32 steps */
		float loud = (at % 8 == 0 ? 0.77f : at % 4 == 0 ? 0.7f : at % 2 == 0 ? 0.63f : 0.55f)
			+ 0.014f * fminf(at % 32, 32 - at % 32) + 0.08f * (play_luck(p) - 0.5f);
		int again = n == PLAY_HIT;

		play_damp(p);
		if (again) /* the last note before now */
			for (uint32_t back = 1; back <= now->steps && n < 0; back++)
				n = now->note[(at + now->steps - back) % now->steps];
		if (n >= 0 && !chord) {
			play_strike(p, key(n), loud + (n - 64) * 0.006f, late);
		} else if (n >= 0) {
			/* On the white keys, and a major chord on a black one. All between E3 and Eb4: one hand reaches that. */
			static const uint8_t third[] = {4, 4, 3, 4, 3, 4, 4, 4, 4, 3, 4, 3}, fifth[] = {7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 8};
			int keys[3] = {n, n + third[n % 12], n + fifth[n % 12]};

			if (!again)
				play_strike(p, key(n), loud, 0);
			for (int i = 0; i < 3; i++) {
				int put = 52 + (keys[i] + 120 - 52) % 12;

				if (put != n)
					play_strike(p, key(put), loud * (again ? 0.5f : 0.45f), late + (put - 52) * 90);
			}
		}
	}
	return p->text.count.n == 1 ? play_ring(p) : 0; /* once for each sample, also in a loop */
}

float play_pluck(struct play_strings *p, float hz, int on)
{
	if (play.lamp >= 0)
		return 0;
	if (on) {
		play_damp(p);
		play_strike(p, hz, 0.9f, 0);
	}
	return play_voice(&p->text.count) == 0 ? play_ring(p) : 0;
}

/* Sound that comes back from four walls, each time softer and duller, and then blurred twice */
float play_room(struct play_walls *w, float in, float much)
{
	static const uint16_t length[] = {1215, 1293, 1390, 1476, 605, 245};
	float *at, all = 0;

	if (!w->data) {
		if (play.arenas == PLAY_LINES)
			return in;
		w->data = play.arena[play.arenas++];
	}
	at = w->data;
	for (int i = 0; i < 6; i++) {
		float old = at[w->at[i]];

		if (i < 4) {
			w->soft[i] += (old - w->soft[i]) * 0.6f;
			at[w->at[i]] = play_sane(in + w->soft[i] * 0.8f);
			all += old * 0.25f;
		} else {
			at[w->at[i]] = play_sane(all + old * 0.5f);
			all = old - all;
		}
		w->at[i] = w->at[i] + 1u < length[i] ? w->at[i] + 1 : 0;
		at += length[i];
	}
	return in + all * much;
}

float bar(float x)
{
	static float tones[256];
	int col = (int)clamp(x, 0, PLAY_COLS - 1);

	if (play.bars_at == play.block)
		return play.bars[col];
	play.bars_at = play.block;
	sig_spectrum(play.heard, tones, 512);
	for (int c = 0, from = 1; c < PLAY_COLS; c++) {
		static const uint8_t to[PLAY_COLS] = {2, 3, 4, 5, 7, 10, 14, 20, 29, 42, 62, 92, 140};
		float most = 0, now;

		for (; from < to[c]; from++)
			most = fmaxf(most, tones[from]);
		now = clamp(1.05f + 0.23f * log2f(most + 1e-3f), 0, 1);
		play.bars[c] = fmaxf(now, play.bars[c] - 0.07f);
	}
	return play.bars[col];
}

/* How loud are the tones of the last 21 ms, as logarithms? */
static void play_hear(const float *heard, uint32_t at, float *level)
{
	static const uint16_t to[PLAY_ROWS + 1] = {133, 85, 55, 35, 23, 14, 9, 6, 4}; /* 47 Hz each */
	static float last[1024], tones[512];

	for (int i = 0; i < 1024; i++)
		last[i] = heard[(at + i) % 1024];
	sig_spectrum(last, tones, 1024);
	for (int y = 0; y < PLAY_ROWS; y++) {
		float loud = 1e-9f;

		for (int i = to[y + 1]; i < to[y]; i++)
			loud += tones[i] * tones[i];
		level[y * PLAY_COLS] = log2f(loud);
	}
}

int word(float *picture)
{
	static float heard[1024], level[PLAY_COLS * PLAY_ROWS], now, calm = 1, most;
	static int column = -1; /* nobody speaks */
	static uint32_t next, quiet;
	static uint32_t at;

	heard[at++ % 1024] = song.now;
	now += (fabsf(song.now) - now) * 0.002f;
	calm += (now - calm) * (now < calm ? 0.001f : 0.00001f); /* the noise of the room */
	if (column < 0 && now > 2.5f * calm + 0.006f) {
		column = next = quiet = 0;
		most = -99;
	}
	if (column < 0)
		return 0;
	if (column == PLAY_COLS) { /* a quarter of a second of quiet ends the word */
		quiet = now < 2 * calm + 0.004f ? quiet + 1 : 0;
		if (quiet == PLAY_RATE / 4)
			column = -1;
		return 0;
	}
	if (++next % (PLAY_RATE / 20))
		return 0;
	play_hear(heard, at, level + column++);
	/* What is far below the loudest tone is the room, not the word. */
	for (int y = 0; y < PLAY_ROWS; y++)
		most = fmaxf(most, level[y * PLAY_COLS + column - 1]);
	for (int i = 0; i < PLAY_COLS * PLAY_ROWS; i++)
		picture[i] = i % PLAY_COLS < column ? clamp(1 + (level[i] - most) * 0.14f, 0, 1) : 0;
	return column;
}

static inline uint8_t play_led(float v)
{
	return v > 0 ? (uint8_t)(clamp(v, 0, 1) * 7 + 0.5f) : 0;
}

/* The next sample. In slow motion sound() runs less often, and what is between two samples is a straight line. */
static inline float play_next(float (*sound)(float t))
{
	float want = play_pace;
	uint32_t step;

	play.pace = fabsf(want - play.pace) < 1e-3f * want ? want : mix(play.pace, want, 0.0004f);
	play.part = play.pace == 1 ? 1 : play.part + play.pace;
	if (play.part >= 1) {
		play.part -= 1;
		play.before = play.newest;
		song.now = play.song_used < play.song_length ? play.song[play.song_used++] * (1.0f / 32768) : 0;
		play.newest = sound((play.now - play.start) * (1.0f / PLAY_RATE));
		play.newest = play_sane(play.newest);
		finger.hit = piano.hit = 0;
		play.now++;
		play.beat += play.beat_step;
		step = (uint32_t)(play.beat >> 30);
		play.stepped = step != play.step;
		play.step = step;
	}
	return clamp(mix(play.before, play.newest, play.part), -1, 1);
}

#define TEST_KEY 127
#define TEST_LONG (2 * PLAY_RATE)
#define ALONE (5 * PLAY_RATE / PLAY_BLOCK) /* blocks: 5 seconds */

/* A soft tone to try the loudspeaker. It starts at nothing: somebody may wear headphones. */
static void test_tone(int16_t *to, int left)
{
	for (int i = 0; i < PLAY_BLOCK; i++, left--) {
		float loud = fminf(fminf(TEST_LONG - left, left) * (2.0f / PLAY_RATE), 1) * 0.25f;

		to[i] = (int16_t)(clamp(to[i] * (1 / 32767.0f) + loud * sinf(left % 1200 * (11 * TAU / 1200)), -1, 1) * 32767);
	}
}

/*
 * If nobody is left on Linux who could stop the sound, it goes down by itself.
 * Who never changes the number is not watched.
 */
static void alone(int16_t *to)
{
	static uint32_t here, since;
	static float loud = 1;
	uint32_t now = (uint32_t)play_cut_4 >> 16;
	float want;

	since = now != here ? 0 : since + 1;
	here = now;
	want = here && (since > ALONE || now == 63) ? 0 : 1; /* 63: Linux wants it quiet, before a pause */
	if (loud == 1 && want == 1)
		return;
	for (int i = 0; i < PLAY_BLOCK; i++) {
		loud = want > loud ? fminf(loud + 1.0f / PLAY_BLOCK, 1) : fmaxf(loud - 1.0f / PLAY_BLOCK, want);
		to[i] = (int16_t)(to[i] * loud);
	}
}

int play_frame(void *out, uint32_t ms, const struct play_code *code)
{
	static int16_t kept[PLAY_KEPT][PLAY_BLOCK];
	static volatile float *const shape[] = {&play_cut_0, &play_cut_1, &play_cut_2, &play_cut_3, &play_cut_4};
	static uint32_t ready, touches, keys, last;
	static int test;
	struct play_frame *f = out;
	uint32_t start = dsp_micros(), at, step = play.step;
	int touched, pressed, stepped;
	uint8_t *pictures;
	float t;

	if (!ready) {
		for (int i = 0; i <= 1024; i++)
			play.table[i] = sinf(i * (TAU / 1024));
		play.block = ms / (1000 * PLAY_BLOCK / PLAY_RATE);
		play.now = play.start = play.block * PLAY_BLOCK;
		at = (uint32_t)(int)play_since;
		play.music = (int)at < 0 ? play.now : at ? play.now - (play.block + 1 - at) % 4194304 * PLAY_BLOCK : 0;
		play.lamp = -1;
		play.pace = play_pace;
		tempo(120);
		play.tempo_set = 0;
		ready = 1;
	}
	at = (uint32_t)play_finger_at;
	finger.x = (at >> 8 & 255) * (1.0f / 16);
	finger.y = (at >> 1 & 127) * (1.0f / 16);
	finger.down = at & 1;
	touched = at >> 16 != touches;
	touches = at >> 16;
	at = (uint32_t)play_piano_at;
	pressed = at >> 8 != keys;
	keys = at >> 8;
	if ((at >> 1 & 127) == TEST_KEY) { /* no key of a piano */
		if (pressed && (at & 1))
			test = TEST_LONG;
		at = pressed = 0;
	}
	piano.down = at & 1;
	if (pressed || piano.hz == 0)
		piano.hz = key(at >> 1 & 127);
	for (int i = 0; i < PLAY_COLS * PLAY_ROWS; i++)
		play.cut[i] = (uint32_t)*shape[i / 22] >> i % 22 & 1;
	play.block++;
	t = (play.now - play.start) * (1.0f / PLAY_RATE);
	for (int i = 0; i < play.probes; i++) {
		if (play.probes_in_light >> i & 1)
			memmove(&play.probe[i][0], &play.probe[i][1], sizeof(play.probe[i]) - sizeof(float));
		else
			for (int n = 0; n < PLAY_POINTS - 1; n++)
				play.probe[i][n] = play.probe[i][PLAY_POINTS - 1];
	}
	play.dt = 1.0f / PLAY_RATE;
	if (code->sound) {
		int16_t *to = kept[play.block % PLAY_KEPT];
		float most = 0;

		finger.hit |= touched; /* until sound() has seen it */
		piano.hit |= pressed;
		for (int i = 0; i < PLAY_BLOCK; i++) {
			float v;

			play.probe_at = i / (PLAY_BLOCK / PLAY_POINTS);
			v = play_next(code->sound);
			most = fmaxf(most, fabsf(v));
			to[i] = (int16_t)(v * 32767);
			if (i >= PLAY_BLOCK - 512)
				play.heard[i - (PLAY_BLOCK - 512)] = v;
		}
		play.level = most > play.level ? most : mix(play.level, most, 0.2f);
		if (test)
			test_tone(to, test);
		alone(to);
		dsp_speaker(to, PLAY_BLOCK, 1);
	} else {
		uint32_t samples;

		if (test) {
			int16_t *to = kept[play.block % PLAY_KEPT];

			memset(to, 0, sizeof(kept[0]));
			test_tone(to, test);
			dsp_speaker(to, PLAY_BLOCK, 1);
		}

		play.pace = play_pace;
		play.part += PLAY_BLOCK * play.pace;
		samples = (uint32_t)play.part;
		play.part -= samples;
		play.now += samples;
		play.beat += (uint64_t)samples * play.beat_step;
		play.step = (uint32_t)(play.beat >> 30);
	}
	f->kept = code->sound ? PLAY_KEPT : test != 0;
	test -= test ? PLAY_BLOCK : 0;
	/* Now each lamp is a voice, and from one picture to the next is one step of time. */
	at = finger.hit | piano.hit << 1;
	stepped = play.stepped;
	finger.hit = touched;
	piano.hit = pressed;
	play.stepped = play.step != step;
	play.dt = play.pace * PLAY_BLOCK / PLAY_RATE;
	for (play.lamp = 0; play.lamp < PLAY_COLS * PLAY_ROWS; play.lamp++)
		f->led[play.lamp] = code->light ? play_led(code->light(play.lamp % PLAY_COLS, play.lamp / PLAY_COLS, t)) : 0;
	f->magic = PLAY_MAGIC;
	f->block = play.block;
	f->samples = PLAY_BLOCK;
	f->probes = play.probes;
	f->step = play.step;
	f->level = play.level;
	f->late = last ? (int32_t)(start - last) - 1000000 / (PLAY_RATE / PLAY_BLOCK) : 0;
	last = start;
	for (int i = 0; i < play.probes; i++)
		for (uint32_t c = 0; c < sizeof(f->probe_name[i]); c++)
			if (!(f->probe_name[i][c] = play.probe_name[i][c]))
				break;
	memcpy(f->probe, play.probe, sizeof(f->probe));
	for (int i = 0; i < f->kept; i++)
		memcpy(&f->sound[i * PLAY_BLOCK], kept[(play.block + 1 + PLAY_KEPT - f->kept + i) % PLAY_KEPT], sizeof(kept[0]));
	pictures = (uint8_t *)&f->sound[f->kept * PLAY_BLOCK];
	if (code->many)
		for (int n = 0; n < PLAY_PICTURES; n++)
			for (play.lamp = 0; play.lamp < PLAY_COLS * PLAY_ROWS; play.lamp++)
				*pictures++ = play_led(code->many(n, play.lamp % PLAY_COLS, play.lamp / PLAY_COLS, t));
	play.lamp = -1;
	play.stepped = stepped;
	finger.hit = at & 1;
	piano.hit = at >> 1;
	return pictures - (uint8_t *)out;
}

/* in: the samples from here on, one block of them or more. After the frame comes how many of them it used. */
int play_song(const int16_t *in, int in_len, void *out, int out_max)
{
	uint8_t *end;

	play.song = in;
	play.song_length = in_len / 2;
	play.song_used = 0;
	song.on = 1;
	end = (uint8_t *)out + frame(out, out_max, dsp_micros() / 1000);
	song.on = 0;
	play.song_length = 0;
	memcpy(end, &play.song_used, 4);
	return end + 4 - (uint8_t *)out;
}

/* PLAY_KEEP alone asks for what the program keeps. The answer, sent to the next program, gives it back. */
int play_keep(const struct play_kept *kept, const uint32_t *in, int in_len, uint32_t *out)
{
	int size = kept ? kept->size : 0;

	if (in_len < 4 || in[0] != PLAY_KEEP)
		return 0;
	out[0] = PLAY_KEEP;
	if (in_len > 4) {
		if (in_len == 4 + size)
			memcpy(kept->at, in + 1, size);
		return 4;
	}
	if (size)
		memcpy(out + 1, kept->at, size);
	return 4 + size;
}
