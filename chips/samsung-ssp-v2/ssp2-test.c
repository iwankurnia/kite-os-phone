// SPDX-License-Identifier: GPL-2.0-only
/*
 * KUnit tests of the sensor hub's driver: the parser with made-up and broken
 * messages, and the whole of it but SPI against a small hub in software.
 *
 * The hub in software behaves as the firmware does (19010800, read in its
 * machine code): one task for both directions, a message is offered three
 * times and then the hub restarts, ADD and REMOVE are counted, the first
 * sample after ADD is an old one. All values are made up.
 */
#include <kunit/device.h>
#include <kunit/test.h>
#include <linux/cleanup.h>
#include <linux/delay.h>
#include <linux/iio/iio.h>
#include <linux/input.h>
#include <linux/kthread.h>
#include <linux/prandom.h>
#include <linux/slab.h>
#include <linux/unaligned.h>

#include "ssp2.h"

/* --- the parser --- */

struct seen {
	unsigned int samples, resets, cals, texts, stacks;
	u8 type;
	u8 values[SSP2_VALUES_MAX];
	u32 age[8];
	u32 bytes;		/* so that all that is handed out is read */
};

static void seen_sample(void *ctx, u8 type, const u8 *values, u32 age)
{
	struct seen *s = ctx;

	if (s->samples < ARRAY_SIZE(s->age))
		s->age[s->samples] = age;
	s->samples++;
	s->type = type;
	memcpy(s->values, values, ssp2_values_size(type));
}

static void seen_reset(void *ctx)
{
	((struct seen *)ctx)->resets++;
}

static void seen_cal(void *ctx, const u8 *cal)
{
	struct seen *s = ctx;

	s->cals++;
	s->bytes += cal[0] + cal[5];
}

static void seen_text(void *ctx, const char *text, int len)
{
	struct seen *s = ctx;

	s->texts++;
	while (len--)
		s->bytes += *text++;
}

static void seen_stack(void *ctx, const u8 *stack, unsigned int words)
{
	struct seen *s = ctx;

	s->stacks++;
	while (words--)
		s->bytes += stack[4 * words + 3];
}

static const struct ssp2_sink seen_sink = {
	.sample = seen_sample,
	.reset = seen_reset,
	.gyro_cal = seen_cal,
	.text = seen_text,
	.callstack = seen_stack,
};

/* in memory of exactly this size, for KASAN to see a byte too much */
static int parse(struct kunit *test, struct seen *seen, const u8 *buf, size_t len)
{
	u8 *copy = kmemdup(buf, len ?: 1, GFP_KERNEL);
	int ret;

	KUNIT_ASSERT_NOT_NULL(test, copy);
	memset(seen, 0, sizeof(*seen));
	ret = ssp2_parse(copy, len, &seen_sink, seen);
	kfree(copy);
	return ret;
}

static void parse_header(struct kunit *test)
{
	struct ssp2_header h;
	u8 b[SSP2_HEADER_SIZE];

	ssp2_put_header(b, SSP2_CMD_GET, SSP2_TYPE_HUB, SSP2_SCAN, 0x0102);
	KUNIT_EXPECT_EQ(test, b[3], 0x02);
	KUNIT_EXPECT_EQ(test, b[4], 0x01);
	KUNIT_EXPECT_EQ(test, ssp2_get_header(b, &h), 0);
	KUNIT_EXPECT_EQ(test, h.type, SSP2_TYPE_HUB);
	KUNIT_EXPECT_EQ(test, h.sub, SSP2_SCAN);
	KUNIT_EXPECT_EQ(test, h.len, 0x0102);

	ssp2_put_header(b, SSP2_CMD_REPORT, 0, 0, SSP2_FRAME_MAX);
	KUNIT_EXPECT_EQ(test, ssp2_get_header(b, &h), 0);
	ssp2_put_header(b, SSP2_CMD_REPORT, 0, 0, SSP2_FRAME_MAX + 1);
	KUNIT_EXPECT_EQ(test, ssp2_get_header(b, &h), -EPROTO);
	ssp2_put_header(b, SSP2_CMD_REPORT, 0, 0, 0);
	KUNIT_EXPECT_EQ(test, ssp2_get_header(b, &h), -EPROTO);
	ssp2_put_header(b, SSP2_CMD_ADD, 1, 0, 1);
	KUNIT_EXPECT_EQ(test, ssp2_get_header(b, &h), -EPROTO);
	/* a line that is stuck */
	memset(b, 0, sizeof(b));
	KUNIT_EXPECT_EQ(test, ssp2_get_header(b, &h), -EPROTO);
	memset(b, 0xff, sizeof(b));
	KUNIT_EXPECT_EQ(test, ssp2_get_header(b, &h), -EPROTO);
}

/* accelerometer, one sample; proximity; then the hub's own words */
static const u8 mixed[] = {
	0x37, 1, 1, 0,  0x10, 0x00, 0x00, 0xf0, 0xff, 0x7f,  0x00, 0x71, 0x02, 0x00,
	0x37, 8, 1, 0,  1, 77,  0, 0, 0, 0,
	0x08, 1, 0, 2, 0, 3, 0,
	0x05, 1, 8,
	0x01, 2, 0, 0xaa, 0xbb,
	0x07,
	0x0f, 8, 1, 2, 3, 4, 5, 6, 7, 8,
	0x03, 4, '#', 'p', '\n', 0,
};

static void parse_mixed(struct kunit *test)
{
	struct seen seen;
	size_t len;

	KUNIT_EXPECT_EQ(test, parse(test, &seen, mixed, sizeof(mixed)), 0);
	KUNIT_EXPECT_EQ(test, seen.samples, 2);
	KUNIT_EXPECT_EQ(test, seen.type, SSP2_TYPE_PROX);
	KUNIT_EXPECT_EQ(test, seen.values[0], 1);
	KUNIT_EXPECT_EQ(test, seen.values[1], 77);
	KUNIT_EXPECT_EQ(test, seen.cals, 1);
	KUNIT_EXPECT_EQ(test, seen.resets, 1);
	KUNIT_EXPECT_EQ(test, seen.stacks, 1);
	KUNIT_EXPECT_EQ(test, seen.texts, 1);

	KUNIT_EXPECT_EQ(test, parse(test, &seen, mixed, 14), 0);
	KUNIT_EXPECT_EQ(test, seen.samples, 1);
	KUNIT_EXPECT_EQ(test, (s16)get_unaligned_le16(seen.values), 16);
	KUNIT_EXPECT_EQ(test, (s16)get_unaligned_le16(seen.values + 2), -4096);
	KUNIT_EXPECT_EQ(test, (s16)get_unaligned_le16(seen.values + 4), 32767);
	/* nothing came after it: it is of now, whatever its delta says */
	KUNIT_EXPECT_EQ(test, seen.age[0], 0);

	/* cut off anywhere: never more than was there, never read further */
	for (len = 0; len < sizeof(mixed); len++) {
		parse(test, &seen, mixed, len);
		KUNIT_EXPECT_LE(test, seen.samples, 2);
	}
	KUNIT_EXPECT_EQ(test, parse(test, &seen, mixed, 13), -EMSGSIZE);
	KUNIT_EXPECT_EQ(test, seen.samples, 0);
	KUNIT_EXPECT_EQ(test, parse(test, &seen, mixed, 3), -EMSGSIZE);
	KUNIT_EXPECT_EQ(test, parse(test, &seen, mixed, 24 + 6), -EMSGSIZE);
	KUNIT_EXPECT_EQ(test, seen.cals, 0);
}

static void parse_batch(struct kunit *test)
{
	struct seen seen;
	u8 b[4 + 3 * 10] = { 0x37, SSP2_TYPE_GYRO, 3, 0 };
	int i;

	for (i = 0; i < 3; i++) {
		put_unaligned_le16(i, b + 4 + 10 * i);
		put_unaligned_le32(5000 + i, b + 4 + 10 * i + 6);
	}
	KUNIT_EXPECT_EQ(test, parse(test, &seen, b, sizeof(b)), 0);
	KUNIT_EXPECT_EQ(test, seen.samples, 3);
	KUNIT_EXPECT_EQ(test, seen.age[0], 5001 + 5002);
	KUNIT_EXPECT_EQ(test, seen.age[1], 5002);
	KUNIT_EXPECT_EQ(test, seen.age[2], 0);
	KUNIT_EXPECT_EQ(test, seen.values[0], 2);

	/* nonsense in the times stays within bounds */
	for (i = 0; i < 3; i++)
		put_unaligned_le32(U32_MAX, b + 4 + 10 * i + 6);
	KUNIT_EXPECT_EQ(test, parse(test, &seen, b, sizeof(b)), 0);
	KUNIT_EXPECT_EQ(test, seen.age[0], 20 * USEC_PER_SEC);
	KUNIT_EXPECT_EQ(test, seen.age[2], 0);

	/* more promised than sent: none of them is taken */
	b[2] = 4;
	KUNIT_EXPECT_EQ(test, parse(test, &seen, b, sizeof(b)), -EMSGSIZE);
	KUNIT_EXPECT_EQ(test, seen.samples, 0);
	b[2] = 0xff;
	b[3] = 0xff;
	KUNIT_EXPECT_EQ(test, parse(test, &seen, b, sizeof(b)), -EMSGSIZE);
	b[2] = 0;
	b[3] = 0;
	KUNIT_EXPECT_EQ(test, parse(test, &seen, b, sizeof(b)), -EINVAL);
	KUNIT_EXPECT_EQ(test, seen.samples, 0);
}

static void parse_bad(struct kunit *test)
{
	static const u8 text0[] = { 3, 0 }, text[] = { 3, 5, 'a', 'b' };
	static const u8 stack3[] = { 0x0f, 3, 1, 2, 3 }, stack[] = { 0x0f, 8, 1, 2, 3, 4 };
	static const u8 library[] = { 1, 0xff, 0xff, 0 };
	static const u8 type0[] = { 0x37, 0, 1, 0, 0, 0, 0, 0, 0, 0 };
	static const u8 type99[] = { 0x37, 99, 1, 0, 0, 0, 0, 0, 0, 0 };
	static const u8 unknown[] = { 0x42 };
	struct seen seen;
	u8 *dump;

	KUNIT_EXPECT_LT(test, parse(test, &seen, text0, sizeof(text0)), 0);
	KUNIT_EXPECT_LT(test, parse(test, &seen, text, sizeof(text)), 0);
	KUNIT_EXPECT_LT(test, parse(test, &seen, stack3, sizeof(stack3)), 0);
	KUNIT_EXPECT_LT(test, parse(test, &seen, stack, sizeof(stack)), 0);
	KUNIT_EXPECT_LT(test, parse(test, &seen, library, sizeof(library)), 0);
	KUNIT_EXPECT_LT(test, parse(test, &seen, type0, sizeof(type0)), 0);
	KUNIT_EXPECT_LT(test, parse(test, &seen, type99, sizeof(type99)), 0);
	KUNIT_EXPECT_LT(test, parse(test, &seen, unknown, sizeof(unknown)), 0);
	KUNIT_EXPECT_EQ(test, seen.samples + seen.texts + seen.stacks, 0);

	/* a piece of a crash dump is passed over */
	dump = kunit_kzalloc(test, 2 + SSP2_DUMP_SIZE + 1, GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, dump);
	dump[0] = SSP2_MSG_DUMP;
	dump[2 + SSP2_DUMP_SIZE] = SSP2_MSG_RESET;
	KUNIT_EXPECT_EQ(test, parse(test, &seen, dump, 2 + SSP2_DUMP_SIZE + 1), 0);
	KUNIT_EXPECT_EQ(test, seen.resets, 1);
	KUNIT_EXPECT_LT(test, parse(test, &seen, dump, 1 + SSP2_DUMP_SIZE), 0);
}

static void parse_noise(struct kunit *test)
{
	static const u8 kinds[] = { 1, 3, 5, 7, 8, 0x0f, 0x37, 0x37, 0x37, 0xdd };
	struct rnd_state rnd;
	struct seen seen;
	u8 b[200];
	int i;

	prandom_seed_state(&rnd, 7885);
	for (i = 0; i < 20000; i++) {
		size_t len = prandom_u32_state(&rnd) % sizeof(b), j;

		prandom_bytes_state(&rnd, b, sizeof(b));
		/* mostly small numbers: more of it looks right for longer */
		for (j = 0; j < sizeof(b); j++)
			if (b[j] & 1)
				b[j] = b[j] & 2 ? kinds[(b[j] >> 2) % ARRAY_SIZE(kinds)] : b[j] >> 5;
		b[0] = kinds[i % ARRAY_SIZE(kinds)];
		parse(test, &seen, b, len);
		KUNIT_ASSERT_LE(test, seen.samples, len / 6);
	}
}

/* --- a hub in software --- */

#define SIM_VERSION	12345678
#define SIM_TYPES	10
#define SIM_ALL		(BIT(1) | BIT(2) | BIT(4) | BIT(5) | BIT(6) | BIT(8))

struct sim {
	struct ssp2_hub hub;
	struct ssp2_board board;
	struct kunit *test;
	struct task_struct *task, *irq_task;
	wait_queue_head_t wait, irq_wait;

	spinlock_t lock;
	int line_int, line_ready, line_request, line_reset;
	const u8 *out;
	size_t out_len, out_pos;
	u8 command[SSP2_COMMAND_SIZE];
	bool has_command;
	bool irq_pending;

	struct mutex irq_lock;		/* the handler runs */
	bool irq_on;

	/* the program in the hub; its task only, others look */
	bool up;
	int count[SIM_TYPES];
	unsigned int ms[SIM_TYPES];
	bool old[SIM_TYPES];
	ktime_t due[SIM_TYPES];
	unsigned int starts, adds, removes, rates, axes, extras;
	bool suspended;
	int near_told;
	u8 frame[SSP2_FRAME_MAX + SSP2_HEADER_SIZE];

	/* what the test wants of it */
	u64 scan;
	bool near;
	bool far_unsaid;		/* far when switched on: not worth a word */
	bool no_start, mute, no_answer, crash, long_report;
	bool crashes;			/* it has crashed in this test */
	bool fragile;			/* a gyroscope that kills it */
	u8 silent;			/* this sensor gives nothing */
	unsigned int garbage;		/* so many headers are nonsense */
};

static void sim_irq_edge(struct sim *m)
{
	WRITE_ONCE(m->irq_pending, true);
	wake_up(&m->irq_wait);
}

static int sim_irq_thread(void *data)
{
	struct sim *m = data;

	while (!kthread_should_stop()) {
		wait_event_interruptible(m->irq_wait, kthread_should_stop() ||
					 (READ_ONCE(m->irq_pending) && READ_ONCE(m->irq_on)));
		guard(mutex)(&m->irq_lock);
		if (!m->irq_on || !m->irq_pending)
			continue;
		WRITE_ONCE(m->irq_pending, false);
		ssp2_interrupt(&m->hub, ktime_get_ns());
	}
	return 0;
}

/* Offer one message; false: nobody came, or the hub was reset */
static bool sim_send(struct sim *m, u8 cmd, u8 type, u8 sub, const void *data, size_t len)
{
	bool taken = false;
	int tries;

	ssp2_put_header(m->frame, cmd, type, sub, len);
	memcpy(m->frame + SSP2_HEADER_SIZE, data, len);
	if (m->garbage) {
		m->garbage--;
		memset(m->frame, 0xa5, SSP2_HEADER_SIZE);
	}
	if (m->long_report && cmd == SSP2_CMD_REPORT) {
		m->long_report = false;
		put_unaligned_le16(0xffff, m->frame + 3);
	}
	for (tries = 0; tries < 3 && !taken; tries++) {
		scoped_guard(spinlock_irq, &m->lock) {
			if (!tries) {
				m->out = m->frame;
				m->out_len = SSP2_HEADER_SIZE + len;
				m->out_pos = 0;
			}
			m->line_int = 0;
		}
		sim_irq_edge(m);
		wait_event_timeout(m->wait, READ_ONCE(m->out_pos) >= m->out_len ||
				   !READ_ONCE(m->line_reset) || kthread_should_stop(),
				   msecs_to_jiffies(200));
		scoped_guard(spinlock_irq, &m->lock) {
			taken = m->out_pos >= m->out_len;
			m->line_int = 1;
		}
		if (!m->line_reset || kthread_should_stop())
			break;
	}
	m->out = NULL;
	if (!taken)
		m->up = false;
	return taken;
}

static void sim_command(struct sim *m, const u8 *c)
{
	u16 len = get_unaligned_le16(c + 3);
	const u8 *data = c + SSP2_HEADER_SIZE;
	u8 type = c[1];
	__le32 version = cpu_to_le32(SIM_VERSION);
	__le64 scan = cpu_to_le64(m->scan);

	if (type >= SIM_TYPES && type != SSP2_TYPE_HUB)
		return;
	switch (c[0]) {
	case SSP2_CMD_ADD:
		KUNIT_EXPECT_EQ(m->test, len, 8);
		m->count[type]++;
		m->ms[type] = get_unaligned_le32(data);
		m->old[type] = true;
		if (type == SSP2_TYPE_GYRO && m->fragile)
			m->crash = true;
		m->near_told = m->far_unsaid ? 0 : -1;
		m->due[type] = ktime_add_ms(ktime_get(), m->ms[type]);
		m->adds++;
		break;
	case SSP2_CMD_RATE:
		m->ms[type] = get_unaligned_le32(data);
		m->due[type] = ktime_add_ms(ktime_get(), m->ms[type]);
		m->rates++;
		break;
	case SSP2_CMD_REMOVE:
		/* it may have restarted a moment before */
		if (!m->count[type]) {
			KUNIT_EXPECT_TRUE(m->test, m->crashes);
			break;
		}
		m->count[type]--;
		m->removes++;
		break;
	case SSP2_CMD_SET:
		if (type == SSP2_TYPE_HUB)
			m->suspended = c[2] == SSP2_AP_SUSPEND;
		else if (c[2] == SSP2_AXIS && len == 4)
			m->axes += get_unaligned_le32(data);
		else
			m->extras++;
		break;
	case SSP2_CMD_GET:
		if (m->no_answer)
			break;
		if (c[2] == SSP2_VERSION)
			sim_send(m, SSP2_CMD_GET, type, c[2], &version, 4);
		else if (c[2] == SSP2_SCAN)
			sim_send(m, SSP2_CMD_GET, type, c[2], &scan, 8);
		break;
	}
}

static void sim_listen(struct sim *m)
{
	u8 command[SSP2_COMMAND_SIZE];
	bool got;

	WRITE_ONCE(m->line_ready, 0);
	wait_event_timeout(m->wait, READ_ONCE(m->line_request) || !READ_ONCE(m->line_reset) ||
			   kthread_should_stop(), msecs_to_jiffies(500));
	scoped_guard(spinlock_irq, &m->lock) {
		got = m->has_command && m->line_reset;
		m->has_command = false;
		memcpy(command, m->command, sizeof(command));
	}
	WRITE_ONCE(m->line_ready, 1);
	if (got)
		sim_command(m, command);
}

static void sim_samples(struct sim *m)
{
	ktime_t now = ktime_get();
	u8 b[64] = { 0x37 };
	int type;

	for (type = 0; type < SIM_TYPES && m->up; type++) {
		unsigned int size = ssp2_values_size(type);

		if (!m->count[type] || type == m->silent)
			continue;
		memset(b + 1, 0, sizeof(b) - 1);
		b[1] = type;
		b[2] = 1;
		if (type == SSP2_TYPE_PROX) {
			if (m->near_told == m->near)
				continue;
			m->near_told = m->near;
			b[4] = m->near;
		} else {
			if (ktime_before(now, m->due[type]) || m->suspended)
				continue;
			m->due[type] = ktime_add_ms(now, m->ms[type]);
			/* 1000 + type, -4096, 3; what is old says 30000 */
			put_unaligned_le16(m->old[type] ? 30000 : 1000 + type, b + 4);
			if (size == 6) {
				put_unaligned_le16(-4096, b + 6);
				put_unaligned_le16(3, b + 8);
			}
			m->old[type] = false;
		}
		sim_send(m, SSP2_CMD_REPORT, 0, 0, b, 4 + size + 4);
	}
}

static int sim_thread(void *data)
{
	static const u8 greeting[] = { SSP2_MSG_RESET };
	static const u8 crash[] = { SSP2_MSG_CALLSTACK, 4, 1, 2, 0, 8 };
	struct sim *m = data;

	while (!kthread_should_stop()) {
		if (!READ_ONCE(m->line_reset) || !m->up) {
			m->up = false;
			memset(m->count, 0, sizeof(m->count));
			m->suspended = false;
			m->near_told = -1;
			WRITE_ONCE(m->line_ready, 1);
			usleep_range(500, 1000);
			if (!READ_ONCE(m->line_reset) || m->no_start)
				continue;
			m->up = true;
			m->axes = 0;
			m->extras = 0;
			m->starts++;
			sim_send(m, SSP2_CMD_REPORT, 0, 0, greeting, sizeof(greeting));
			continue;
		}
		if (m->crash) {
			m->crash = false;
			m->crashes = true;
			sim_send(m, SSP2_CMD_REPORT, 0, 0, crash, sizeof(crash));
			m->up = false;
			continue;
		}
		if (!READ_ONCE(m->line_request) && !m->mute) {
			sim_listen(m);
			continue;
		}
		sim_samples(m);
		wait_event_timeout(m->wait, !READ_ONCE(m->line_request) || !READ_ONCE(m->line_reset) ||
				   kthread_should_stop(), msecs_to_jiffies(2) ?: 1);
	}
	return 0;
}

static struct sim *to_sim(struct ssp2_hub *hub)
{
	return container_of(hub, struct sim, hub);
}

static int sim_read(struct ssp2_hub *hub, void *buf, size_t len)
{
	struct sim *m = to_sim(hub);
	size_t n = 0;

	might_sleep();
	memset(buf, 0, len);
	scoped_guard(spinlock_irq, &m->lock) {
		if (m->out) {
			n = min(len, m->out_len - m->out_pos);
			memcpy(buf, m->out + m->out_pos, n);
			WRITE_ONCE(m->out_pos, m->out_pos + n);
		}
	}
	wake_up(&m->wait);
	return 0;
}

static int sim_write(struct ssp2_hub *hub, const void *buf, size_t len)
{
	struct sim *m = to_sim(hub);

	might_sleep();
	KUNIT_EXPECT_EQ(m->test, len, SSP2_COMMAND_SIZE);
	guard(spinlock_irq)(&m->lock);
	/* the hub takes a command only when it has said that it is ready */
	KUNIT_EXPECT_EQ(m->test, m->line_ready, 0);
	memcpy(m->command, buf, min_t(size_t, len, SSP2_COMMAND_SIZE));
	m->has_command = true;
	return 0;
}

static int sim_get(struct ssp2_hub *hub, enum ssp2_line line)
{
	struct sim *m = to_sim(hub);

	return line == SSP2_LINE_INT ? READ_ONCE(m->line_int) : READ_ONCE(m->line_ready);
}

static void sim_set(struct ssp2_hub *hub, enum ssp2_line line, int value)
{
	struct sim *m = to_sim(hub);

	if (line == SSP2_LINE_RESET)
		WRITE_ONCE(m->line_reset, value);
	else
		WRITE_ONCE(m->line_request, value);
	wake_up(&m->wait);
}

static void sim_irq(struct ssp2_hub *hub, bool on)
{
	struct sim *m = to_sim(hub);

	/* as disable_irq(): waits for the handler */
	scoped_guard(mutex, &m->irq_lock)
		WRITE_ONCE(m->irq_on, on);
	wake_up(&m->irq_wait);
}

static const struct ssp2_bus sim_bus = {
	.read = sim_read,
	.write = sim_write,
	.get = sim_get,
	.set = sim_set,
	.irq = sim_irq,
};

static int sim_init(struct kunit *test)
{
	struct sim *m = kunit_kzalloc(test, sizeof(*m), GFP_KERNEL);
	struct device *dev;

	KUNIT_ASSERT_NOT_NULL(test, m);
	m->test = test;
	m->scan = SIM_ALL;
	m->near_told = -1;
	m->line_int = 1;
	m->line_ready = 1;
	m->line_request = 1;
	spin_lock_init(&m->lock);
	mutex_init(&m->irq_lock);
	init_waitqueue_head(&m->wait);
	init_waitqueue_head(&m->irq_wait);

	m->board.accel_position = 7;
	m->board.magn_position = 5;
	memset(m->board.prox_threshold, 50, 4);
	m->board.has_light_coef = true;
	m->board.has_magn_matrix = true;

	dev = kunit_device_register(test, "ssp2-sim");
	KUNIT_ASSERT_FALSE(test, IS_ERR(dev));
	KUNIT_ASSERT_EQ(test, ssp2_init(&m->hub, dev, &sim_bus, &m->board), 0);
	m->hub.idle_ms = 1200;		/* longer than a read may wait */

	m->task = kthread_run(sim_thread, m, "ssp2-sim");
	KUNIT_ASSERT_FALSE(test, IS_ERR(m->task));
	m->irq_task = kthread_run(sim_irq_thread, m, "ssp2-sim-irq");
	if (IS_ERR(m->irq_task))
		kthread_stop(m->task);
	KUNIT_ASSERT_FALSE(test, IS_ERR(m->irq_task));
	test->priv = m;
	return 0;
}

static void sim_exit(struct kunit *test)
{
	struct sim *m = test->priv;

	if (!m)
		return;
	ssp2_unregister(&m->hub);
	ssp2_stop(&m->hub);
	KUNIT_EXPECT_EQ(test, m->line_reset, 0);
	KUNIT_EXPECT_FALSE(test, m->irq_on);
	kthread_stop(m->irq_task);
	kthread_stop(m->task);
}

static struct sim *sim_run(struct kunit *test)
{
	struct sim *m = test->priv;

	KUNIT_ASSERT_EQ(test, ssp2_start(&m->hub), 0);
	KUNIT_ASSERT_EQ(test, ssp2_register(&m->hub), 0);
	return m;
}

#define EVENTUALLY(test, condition, ms) do {					\
	int _t = (ms) / 5;							\
	while (!(condition) && _t--)						\
		msleep(5);							\
	KUNIT_EXPECT_TRUE_MSG(test, (condition), "not within %d ms: " #condition, (int)(ms)); \
} while (0)

static int sim_value(struct sim *m, int sensor, int channel, int *val)
{
	struct iio_dev *d = m->hub.sensors[sensor].indio_dev;
	int val2, ret;

	ret = d->info->read_raw(d, &d->channels[channel], val, &val2,
				sensor == SSP2_LIGHT ? IIO_CHAN_INFO_PROCESSED : IIO_CHAN_INFO_RAW);
	return ret == IIO_VAL_INT ? 0 : ret;
}

static bool sim_switch(struct sim *m)
{
	return test_bit(SW_FRONT_PROXIMITY, m->hub.prox_input->sw);
}

static void hub_start(struct kunit *test)
{
	struct sim *m = test->priv;
	int i;

	m->scan &= ~BIT(SSP2_TYPE_PRESSURE);
	sim_run(test);
	KUNIT_EXPECT_EQ(test, m->hub.version, SIM_VERSION);
	KUNIT_EXPECT_EQ(test, m->starts, 1);
	KUNIT_EXPECT_EQ(test, m->axes, 7 + 7 + 5);
	KUNIT_EXPECT_EQ(test, m->extras, 2);
	KUNIT_EXPECT_NULL(test, m->hub.sensors[SSP2_PRESSURE].indio_dev);
	KUNIT_EXPECT_NOT_NULL(test, m->hub.sensors[SSP2_ACCEL].indio_dev);
	KUNIT_EXPECT_NOT_NULL(test, m->hub.prox_input);
	/* nobody asked: nothing runs */
	msleep(50);
	for (i = 0; i < SIM_TYPES; i++)
		KUNIT_EXPECT_EQ(test, m->count[i], 0);
	KUNIT_EXPECT_EQ(test, m->adds, 0);
}

static void hub_raw(struct kunit *test)
{
	struct sim *m = sim_run(test);
	ktime_t start;
	int val, i;

	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 0, &val), 0);
	KUNIT_EXPECT_EQ(test, val, 1000 + SSP2_TYPE_ACCEL);
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 1, &val), 0);
	KUNIT_EXPECT_EQ(test, val, -4096);
	/* quick for the first, slow for the rest */
	KUNIT_EXPECT_EQ(test, m->ms[SSP2_TYPE_ACCEL], 320);
	KUNIT_EXPECT_EQ(test, m->count[SSP2_TYPE_ACCEL], 1);

	start = ktime_get();
	for (i = 0; i < 100; i++)
		KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 2, &val), 0);
	KUNIT_EXPECT_LT(test, ktime_ms_delta(ktime_get(), start), 100);
	KUNIT_EXPECT_EQ(test, m->adds, 1);

	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_LIGHT, 0, &val), 0);
	KUNIT_EXPECT_EQ(test, val, 1000 + SSP2_TYPE_LIGHT);
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_GYRO, 0, &val), 0);
	KUNIT_EXPECT_EQ(test, val, 1000 + SSP2_TYPE_GYRO);
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_MAGN, 0, &val), 0);
	KUNIT_EXPECT_EQ(test, val, 1000 + SSP2_TYPE_MAGN);
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_PRESSURE, 0, &val), 0);

	/* off again when nobody reads */
	EVENTUALLY(test, m->removes == 5, 4000);
	KUNIT_EXPECT_EQ(test, m->count[SSP2_TYPE_ACCEL], 0);
	/* and what it said before is not given out as new */
	KUNIT_EXPECT_FALSE(test, m->hub.sensors[SSP2_ACCEL].fresh);
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 0, &val), 0);
	KUNIT_EXPECT_EQ(test, val, 1000 + SSP2_TYPE_ACCEL);
	KUNIT_EXPECT_EQ(test, m->starts, 1);
}

static void hub_proximity(struct kunit *test)
{
	struct sim *m = sim_run(test);
	struct input_dev *input = m->hub.prox_input;

	m->near = true;
	KUNIT_EXPECT_EQ(test, input->open(input), 0);
	EVENTUALLY(test, sim_switch(m), 500);
	m->near = false;
	EVENTUALLY(test, !sim_switch(m), 500);
	m->near = true;
	EVENTUALLY(test, sim_switch(m), 500);
	KUNIT_EXPECT_EQ(test, m->count[SSP2_TYPE_PROX], 1);

	/* closed while near: far for the next one, until the hub speaks */
	input->close(input);
	EVENTUALLY(test, m->count[SSP2_TYPE_PROX] == 0, 500);
	KUNIT_EXPECT_FALSE(test, sim_switch(m));
	KUNIT_EXPECT_EQ(test, input->open(input), 0);
	EVENTUALLY(test, sim_switch(m), 500);
	input->close(input);
}

static void hub_buffer(struct kunit *test)
{
	struct sim *m = sim_run(test);
	struct ssp2_sensor *s = &m->hub.sensors[SSP2_ACCEL];
	struct iio_dev *d = s->indio_dev;
	int val, val2;

	KUNIT_ASSERT_EQ(test, d->setup_ops->postenable(d), 0);
	EVENTUALLY(test, m->ms[SSP2_TYPE_ACCEL] == 80, 500);
	EVENTUALLY(test, READ_ONCE(s->fresh), 1000);

	/* the slowest that is fast enough */
	KUNIT_EXPECT_EQ(test, d->info->write_raw(d, &d->channels[0], 60, 0, IIO_CHAN_INFO_SAMP_FREQ), 0);
	EVENTUALLY(test, m->ms[SSP2_TYPE_ACCEL] == 10, 500);
	KUNIT_EXPECT_GT(test, d->info->read_raw(d, &d->channels[0], &val, &val2, IIO_CHAN_INFO_SAMP_FREQ), 0);
	KUNIT_EXPECT_EQ(test, val, 100);
	KUNIT_EXPECT_EQ(test, d->info->write_raw(d, &d->channels[0], 9999, 0, IIO_CHAN_INFO_SAMP_FREQ), 0);
	EVENTUALLY(test, m->ms[SSP2_TYPE_ACCEL] == 5, 500);
	KUNIT_EXPECT_EQ(test, d->info->write_raw(d, &d->channels[0], 0, 0, IIO_CHAN_INFO_SAMP_FREQ), -EINVAL);

	/* a reader beside it changes nothing, nor when he goes */
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 0, &val), 0);
	KUNIT_EXPECT_EQ(test, val, 1000 + SSP2_TYPE_ACCEL);
	msleep(1500);
	KUNIT_EXPECT_EQ(test, m->ms[SSP2_TYPE_ACCEL], 5);
	KUNIT_EXPECT_EQ(test, m->count[SSP2_TYPE_ACCEL], 1);
	KUNIT_EXPECT_EQ(test, m->adds, 1);

	KUNIT_EXPECT_EQ(test, d->setup_ops->predisable(d), 0);
	EVENTUALLY(test, m->count[SSP2_TYPE_ACCEL] == 0, 500);
}

static void hub_sleep(struct kunit *test)
{
	struct sim *m = sim_run(test);
	struct input_dev *input = m->hub.prox_input;
	int val;

	KUNIT_EXPECT_EQ(test, input->open(input), 0);
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 0, &val), 0);

	/* all off, and its interrupt armed */
	KUNIT_EXPECT_TRUE(test, ssp2_suspend(&m->hub, false));
	EVENTUALLY(test, m->suspended, 500);
	KUNIT_EXPECT_EQ(test, m->count[SSP2_TYPE_PROX], 0);
	KUNIT_EXPECT_EQ(test, m->count[SSP2_TYPE_ACCEL], 0);
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 0, &val), -EBUSY);
	ssp2_resume(&m->hub);
	EVENTUALLY(test, !m->suspended, 500);
	EVENTUALLY(test, m->count[SSP2_TYPE_PROX] == 1, 500);
	m->near = true;
	EVENTUALLY(test, sim_switch(m), 500);

	/* proximity may wake */
	KUNIT_EXPECT_TRUE(test, ssp2_suspend(&m->hub, true));
	EVENTUALLY(test, m->suspended, 500);
	KUNIT_EXPECT_EQ(test, m->count[SSP2_TYPE_PROX], 1);
	m->near = false;
	EVENTUALLY(test, !sim_switch(m), 500);
	ssp2_resume(&m->hub);
	EVENTUALLY(test, !m->suspended, 500);
	EVENTUALLY(test, m->count[SSP2_TYPE_ACCEL] == 1, 500);
	msleep(50);

	/* it does not answer: asleep all the same, silent, and back afterwards */
	m->mute = true;
	KUNIT_EXPECT_FALSE(test, ssp2_suspend(&m->hub, false));
	KUNIT_EXPECT_EQ(test, m->line_reset, 0);
	KUNIT_EXPECT_FALSE(test, m->irq_on);
	m->mute = false;
	ssp2_resume(&m->hub);
	EVENTUALLY(test, m->count[SSP2_TYPE_PROX] == 1, 3000);
	m->near = true;
	EVENTUALLY(test, sim_switch(m), 500);

	/*
	 * It crashes and does not come back, which has to be noticed although
	 * nobody asks it for anything. Then asleep while it is being reset
	 */
	m->no_start = true;
	m->crash = true;
	EVENTUALLY(test, READ_ONCE(m->hub.state) == SSP2_BOOTING, 4000);
	KUNIT_EXPECT_FALSE(test, ssp2_suspend(&m->hub, false));
	KUNIT_EXPECT_EQ(test, m->line_reset, 0);
	KUNIT_EXPECT_EQ(test, m->hub.state, SSP2_PARKED);
	m->no_start = false;
	ssp2_resume(&m->hub);
	EVENTUALLY(test, m->count[SSP2_TYPE_PROX] == 1, 5000);
	input->close(input);
}

static void hub_crash(struct kunit *test)
{
	struct sim *m = sim_run(test);
	struct input_dev *input = m->hub.prox_input;
	int val;

	KUNIT_EXPECT_EQ(test, input->open(input), 0);
	m->near = true;
	EVENTUALLY(test, sim_switch(m), 500);
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 0, &val), 0);

	m->crash = true;
	EVENTUALLY(test, m->starts >= 3, 3000);		/* its own start, and our reset */
	EVENTUALLY(test, m->count[SSP2_TYPE_PROX] == 1, 3000);
	KUNIT_EXPECT_EQ(test, m->axes, 7 + 7 + 5);
	EVENTUALLY(test, sim_switch(m), 500);

	/* taken away from the ear while the hub was out of its mind */
	m->far_unsaid = true;
	m->near = false;
	m->near_told = 0;
	m->crash = true;
	EVENTUALLY(test, !sim_switch(m), 3000);
	EVENTUALLY(test, m->count[SSP2_TYPE_PROX] == 1, 3000);
	m->near = true;
	EVENTUALLY(test, sim_switch(m), 500);
	m->near = false;
	EVENTUALLY(test, !sim_switch(m), 500);
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 0, &val), 0);
	KUNIT_EXPECT_EQ(test, val, 1000 + SSP2_TYPE_ACCEL);
	input->close(input);
}

/* it crashes again and again: that must end, or the battery will */
static void hub_crash_loop(struct kunit *test)
{
	struct sim *m = sim_run(test);
	struct iio_dev *d = m->hub.sensors[SSP2_GYRO].indio_dev;

	m->fragile = true;
	KUNIT_EXPECT_EQ(test, d->setup_ops->postenable(d), 0);
	EVENTUALLY(test, READ_ONCE(m->hub.state) == SSP2_DEAD, 20000);
	KUNIT_EXPECT_LE(test, m->starts, 13);
	KUNIT_EXPECT_EQ(test, m->line_reset, 0);
	KUNIT_EXPECT_EQ(test, d->setup_ops->predisable(d), 0);
}

static void hub_nonsense(struct kunit *test)
{
	struct sim *m = sim_run(test);
	struct input_dev *input = m->hub.prox_input;

	KUNIT_EXPECT_EQ(test, input->open(input), 0);
	EVENTUALLY(test, m->count[SSP2_TYPE_PROX] == 1, 500);
	/* a length that cannot be: the rest is never fetched */
	m->crashes = true;
	m->long_report = true;
	m->near = true;
	EVENTUALLY(test, m->starts >= 2, 5000);
	EVENTUALLY(test, m->count[SSP2_TYPE_PROX] == 1, 3000);
	EVENTUALLY(test, sim_switch(m), 1000);
	m->garbage = 2;
	m->near = false;
	EVENTUALLY(test, !sim_switch(m), 5000);
	input->close(input);
}

static void hub_deaf(struct kunit *test)
{
	struct sim *m = sim_run(test);
	struct input_dev *input = m->hub.prox_input;
	int val;

	KUNIT_EXPECT_EQ(test, input->open(input), 0);
	m->near = true;
	EVENTUALLY(test, sim_switch(m), 500);

	/* it hears nothing any more and does not come back */
	m->mute = true;
	m->no_start = true;
	KUNIT_EXPECT_NE(test, sim_value(m, SSP2_ACCEL, 0, &val), 0);
	EVENTUALLY(test, READ_ONCE(m->hub.state) == SSP2_DEAD, 40000);
	KUNIT_EXPECT_EQ(test, m->line_reset, 0);
	KUNIT_EXPECT_FALSE(test, m->irq_on);
	/* the screen must not stay dark */
	KUNIT_EXPECT_FALSE(test, sim_switch(m));
	KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 0, &val), -EIO);

	/* later it gets another chance, when somebody wants something */
	m->mute = false;
	m->no_start = false;
	m->hub.reset_since = jiffies - 20 * 60 * HZ;
	sim_value(m, SSP2_ACCEL, 0, &val);
	EVENTUALLY(test, READ_ONCE(m->hub.state) == SSP2_RUNNING, 5000);
	EVENTUALLY(test, sim_switch(m), 1000);
	input->close(input);
}

static void hub_absent(struct kunit *test)
{
	struct sim *m = test->priv;

	m->no_answer = true;
	KUNIT_EXPECT_EQ(test, ssp2_start(&m->hub), -ETIMEDOUT);
	KUNIT_EXPECT_EQ(test, m->line_reset, 0);
	KUNIT_EXPECT_EQ(test, m->starts, 3);
	KUNIT_EXPECT_EQ(test, m->adds + m->rates, 0);
}

static void hub_broken_sensor(struct kunit *test)
{
	struct sim *m = sim_run(test);
	struct input_dev *input = m->hub.prox_input;
	ktime_t start;
	int val, i;

	m->silent = SSP2_TYPE_ACCEL;
	for (i = 0; i < 3; i++)
		KUNIT_EXPECT_EQ(test, sim_value(m, SSP2_ACCEL, 0, &val), -ETIMEDOUT);
	/* from then on it neither delays the reader nor disturbs the others */
	start = ktime_get();
	for (i = 0; i < 10; i++)
		KUNIT_EXPECT_NE(test, sim_value(m, SSP2_ACCEL, 0, &val), 0);
	KUNIT_EXPECT_LT(test, ktime_ms_delta(ktime_get(), start), 500);
	KUNIT_EXPECT_EQ(test, m->starts, 2);
	KUNIT_EXPECT_EQ(test, input->open(input), 0);
	m->near = true;
	EVENTUALLY(test, sim_switch(m), 1000);
	input->close(input);

	m->silent = 0;
	EVENTUALLY(test, !sim_value(m, SSP2_ACCEL, 0, &val), 2000);
}

static int hub_reader(void *data)
{
	struct sim *m = data;
	int val;

	while (!kthread_should_stop()) {
		sim_value(m, SSP2_ACCEL, 0, &val);
		sim_value(m, SSP2_LIGHT, 0, &val);
		msleep(20);
	}
	return 0;
}

/* everything at once, for lockdep and KASAN; ends with all of it in use */
static void hub_stress(struct kunit *test)
{
	struct sim *m = sim_run(test);
	struct input_dev *input = m->hub.prox_input;
	struct iio_dev *d = m->hub.sensors[SSP2_GYRO].indio_dev;
	struct task_struct *reader;
	bool on;
	int i;

	reader = kthread_run(hub_reader, m, "ssp2-reader");
	KUNIT_ASSERT_FALSE(test, IS_ERR(reader));
	for (i = 0; i < 25; i++) {
		m->near = i & 1;
		input->open(input);
		on = !d->setup_ops->postenable(d);
		msleep(30);
		if (i % 10 == 9)
			m->crash = true;
		if (i % 5 == 4) {
			ssp2_suspend(&m->hub, i & 1);
			msleep(5);
			ssp2_resume(&m->hub);
		}
		if (on)
			d->setup_ops->predisable(d);
		input->close(input);
	}
	kthread_stop(reader);
	EVENTUALLY(test, READ_ONCE(m->hub.state) == SSP2_RUNNING, 10000);
	/* nothing was left on */
	EVENTUALLY(test, !m->count[SSP2_TYPE_PROX] && !m->count[SSP2_TYPE_GYRO] &&
		   !m->count[SSP2_TYPE_ACCEL] && !m->count[SSP2_TYPE_LIGHT], 3000);
	m->near = true;
	input->open(input);
	KUNIT_EXPECT_EQ(test, d->setup_ops->postenable(d), 0);
	EVENTUALLY(test, sim_switch(m), 1000);
	input->close(input);
	d->setup_ops->predisable(d);
}

static struct kunit_case parse_cases[] = {
	KUNIT_CASE(parse_header),
	KUNIT_CASE(parse_mixed),
	KUNIT_CASE(parse_batch),
	KUNIT_CASE(parse_bad),
	KUNIT_CASE_SLOW(parse_noise),
	{ }
};

static struct kunit_suite parse_suite = {
	.name = "ssp2-parse",
	.test_cases = parse_cases,
};

static struct kunit_case hub_cases[] = {
	KUNIT_CASE(hub_start),
	KUNIT_CASE_SLOW(hub_raw),
	KUNIT_CASE_SLOW(hub_proximity),
	KUNIT_CASE_SLOW(hub_buffer),
	KUNIT_CASE_SLOW(hub_sleep),
	KUNIT_CASE_SLOW(hub_crash),
	KUNIT_CASE_SLOW(hub_crash_loop),
	KUNIT_CASE_SLOW(hub_nonsense),
	KUNIT_CASE_SLOW(hub_deaf),
	KUNIT_CASE_SLOW(hub_absent),
	KUNIT_CASE_SLOW(hub_broken_sensor),
	KUNIT_CASE_SLOW(hub_stress),
	{ }
};

static struct kunit_suite hub_suite = {
	.name = "ssp2-hub",
	.init = sim_init,
	.exit = sim_exit,
	.test_cases = hub_cases,
};

kunit_test_suites(&parse_suite, &hub_suite);
