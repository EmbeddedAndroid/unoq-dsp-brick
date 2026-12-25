// SPDX-License-Identifier: Apache-2.0
/*
 * Runs the code of the user on Linux, with the calls and the pace it has on
 * the DSP. on_linux.py starts it and talks to it through struct shared.
 *
 * linux SHARED_FD OBJECT_FD
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#define PARAMS 16
#define HALF 32752
#define LOG 4096
#define NAME 128

/* The same in on_linux.py */
struct shared {
	int32_t status; /* 0: starts, 1: runs, below: the code said no */
	uint32_t seq;   /* of the frame, odd while it is written */
	uint32_t length, us, missed;
	uint32_t period, size; /* wanted, period 0 is a stop */
	uint32_t call;         /* length of the input + 1, 0 when it is done */
	int32_t result;
	uint32_t call_us;
	uint32_t logged;
	uint32_t frames; /* there is a frame() */
	uint32_t params;
	struct {
		char name[NAME];
		float set, start, min, max;
	} param[PARAMS];
	char log[LOG];
	uint8_t frame[HALF + 16], in[HALF + 16], out[HALF + 16];
};

struct dsp_param {
	volatile float *value;
	float min, max;
};

static struct shared *shared;
static const struct dsp_param *params[PARAMS];

static uint64_t now(clockid_t clock)
{
	struct timespec t;

	clock_gettime(clock, &t);
	return t.tv_sec * 1000000000ull + t.tv_nsec;
}

__attribute__((visibility("default"))) uint32_t dsp_micros(void)
{
	return now(CLOCK_MONOTONIC) / 1000;
}

/* The display hears only the DSP */
__attribute__((visibility("default"))) void dsp_speaker(const int16_t *samples, int count, int channels)
{
}

__attribute__((visibility("default"))) void dsp_log(const char *text)
{
	uint32_t at = shared->logged;

	for (int i = 0; i < 120 && text[i]; i++)
		shared->log[at++ % LOG] = text[i];
	shared->log[at++ % LOG] = '\n';
	__atomic_store_n(&shared->logged, at, __ATOMIC_RELEASE);
}

static void wait_until(uint64_t ns)
{
	struct timespec t = { ns / 1000000000, ns % 1000000000 };

	clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &t, NULL);
}

#define ALLOW(name)                                                            \
	BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_##name, 0, 1),                 \
		BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW)
/* openat() only to read what is there */
#define ALLOW_READING                                                          \
	BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_openat, 0, 4),                 \
		BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, args[2])), \
		BPF_JUMP(BPF_JMP | BPF_JSET | BPF_K, O_ACCMODE | O_CREAT | O_TRUNC, 0, 1), \
		BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS),           \
		BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW)
#define FILTER(...)                                                            \
	(struct sock_filter[]){                                                \
		BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr)), \
		ALLOW(clock_nanosleep), ALLOW(clock_gettime), ALLOW(exit_group), \
		ALLOW(rt_sigreturn), __VA_ARGS__                               \
		BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS) }
#define LOCK(...) lock(FILTER(__VA_ARGS__), sizeof(FILTER(__VA_ARGS__)) / sizeof(struct sock_filter))

static void lock(struct sock_filter *filter, unsigned short length)
{
	struct sock_fprog program = { length, filter };

	if (prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &program))
		_exit(3);
}

int main(int argc, char **argv)
{
	int (*setup)(void), (*process)(const void *, int, void *, int);
	int (*frame)(void *, int, uint32_t);
	uint64_t due = 0, period = 0;
	char path[40];
	void *code;

	if (argc != 3 || prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) || prctl(PR_SET_PDEATHSIG, 9))
		return 3;
	shared = mmap(NULL, sizeof(*shared), PROT_READ | PROT_WRITE, MAP_SHARED, atoi(argv[1]), 0);
	if (shared == MAP_FAILED)
		return 3;
	snprintf(path, sizeof(path), "/proc/self/fd/%s", argv[2]);
	/* The code may run while it is loaded (constructors): no connection and no other process, only what dlopen() needs */
	LOCK(ALLOW_READING, ALLOW(read), ALLOW(lseek), ALLOW(fstat), ALLOW(newfstatat), ALLOW(close), ALLOW(mmap), ALLOW(munmap),
	     ALLOW(mprotect), ALLOW(brk), ALLOW(futex), ALLOW(getrandom), ALLOW(prctl),);
	code = dlopen(path, RTLD_NOW);
	if (!code) {
		shared->status = -ENODATA; /* like the loader on the DSP */
		return 0;
	}
	setup = dlsym(code, "setup");
	process = dlsym(code, "process");
	frame = dlsym(code, "frame");
	shared->frames = !!frame;
	for (uint32_t i = 0; i < shared->params; i++) {
		params[i] = dlsym(code, shared->param[i].name);
		if (!params[i])
			return 3;
		shared->param[i].set = shared->param[i].start = *params[i]->value;
		shared->param[i].min = params[i]->min;
		shared->param[i].max = params[i]->max;
	}
	/* From here on it can compute and sleep */
	LOCK();
	int answer = setup ? setup() : 0;
	__atomic_store_n(&shared->status, answer < 0 ? answer : 1, __ATOMIC_RELEASE);
	if (answer < 0)
		return 0;

	for (;;) {
		uint32_t call = __atomic_load_n(&shared->call, __ATOMIC_ACQUIRE);
		uint32_t want = __atomic_load_n(&shared->period, __ATOMIC_ACQUIRE);

		for (uint32_t i = 0; i < shared->params; i++)
			*params[i]->value = shared->param[i].set;
		if (call) {
			uint64_t start = now(CLOCK_THREAD_CPUTIME_ID);

			shared->result = process ? process(shared->in, call - 1, shared->out, HALF) : -ENOENT;
			shared->call_us = (now(CLOCK_THREAD_CPUTIME_ID) - start) / 1000;
			__atomic_store_n(&shared->call, 0, __ATOMIC_RELEASE);
		}
		if (want * 1000ull != period) {
			period = want * 1000ull;
			due = now(CLOCK_MONOTONIC);
		}
		if (!period || !frame) {
			wait_until(now(CLOCK_MONOTONIC) + 1000000);
			continue;
		}
		due += period;
		wait_until(due);
		uint64_t at = now(CLOCK_MONOTONIC);
		if (at > due + period) { /* Linux came too late for whole frames */
			shared->missed += (at - due) / period;
			due += (at - due) / period * period;
		}
		if (!shared->period)
			continue; /* it was stopped while this slept */
		uint64_t start = now(CLOCK_THREAD_CPUTIME_ID);
		uint32_t seq = shared->seq;

		__atomic_store_n(&shared->seq, seq + 1, __ATOMIC_SEQ_CST);
		int length = frame(shared->frame, shared->size, at / 1000000);
		if (length < 0) {
			shared->status = length;
			return 0;
		}
		shared->length = length;
		shared->us = (now(CLOCK_THREAD_CPUTIME_ID) - start) / 1000;
		__atomic_store_n(&shared->seq, seq + 2, __ATOMIC_SEQ_CST);
	}
}
