/*
 * QDSP6 core clock: bring up the QDSP6SS Spark PLL and move the core RCG
 * onto it. Linux has most of this in public: the block at 0x0a400000
 * (sm6115.dtsi, the same LPASS), SLEEP_CBCR (qcom_q6v5_adsp.c), the PLL
 * layout (CLK_ALPHA_PLL_TYPE_DEFAULT) and the config, test and VCO values
 * (gcc-qcm2290.c, dispcc-qcm2290.c). The offsets of the PLL and the RCG,
 * the calibration L and the sequence follow Qualcomm's own ADSP image for
 * this chip. 403.2 MHz is 806.4 MHz divided by two.
 *
 * The stock image also completes the LPASS AON boot handshake and sets
 * up SSC bus clocks; the PLL locks without either (the AON register
 * bus-faults when this guest reads it).
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <errno.h>
#include <stdbool.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>
#include <zephyr/sys/util.h>
#include "q6clk.h"

#define PUB			0x0a400000U
#define CORE_CMD_RCGR		0x028U
#define CORE_CFG_RCGR		0x02cU
#define SLEEP_CBCR		0x03cU
#define PLL_MODE		0x200U
#define PLL_L_VAL		0x204U
#define PLL_ALPHA_VAL		0x208U
#define PLL_ALPHA_VAL_U		0x20cU
#define PLL_USER_CTL		0x210U
#define PLL_USER_CTL_U		0x214U
#define PLL_CONFIG_CTL		0x218U
#define PLL_TEST_CTL		0x21cU
#define PLL_TEST_CTL_U		0x220U

#define MODE_LOCK_DET		BIT(31)
#define MODE_RESET_N		BIT(2)
#define MODE_BYPASSNL		BIT(1)
#define MODE_OUTCTRL		BIT(0)

#define USER_VCO_SEL(x)		((uint32_t)(x) << 20)
#define USER_POST_DIV(x)	((uint32_t)(x) << 8)
/* main and bit 2, as the stock image has them */
#define USER_OUTPUTS		0x5U
#define USER_U_CAL_L(x)		((uint32_t)(x) << 16)
#define USER_U_LOCK_DET		BIT(2)

#define PLL_CONFIG_VAL		0x4001055bU
#define PLL_TEST_U_VAL		0x1U
#define PLL_VCO_SEL		2U
#define PLL_CAL_L		0x2aU

#define CMD_UPDATE		BIT(0)
#define CFG_SRC_PLL		(1U << 8)
#define CFG_SRC_SEL_MASK	(7U << 8)
#define CFG_SRC_DIV1		1U
#define CFG_MASK		0x71fU

#define XO_KHZ			19200U
/*
 * UPDATE clears before the core mux has finished leaving the PLL. With
 * the PLL turned off right after it, every second switch back to the PLL
 * hung; 100 us later, three in eight did; 10 ms later, none of 35.
 */
#define MUX_DRAIN_US		10000U
/*
 * 100 ms of the 19.2 MHz timer: lock takes 3.5 to 14 ms here (the stock
 * driver allows 200 us), and a switch back to XO was seen to finish
 * after 10 ms.
 */
#define POLL_TIMEOUT_CYC	1920000U

/* Faster ones need a vote for LPI_CX, which sits at 680 mV without one. */
static const struct {
	uint32_t khz;
	uint8_t l;
	uint8_t post_div;
} plls[] = {
	{ 403200, 0x2a, 1 },
	{ 595200, 0x1f, 0 },
};

/* the sleep clock was enabled since this DSP boot */
static bool sleep_on;

static inline uint32_t rd_abs(uint32_t a)
{
	return *(volatile uint32_t *)a;
}

static inline void wr_abs(uint32_t a, uint32_t v)
{
	*(volatile uint32_t *)a = v;
	__asm__ volatile("syncht" ::: "memory");
}

static inline uint32_t rd(uint32_t off)
{
	return rd_abs(PUB + off);
}

static inline void wr(uint32_t off, uint32_t v)
{
	wr_abs(PUB + off, v);
}

/* poll until (reg & mask) == want, at most POLL_TIMEOUT_CYC; elapsed cycles or -ETIMEDOUT */
static int poll(uint32_t a, uint32_t mask, uint32_t want)
{
	uint32_t t0 = k_cycle_get_32(), dt;

	do {
		dt = k_cycle_get_32() - t0;
		if ((rd_abs(a) & mask) == want) {
			return (int)dt;
		}
	} while (dt < POLL_TIMEOUT_CYC);
	return -ETIMEDOUT;
}

static int rcg_switch(uint32_t val)
{
	wr(CORE_CFG_RCGR, (rd(CORE_CFG_RCGR) & ~CFG_MASK) | val);
	wr(CORE_CMD_RCGR, rd(CORE_CMD_RCGR) | CMD_UPDATE);
	return poll(PUB + CORE_CMD_RCGR, CMD_UPDATE, 0) < 0 ? -ETIMEDOUT : 0;
}

/*
 * Back to XO and the PLL off, after the core mux has drained. On XO
 * already (as after reset) the RCG is left alone: an update there never
 * completes.
 */
static int to_xo(void)
{
	if (rd(CORE_CFG_RCGR) & CFG_SRC_SEL_MASK) {
		if (rcg_switch(0) < 0) {
			return -EBUSY;
		}
		k_busy_wait(MUX_DRAIN_US);
	}
	wr(PLL_MODE, 0);
	return 0;
}

int q6clk_set_khz(uint32_t khz)
{
	size_t n;
	int ret;

	for (n = 0; n < ARRAY_SIZE(plls) && plls[n].khz != khz; n++) {
	}
	if (khz != XO_KHZ && n == ARRAY_SIZE(plls)) {
		return -EINVAL;
	}

	/* an update that timed out earlier may still move the core mux */
	if (rd(CORE_CMD_RCGR) & CMD_UPDATE) {
		return -EBUSY;
	}
	/* the PLL L and dividers only change while it is off */
	ret = to_xo();
	if (ret < 0 || khz == XO_KHZ) {
		return ret;
	}
	if (!sleep_on) {
		wr(SLEEP_CBCR, 1);
		sleep_on = true;
	}
	wr(PLL_CONFIG_CTL, PLL_CONFIG_VAL);
	wr(PLL_TEST_CTL, 0);
	wr(PLL_TEST_CTL_U, PLL_TEST_U_VAL);
	wr(PLL_L_VAL, plls[n].l);
	wr(PLL_ALPHA_VAL, 0);
	wr(PLL_ALPHA_VAL_U, 0);
	wr(PLL_USER_CTL, USER_OUTPUTS | USER_VCO_SEL(PLL_VCO_SEL) | USER_POST_DIV(plls[n].post_div));
	wr(PLL_USER_CTL_U, USER_U_CAL_L(PLL_CAL_L) | USER_U_LOCK_DET);
	wr(PLL_MODE, MODE_BYPASSNL);
	k_busy_wait(5);
	wr(PLL_MODE, MODE_BYPASSNL | MODE_RESET_N);
	k_busy_wait(50);
	ret = poll(PUB + PLL_MODE, MODE_LOCK_DET, MODE_LOCK_DET);
	if (ret < 0) {
		wr(PLL_MODE, 0);
		return -EIO;
	}
	wr(PLL_MODE, MODE_BYPASSNL | MODE_RESET_N | MODE_OUTCTRL);
	ret = rcg_switch(CFG_SRC_PLL | CFG_SRC_DIV1);
	if (ret < 0) {
		printk("q6clk: rcg update timeout: cmd %08x cfg %08x mode %08x\n",
		       rd(CORE_CMD_RCGR), rd(CORE_CFG_RCGR), rd(PLL_MODE));
		/*
		 * Should the switch to the PLL complete late and the one back
		 * to XO not, the core may run from the PLL: leave it on.
		 */
		if (to_xo() < 0) {
			return -EBUSY;
		}
	}
	return ret;
}

uint32_t q6clk_measure_khz(uint32_t ms)
{
	uint64_t p0, p1, t0, t1;
	unsigned int key = irq_lock();

	__asm__ volatile("%0 = upcycle" : "=r"(p0));
	t0 = k_cycle_get_64();
	k_busy_wait(ms * 1000U);
	__asm__ volatile("%0 = upcycle" : "=r"(p1));
	t1 = k_cycle_get_64();
	irq_unlock(key);
	if (t1 == t0) {
		return 0;
	}
	return (uint32_t)((p1 - p0) * (sys_clock_hw_cycles_per_sec() / 1000U) / (t1 - t0));
}
