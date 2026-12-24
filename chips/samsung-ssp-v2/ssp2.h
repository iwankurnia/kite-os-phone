/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Samsung sensor hub, second protocol ("stm_v2"): an STM32F410 on SPI with the
 * phone's sensors behind it.
 *
 * What goes over the wire is from Samsung's 4.4 kernel for the Galaxy A8
 * (2018), drivers/sensorhub/stm_v2 (GPL-2.0), Copyright (C) 2012-2015 Samsung
 * Electronics Co. Ltd.: ssp_comm.c, ssp_cmd_define.h, ssp_data.[ch],
 * ssp_sensorlist.h. No code was taken over.
 */
#ifndef SSP2_H
#define SSP2_H

#include <linux/bits.h>
#include <linux/completion.h>
#include <linux/iio/iio.h>
#include <linux/mutex.h>
#include <linux/spinlock.h>
#include <linux/types.h>
#include <linux/wait.h>
#include <linux/workqueue.h>

/* A command is always 64 bytes: header, then up to 59 bytes of data */
#define SSP2_COMMAND_SIZE	64
#define SSP2_HEADER_SIZE	5
#define SSP2_DATA_MAX		(SSP2_COMMAND_SIZE - SSP2_HEADER_SIZE)
/*
 * What the hub sends: the same header, then as many bytes as it says. Reports
 * are at most 512 bytes and 252 of text, a piece of a crash dump is 1026.
 */
#define SSP2_FRAME_MAX		2048

/* ssp_cmd_define.h: SSP_COMMAND */
enum {
	SSP2_CMD_ADD,			/* a sensor on: le32 ms, le32 ms of batching */
	SSP2_CMD_REMOVE,
	SSP2_CMD_RATE,
	SSP2_CMD_SET,
	SSP2_CMD_GET,
	SSP2_CMD_REPORT,		/* from the hub only */
};

/* ssp_cmd_define.h: VALUE_TYPE, the ones used here */
enum {
	SSP2_AP_RESUME = 1,
	SSP2_AP_SUSPEND = 2,
	SSP2_VERSION = 12,
	SSP2_AXIS = 26,
	SSP2_SCAN = 27,
	SSP2_PROX_THRESHOLD = 30,
	SSP2_MAGN_MATRIX = 32,
	SSP2_LIGHT_COEF = 34,
	SSP2_CAL_DATA = 35,
};

/* who a command is for: Android's sensor numbers, or the hub itself */
enum {
	SSP2_TYPE_ACCEL = 1,
	SSP2_TYPE_MAGN = 2,
	SSP2_TYPE_GYRO = 4,
	SSP2_TYPE_LIGHT = 5,
	SSP2_TYPE_PRESSURE = 6,
	SSP2_TYPE_PROX = 8,
	SSP2_TYPE_HUB = 255,
};

/* ssp_data.h: what a report is made of */
enum {
	SSP2_MSG_LIBRARY = 0x01,
	SSP2_MSG_TEXT = 0x03,
	SSP2_MSG_META = 0x05,
	SSP2_MSG_RESET = 0x07,
	SSP2_MSG_GYRO_CAL = 0x08,
	SSP2_MSG_CALLSTACK = 0x0f,
	SSP2_MSG_DATA = 0x37,
	SSP2_MSG_DUMP = 0xdd,
};

#define SSP2_VALUES_MAX		18
#define SSP2_DUMP_SIZE		1024

struct ssp2_header {
	u8 cmd;
	u8 type;
	u8 sub;
	u16 len;
};

/* Where the parser takes what it finds */
struct ssp2_sink {
	/* values: ssp2_values_size(type) bytes, taken age_us before the report */
	void (*sample)(void *ctx, u8 type, const u8 *values, u32 age_us);
	void (*reset)(void *ctx);
	void (*gyro_cal)(void *ctx, const u8 *cal);
	void (*text)(void *ctx, const char *text, int len);
	void (*callstack)(void *ctx, const u8 *stack, unsigned int words);
};

void ssp2_put_header(u8 *buf, u8 cmd, u8 type, u8 sub, u16 len);
int ssp2_get_header(const u8 *buf, struct ssp2_header *h);
unsigned int ssp2_values_size(u8 type);
int ssp2_parse(const u8 *buf, size_t len, const struct ssp2_sink *sink, void *ctx);

/* --- the hub --- */

enum ssp2_line {
	SSP2_LINE_INT,		/* hub to phone, low: a message waits */
	SSP2_LINE_READY,	/* hub to phone, low: send your command */
	SSP2_LINE_REQUEST,	/* phone to hub, low: a command waits */
	SSP2_LINE_RESET,	/* phone to hub, low: in reset */
};

struct ssp2_hub;

/* The way to the hub: SPI and GPIOs, or a hub in software (ssp2-test.c) */
struct ssp2_bus {
	int (*read)(struct ssp2_hub *hub, void *buf, size_t len);
	int (*write)(struct ssp2_hub *hub, const void *buf, size_t len);
	int (*get)(struct ssp2_hub *hub, enum ssp2_line line);
	void (*set)(struct ssp2_hub *hub, enum ssp2_line line, int value);
	void (*irq)(struct ssp2_hub *hub, bool on);
};

/* What only the board knows. The matrix and coefficients are optional */
struct ssp2_board {
	u32 accel_position;
	u32 magn_position;
	u8 prox_threshold[4];
	bool has_light_coef;
	s32 light_coef[7];
	bool has_magn_matrix;
	u8 magn_matrix[27];
	struct iio_mount_matrix accel_mount;
};

enum {
	SSP2_ACCEL,
	SSP2_GYRO,
	SSP2_MAGN,
	SSP2_LIGHT,
	SSP2_PRESSURE,
	SSP2_PROX,
	SSP2_NUM_SENSORS
};

struct ssp2_sensor {
	struct ssp2_hub *hub;
	u8 type;
	bool present;			/* the hub found it at its last start */

	/* under hub->lock: who wants it, and what the hub was told */
	bool open;			/* proximity: somebody listens */
	bool raw;			/* somebody reads from sysfs */
	bool buffered;
	u16 raw_ms;
	u16 buffer_ms;
	u16 told_ms;			/* 0: off */
	struct delayed_work raw_idle;

	/* the newest sample */
	spinlock_t sample_lock;
	bool running;
	bool fresh;
	u8 silent;			/* times somebody waited for nothing */
	u8 drop;			/* so many samples are still old ones */
	ktime_t settled;
	unsigned long on_since;
	u8 values[SSP2_VALUES_MAX];
	wait_queue_head_t wait;

	struct mutex push_lock;		/* the buffer may take samples */
	bool push;

	struct iio_dev *indio_dev;
};

enum ssp2_state {
	SSP2_STOPPED,
	SSP2_BOOTING,
	SSP2_RUNNING,
	SSP2_PARKED,			/* kept in reset for a system sleep */
	SSP2_DEAD,			/* kept in reset: it does not work */
};

struct ssp2_hub {
	struct device *dev;
	const struct ssp2_bus *bus;
	void *bus_data;
	const struct ssp2_board *board;

	struct mutex lock;		/* one talks to the hub at a time */
	struct mutex transfer_lock;	/* one uses the bus at a time; inside lock */
	u8 *tx, *rx;
	bool irq_on;
	bool asleep;
	bool prox_wakes;
	u32 version;
	u8 gyro_cal[6];
	bool has_gyro_cal;

	spinlock_t state_lock;		/* the block below */
	enum ssp2_state state;
	unsigned int boots;		/* times it said that it has started */
	bool need_reset;
	bool need_resume;
	bool stopping;
	struct {
		bool waiting;
		u8 type, sub;
		void *buf;
		size_t size, len;
	} request;

	struct completion booted;
	struct completion answered;
	struct work_struct work;

	s64 event_time;			/* of the message the interrupt thread is at */
	unsigned int bad_frames;	/* messages it could not read, in a row */
	unsigned int resets;		/* in the time that began at reset_since */
	unsigned long reset_since;
	unsigned long idle_ms;

	struct ssp2_sensor sensors[SSP2_NUM_SENSORS];
	struct input_dev *prox_input;
};

/* ssp2-core.c */
int ssp2_init(struct ssp2_hub *hub, struct device *dev, const struct ssp2_bus *bus,
	      const struct ssp2_board *board);
int ssp2_start(struct ssp2_hub *hub);
void ssp2_stop(struct ssp2_hub *hub);
bool ssp2_suspend(struct ssp2_hub *hub, bool prox_wakes);
void ssp2_resume(struct ssp2_hub *hub);
void ssp2_quiet(struct ssp2_hub *hub);
void ssp2_interrupt(struct ssp2_hub *hub, s64 time);
int ssp2_update(struct ssp2_sensor *s);
int ssp2_read_values(struct ssp2_sensor *s, u8 *values);

/* ssp2-iio.c */
int ssp2_register(struct ssp2_hub *hub);
void ssp2_unregister(struct ssp2_hub *hub);
void ssp2_push(struct ssp2_sensor *s, const u8 *values, u32 age_us);
void ssp2_report_prox(struct ssp2_hub *hub, bool near);

#endif
