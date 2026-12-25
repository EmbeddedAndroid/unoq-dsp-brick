/*
 * SPDX-FileCopyrightText: Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
 * SPDX-License-Identifier: Apache-2.0
 */
#ifndef QRB2210_RAMLOG_H_
#define QRB2210_RAMLOG_H_

#include <stddef.h>
#include <stdint.h>

#define QRB2210_LOG_MAGIC 0x32305155U

struct qrb2210_channel {
	uint32_t magic;
	uint32_t length;
	char guest[64];
	char text[952];
	uint32_t ring[768];
};

/** Publish the guest ID and install the console hooks. */
void qrb2210_log_init(volatile struct qrb2210_channel *channel);

#endif
