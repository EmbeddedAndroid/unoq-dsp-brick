/* SPDX-License-Identifier: Apache-2.0 */
/* The only function of a C library that the H2 kernel needs. */
#include <stddef.h>

void *memset(void *s, int c, size_t n)
{
	for (char *p = s; n > 0; n--) {
		*p++ = c;
	}
	return s;
}
