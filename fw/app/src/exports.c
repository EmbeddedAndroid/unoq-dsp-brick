/* SPDX-License-Identifier: Apache-2.0 */
/*
 * What a module may call: string.h and math.h in include/mod, and the helpers
 * clang calls for operations the core has no instruction for.
 */
#include <math.h>
#include <string.h>
#include <zephyr/llext/symbol.h>

/* memcpy, memmove, memset and the rest of string.h come with CONFIG_LLEXT_EXPORT_SYMBOL_GROUP_LIBC. */

EXPORT_SYMBOL(sinf);
EXPORT_SYMBOL(cosf);
EXPORT_SYMBOL(tanf);
EXPORT_SYMBOL(asinf);
EXPORT_SYMBOL(acosf);
EXPORT_SYMBOL(atanf);
EXPORT_SYMBOL(atan2f);
EXPORT_SYMBOL(sqrtf);
EXPORT_SYMBOL(hypotf);
EXPORT_SYMBOL(powf);
EXPORT_SYMBOL(expf);
EXPORT_SYMBOL(logf);
EXPORT_SYMBOL(log2f);
EXPORT_SYMBOL(log10f);
EXPORT_SYMBOL(floorf);
EXPORT_SYMBOL(ceilf);
EXPORT_SYMBOL(roundf);
EXPORT_SYMBOL(fmodf);

#define HELPER(name)                                                           \
	extern void name(void);                                                \
	EXPORT_SYMBOL(name)

HELPER(__hexagon_divsf3);
HELPER(__hexagon_divsi3);
HELPER(__hexagon_udivsi3);
HELPER(__hexagon_modsi3);
HELPER(__hexagon_umodsi3);
HELPER(__hexagon_divdi3);
HELPER(__hexagon_udivdi3);
HELPER(__hexagon_moddi3);
HELPER(__hexagon_umoddi3);
HELPER(__hexagon_adddf3);
HELPER(__hexagon_subdf3);
HELPER(__hexagon_muldf3);
HELPER(__hexagon_divdf3);
HELPER(__hexagon_memcpy_likely_aligned_min32bytes_mult8bytes);
