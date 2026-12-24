// SPDX-License-Identifier: GPL-2.0-only
/*
 * Samsung sensor hub, second protocol: taking its messages apart.
 *
 * Everything here comes from another processor: no length is believed.
 * Layouts: Samsung's drivers/sensorhub/stm_v2/ssp_data.c, parse_dataframe().
 */
#include <linux/kernel.h>
#include <linux/minmax.h>
#include <linux/string.h>
#include <linux/unaligned.h>

#include "ssp2.h"

/* the time between two samples of a batch; more than this is nonsense */
#define SSP2_DELTA_MAX_US	(10 * USEC_PER_SEC)

void ssp2_put_header(u8 *buf, u8 cmd, u8 type, u8 sub, u16 len)
{
	buf[0] = cmd;
	buf[1] = type;
	buf[2] = sub;
	put_unaligned_le16(len, buf + 3);
}

/* -EPROTO: not a header, or one of something the hub never sends by itself */
int ssp2_get_header(const u8 *buf, struct ssp2_header *h)
{
	h->cmd = buf[0];
	h->type = buf[1];
	h->sub = buf[2];
	h->len = get_unaligned_le16(buf + 3);

	if (h->cmd != SSP2_CMD_GET && h->cmd != SSP2_CMD_REPORT)
		return -EPROTO;
	if (h->len > SSP2_FRAME_MAX)
		return -EPROTO;
	if (h->cmd == SSP2_CMD_REPORT && !h->len)
		return -EPROTO;
	return 0;
}

/* ssp_sensorlist.h: get_data_len. 0: a sensor that is never switched on here */
unsigned int ssp2_values_size(u8 type)
{
	switch (type) {
	case SSP2_TYPE_ACCEL:		/* s16 x, y, z */
	case SSP2_TYPE_GYRO:
		return 6;
	case SSP2_TYPE_MAGN:		/* s16 x, y, z, u8 accuracy */
		return 7;
	case SSP2_TYPE_LIGHT:		/* u32 lux, s32 K, u16 r, g, b, clear, u8 time, gain */
		return 18;
	case SSP2_TYPE_PRESSURE:	/* s32 pressure, s16 temperature */
		return 6;
	case SSP2_TYPE_PROX:		/* u8 near, u8 reflected light */
		return 2;
	}
	return 0;
}

/* type, le16 number of samples, and each: values, le32 us since the last one */
static int ssp2_parse_data(const u8 *p, size_t left, const struct ssp2_sink *sink, void *ctx)
{
	unsigned int count, values, size, i;
	u32 age = 0;

	if (left < 4)
		return -EMSGSIZE;
	values = ssp2_values_size(p[1]);
	count = get_unaligned_le16(p + 2);
	if (!values || !count)
		return -EINVAL;
	size = values + 4;
	if (count > (left - 4) / size)
		return -EMSGSIZE;

	/* the last one is of now */
	for (i = 1; i < count; i++)
		age += min_t(u32, get_unaligned_le32(p + 4 + i * size + values),
			     SSP2_DELTA_MAX_US);
	for (i = 0; i < count; i++) {
		if (i)
			age -= min_t(u32, get_unaligned_le32(p + 4 + i * size + values),
				     SSP2_DELTA_MAX_US);
		sink->sample(ctx, p[1], p + 4 + i * size, age);
	}
	return 4 + count * size;
}

/*
 * One report: a row of messages, each with its own form. Returns 0, or an
 * error at the first one that is not understood: where the next one begins is
 * unknown then.
 */
int ssp2_parse(const u8 *buf, size_t len, const struct ssp2_sink *sink, void *ctx)
{
	while (len) {
		size_t used;
		int ret;

		switch (buf[0]) {
		case SSP2_MSG_DATA:
			ret = ssp2_parse_data(buf, len, sink, ctx);
			if (ret < 0)
				return ret;
			used = ret;
			break;
		case SSP2_MSG_TEXT:		/* u8 length, text */
			if (len < 2 || !buf[1] || buf[1] > len - 2)
				return -EMSGSIZE;
			used = 2 + buf[1];
			sink->text(ctx, buf + 2, strnlen(buf + 2, buf[1]));
			break;
		case SSP2_MSG_LIBRARY:		/* le16 length, data. Not asked for */
			if (len < 3 || get_unaligned_le16(buf + 1) > len - 3)
				return -EMSGSIZE;
			used = 3 + get_unaligned_le16(buf + 1);
			break;
		case SSP2_MSG_META:		/* u8 what, u8 sensor */
			used = 3;
			break;
		case SSP2_MSG_RESET:
			used = 1;
			sink->reset(ctx);
			break;
		case SSP2_MSG_GYRO_CAL:		/* s16 x, y, z */
			used = 7;
			if (len >= used)
				sink->gyro_cal(ctx, buf + 1);
			break;
		case SSP2_MSG_CALLSTACK:	/* u8 length, le32 addresses */
			if (len < 2 || buf[1] % 4 || buf[1] > len - 2)
				return -EMSGSIZE;
			used = 2 + buf[1];
			sink->callstack(ctx, buf + 2, buf[1] / 4);
			break;
		case SSP2_MSG_DUMP:		/* u8 number, 1024 bytes of its memory */
			used = 2 + SSP2_DUMP_SIZE;
			break;
		default:
			return -EINVAL;
		}
		if (used > len)
			return -EMSGSIZE;
		buf += used;
		len -= used;
	}
	return 0;
}
