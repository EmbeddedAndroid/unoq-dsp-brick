// Compares a drawn shape with the shapes it was taught.
//
// Every shape is turned into 32 points at equal distances, moved to the middle
// and scaled to the same size. Two shapes are compared with dynamic time
// warping: it finds the best way to walk along both, so drawing one part
// slower or larger does not matter much.

#include <math.h>
#include <unoq_dsp.h>

#define POINTS 32
#define SHAPES 40
#define NAMES 8

struct point {
	float x, y;
};

struct request {
	int teach; // -1: guess, 0 to 7: this is an example of that name
	int count;
	struct point p[];
};

static struct shape {
	int name;
	struct point p[POINTS];
} shapes[SHAPES];
static int taught;

static float distance(struct point a, struct point b)
{
	return sqrtf((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y));
}

// Returns 0 if the line is too short to be a shape.
static int normalize(const struct point *in, int count, struct point *out)
{
	float length = 0, walked = 0, size = 0;
	struct point middle = {0, 0}, at = in[0];
	int n = 1;

	for (int i = 1; i < count; i++) {
		length += distance(in[i - 1], in[i]);
	}
	if (length < 1e-3f) {
		return 0;
	}
	out[0] = in[0];
	for (int i = 1; i < count && n < POINTS; i++) {
		float step = distance(at, in[i]);

		// Place points on this piece of the line until the next one is further away than its end.
		while (step > 0 && walked + step >= length / (POINTS - 1) && n < POINTS) {
			float part = (length / (POINTS - 1) - walked) / step;

			at.x += part * (in[i].x - at.x);
			at.y += part * (in[i].y - at.y);
			out[n++] = at;
			walked = 0;
			step = distance(at, in[i]);
		}
		walked += step;
		at = in[i];
	}
	while (n < POINTS) {
		out[n++] = in[count - 1];
	}

	for (int i = 0; i < POINTS; i++) {
		middle.x += out[i].x / POINTS;
		middle.y += out[i].y / POINTS;
	}
	for (int i = 0; i < POINTS; i++) {
		out[i].x -= middle.x;
		out[i].y -= middle.y;
		size = fmaxf(size, fmaxf(fabsf(out[i].x), fabsf(out[i].y)));
	}
	for (int i = 0; i < POINTS; i++) {
		out[i].x /= size;
		out[i].y /= size;
	}
	return 1;
}

static float compare(const struct point *a, const struct point *b)
{
	// cost[i][j]: the cheapest way to walk to point i of a and point j of b
	static float cost[POINTS + 1][POINTS + 1];

	for (int i = 0; i <= POINTS; i++) {
		cost[i][0] = cost[0][i] = 1e9f;
	}
	cost[0][0] = 0;
	for (int i = 1; i <= POINTS; i++) {
		for (int j = 1; j <= POINTS; j++) {
			float before = fminf(cost[i - 1][j - 1], fminf(cost[i - 1][j], cost[i][j - 1]));

			cost[i][j] = before + distance(a[i - 1], b[j - 1]);
		}
	}
	return cost[POINTS][POINTS] / POINTS;
}

// Gets a struct request. Returns one byte after it has learned a shape, else for each name how
// different the shape is from its best example. Returns nothing if the drawing is too short.
int process(const void *in, int in_len, void *out, int out_max)
{
	const struct request *r = in;
	struct point p[POINTS];
	float *best = out;

	if (in_len < (int)sizeof(*r) || r->teach >= NAMES || r->count < 2 ||
	    r->count > (in_len - (int)sizeof(*r)) / (int)sizeof(struct point) ||
	    !normalize(r->p, r->count, p)) {
		return 0;
	}
	if (r->teach >= 0) {
		struct shape *s = &shapes[taught++ % SHAPES]; // the oldest one goes when all are used

		s->name = r->teach;
		for (int i = 0; i < POINTS; i++) {
			s->p[i] = p[i];
		}
		*(uint8_t *)out = 1;
		return 1;
	}
	for (int n = 0; n < NAMES; n++) {
		best[n] = 1e9f;
	}
	for (int i = 0; i < taught && i < SHAPES; i++) {
		best[shapes[i].name] = fminf(best[shapes[i].name], compare(p, shapes[i].p));
	}
	return NAMES * sizeof(float);
}
