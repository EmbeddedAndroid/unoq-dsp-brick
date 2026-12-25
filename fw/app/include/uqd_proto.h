/* SPDX-License-Identifier: Apache-2.0 */
/*
 * Shared memory between the Linux service and the resident DSP firmware.
 *
 * One item in the APPS to ADSP partition of SMEM. Both sides map it as device
 * memory, so every access is an aligned 32-bit word (or an aligned byte).
 * Linux writes cmd, param and the first half of data. The DSP writes the rest.
 */
#ifndef UQD_PROTO_H_
#define UQD_PROTO_H_

#include <stdint.h>

#define UQD_MAGIC 0x31445155U /* "UQD1" */
#define UQD_ABI 1U
#define UQD_SMEM_ITEM 511U
#define UQD_PARAMS 16U
#define UQD_TEXT 128U
#define UQD_LOG 1024U

enum uqd_op {
	UQD_OP_PING = 1,   /* val = arg */
	UQD_OP_WRITE,      /* arg0 image offset, arg1 length: copy data to the image buffer */
	UQD_OP_LOAD,       /* arg0 image length, arg1 CRC32, arg2 init deadline in ms */
	UQD_OP_UNLOAD,
	UQD_OP_CALL,       /* arg0 input length, arg1 deadline in ms; val0 output length, val1 us */
	UQD_OP_START,      /* arg0 period in us, arg1 output size: run frame() until STOP */
	UQD_OP_STOP,
	UQD_OP_CLOCK,      /* arg0 kHz or 0 to read; val0 measured kHz */
	UQD_OP_INFO,       /* val0 loads, val1 faults, val2 timeouts, val3 params, val4 stream
			    * period in us or 0; text: why the module last failed */
	UQD_OP_PARAM,      /* arg0 index; val0 value, val1 min, val2 max (float bits), text name */
	UQD_OP_SPEAKER,    /* arg0 loudness of the display sound, 0 to 256, or -1 to only ask; val0
			    * loudness, val1 blocks, val2 gaps, val3 samples ahead, val4 place */
	UQD_OP_FEED,       /* as CALL, also while frame() runs: process() comes between two frames. The
			    * output has room for 16 bytes and is in val2 to val5 */
};

struct uqd_cmd {
	uint32_t seq;
	uint32_t op;
	uint32_t arg[6];
};

struct uqd_rsp {
	uint32_t seq;
	int32_t status; /* 0 or a negative errno, -ENODEV: the module is gone */
	uint32_t val[6];
	char text[UQD_TEXT];
};

struct uqd_frame {
	uint32_t seq; /* odd while the DSP writes the frame */
	uint32_t len;
	uint32_t us;     /* time spent in frame() */
	uint32_t missed; /* periods that ran late */
	int32_t status;  /* negative errno once the module failed and the stream ended, as in rsp */
};

struct uqd_shm {
	uint32_t magic;
	uint32_t abi;
	uint32_t size; /* bytes in data */
	uint32_t alive; /* uptime in ms */
	char build[64];
	uint32_t pad0[12];
	struct uqd_cmd cmd; /* 128 */
	uint32_t pad1[24];
	struct uqd_rsp rsp; /* 256 */
	uint32_t pad2[24];
	uint32_t param[UQD_PARAMS]; /* 512, 32-bit float or int, live */
	struct uqd_frame frame; /* 576 */
	uint32_t log_head; /* 596, bytes ever written to log */
	uint32_t pad3[106];
	uint8_t log[UQD_LOG]; /* 1024 */
	uint32_t data[]; /* 2048: first half to the DSP, second half to Linux */
};

#endif
