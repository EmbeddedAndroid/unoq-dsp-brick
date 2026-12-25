/* SPDX-License-Identifier: Apache-2.0 */
#include <unoq_dsp.h>
int rec(volatile int n) { volatile char b[512]; b[0] = n; return rec(n + 1) + b[0]; }
int process(const void *in, int in_len, void *out, int out_max) { return rec(0); }
