/* SPDX-License-Identifier: Apache-2.0 */
#include <unoq_dsp.h>
int missing(int x);
int process(const void *in, int in_len, void *out, int out_max) { return missing(1); }
