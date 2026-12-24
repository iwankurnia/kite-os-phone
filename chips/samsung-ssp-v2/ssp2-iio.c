// SPDX-License-Identifier: GPL-2.0-only
/*
 * Samsung sensor hub, second protocol: what the rest of the system sees.
 *
 * An IIO device for each sensor the hub has found, and an input device with
 * SW_FRONT_PROXIMITY for the proximity sensor. The hub decides about near and
 * far itself and says so when it changes: a switch, which wakes who waits for
 * it at once. iio-sensor-proxy would read an IIO proximity channel every 0.7
 * seconds instead (3.7: drv-iio-poll-proximity.c, drv-input-proximity.c).
 *
 * Axes: the hub turns its values into the phone's frame as Android has it (x
 * to the right, y up, z out of the screen; at rest +g on the axis that points
 * up). For the accelerometer the device tree has a mount matrix from there to
 * the frame of iio-sensor-proxy.
 *
 * Scales are from the firmware's own arithmetic (19010800, the same constants
 * in 18061200 and 18120500) and agree with Samsung's factory tests:
 *   accelerometer	8 g range, 4096 per g	(accel_lsm6dsl.c: MAX_ACCEL_1G)
 *   gyroscope		1000 degrees/s range, 0.035 degrees/s
 *   magnetometer	0.06 uT, after AKM's calibration in the hub
 *   pressure		4096 per hPa, 0.01 degrees C (LPS22HB)
 *   light		lux
 */
#include <linux/cleanup.h>
#include <linux/device.h>
#include <linux/iio/buffer.h>
#include <linux/iio/iio.h>
#include <linux/iio/kfifo_buf.h>
#include <linux/input.h>
#include <linux/ktime.h>
#include <linux/unaligned.h>

#include "ssp2.h"

/* The hub rounds down to one of these (firmware, 19010800: 0x08005338) */
static const u16 ssp2_ms[] = { 5, 10, 20, 40, 80, 160, 320 };
/* the same as a list of frequencies: Hz, millionths */
static const int ssp2_freqs[] = {
	200, 0, 100, 0, 50, 0, 25, 0, 12, 500000, 6, 250000, 3, 125000,
};

struct ssp2_iio {
	struct ssp2_sensor *s;
};

/* accelerometer, gyroscope, magnetometer */
struct ssp2_scan_xyz {
	__le16 v[3];
	aligned_s64 time;
};

struct ssp2_scan_pressure {
	__le32 pressure;
	__le16 temperature;
	aligned_s64 time;
};

static const struct iio_mount_matrix *ssp2_accel_mount(const struct iio_dev *indio_dev,
						       const struct iio_chan_spec *chan)
{
	const struct ssp2_iio *priv = iio_priv(indio_dev);

	return &priv->s->hub->board->accel_mount;
}

static const struct iio_chan_spec_ext_info ssp2_accel_info[] = {
	IIO_MOUNT_MATRIX(IIO_SHARED_BY_TYPE, ssp2_accel_mount),
	{ }
};

#define SSP2_AXIS_CHANNEL(_type, _axis, _index, _ext) {			\
	.type = _type,							\
	.modified = 1,							\
	.channel2 = IIO_MOD_##_axis,					\
	.address = 2 * (_index),					\
	.scan_index = _index,						\
	.scan_type = {							\
		.sign = 's',						\
		.realbits = 16,						\
		.storagebits = 16,					\
		.endianness = IIO_LE,					\
	},								\
	.info_mask_separate = BIT(IIO_CHAN_INFO_RAW),			\
	.info_mask_shared_by_type = BIT(IIO_CHAN_INFO_SCALE),		\
	.info_mask_shared_by_all = BIT(IIO_CHAN_INFO_SAMP_FREQ),	\
	.info_mask_shared_by_all_available = BIT(IIO_CHAN_INFO_SAMP_FREQ), \
	.ext_info = _ext,						\
}

#define SSP2_XYZ_CHANNELS(_type, _ext) {				\
	SSP2_AXIS_CHANNEL(_type, X, 0, _ext),				\
	SSP2_AXIS_CHANNEL(_type, Y, 1, _ext),				\
	SSP2_AXIS_CHANNEL(_type, Z, 2, _ext),				\
	IIO_CHAN_SOFT_TIMESTAMP(3),					\
}

static const struct iio_chan_spec ssp2_accel_channels[] = SSP2_XYZ_CHANNELS(IIO_ACCEL, ssp2_accel_info);
static const struct iio_chan_spec ssp2_gyro_channels[] = SSP2_XYZ_CHANNELS(IIO_ANGL_VEL, NULL);
static const struct iio_chan_spec ssp2_magn_channels[] = SSP2_XYZ_CHANNELS(IIO_MAGN, NULL);

static const struct iio_chan_spec ssp2_light_channels[] = {
	{
		.type = IIO_LIGHT,
		.address = 0,
		.scan_index = -1,
		.info_mask_separate = BIT(IIO_CHAN_INFO_PROCESSED),
	},
};

static const struct iio_chan_spec ssp2_pressure_channels[] = {
	{
		.type = IIO_PRESSURE,
		.address = 0,
		.scan_index = 0,
		.scan_type = {
			.sign = 's',
			.realbits = 32,
			.storagebits = 32,
			.endianness = IIO_LE,
		},
		.info_mask_separate = BIT(IIO_CHAN_INFO_RAW) | BIT(IIO_CHAN_INFO_SCALE),
		.info_mask_shared_by_all = BIT(IIO_CHAN_INFO_SAMP_FREQ),
		.info_mask_shared_by_all_available = BIT(IIO_CHAN_INFO_SAMP_FREQ),
	},
	{
		.type = IIO_TEMP,
		.address = 4,
		.scan_index = 1,
		.scan_type = {
			.sign = 's',
			.realbits = 16,
			.storagebits = 16,
			.endianness = IIO_LE,
		},
		.info_mask_separate = BIT(IIO_CHAN_INFO_RAW) | BIT(IIO_CHAN_INFO_SCALE),
		.info_mask_shared_by_all = BIT(IIO_CHAN_INFO_SAMP_FREQ),
		.info_mask_shared_by_all_available = BIT(IIO_CHAN_INFO_SAMP_FREQ),
	},
	IIO_CHAN_SOFT_TIMESTAMP(2),
};

/* The hub sends all of a sample; the core gives everybody what he wants of it */
static const unsigned long ssp2_xyz_mask[] = { GENMASK(2, 0), 0 };
static const unsigned long ssp2_pressure_mask[] = { GENMASK(1, 0), 0 };

struct ssp2_desc {
	const char *name;
	const struct iio_chan_spec *channels;
	int num_channels;
	const unsigned long *masks;	/* NULL: no buffer */
	u8 first_ms;			/* index of the fastest rate that makes sense */
};

#define SSP2_DESC(_name, _channels, _masks, _first) {			\
	.name = _name,							\
	.channels = _channels,						\
	.num_channels = ARRAY_SIZE(_channels),				\
	.masks = _masks,						\
	.first_ms = _first,						\
}

static const struct ssp2_desc ssp2_descs[SSP2_NUM_SENSORS] = {
	[SSP2_ACCEL] = SSP2_DESC("ssp-accel", ssp2_accel_channels, ssp2_xyz_mask, 0),
	[SSP2_GYRO] = SSP2_DESC("ssp-gyro", ssp2_gyro_channels, ssp2_xyz_mask, 0),
	[SSP2_MAGN] = SSP2_DESC("ssp-magn", ssp2_magn_channels, ssp2_xyz_mask, 2),
	[SSP2_LIGHT] = SSP2_DESC("ssp-light", ssp2_light_channels, NULL, 0),
	/* it measures ten times a second */
	[SSP2_PRESSURE] = SSP2_DESC("ssp-pressure", ssp2_pressure_channels, ssp2_pressure_mask, 5),
};

static const struct ssp2_desc *ssp2_desc(struct ssp2_sensor *s)
{
	return &ssp2_descs[s - s->hub->sensors];
}

static int ssp2_read_raw(struct iio_dev *indio_dev, struct iio_chan_spec const *chan,
			 int *val, int *val2, long mask)
{
	struct ssp2_sensor *s = ((struct ssp2_iio *)iio_priv(indio_dev))->s;
	u8 values[SSP2_VALUES_MAX];
	int i, ret;

	switch (mask) {
	case IIO_CHAN_INFO_RAW:
	case IIO_CHAN_INFO_PROCESSED:
		ret = ssp2_read_values(s, values);
		if (ret)
			return ret;
		if (chan->type == IIO_LIGHT) {
			/* a u32; the brightest day has 100000 */
			*val = min_t(u32, get_unaligned_le32(values), INT_MAX);
			return IIO_VAL_INT;
		}
		if (chan->type == IIO_PRESSURE)
			*val = (s32)get_unaligned_le32(values);
		else
			*val = (s16)get_unaligned_le16(values + chan->address);
		return IIO_VAL_INT;

	case IIO_CHAN_INFO_SCALE:
		*val = 0;
		switch (chan->type) {
		case IIO_ACCEL:			/* 9.80665 / 4096 m/s^2 */
			*val2 = 2394202;
			return IIO_VAL_INT_PLUS_NANO;
		case IIO_ANGL_VEL:		/* 0.035 pi / 180 rad/s */
			*val2 = 610865;
			return IIO_VAL_INT_PLUS_NANO;
		case IIO_MAGN:			/* 0.06 uT in gauss */
			*val2 = 600000;
			return IIO_VAL_INT_PLUS_NANO;
		case IIO_PRESSURE:		/* 1 / 4096 hPa in kPa */
			*val = 1;
			*val2 = 40960;
			return IIO_VAL_FRACTIONAL;
		case IIO_TEMP:			/* 0.01 degrees in thousandths */
			*val = 10;
			return IIO_VAL_INT;
		default:
			return -EINVAL;
		}

	case IIO_CHAN_INFO_SAMP_FREQ:
		for (i = 0; i < ARRAY_SIZE(ssp2_ms) - 1; i++)
			if (READ_ONCE(s->buffer_ms) == ssp2_ms[i])
				break;
		*val = ssp2_freqs[2 * i];
		*val2 = ssp2_freqs[2 * i + 1];
		return IIO_VAL_INT_PLUS_MICRO;
	}
	return -EINVAL;
}

static int ssp2_read_avail(struct iio_dev *indio_dev, struct iio_chan_spec const *chan,
			   const int **vals, int *type, int *length, long mask)
{
	struct ssp2_sensor *s = ((struct ssp2_iio *)iio_priv(indio_dev))->s;
	int first = ssp2_desc(s)->first_ms;

	if (mask != IIO_CHAN_INFO_SAMP_FREQ)
		return -EINVAL;
	*vals = &ssp2_freqs[2 * first];
	*length = ARRAY_SIZE(ssp2_freqs) - 2 * first;
	*type = IIO_VAL_INT_PLUS_MICRO;
	return IIO_AVAIL_LIST;
}

/* The slowest rate that is at least what was asked for. It is for the buffer */
static int ssp2_write_raw(struct iio_dev *indio_dev, struct iio_chan_spec const *chan,
			  int val, int val2, long mask)
{
	struct ssp2_sensor *s = ((struct ssp2_iio *)iio_priv(indio_dev))->s;
	int first = ssp2_desc(s)->first_ms;
	int i;

	if (mask != IIO_CHAN_INFO_SAMP_FREQ)
		return -EINVAL;
	if (val < 0 || val2 < 0 || (!val && !val2))
		return -EINVAL;
	for (i = ARRAY_SIZE(ssp2_ms) - 1; i > first; i--)
		if (ssp2_freqs[2 * i] > val ||
		    (ssp2_freqs[2 * i] == val && ssp2_freqs[2 * i + 1] >= val2))
			break;

	guard(mutex)(&s->hub->lock);
	s->buffer_ms = ssp2_ms[i];
	return s->buffered ? ssp2_update(s) : 0;
}

static const struct iio_info ssp2_info = {
	.read_raw = ssp2_read_raw,
	.read_avail = ssp2_read_avail,
	.write_raw = ssp2_write_raw,
};

static void ssp2_gate(struct ssp2_sensor *s, bool open)
{
	guard(mutex)(&s->push_lock);
	s->push = open;
}

static int ssp2_postenable(struct iio_dev *indio_dev)
{
	struct ssp2_sensor *s = ((struct ssp2_iio *)iio_priv(indio_dev))->s;
	int ret;

	ssp2_gate(s, true);
	guard(mutex)(&s->hub->lock);
	s->buffered = true;
	ret = ssp2_update(s);
	if (ret) {
		s->buffered = false;
		ssp2_update(s);
		ssp2_gate(s, false);
	}
	return ret;
}

static int ssp2_predisable(struct iio_dev *indio_dev)
{
	struct ssp2_sensor *s = ((struct ssp2_iio *)iio_priv(indio_dev))->s;

	scoped_guard(mutex, &s->hub->lock) {
		s->buffered = false;
		ssp2_update(s);
	}
	/* after this the interrupt thread does not touch the buffer any more */
	ssp2_gate(s, false);
	return 0;
}

static const struct iio_buffer_setup_ops ssp2_buffer_ops = {
	.postenable = ssp2_postenable,
	.predisable = ssp2_predisable,
};

/* From the interrupt thread */
void ssp2_push(struct ssp2_sensor *s, const u8 *values, u32 age_us)
{
	struct iio_dev *indio_dev = s->indio_dev;
	s64 time;

	guard(mutex)(&s->push_lock);
	if (!s->push)
		return;
	/* in the clock its reader has chosen: when the hub spoke, less the age */
	time = iio_get_time_ns(indio_dev) - (ktime_get_ns() - s->hub->event_time) -
	       (s64)age_us * NSEC_PER_USEC;
	if (s->type == SSP2_TYPE_PRESSURE) {
		struct ssp2_scan_pressure scan = { };

		memcpy(&scan.pressure, values, 4);
		memcpy(&scan.temperature, values + 4, 2);
		iio_push_to_buffers_with_ts(indio_dev, &scan, sizeof(scan), time);
	} else {
		struct ssp2_scan_xyz scan = { };

		memcpy(scan.v, values, sizeof(scan.v));
		iio_push_to_buffers_with_ts(indio_dev, &scan, sizeof(scan), time);
	}
}

/* --- proximity --- */

static int ssp2_prox_open(struct input_dev *input)
{
	struct ssp2_hub *hub = input_get_drvdata(input);
	struct ssp2_sensor *s = &hub->sensors[SSP2_PROX];

	guard(mutex)(&hub->lock);
	s->open = true;
	/*
	 * Far until the hub says otherwise, which it does a moment after it was
	 * switched on. An error is not one of opening: a hub that is being
	 * reset is told again when it runs.
	 */
	ssp2_update(s);
	return 0;
}

static void ssp2_prox_close(struct input_dev *input)
{
	struct ssp2_hub *hub = input_get_drvdata(input);
	struct ssp2_sensor *s = &hub->sensors[SSP2_PROX];

	scoped_guard(mutex, &hub->lock) {
		s->open = false;
		ssp2_update(s);
	}
	/* "near" must not outlive the call for the next one who opens it */
	ssp2_report_prox(hub, false);
}

void ssp2_report_prox(struct ssp2_hub *hub, bool near)
{
	/* against ssp2_unregister() */
	guard(mutex)(&hub->sensors[SSP2_PROX].push_lock);
	if (!hub->prox_input)
		return;
	input_report_switch(hub->prox_input, SW_FRONT_PROXIMITY, near);
	input_sync(hub->prox_input);
}

static int ssp2_register_prox(struct ssp2_hub *hub)
{
	struct input_dev *input;
	int ret;

	input = input_allocate_device();
	if (!input)
		return -ENOMEM;
	input->name = "ssp-proximity";
	input->phys = "ssp/input0";
	input->id.bustype = BUS_SPI;
	input->dev.parent = hub->dev;
	input->open = ssp2_prox_open;
	input->close = ssp2_prox_close;
	input_set_capability(input, EV_SW, SW_FRONT_PROXIMITY);
	input_set_drvdata(input, hub);
	hub->prox_input = input;
	ret = input_register_device(input);
	if (ret) {
		scoped_guard(mutex, &hub->sensors[SSP2_PROX].push_lock)
			hub->prox_input = NULL;
		input_free_device(input);
	}
	return ret;
}

/* --- all of them --- */

static int ssp2_register_one(struct ssp2_sensor *s)
{
	const struct ssp2_desc *d = ssp2_desc(s);
	struct device *dev = s->hub->dev;
	struct iio_dev *indio_dev;
	int ret;

	indio_dev = devm_iio_device_alloc(dev, sizeof(struct ssp2_iio));
	if (!indio_dev)
		return -ENOMEM;
	((struct ssp2_iio *)iio_priv(indio_dev))->s = s;
	indio_dev->name = d->name;
	indio_dev->channels = d->channels;
	indio_dev->num_channels = d->num_channels;
	indio_dev->available_scan_masks = d->masks;
	indio_dev->info = &ssp2_info;
	indio_dev->modes = INDIO_DIRECT_MODE;
	if (d->masks) {
		ret = devm_iio_kfifo_buffer_setup(dev, indio_dev, &ssp2_buffer_ops);
		if (ret)
			return ret;
	}
	s->buffer_ms = max_t(u16, s->buffer_ms, ssp2_ms[d->first_ms]);
	s->indio_dev = indio_dev;
	ret = iio_device_register(indio_dev);
	if (ret)
		s->indio_dev = NULL;
	return ret;
}

void ssp2_unregister(struct ssp2_hub *hub)
{
	struct input_dev *input;
	int i;

	scoped_guard(mutex, &hub->sensors[SSP2_PROX].push_lock) {
		input = hub->prox_input;
		hub->prox_input = NULL;
	}
	if (input)
		input_unregister_device(input);
	for (i = 0; i < SSP2_NUM_SENSORS; i++)
		if (hub->sensors[i].indio_dev)
			iio_device_unregister(hub->sensors[i].indio_dev);
}

/* After ssp2_start(): only what the hub has found */
int ssp2_register(struct ssp2_hub *hub)
{
	int i, ret;

	for (i = 0; i < SSP2_NUM_SENSORS; i++) {
		if (!hub->sensors[i].present)
			continue;
		if (i == SSP2_PROX)
			ret = ssp2_register_prox(hub);
		else
			ret = ssp2_register_one(&hub->sensors[i]);
		if (ret) {
			ssp2_unregister(hub);
			return ret;
		}
	}
	return 0;
}
