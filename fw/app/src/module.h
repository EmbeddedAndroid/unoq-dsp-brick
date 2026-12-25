/* SPDX-License-Identifier: Apache-2.0 */
#ifndef MODULE_H_
#define MODULE_H_

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

struct module_stats {
	uint32_t loads;
	uint32_t faults;
	uint32_t timeouts;
};
extern struct module_stats module_stats;

/* Every function returns 0 or a negative errno and leaves a reason in module_text(). */
int module_load(const void *image, size_t len, uint32_t deadline_ms);
int module_unload(void);
/* Returns the output length. in and out must be RAM, not shared memory. */
int module_call(const void *in, size_t in_len, void *out, size_t out_max, uint32_t deadline_ms,
		uint32_t *us);
int module_frame(void *out, size_t out_max, uint32_t deadline_ms, uint32_t *us);
/* Number of parameters. name and limits of parameter i. */
size_t module_params(void);
bool module_has_frame(void);
int module_param(size_t i, const char **name, float *value, float *min, float *max);
int module_param_set(size_t i, float value);
const char *module_text(void);

#endif
