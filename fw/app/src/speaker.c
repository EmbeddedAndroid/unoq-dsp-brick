/* SPDX-License-Identifier: Apache-2.0 */
/*
 * Sound for the display bridge (ANX7625) of the UNO Q: I2S, 48 kHz, two slots
 * of 32 bits, made by the LPASS audio interface from a ring that a DMA reads.
 *
 * The interface and its DMA are laid out as in sound/soc/qcom/lpass-sc7180.c
 * of Linux, the clocks as in lpassaudiocc-scuba.c of Qualcomm's Android kernel,
 * the pins as in pinctrl-sm6115-lpass-lpi.c.
 *
 * The bit clock comes from the same crystal as the timer of the DSP. A program
 * that makes 960 samples every 20 ms never runs away from it.
 */
#include <errno.h>
#include <stdbool.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/util.h>
#include "mod/unoq_dsp.h"
#include "speaker.h"

#define AIF         0x0a500000U
#define I2S_CTL     (AIF + 0x1000)
#define DMA_CTL     (AIF + 0xc000)
#define DMA_BASE    (DMA_CTL + 0x04)
#define DMA_BUFF    (DMA_CTL + 0x08)
#define DMA_CURR    (DMA_CTL + 0x0c)
#define DMA_PER     (DMA_CTL + 0x10)

#define I2S_RESET   BIT(31)
#define I2S_SPKEN   BIT(16)
#define I2S_SD0     (1U << 11)
#define I2S_32BIT   2U

#define DMA_RESET   BIT(31)
#define DMA_DYNCLK  BIT(21)
#define DMA_BURST   BIT(20)
#define DMA_2WORDS  (1U << 16)
#define DMA_PORT0   (1U << 12)
#define DMA_FIFO8   (7U << 1)
#define DMA_ENABLE  BIT(0)

/* bit clock: 19.2 MHz * 4 / 25 = 3.072 MHz */
#define BITCLK      0x0a551000U
#define RCG_CMD     (BITCLK + 0x04)
#define RCG_CFG     (BITCLK + 0x08)
#define RCG_M       (BITCLK + 0x0c)
#define RCG_N       (BITCLK + 0x10)
#define RCG_D       (BITCLK + 0x14)
#define BITCLK_CBCR (BITCLK + 0x1c)
#define RCG_XO_MND  (2U << 12 | 1U)
#define RCG_UPDATE  BIT(0)
#define RCG_ROOT_EN BIT(1)
#define CLK_OFF     BIT(31)

#define FIFO_CBCR(n) (0x0a55e000U + 4 * (n))

#define AUDIO_GDSCR 0x0a789090U
#define AUDIO_CBCR  0x0a789014U
#define GDSC_OFF    BIT(0)
#define GDSC_ON     BIT(31)

#define PIN(n)      (0x0a7c0000U + 0x1000 * (n))
#define PIN_MASK    0x3ffU
#define PIN_8MA     (3U << 6)
#define PIN_FUNC(n) ((n) << 2)

/* The DMA reads zeros from DDR. This is memory of LPASS. */
#define RING        ((volatile uint32_t *)0x0a660000U)
#define FRAMES      3840U /* 80 ms */
#define WORDS       (2 * FRAMES)
#define LEAD        960U  /* so much waits when the sound starts */
#define CHECK_MS    4
#define NEAR        (48U * (CHECK_MS + 2))
#define TAIL        240U  /* 5 ms from the last sample down to silence */

/*
 * Somebody may wear headphones. The loudness starts at nothing and needs a
 * third of a second for all of it. After a gap or down it goes faster.
 */
#define STEPS       64U
#define RISE_FIRST  1U
#define RISE        16U
#define FALL        32U

static struct k_spinlock lock;
static struct speaker_state now;
static bool running, sounding;
static uint32_t put; /* the frame of the ring that is written next */
static uint32_t wiped; /* the frame of the ring that is silenced next */
static uint32_t loud; /* of the newest sample, STEPS for each step of the gain */
static uint32_t rise;

static inline uint32_t rd(uint32_t a)
{
	return *(volatile uint32_t *)a;
}

static inline void wr(uint32_t a, uint32_t v)
{
	*(volatile uint32_t *)a = v;
	__asm__ volatile("syncht" ::: "memory");
}

static int wait_for(uint32_t a, uint32_t mask, uint32_t want)
{
	for (int i = 0; i < 100; i++) {
		if ((rd(a) & mask) == want) {
			return 0;
		}
		k_busy_wait(10);
	}
	return -ETIMEDOUT;
}

static uint32_t playing(void)
{
	return (rd(DMA_CURR) - (uint32_t)RING) / 8 % FRAMES;
}

static uint32_t ahead(void)
{
	return (put + FRAMES - playing()) % FRAMES;
}

/*
 * The bridge takes 24 bits, right justified: Arduino's kernel sets it up so,
 * because the stock firmware sends them like that. A bridge that still takes
 * them left justified finds the high byte there too, not the low one, which
 * would be loud noise.
 */
static inline uint32_t slot(int32_t v)
{
	return ((uint32_t)(v >> 8) << 24) | ((uint32_t)v & 0xffff) << 8;
}

static inline void send(uint32_t at, int32_t left, int32_t right)
{
	RING[2 * at] = slot(left);
	RING[2 * at + 1] = slot(right);
}

static inline uint32_t after(uint32_t at)
{
	return at + 1 == FRAMES ? 0 : at + 1;
}

/*
 * What has been played becomes silence. So the DMA only finds the end of the
 * newest block, its tail and nothing, whatever happens to the program.
 */
static void check(struct k_timer *timer)
{
	k_spinlock_key_t key = k_spin_lock(&lock);
	uint32_t at = playing();

	ARG_UNUSED(timer);
	while (wiped != at) {
		send(wiped, 0, 0);
		wiped = after(wiped);
	}
	if (sounding && (ahead() < NEAR || ahead() > FRAMES - NEAR)) {
		sounding = false;
		loud = 0;
		now.gaps++;
	}
	k_spin_unlock(&lock, key);
}
static K_TIMER_DEFINE(check_timer, check, NULL);

static int start(void)
{
	int ret;

	wr(AUDIO_GDSCR, rd(AUDIO_GDSCR) & ~GDSC_OFF);
	ret = wait_for(AUDIO_GDSCR, GDSC_ON, GDSC_ON);
	if (ret == 0) {
		wr(AUDIO_CBCR, rd(AUDIO_CBCR) | 1);
		ret = wait_for(AUDIO_CBCR, CLK_OFF, 0);
	}
	if (ret < 0) {
		return ret;
	}
	for (int i = 0; i < 4; i++) {
		wr(FIFO_CBCR(i), rd(FIFO_CBCR(i)) | 1);
	}
	wr(DMA_CTL, DMA_RESET);
	wr(I2S_CTL, I2S_RESET);
	k_busy_wait(20);
	wr(DMA_CTL, DMA_DYNCLK);
	wr(I2S_CTL, I2S_SD0 | I2S_32BIT);

	wr(BITCLK_CBCR, 0);
	wr(RCG_CFG, RCG_XO_MND);
	wr(RCG_M, 4);
	wr(RCG_N, 0xffff & ~(25U - 4U));
	wr(RCG_D, 0xffff & ~25U);
	wr(RCG_CMD, rd(RCG_CMD) | RCG_ROOT_EN | RCG_UPDATE);
	ret = wait_for(RCG_CMD, RCG_UPDATE, 0);
	if (ret < 0) {
		return ret;
	}
	wr(BITCLK_CBCR, 1);
	ret = wait_for(BITCLK_CBCR, CLK_OFF, 0);
	if (ret < 0) {
		return ret;
	}

	for (uint32_t i = 0; i < FRAMES; i++) {
		send(i, 0, 0);
	}
	wr(PIN(10), (rd(PIN(10)) & ~PIN_MASK) | PIN_8MA | PIN_FUNC(1U)); /* clock */
	wr(PIN(11), (rd(PIN(11)) & ~PIN_MASK) | PIN_8MA | PIN_FUNC(1U)); /* word select */
	wr(PIN(12), (rd(PIN(12)) & ~PIN_MASK) | PIN_8MA | PIN_FUNC(2U)); /* data */
	wr(DMA_BASE, (uint32_t)RING);
	wr(DMA_BUFF, WORDS - 1);
	wr(DMA_PER, WORDS / 4 - 1);
	wr(DMA_CTL, DMA_DYNCLK | DMA_BURST | DMA_2WORDS | DMA_PORT0 | DMA_FIFO8);
	wr(DMA_CTL, rd(DMA_CTL) | DMA_ENABLE);
	k_busy_wait(20);
	wr(I2S_CTL, rd(I2S_CTL) | I2S_SPKEN);
	running = true;
	k_timer_start(&check_timer, K_MSEC(CHECK_MS), K_MSEC(CHECK_MS));
	return 0;
}

int speaker_gain(uint32_t gain)
{
	k_spinlock_key_t key;
	int ret = 0;

	if (gain > 256) {
		return -EINVAL;
	}
	if (gain != 0 && !running) {
		ret = start();
	}
	if (ret < 0) {
		return ret;
	}
	key = k_spin_lock(&lock);
	if (now.gain == 0) {
		rise = RISE_FIRST;
	}
	now.gain = gain;
	k_spin_unlock(&lock, key);
	return 0;
}

void speaker_get(struct speaker_state *state)
{
	k_spinlock_key_t key = k_spin_lock(&lock);

	*state = now;
	state->ahead = sounding ? ahead() : 0;
	state->played = running ? playing() : 0;
	k_spin_unlock(&lock, key);
}

void dsp_speaker(const int16_t *samples, int count, int channels)
{
	uint32_t at, n = (uint32_t)count, used, want, now_loud, up;
	int32_t left = 0, right = 0;
	k_spinlock_key_t key;

	if (!running || count <= 0 || channels < 1 || channels > 2 || (now.gain == 0 && loud == 0)) {
		return;
	}
	key = k_spin_lock(&lock);
	if (sounding && ahead() > FRAMES - NEAR) {
		/* the DMA has passed the end, and check() has not seen it yet */
		sounding = false;
		loud = 0;
		now.gaps++;
	}
	if (!sounding) {
		put = (playing() + LEAD) % FRAMES;
		sounding = true;
	}
	used = ahead() + NEAR + TAIL;
	if (used + n > FRAMES) {
		/* more than real time: the rest has no place */
		n = used < FRAMES ? FRAMES - used : 0;
		now.gaps++;
	}
	at = put;
	want = now.gain * STEPS;
	now_loud = loud;
	up = rise;
	put = (put + n) % FRAMES;
	now.blocks++;
	k_spin_unlock(&lock, key);
	if (n == 0) {
		return;
	}
	for (uint32_t i = 0; i < n; i++) {
		if (now_loud < want) {
			now_loud = MIN(now_loud + up, want);
		} else if (now_loud > want) {
			now_loud -= MIN(FALL, now_loud - want);
		}
		left = samples[i * channels] * (int32_t)now_loud / (int32_t)(256 * STEPS);
		right = channels == 1 ? left :
			samples[i * channels + 1] * (int32_t)now_loud / (int32_t)(256 * STEPS);
		send(at, left, right);
		at = after(at);
	}
	/* The next block goes over it. If there is none, this is the end. */
	for (int32_t i = TAIL - 1; i >= 0; i--) {
		send(at, left * i / (int32_t)TAIL, right * i / (int32_t)TAIL);
		at = after(at);
	}
	key = k_spin_lock(&lock);
	if (sounding) { /* after a gap it starts from nothing again */
		loud = now_loud;
		if (loud == now.gain * STEPS) {
			rise = RISE;
		}
	}
	k_spin_unlock(&lock, key);
}
