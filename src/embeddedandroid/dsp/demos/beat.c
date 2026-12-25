// Rock, paper, scissors. The DSP learns how you play and guesses your next move.
//
// It chooses its own move before you tap and locks it: it gives away a fingerprint of the move first, and the move
// itself only together with yours. The page checks that both belong together.

#include <math.h>
#include <string.h>
#include <unoq_dsp.h>

#define ROUNDS 2 // so many rounds back it looks
#define SEEN (1 + 9 * ROUNDS + 9 + 9)
#define SALT 16

DSP_PARAM(rate, 0.2, 0, 2); // how much one round changes the weights

enum { ROCK, PAPER, SCISSORS };
enum { NEW, PLAY };

struct ask {
	int32_t what, move;
	uint8_t noise[32]; // from Linux, so that nobody can know what the salt will be
};
struct habit {
	int32_t after, what, times, of; // after: 0 to 2 the last move, 3 to 5 a tie, a win, a loss of the player, 6 always. what: 0 to 2 a move, 3 to 5 stay, step up, step down
};
struct answer {
	uint32_t rounds, hits, us;	// us: guessing and learning of this round, without the lock
	int32_t you, board, guess, result; // result: 0 tie, 1 you win, 2 the board wins
	float sure[3];			// what it thought about this round
	struct habit habit;
	uint8_t salt[SALT], lock[32];	// what opens the lock of this round, and the lock of the next one
	uint8_t show[104], wait[104];	// two pictures for the LEDs
};

static float weight[3][SEEN][3], chance[3];
static int mine[ROUNDS], yours[ROUNDS], rounds, hits, move, guess;
static int seen[ROUNDS * 3 + 3], count; // the numbers of the things that are true now. All others are 0
static int after[7][6], times[7];
static uint8_t pool[32], salt[SALT];

/* SHA-256, FIPS 180-4, for messages up to 55 bytes */
static uint32_t turn(uint32_t v, int n)
{
	return v >> n | v << (32 - n);
}

static void sha256(const uint8_t *text, int len, uint8_t *out)
{
	static const uint32_t k[64] = {
		0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be,
		0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa,
		0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85,
		0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
		0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f,
		0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
	uint32_t w[64], s[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19}, v[8];
	uint8_t block[64] = {0};

	memcpy(block, text, len);
	block[len] = 0x80;
	block[62] = len >> 5;
	block[63] = len << 3;
	for (int i = 0; i < 16; i++)
		w[i] = (uint32_t)block[4 * i] << 24 | block[4 * i + 1] << 16 | block[4 * i + 2] << 8 | block[4 * i + 3];
	for (int i = 16; i < 64; i++)
		w[i] = w[i - 16] + w[i - 7] + (turn(w[i - 15], 7) ^ turn(w[i - 15], 18) ^ w[i - 15] >> 3) + (turn(w[i - 2], 17) ^ turn(w[i - 2], 19) ^ w[i - 2] >> 10);
	memcpy(v, s, sizeof(v));
	for (int i = 0; i < 64; i++) {
		uint32_t a = v[7] + (turn(v[4], 6) ^ turn(v[4], 11) ^ turn(v[4], 25)) + ((v[4] & v[5]) ^ (~v[4] & v[6])) + k[i] + w[i];
		uint32_t b = (turn(v[0], 2) ^ turn(v[0], 13) ^ turn(v[0], 22)) + ((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));

		for (int j = 7; j > 0; j--)
			v[j] = v[j - 1];
		v[4] += a;
		v[0] = a + b;
	}
	for (int i = 0; i < 32; i++)
		out[i] = (s[i / 4] + v[i / 4]) >> (24 - i % 4 * 8);
}

// What is true before this round: the last moves, who won, and how it changed
static void look(void)
{
	count = 0;
	seen[count++] = 0;
	for (int h = 0; h < ROUNDS && h < rounds; h++) {
		seen[count++] = 1 + 9 * h + yours[h];
		seen[count++] = 1 + 9 * h + 3 + mine[h];
		seen[count++] = 1 + 9 * h + 6 + (yours[h] - mine[h] + 3) % 3;
	}
	if (rounds > 1) {
		int won = (yours[0] - mine[0] + 3) % 3;

		seen[count++] = 1 + 9 * ROUNDS + 3 * won + (yours[1] - mine[1] + 3) % 3;
		seen[count++] = 1 + 9 * ROUNDS + 9 + 3 * won + (yours[0] - yours[1] + 3) % 3;
	}
}

// The three ways to say a move: by its name, as a step from your last one, as a step from the last one of the board
static int said(int way, int m)
{
	return way == 0 ? m : (m - (way == 1 ? yours[0] : mine[0]) + 3) % 3;
}

static void think(void)
{
	float most = -1e9, all = 0;

	look();
	for (int m = 0; m < 3; m++) {
		float sum = 0;

		for (int way = 0; way < (rounds ? 3 : 1); way++)
			for (int i = 0; i < count; i++)
				sum += weight[way][seen[i]][said(way, m)];
		chance[m] = sum;
		most = fmaxf(most, sum);
	}
	for (int m = 0; m < 3; m++)
		all += chance[m] = expf(chance[m] - most);
	for (int m = 0; m < 3; m++)
		chance[m] /= all;
}

static void learn(int you)
{
	float step = rate / sqrtf(count);

	for (float *w = weight[0][0]; w < weight[0][0] + 9 * SEEN; w++) // old rounds count less and less
		*w *= 0.995;
	//[ learn
	for (int m = 0; m < 3; m++) {
		float wrong = (m == you) - chance[m];

		for (int way = 0; way < (rounds ? 3 : 1); way++)
			for (int i = 0; i < count; i++)
				weight[way][seen[i]][said(way, m)] += step * wrong;
	}
	//]
}

static void remember(int you)
{
	if (rounds) {
		int now[2] = {you, 3 + (you - yours[0] + 3) % 3}, before[3] = {yours[0], 3 + (yours[0] - mine[0] + 3) % 3, 6};

		for (int b = 0; b < 3; b++) {
			times[before[b]]++;
			after[before[b]][now[0]]++;
			after[before[b]][now[1]]++;
		}
	}
	for (int h = ROUNDS - 1; h > 0; h--)
		yours[h] = yours[h - 1], mine[h] = mine[h - 1];
	yours[0] = you, mine[0] = move;
	rounds++;
}

// The habit that luck explains the least. of is 0 if there is none that is worth a sentence
static struct habit noticed(void)
{
	struct habit best = {0};
	float most = 3.5; // sigma. There are 42 habits to choose from, one of them always looks good

	for (int b = 0; b < 7; b++)
		for (int w = 0; w < 6; w++) {
			float far = (after[b][w] - times[b] / 3.0) / sqrtf(times[b] * 2 / 9.0 + 1e-6);

			if (times[b] >= 8 && far > most)
				most = far, best = (struct habit){b, w, after[b][w], times[b]};
		}
	return best;
}

static void lock(const uint8_t *noise, uint8_t *out)
{
	static const char *names[] = {"rock", "paper", "scissors"};
	uint8_t mix[52], text[8 + 1 + 2 * SALT];
	uint32_t now = dsp_micros();
	int len = 0;

	memcpy(mix, pool, 32);
	memcpy(mix + 32, noise, 16);
	memcpy(mix + 48, &now, 4);
	sha256(mix, sizeof(mix), pool);
	guess = 0;
	for (int m = 1, same = 1; m < 3; m++) // between equal ones luck decides
		if (chance[m] > chance[guess] + 1e-6f)
			guess = m, same = 1;
		else if (chance[m] > chance[guess] - 1e-6f && pool[31 - m] % ++same == 0)
			guess = m;
	move = (guess + 1) % 3;
	memcpy(salt, pool, SALT);
	sha256(pool, 32, pool); // the salt will be known, what comes after it must not

	for (const char *n = names[move]; *n; n++)
		text[len++] = *n;
	text[len++] = ' ';
	for (int i = 0; i < SALT; i++) {
		text[len++] = "0123456789abcdef"[salt[i] >> 4];
		text[len++] = "0123456789abcdef"[salt[i] & 15];
	}
	sha256(text, len, out);
}

// Hands of 5 x 7 lamps, one bit for each
static void draw(uint8_t *led, int left, int what, int bright)
{
	static const uint8_t hands[4][7] = {
		{0b00000, 0b01110, 0b11111, 0b11111, 0b11111, 0b01110, 0b00000}, // a stone
		{0b11111, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b11111}, // a sheet
		{0b10001, 0b01010, 0b01010, 0b00100, 0b11011, 0b11011, 0b00000}, // scissors
		{0b01110, 0b10001, 0b10001, 0b11111, 0b11011, 0b11011, 0b11111}, // a lock
	};

	for (int y = 0; y < 7; y++)
		for (int x = 0; x < 5; x++)
			if (hands[what][y] >> (4 - x) & 1)
				led[y * 13 + left + x] = bright;
}

int process(const void *in, int in_len, void *out, int out_max)
{
	const struct ask *ask = in;
	struct answer *a = out;
	uint32_t began;

	if (in_len != sizeof(*ask) || out_max < (int)sizeof(*a) || ask->move < 0 || ask->move > 2)
		return -1;
	memset(a, 0, sizeof(*a));
	if (ask->what == NEW) {
		memset(weight, 0, sizeof(weight));
		memset(after, 0, sizeof(after));
		memset(times, 0, sizeof(times));
		rounds = hits = 0;
		think();
	} else {
		memcpy(a->sure, chance, sizeof(chance));
		memcpy(a->salt, salt, SALT);
		a->you = ask->move, a->board = move, a->guess = guess;
		a->result = (ask->move - move + 3) % 3;
		hits += guess == ask->move;
		draw(a->show, 0, ask->move, a->result == 1 ? 7 : 3);
		draw(a->show, 8, move, a->result == 2 ? 7 : 3);
		for (int x = 0; x < 13 && a->result; x++) // a line under the winner
			a->show[7 * 13 + x] = a->result == 1 ? 7 * (x < 5) : 7 * (x > 7);
		began = dsp_micros();
		learn(ask->move);
		remember(ask->move);
		think();
		a->us = dsp_micros() - began;
	}
	lock(ask->noise, a->lock);
	draw(a->wait, 4, 3, 5);
	a->rounds = rounds, a->hits = hits;
	a->habit = noticed();
	return sizeof(*a);
}
