/*
 * QDSP6 core clock on the QRB2210 ADSP: the Q6 core runs from the 19.2 MHz
 * XO at reset and nothing else raises it, so the guest programs the
 * QDSP6SS Spark PLL and switches the core RCG to it.
 *
 * SPDX-License-Identifier: Apache-2.0
 */
#ifndef Q6CLK_H_
#define Q6CLK_H_

#include <stdint.h>

/*
 * Run the core at 403200 or 595200 kHz from the PLL, or at 19200 from XO.
 * 0 or a negative errno: -EINVAL changes nothing; -EBUSY means an RCG
 * update did not complete, so the core may still run from the PLL, which
 * is left on; after any other error the core is on XO with the PLL off.
 */
int q6clk_set_khz(uint32_t khz);

/* Core cycles (UPCYCLE) per ms of the 19.2 MHz timer over ms milliseconds. */
uint32_t q6clk_measure_khz(uint32_t ms);

#endif
