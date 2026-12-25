/* SPDX-License-Identifier: Apache-2.0 */
/* One parameter more than there is room for. */
#include <unoq_dsp.h>
#define P(n) DSP_PARAM(p##n, 0.0f, 0.0f, 1.0f)
P(1); P(2); P(3); P(4); P(5); P(6); P(7); P(8); P(9); P(10); P(11); P(12); P(13); P(14); P(15); P(16); P(17);
int process(const void *in, int in_len, void *out, int out_max) { return 0; }
