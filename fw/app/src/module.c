/* SPDX-License-Identifier: Apache-2.0 */
/*
 * One user module at a time, loaded with LLEXT and run in its own thread.
 *
 * The thread has a lower priority than the service, so a deadline can end it.
 * A CPU fault ends only this thread. Both leave the module dead: it must be
 * loaded again. Nothing stops a module from writing to memory it does not own.
 */
#include <string.h>
#include <zephyr/fatal.h>
#include <zephyr/kernel.h>
#include <zephyr/llext/buf_loader.h>
#include <zephyr/llext/llext.h>
#include <zephyr/llext/symbol.h>
#include <zephyr/sys/printk.h>
#include <zephyr/arch/hexagon/arch.h>
#include "module.h"
#include "uqd_proto.h"
#include "mod/unoq_dsp.h"

#define PARAM_PREFIX "dsp_param_"

enum job { JOB_SETUP, JOB_PROCESS, JOB_FRAME };

static K_THREAD_STACK_DEFINE(stack, 32768);
static struct k_thread thread;
static K_SEM_DEFINE(go, 0, 1);
static K_SEM_DEFINE(done, 0, 1);

static struct {
	struct llext *ext;
	bool dead;
	bool started; /* thread exists */
	int (*setup)(void);
	int (*process)(const void *in, int in_len, void *out, int out_max);
	int (*frame)(void *out, int out_max, uint32_t ms);
	const struct dsp_param *param[UQD_PARAMS];
	const char *param_name[UQD_PARAMS];
	size_t params;
} mod;

static struct {
	enum job job;
	const void *in;
	size_t in_len;
	void *out;
	size_t out_max;
	int ret;
	uint32_t us;
	volatile bool faulted;
	uint32_t pc;
	uint32_t caller;
	uint32_t addr;
	uint32_t cause;
} run;

static char text[UQD_TEXT];
struct module_stats module_stats;

const char *module_text(void)
{
	return text;
}

uint32_t dsp_micros(void)
{
	/* The 32-bit cycle count wraps every 224 s, long before 32 bits of microseconds. */
	return (uint32_t)k_cyc_to_us_floor64(k_cycle_get_64());
}
EXPORT_SYMBOL(dsp_micros);
EXPORT_SYMBOL(dsp_log);
EXPORT_SYMBOL(dsp_speaker);

static void worker(void *a, void *b, void *c)
{
	while (true) {
		uint32_t t0;

		k_sem_take(&go, K_FOREVER);
		t0 = k_cycle_get_32();
		switch (run.job) {
		case JOB_SETUP:
			run.ret = mod.setup();
			break;
		case JOB_PROCESS:
			run.ret = mod.process(run.in, run.in_len, run.out, run.out_max);
			break;
		case JOB_FRAME:
			run.ret = mod.frame(run.out, run.out_max, k_uptime_get_32());
			break;
		}
		run.us = k_cyc_to_us_floor32(k_cycle_get_32() - t0);
		k_sem_give(&done);
	}
}

/* Returning from here ends only the faulting thread. */
void k_sys_fatal_error_handler(unsigned int reason, const struct arch_esf *esf)
{
	if (k_current_get() == &thread && !k_is_in_isr()) {
		run.cause = reason;
		run.pc = esf ? esf->pc : 0;
		run.caller = esf ? esf->r31_lr : 0;
		run.addr = esf ? esf->event_info[3] : 0;
		run.faulted = true;
		return;
	}
	printk("firmware fault %u in %p\n", reason, k_current_get());
	k_fatal_halt(reason);
}

/* Offset in the code of the module, or -1. */
static int module_offset(uint32_t pc)
{
	uint32_t base = (uint32_t)mod.ext->mem[LLEXT_MEM_TEXT];

	return pc - base < mod.ext->mem_size[LLEXT_MEM_TEXT] ? (int)(pc - base) : -1;
}

static int run_job(enum job job, uint32_t deadline_ms)
{
	int64_t end;

	deadline_ms = CLAMP(deadline_ms, 1U, 60000U);
	end = k_uptime_get() + deadline_ms;
	run.job = job;
	run.faulted = false;
	k_sem_reset(&done);
	k_sem_give(&go);
	while (k_sem_take(&done, K_MSEC(1)) != 0) {
		if (run.faulted) {
			mod.dead = true;
			module_stats.faults++;
			/* Linux finds the line of code from code and caller. */
			snprintk(text, sizeof(text),
				 "crashed: reason=%u address=0x%x code=%d caller=%d pc=0x%x",
				 run.cause, run.addr, module_offset(run.pc),
				 module_offset(run.caller), run.pc);
			return -EFAULT;
		}
		if (k_uptime_get() > end) {
			k_thread_abort(&thread);
			mod.dead = true;
			module_stats.timeouts++;
			snprintk(text, sizeof(text), "stopped: did not return within %u ms",
				 deadline_ms);
			return -ETIMEDOUT;
		}
	}
	if (run.ret < 0) {
		snprintk(text, sizeof(text), "%sreturned %d", job == JOB_SETUP ? "setup " : "",
			 run.ret);
		return -EIO;
	}
	return run.ret;
}

int module_unload(void)
{
	if (mod.ext == NULL) {
		return -ENOENT;
	}
	if (mod.started) {
		k_thread_abort(&thread);
	}
	/* One user and no dependencies, so the count always reaches zero. */
	(void)llext_unload(&mod.ext);
	memset(&mod, 0, sizeof(mod));
	return 0;
}

int module_load(const void *image, size_t len, uint32_t deadline_ms)
{
	struct llext_buf_loader loader = LLEXT_TEMPORARY_BUF_LOADER(image, len);
	struct llext_load_param param = LLEXT_LOAD_PARAM_DEFAULT;
	int ret;

	(void)module_unload();
	text[0] = '\0';
	ret = llext_load(&loader.loader, "user", &mod.ext, &param);
	if (ret < 0) {
		mod.ext = NULL;
		snprintk(text, sizeof(text), "the DSP refused the object (%d)", ret);
		return ret;
	}
	for (size_t i = 0; i < mod.ext->exp_tab.sym_cnt; i++) {
		const struct llext_symbol *s = &mod.ext->exp_tab.syms[i];

		if (strncmp(s->name, PARAM_PREFIX, sizeof(PARAM_PREFIX) - 1) != 0) {
			continue;
		}
		if (mod.params == UQD_PARAMS) {
			(void)module_unload();
			snprintk(text, sizeof(text), "more than %u parameters", UQD_PARAMS);
			return -E2BIG;
		}
		mod.param[mod.params] = s->addr;
		mod.param_name[mod.params++] = s->name + sizeof(PARAM_PREFIX) - 1;
	}
	mod.setup = llext_find_sym(&mod.ext->exp_tab, "setup");
	mod.process = llext_find_sym(&mod.ext->exp_tab, "process");
	mod.frame = llext_find_sym(&mod.ext->exp_tab, "frame");
	if (mod.process == NULL && mod.frame == NULL) {
		(void)module_unload();
		snprintk(text, sizeof(text), "no process or frame function");
		return -ENOEXEC;
	}
	k_sem_reset(&go);
	k_thread_create(&thread, stack, K_THREAD_STACK_SIZEOF(stack), worker, NULL, NULL, NULL,
			K_PRIO_PREEMPT(10), 0, K_NO_WAIT);
	mod.started = true;
	module_stats.loads++;
	if (mod.setup != NULL) {
		ret = run_job(JOB_SETUP, deadline_ms);
		if (ret < 0) {
			(void)module_unload();
			return ret;
		}
	}
	return 0;
}

static int invoke(enum job job, bool present, void *out, size_t out_max, uint32_t deadline_ms,
		  uint32_t *us)
{
	int ret;

	if (mod.ext == NULL || !present) {
		snprintk(text, sizeof(text), "%s", mod.ext ? "the module has no such function"
							    : "no module loaded");
		return mod.ext ? -ENOENT : -ENODEV;
	}
	if (mod.dead) {
		return -EPIPE; /* text still holds the first reason */
	}
	run.out = out;
	run.out_max = out_max;
	text[0] = '\0';
	ret = run_job(job, deadline_ms);
	*us = run.us;
	if (ret > (int)out_max) {
		snprintk(text, sizeof(text), "returned %d bytes, only %zu fit", ret, out_max);
		return -EOVERFLOW;
	}
	return ret;
}

int module_call(const void *in, size_t in_len, void *out, size_t out_max, uint32_t deadline_ms,
		uint32_t *us)
{
	run.in = in;
	run.in_len = in_len;
	return invoke(JOB_PROCESS, mod.process != NULL, out, out_max, deadline_ms, us);
}

int module_frame(void *out, size_t out_max, uint32_t deadline_ms, uint32_t *us)
{
	return invoke(JOB_FRAME, mod.frame != NULL, out, out_max, deadline_ms, us);
}

size_t module_params(void)
{
	return mod.params;
}

bool module_has_frame(void)
{
	return mod.frame != NULL;
}

int module_param(size_t i, const char **name, float *value, float *min, float *max)
{
	if (i >= mod.params) {
		return -ENOENT;
	}
	*name = mod.param_name[i];
	*value = *mod.param[i]->value;
	*min = mod.param[i]->min;
	*max = mod.param[i]->max;
	return 0;
}

int module_param_set(size_t i, float value)
{
	if (i >= mod.params) {
		return -ENOENT;
	}
	/* The comparison is false for NaN. */
	if (!(value >= mod.param[i]->min && value <= mod.param[i]->max)) {
		return -ERANGE;
	}
	*mod.param[i]->value = value;
	return 0;
}
