/* SPDX-License-Identifier: Apache-2.0 */
/* What the DSP firmware offers from string.h */
#ifndef STRING_H_
#define STRING_H_

#include <stddef.h>

void *memcpy(void *to, const void *from, size_t n);
void *memmove(void *to, const void *from, size_t n);
void *memset(void *to, int byte, size_t n);

#endif
