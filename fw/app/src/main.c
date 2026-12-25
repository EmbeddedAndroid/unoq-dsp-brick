/* SPDX-License-Identifier: Apache-2.0 */
/*
 * Resident firmware: polls one command word in shared memory and serves it.
 *
 * Every length and offset from Linux is copied once and checked before use.
 */
#include <string.h>
#include <zephyr/device.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/barrier.h>
#include <zephyr/sys/crc.h>
#include <zephyr/sys/printk.h>
#include <qcom_smem.h>
#include "module.h"
#include "q6clk.h"
#include "speaker.h"
#include "uqd_proto.h"
#include "mod/unoq_dsp.h"

#define IMAGE_MAX KB(256)
#define BLOCK_MAX KB(32)
#define IDLE_POLL_US 1000
#define BUSY_POLL_US 100
/* Poll fast for this long after a command. */
#define BUSY_MS 200
#define BOOT_KHZ 403200

BUILD_ASSERT(offsetof(struct uqd_shm, cmd) == 128);
BUILD_ASSERT(offsetof(struct uqd_shm, rsp) == 256);
BUILD_ASSERT(offsetof(struct uqd_shm, param) == 512);
BUILD_ASSERT(offsetof(struct uqd_shm, log) == 1024);
BUILD_ASSERT(offsetof(struct uqd_shm, data) == 2048);

static volatile struct uqd_shm *shm;
static uint32_t half; /* bytes in each direction, a multiple of 16 */
static uint32_t image[IMAGE_MAX / 4] __aligned(8);
static uint32_t in[BLOCK_MAX / 4] __aligned(8);
static uint32_t out[BLOCK_MAX / 4] __aligned(8);

static struct {
	uint32_t period_us;
	uint32_t out_max;
	int64_t next_us;
} stream;

static uint32_t param_seen[UQD_PARAMS];

/* Shared memory is device memory: word accesses only. */
static void from_shm(uint32_t *dst, const volatile uint32_t *src, size_t bytes)
{
	for (size_t i = 0; i < DIV_ROUND_UP(bytes, 4); i++) {
		dst[i] = src[i];
	}
}

static void to_shm(volatile uint32_t *dst, const uint32_t *src, size_t bytes)
{
	for (size_t i = 0; i < DIV_ROUND_UP(bytes, 4); i++) {
		dst[i] = src[i];
	}
}

void dsp_log(const char *line)
{
	uint32_t head = shm->log_head;

	for (size_t i = 0; i < 120 && line[i] != '\0'; i++) {
		shm->log[head++ % UQD_LOG] = line[i];
	}
	shm->log[head++ % UQD_LOG] = '\n';
	barrier_dsync_fence_full();
	shm->log_head = head;
}

static uint32_t float_bits(float f)
{
	uint32_t u;

	memcpy(&u, &f, sizeof(u));
	return u;
}

static void apply_params(void)
{
	for (size_t i = 0; i < module_params(); i++) {
		uint32_t raw = shm->param[i];
		float value;

		if (raw == param_seen[i]) {
			continue;
		}
		param_seen[i] = raw;
		memcpy(&value, &raw, sizeof(value));
		(void)module_param_set(i, value);
	}
}

static int64_t uptime_us(void)
{
	return k_ticks_to_us_floor64(k_uptime_ticks());
}

static int load(const uint32_t *arg, const char **text)
{
	uint32_t len = arg[0];
	int ret;

	if (len == 0 || len > IMAGE_MAX) {
		return -EFBIG;
	}
	if (crc32_ieee((const uint8_t *)image, len) != arg[1]) {
		return -EBADMSG;
	}
	ret = module_load(image, len, arg[2]);
	*text = module_text();
	for (size_t i = 0; ret == 0 && i < module_params(); i++) {
		const char *name;
		float value, min, max;

		(void)module_param(i, &name, &value, &min, &max);
		param_seen[i] = float_bits(value);
		shm->param[i] = param_seen[i];
	}
	return ret;
}

static int serve(uint32_t op, const uint32_t *arg, uint32_t *val, const char **text)
{
	int ret;

	switch (op) {
	case UQD_OP_PING:
		memcpy(val, arg, 6 * sizeof(*val));
		return 0;
	case UQD_OP_WRITE:
		if (arg[1] > half || arg[0] > IMAGE_MAX || arg[1] > IMAGE_MAX - arg[0] ||
		    arg[0] % 4 != 0) {
			return -EINVAL;
		}
		from_shm(&image[arg[0] / 4], shm->data, arg[1]);
		return 0;
	case UQD_OP_LOAD:
		stream.period_us = 0;
		shm->frame.status = 0;
		ret = load(arg, text);
		val[0] = module_params();
		return ret;
	case UQD_OP_UNLOAD:
		stream.period_us = 0;
		return module_unload();
	case UQD_OP_CALL:
		if (arg[0] > MIN(half, sizeof(in))) {
			return -EINVAL;
		}
		if (stream.period_us != 0) {
			/* Both would write to the same half of the shared data. */
			*text = "stop the stream first";
			return -EBUSY;
		}
		from_shm(in, shm->data, arg[0]);
		ret = module_call(in, arg[0], out, MIN(half, sizeof(out)), arg[1], &val[1]);
		*text = module_text();
		if (ret < 0) {
			return ret;
		}
		to_shm(shm->data + half / 4, out, ret);
		val[0] = ret;
		return 0;
	case UQD_OP_FEED: {
		uint32_t small[4] __aligned(8) = {0};

		if (arg[0] > MIN(half, sizeof(in))) {
			return -EINVAL;
		}
		from_shm(in, shm->data, arg[0]);
		ret = module_call(in, arg[0], small, sizeof(small), arg[1], &val[1]);
		*text = module_text();
		if (ret < 0) {
			if (stream.period_us != 0) {
				/* whoever waits for a frame hears of it too */
				shm->frame.status = ret;
			}
			stream.period_us = 0;
			return ret;
		}
		memcpy(&val[2], small, sizeof(small));
		val[0] = ret;
		return 0;
	}
	case UQD_OP_START:
		if (arg[0] < 1000 || arg[0] > 10000000 || arg[1] > MIN(half, sizeof(out))) {
			*text = "frames need a period of 1 ms to 10 s and at most 32 KB";
			return -EINVAL;
		}
		if (!module_has_frame()) {
			*text = "the module has no frame function";
			return -ENOENT;
		}
		shm->frame.seq = 0;
		shm->frame.missed = 0;
		shm->frame.status = 0;
		stream.out_max = arg[1];
		stream.next_us = uptime_us();
		stream.period_us = arg[0];
		return 0;
	case UQD_OP_STOP:
		stream.period_us = 0;
		return 0;
	case UQD_OP_CLOCK:
		ret = arg[0] ? q6clk_set_khz(arg[0]) : 0;
		val[0] = q6clk_measure_khz(20);
		return ret;
	case UQD_OP_INFO:
		val[0] = module_stats.loads;
		val[1] = module_stats.faults;
		val[2] = module_stats.timeouts;
		val[3] = module_params();
		val[4] = stream.period_us;
		*text = module_text();
		return 0;
	case UQD_OP_PARAM: {
		float value, min, max;

		ret = module_param(arg[0], text, &value, &min, &max);
		if (ret == 0) {
			val[0] = float_bits(value);
			val[1] = float_bits(min);
			val[2] = float_bits(max);
		}
		return ret;
	}
	case UQD_OP_SPEAKER: {
		struct speaker_state s;

		ret = arg[0] == UINT32_MAX ? 0 : speaker_gain(arg[0]);
		speaker_get(&s);
		val[0] = s.gain;
		val[1] = s.blocks;
		val[2] = s.gaps;
		val[3] = s.ahead;
		val[4] = s.played;
		return ret;
	}
	default:
		return -ENOTSUP;
	}
}

static void next_frame(void)
{
	int64_t late = uptime_us() - stream.next_us;
	uint32_t us = 0;
	int ret;

	if (late < 0) {
		return;
	}
	if (late >= stream.period_us) {
		shm->frame.missed += late / stream.period_us;
		stream.next_us += late;
	}
	stream.next_us += stream.period_us;
	ret = module_frame(out, stream.out_max, 1000, &us);
	if (ret < 0) {
		/* Linux reads the reason with UQD_OP_INFO. */
		stream.period_us = 0;
		shm->frame.status = ret;
		return;
	}
	shm->frame.seq++;
	barrier_dsync_fence_full();
	to_shm(shm->data + half / 4, out, ret);
	shm->frame.len = ret;
	shm->frame.us = us;
	barrier_dsync_fence_full();
	shm->frame.seq++;
}

static int attach(void)
{
	const struct device *smem = DEVICE_DT_GET(DT_NODELABEL(smem));
	static const char build[] = CONFIG_QRB2210_ADSP_BUILD_ID;
	volatile void *data;
	size_t size;
	int ret = -ENOMEM;

	/* An item stays until Linux reboots, so a restarted DSP finds its old one. */
	if (qcom_smem_get(smem, 2, 0, UQD_SMEM_ITEM, &data, &size) != 0) {
		for (size = KB(66); ret == -ENOMEM && size >= KB(4); size -= KB(2)) {
			ret = qcom_smem_alloc(smem, 2, 0, UQD_SMEM_ITEM, size, &data);
			if (ret == 0) {
				break;
			}
		}
		if (ret != 0) {
			return ret;
		}
	}
	/* SMEM aligns items to 8 bytes only. Linux applies the same rounding. */
	shm = (volatile void *)ROUND_UP((uintptr_t)data, 64);
	size -= (uintptr_t)shm - (uintptr_t)data;
	if (size < KB(4)) {
		return -ENOMEM;
	}
	shm->magic = 0;
	barrier_dsync_fence_full();
	half = ROUND_DOWN((size - sizeof(struct uqd_shm)) / 2, 16);
	shm->abi = UQD_ABI;
	shm->size = 2 * half;
	shm->log_head = 0;
	shm->frame.seq = 0;
	shm->frame.missed = 0;
	/* Whoever still waits for the DSP that ran before has lost its module. */
	shm->frame.status = -ENODEV;
	shm->rsp.status = -ENODEV;
	shm->rsp.text[0] = '\0';
	barrier_dsync_fence_full();
	shm->rsp.seq = shm->cmd.seq;
	for (size_t i = 0; i < MIN(sizeof(build), sizeof(shm->build)); i++) {
		shm->build[i] = build[i];
	}
	barrier_dsync_fence_full();
	shm->magic = UQD_MAGIC;
	return 0;
}

int main(void)
{
	int64_t busy = 0;
	int ret = attach();

	if (ret != 0) {
		printk("no shared memory: %d\n", ret);
		return ret;
	}
	/* The DSP leaves reset on the 19.2 MHz crystal. Without the PLL it still works, 21 times slower. */
	ret = q6clk_set_khz(BOOT_KHZ);
	printk("uqd ready: %u bytes, core %u kHz (%d)\n", shm->size, q6clk_measure_khz(20), ret);

	while (true) {
		uint32_t seq = shm->cmd.seq;

		shm->alive = k_uptime_get_32();
		if (seq != shm->rsp.seq) {
			uint32_t arg[6], val[6] = {0};
			const char *text = "";
			uint32_t op;
			int ret;

			barrier_dmem_fence_full();
			op = shm->cmd.op;
			from_shm(arg, shm->cmd.arg, sizeof(arg));
			/* What Linux set before this command counts for it. */
			apply_params();
			ret = serve(op, arg, val, &text);
			shm->rsp.status = ret;
			to_shm(shm->rsp.val, val, sizeof(val));
			for (size_t i = 0; i < UQD_TEXT; i++) {
				shm->rsp.text[i] = text[i];
				if (text[i] == '\0') {
					break;
				}
			}
			barrier_dsync_fence_full();
			shm->rsp.seq = seq;
			busy = k_uptime_get() + BUSY_MS;
			/* Command after command must not keep a frame waiting. */
			if (stream.period_us != 0) {
				next_frame();
			}
			continue;
		}
		apply_params();
		if (stream.period_us != 0) {
			next_frame();
			k_usleep(BUSY_POLL_US);
		} else {
			k_usleep(k_uptime_get() < busy ? BUSY_POLL_US : IDLE_POLL_US);
		}
	}
}
