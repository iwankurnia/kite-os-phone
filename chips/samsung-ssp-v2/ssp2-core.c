// SPDX-License-Identifier: GPL-2.0-only
/*
 * Samsung sensor hub, second protocol: talking to the hub.
 *
 * How it goes (ssp_comm.c, ssp_dev.c of Samsung's drivers/sensorhub/stm_v2):
 *
 * A command: REQUEST low; the hub answers with READY low; 64 bytes; REQUEST
 * high; the hub takes READY back up. It does not say whether it understood.
 * GET alone is answered, by a message of its own.
 *
 * A message: the hub pulls INT low and waits until its header and the data have
 * been read. If nobody comes it tries three times more, about two seconds in
 * all, and then resets itself. So INT is never left unserved while the hub
 * runs: it wakes the phone if need be, and a hub that shall be quiet is told to
 * switch its sensors off, or is held in reset.
 *
 * While the hub waits in one of the two it does not start the other, which is
 * why a command may have to wait until the interrupt thread has read a message:
 * nobody may keep that thread from it, so it never takes hub->lock.
 *
 * After its start the hub says SSP2_MSG_RESET, once. It has forgotten all then:
 * which way the sensors face, the calibration, and what was switched on.
 */
#include <linux/cleanup.h>
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/jiffies.h>
#include <linux/ktime.h>
#include <linux/module.h>
#include <linux/slab.h>

#include "ssp2.h"

#define SSP2_LINE_MS		1500	/* as Samsung: 500 times 3 ms */
#define SSP2_ANSWER_MS		1000
#define SSP2_BOOT_MS		3000	/* SSP_SW_RESET_TIME */
#define SSP2_SAMPLE_MS		1000
#define SSP2_IDLE_MS		3000	/* iio-sensor-proxy asks every 0.7 or 0.8 s */

/* Give up after so many resets in this time; try again after as long */
#define SSP2_RESETS_MAX		6
#define SSP2_RESETS_TIME	(10 * 60 * HZ)

/* The slowest the hub can, and what a sensor starts with to be quick */
#define SSP2_SLOW_MS		320
#define SSP2_START_MS		20

static void ssp2_schedule_reset(struct ssp2_hub *hub)
{
	unsigned long flags;
	bool queue = false;

	spin_lock_irqsave(&hub->state_lock, flags);
	if (hub->state == SSP2_RUNNING && !hub->stopping) {
		hub->need_reset = true;
		queue = true;
	}
	spin_unlock_irqrestore(&hub->state_lock, flags);
	if (queue)
		queue_work(system_freezable_wq, &hub->work);
}

static int ssp2_wait_line(struct ssp2_hub *hub, enum ssp2_line line, int value)
{
	ktime_t start = ktime_get();

	for (;;) {
		/* the order matters: look once more after the time is up */
		s64 waited = ktime_ms_delta(ktime_get(), start);

		if (hub->bus->get(hub, line) == value)
			return 0;
		if (waited > SSP2_LINE_MS)
			return -ETIMEDOUT;
		/* normally well below a millisecond: it only has to wake up */
		if (waited < 5)
			usleep_range(100, 200);
		else
			usleep_range(2000, 3000);
	}
}

static int ssp2_send(struct ssp2_hub *hub, u8 cmd, u8 type, u8 sub, const void *data, size_t len)
{
	int ret, up;

	lockdep_assert_held(&hub->lock);
	if (WARN_ON_ONCE(len > SSP2_DATA_MAX))
		return -EINVAL;
	/* it is about to be reset: do not wait for it once more */
	scoped_guard(spinlock_irqsave, &hub->state_lock)
		if (hub->need_reset)
			return -EAGAIN;

	memset(hub->tx, 0, SSP2_COMMAND_SIZE);
	ssp2_put_header(hub->tx, cmd, type, sub, len);
	if (len)
		memcpy(hub->tx + SSP2_HEADER_SIZE, data, len);

	hub->bus->set(hub, SSP2_LINE_REQUEST, 0);
	ret = ssp2_wait_line(hub, SSP2_LINE_READY, 0);
	if (!ret) {
		guard(mutex)(&hub->transfer_lock);
		ret = hub->bus->write(hub, hub->tx, SSP2_COMMAND_SIZE);
	}
	hub->bus->set(hub, SSP2_LINE_REQUEST, 1);
	up = ssp2_wait_line(hub, SSP2_LINE_READY, 1);
	if (!ret)
		ret = up;

	if (ret) {
		dev_warn(hub->dev, "command %u for %u (%u): %d\n", cmd, type, sub, ret);
		/* nobody knows what it made of that, and it counts ADD and REMOVE */
		ssp2_schedule_reset(hub);
	}
	return ret;
}

/* Returns the length of the answer, which may be more than SIZE */
static int ssp2_get(struct ssp2_hub *hub, u8 type, u8 sub, void *buf, size_t size)
{
	int ret;

	reinit_completion(&hub->answered);
	scoped_guard(spinlock_irqsave, &hub->state_lock) {
		hub->request.type = type;
		hub->request.sub = sub;
		hub->request.buf = buf;
		hub->request.size = size;
		hub->request.len = 0;
		hub->request.waiting = true;
	}

	ret = ssp2_send(hub, SSP2_CMD_GET, type, sub, NULL, 0);
	if (!ret && !wait_for_completion_timeout(&hub->answered, msecs_to_jiffies(SSP2_ANSWER_MS)))
		ret = -ETIMEDOUT;

	/* from here on nobody writes to buf any more */
	scoped_guard(spinlock_irqsave, &hub->state_lock) {
		if (!hub->request.waiting)
			ret = hub->request.len;
		hub->request.waiting = false;
	}
	return ret;
}

/* --- messages, in the interrupt thread --- */

static void ssp2_answer(struct ssp2_hub *hub, const struct ssp2_header *h, const u8 *data)
{
	guard(spinlock_irqsave)(&hub->state_lock);
	/* one that comes too late belongs to nobody */
	if (!hub->request.waiting || hub->request.type != h->type || hub->request.sub != h->sub)
		return;
	memcpy(hub->request.buf, data, min_t(size_t, h->len, hub->request.size));
	hub->request.len = h->len;
	hub->request.waiting = false;
	complete(&hub->answered);
}

static void ssp2_on_reset(void *ctx)
{
	struct ssp2_hub *hub = ctx;
	bool crashed;

	scoped_guard(spinlock_irqsave, &hub->state_lock) {
		hub->boots++;
		crashed = hub->state == SSP2_RUNNING;
	}
	complete(&hub->booted);
	if (crashed) {
		dev_warn_ratelimited(hub->dev, "the hub has restarted by itself\n");
		ssp2_schedule_reset(hub);
	}
}

static void ssp2_on_sample(void *ctx, u8 type, const u8 *values, u32 age_us)
{
	struct ssp2_hub *hub = ctx;
	struct ssp2_sensor *s = NULL;
	unsigned long flags;
	bool good;
	int i;

	for (i = 0; i < SSP2_NUM_SENSORS; i++)
		if (hub->sensors[i].type == type)
			s = &hub->sensors[i];
	if (!s)
		return;

	spin_lock_irqsave(&s->sample_lock, flags);
	/* not running: sent before the hub heard that it is off */
	good = s->running;
	if (good && s->drop) {
		s->drop--;
		good = false;
	}
	if (good && ktime_before(ktime_get(), s->settled))
		good = false;
	if (good) {
		memcpy(s->values, values, ssp2_values_size(type));
		s->fresh = true;
		s->silent = 0;
	}
	spin_unlock_irqrestore(&s->sample_lock, flags);
	if (!good)
		return;

	if (type == SSP2_TYPE_PROX) {
		dev_dbg(hub->dev, "proximity: %u, light %u\n", values[0], values[1]);
		ssp2_report_prox(hub, values[0]);
		return;
	}
	wake_up_all(&s->wait);
	ssp2_push(s, values, age_us);
}

static void ssp2_on_gyro_cal(void *ctx, const u8 *cal)
{
	struct ssp2_hub *hub = ctx;

	/* it does this by itself while the phone lies still; it forgets it with a reset */
	guard(spinlock_irqsave)(&hub->state_lock);
	memcpy(hub->gyro_cal, cal, sizeof(hub->gyro_cal));
	hub->has_gyro_cal = true;
}

static void ssp2_on_text(void *ctx, const char *text, int len)
{
	struct ssp2_hub *hub = ctx;

	dev_dbg(hub->dev, "%*pE\n", len, text);
}

static void ssp2_on_callstack(void *ctx, const u8 *stack, unsigned int words)
{
	struct ssp2_hub *hub = ctx;

	/* little endian words; %ph prints 64 bytes at most, the top of it is enough */
	dev_warn_ratelimited(hub->dev, "the hub has crashed (firmware %u): %*ph\n",
			     hub->version, (int)min(4 * words, 64U), stack);
	/*
	 * Normally it restarts now and says so. If it does not, nobody would
	 * notice before the next command, and "near" would stay near until then:
	 * so send it one that changes nothing. No answer means a reset.
	 */
	scoped_guard(spinlock_irqsave, &hub->state_lock) {
		if (hub->state != SSP2_RUNNING || hub->stopping)
			return;
		hub->need_resume = true;
	}
	queue_work(system_freezable_wq, &hub->work);
}

static const struct ssp2_sink ssp2_sink = {
	.sample = ssp2_on_sample,
	.reset = ssp2_on_reset,
	.gyro_cal = ssp2_on_gyro_cal,
	.text = ssp2_on_text,
	.callstack = ssp2_on_callstack,
};

/* INT went low: fetch one message. TIME is for the samples in it */
void ssp2_interrupt(struct ssp2_hub *hub, s64 time)
{
	struct ssp2_header h;
	int ret;

	scoped_guard(mutex, &hub->transfer_lock) {
		if (hub->bus->get(hub, SSP2_LINE_INT))
			return;
		ret = hub->bus->read(hub, hub->rx, SSP2_HEADER_SIZE);
		if (!ret)
			ret = ssp2_get_header(hub->rx, &h);
		if (!ret && h.len)
			ret = hub->bus->read(hub, hub->rx, h.len);
	}
	if (ret) {
		dev_warn_ratelimited(hub->dev, "unreadable message: %d\n", ret);
		/* the hub sends the rest of it again and then resets itself */
		if (++hub->bad_frames >= 3) {
			hub->bad_frames = 0;
			ssp2_schedule_reset(hub);
		}
		return;
	}
	hub->bad_frames = 0;

	if (h.cmd == SSP2_CMD_GET) {
		ssp2_answer(hub, &h, hub->rx);
		return;
	}
	hub->event_time = time;
	ret = ssp2_parse(hub->rx, h.len, &ssp2_sink, hub);
	if (ret)
		dev_warn_ratelimited(hub->dev, "report of %u bytes, starts with %02x: %d\n",
				     h.len, hub->rx[0], ret);
}

/* --- sensors on and off --- */

/* How often somebody wants a sample; 0: nobody does */
static u16 ssp2_wanted_ms(struct ssp2_sensor *s)
{
	struct ssp2_hub *hub = s->hub;

	if (!s->present)
		return 0;
	if (s->type == SSP2_TYPE_PROX) {
		if (!s->open || (hub->asleep && !hub->prox_wakes))
			return 0;
		return 200;	/* what Samsung says; the hub reports changes at once */
	}
	if (hub->asleep)
		return 0;
	if (s->raw && s->buffered)
		return min(s->raw_ms, s->buffer_ms);
	if (s->raw)
		return s->raw_ms;
	return s->buffered ? s->buffer_ms : 0;
}

/*
 * After a sensor was switched on the hub repeats an old value, whatever it
 * was, until the chip has settled (seen in the firmware, 19010800: one for the
 * accelerometer; two, four or eight for the gyroscope by its rate), and takes
 * the registers of the others as they are, before the first measurement has
 * ended.
 */
static void ssp2_expect_old(struct ssp2_sensor *s, u16 ms)
{
	unsigned int settle_ms = 0;

	s->drop = 1;
	switch (s->type) {
	case SSP2_TYPE_GYRO:
		s->drop = ms <= 5 ? 8 : ms <= 20 ? 4 : 2;
		settle_ms = 80;
		break;
	case SSP2_TYPE_MAGN:
		s->drop = 2;
		break;
	case SSP2_TYPE_LIGHT:		/* 50 ms to collect light, and its gain to find */
	case SSP2_TYPE_PRESSURE:	/* ten times a second */
		settle_ms = 150;
		break;
	case SSP2_TYPE_PROX:		/* on change only: the first one counts */
		s->drop = 0;
		break;
	}
	s->settled = ktime_add_ms(ktime_get(), settle_ms);
}

static void ssp2_set_running(struct ssp2_sensor *s, u16 ms)
{
	guard(spinlock_irqsave)(&s->sample_lock);
	/* of those that only change their rate it is the gyroscope alone */
	if (ms && (!s->running || s->type == SSP2_TYPE_GYRO))
		ssp2_expect_old(s, ms);
	if (!ms || !s->running) {
		s->fresh = false;
		s->on_since = jiffies;
	}
	s->running = ms;
}

/* Tell the hub what is wanted of one sensor now */
int ssp2_update(struct ssp2_sensor *s)
{
	struct ssp2_hub *hub = s->hub;
	u16 ms = ssp2_wanted_ms(s);
	__le32 rate[2] = { cpu_to_le32(ms), 0 };
	int ret;

	lockdep_assert_held(&hub->lock);
	if (hub->state == SSP2_DEAD && ms && time_after(jiffies, hub->reset_since + SSP2_RESETS_TIME)) {
		scoped_guard(spinlock_irqsave, &hub->state_lock)
			hub->need_reset = !hub->stopping;
		queue_work(system_freezable_wq, &hub->work);
	}
	if (hub->state != SSP2_RUNNING)
		return ms ? -EIO : 0;
	if (ms == s->told_ms)
		return 0;

	if (!ms) {
		/* off for us, whether or not the hub hears it */
		ssp2_set_running(s, 0);
		s->told_ms = 0;
		return ssp2_send(hub, SSP2_CMD_REMOVE, s->type, 0, rate, 4);
	}

	if (s->type == SSP2_TYPE_PROX) {
		/*
		 * It says what is new to it. A "near" from before a reset or a
		 * sleep, whose end nobody heard of, would keep the screen dark.
		 */
		if (!s->told_ms)
			ssp2_report_prox(hub, false);
		ssp2_send(hub, SSP2_CMD_SET, s->type, SSP2_PROX_THRESHOLD,
			  hub->board->prox_threshold, sizeof(hub->board->prox_threshold));
	}
	ssp2_set_running(s, ms);
	ret = ssp2_send(hub, s->told_ms ? SSP2_CMD_RATE : SSP2_CMD_ADD, s->type, 0,
			rate, sizeof(rate));
	if (!ret)
		s->told_ms = ms;
	else if (!s->told_ms)
		ssp2_set_running(s, 0);
	return ret;
}

static void ssp2_update_all(struct ssp2_hub *hub)
{
	int i;

	for (i = 0; i < SSP2_NUM_SENSORS; i++)
		ssp2_update(&hub->sensors[i]);
}

static void ssp2_raw_idle(struct work_struct *work)
{
	struct ssp2_sensor *s = container_of(to_delayed_work(work), struct ssp2_sensor, raw_idle);

	guard(mutex)(&s->hub->lock);
	/* a reader came while this waited for the lock */
	if (delayed_work_pending(&s->raw_idle))
		return;
	s->raw = false;
	ssp2_update(s);
}

/* Nothing came. Is that the sensor's fault, or was it off for a part of the time? */
static void ssp2_judge_silence(struct ssp2_sensor *s)
{
	struct ssp2_hub *hub = s->hub;
	unsigned int silent;

	guard(mutex)(&hub->lock);
	if (!s->told_ms || time_before(jiffies, s->on_since + msecs_to_jiffies(SSP2_SAMPLE_MS)))
		return;
	scoped_guard(spinlock_irqsave, &s->sample_lock) {
		if (s->fresh || s->silent >= 2)
			return;
		silent = ++s->silent;
	}
	dev_warn(hub->dev, "sensor %u is on and silent\n", s->type);
	/* a reset once; for one broken chip not all shall suffer */
	if (silent == 1)
		ssp2_schedule_reset(hub);
}

/*
 * A sample for somebody who reads from sysfs. The sensor goes on at the first
 * read and off some seconds after the last one; in between, reading costs
 * nothing but a copy.
 */
int ssp2_read_values(struct ssp2_sensor *s, u8 *values)
{
	struct ssp2_hub *hub = s->hub;
	bool started = false;
	unsigned int silent;
	int ret;

	scoped_guard(mutex, &hub->lock) {
		if (hub->stopping || !s->present)
			return -ENODEV;
		if (hub->asleep)
			return -EBUSY;
		silent = s->silent;
		if (!s->raw) {
			s->raw = true;
			s->raw_ms = SSP2_START_MS;
			started = true;
		}
		ret = ssp2_update(s);
		mod_delayed_work(system_freezable_wq, &s->raw_idle, msecs_to_jiffies(hub->idle_ms));
	}
	if (!ret) {
		/* one that did not answer last time keeps nobody waiting again */
		ret = wait_event_interruptible_timeout(s->wait, READ_ONCE(s->fresh),
						       silent > 1 ? 0 : msecs_to_jiffies(SSP2_SAMPLE_MS));
		ret = ret > 0 ? 0 : ret ? ret : -ETIMEDOUT;
	}
	if (started) {
		guard(mutex)(&hub->lock);
		s->raw_ms = SSP2_SLOW_MS;
		if (s->raw)
			ssp2_update(s);
	}
	if (ret == -ETIMEDOUT)
		ssp2_judge_silence(s);
	if (ret)
		return ret;

	scoped_guard(spinlock_irqsave, &s->sample_lock)
		memcpy(values, s->values, ssp2_values_size(s->type));
	return 0;
}

/* --- start, reset, sleep --- */

static void ssp2_set_state(struct ssp2_hub *hub, enum ssp2_state state)
{
	guard(spinlock_irqsave)(&hub->state_lock);
	hub->state = state;
}

static void ssp2_irq(struct ssp2_hub *hub, bool on)
{
	if (hub->irq_on == on)
		return;
	hub->irq_on = on;
	hub->bus->irq(hub, on);
}

/* Held in reset it uses least, and is sure to be quiet */
static void ssp2_hold(struct ssp2_hub *hub, enum ssp2_state state)
{
	int i;

	ssp2_set_state(hub, state);
	ssp2_irq(hub, false);
	hub->bus->set(hub, SSP2_LINE_RESET, 0);
	for (i = 0; i < SSP2_NUM_SENSORS; i++) {
		ssp2_set_running(&hub->sensors[i], 0);
		hub->sensors[i].told_ms = 0;
	}
}

static int ssp2_setup(struct ssp2_hub *hub)
{
	const struct ssp2_board *b = hub->board;
	__le32 le[7], version = 0;
	__le64 scan = 0;
	u8 cal[6];
	bool has_cal;
	int i, ret;

	ret = ssp2_get(hub, SSP2_TYPE_HUB, SSP2_VERSION, &version, sizeof(version));
	if (ret != sizeof(version)) {
		dev_err(hub->dev, "the hub does not tell its version: %d\n", ret);
		return ret < 0 ? ret : -EPROTO;
	}
	hub->version = le32_to_cpu(version);

	ret = ssp2_get(hub, SSP2_TYPE_HUB, SSP2_SCAN, &scan, sizeof(scan));
	if (ret != sizeof(scan)) {
		dev_err(hub->dev, "the hub does not tell its sensors: %d\n", ret);
		return ret < 0 ? ret : -EPROTO;
	}
	for (i = 0; i < SSP2_NUM_SENSORS; i++)
		hub->sensors[i].present = le64_to_cpu(scan) & BIT_ULL(hub->sensors[i].type);

	/* which way the chips lie: the hub turns the axes itself */
	le[0] = cpu_to_le32(b->accel_position);
	ret = ssp2_send(hub, SSP2_CMD_SET, SSP2_TYPE_ACCEL, SSP2_AXIS, le, 4);
	if (!ret)
		ret = ssp2_send(hub, SSP2_CMD_SET, SSP2_TYPE_GYRO, SSP2_AXIS, le, 4);
	le[0] = cpu_to_le32(b->magn_position);
	if (!ret)
		ret = ssp2_send(hub, SSP2_CMD_SET, SSP2_TYPE_MAGN, SSP2_AXIS, le, 4);

	if (!ret && b->has_magn_matrix && hub->sensors[SSP2_MAGN].present)
		ret = ssp2_send(hub, SSP2_CMD_SET, SSP2_TYPE_MAGN, SSP2_MAGN_MATRIX,
				b->magn_matrix, sizeof(b->magn_matrix));
	if (!ret && b->has_light_coef && hub->sensors[SSP2_LIGHT].present) {
		for (i = 0; i < ARRAY_SIZE(b->light_coef); i++)
			le[i] = cpu_to_le32(b->light_coef[i]);
		ret = ssp2_send(hub, SSP2_CMD_SET, SSP2_TYPE_LIGHT, SSP2_LIGHT_COEF, le, sizeof(le));
	}

	scoped_guard(spinlock_irqsave, &hub->state_lock) {
		has_cal = hub->has_gyro_cal;
		memcpy(cal, hub->gyro_cal, sizeof(cal));
	}
	if (!ret && has_cal && hub->sensors[SSP2_GYRO].present)
		ret = ssp2_send(hub, SSP2_CMD_SET, SSP2_TYPE_GYRO, SSP2_CAL_DATA, cal, sizeof(cal));
	if (!ret)
		ret = ssp2_send(hub, SSP2_CMD_SET, SSP2_TYPE_HUB, SSP2_AP_RESUME, NULL, 0);
	return ret;
}

static int ssp2_boot(struct ssp2_hub *hub)
{
	int i, ret;

	lockdep_assert_held(&hub->lock);
	ssp2_hold(hub, SSP2_BOOTING);
	scoped_guard(spinlock_irqsave, &hub->state_lock) {
		hub->need_reset = false;
		hub->boots = 0;
	}
	reinit_completion(&hub->booted);
	hub->bad_frames = 0;
	hub->bus->set(hub, SSP2_LINE_REQUEST, 1);
	usleep_range(1000, 1200);
	/* before it can speak */
	ssp2_irq(hub, true);
	hub->bus->set(hub, SSP2_LINE_RESET, 1);

	if (!wait_for_completion_timeout(&hub->booted, msecs_to_jiffies(SSP2_BOOT_MS))) {
		dev_err(hub->dev, "the hub does not start\n");
		return -ETIMEDOUT;
	}
	ret = ssp2_setup(hub);
	if (ret)
		return ret;

	scoped_guard(spinlock_irqsave, &hub->state_lock) {
		/* once more meanwhile: then it has forgotten what it was told */
		if (hub->boots != 1)
			return -EAGAIN;
		hub->state = SSP2_RUNNING;
	}
	for (i = 0; i < SSP2_NUM_SENSORS; i++)
		if (hub->sensors[i].indio_dev && !hub->sensors[i].present)
			dev_warn(hub->dev, "sensor %u is gone\n", hub->sensors[i].type);
	return 0;
}

static void ssp2_give_up(struct ssp2_hub *hub, int error)
{
	ssp2_hold(hub, SSP2_DEAD);
	/* the wait before the next attempt begins now */
	hub->reset_since = jiffies;
	/* never leave the screen dark because of it */
	ssp2_report_prox(hub, false);
	dev_err(hub->dev, "the sensor hub does not work: %d\n", error);
}

/* One attempt. Too many within some time are enough, also of those that went well */
static int ssp2_revive(struct ssp2_hub *hub)
{
	if (time_after(jiffies, hub->reset_since + SSP2_RESETS_TIME)) {
		hub->reset_since = jiffies;
		hub->resets = 0;
	}
	if (hub->resets >= SSP2_RESETS_MAX) {
		ssp2_give_up(hub, -EIO);
		return -EIO;
	}
	hub->resets++;
	return ssp2_boot(hub);
}

static void ssp2_work(struct work_struct *work)
{
	struct ssp2_hub *hub = container_of(work, struct ssp2_hub, work);
	bool reset, resume;

	guard(mutex)(&hub->lock);
	if (hub->stopping || hub->asleep)
		return;		/* ssp2_resume() comes back to it */
	scoped_guard(spinlock_irqsave, &hub->state_lock) {
		reset = hub->need_reset;
		resume = hub->need_resume;
		hub->need_reset = false;
		hub->need_resume = false;
	}
	if (reset) {
		dev_info(hub->dev, "resetting the sensor hub\n");
		if (ssp2_revive(hub)) {
			if (hub->state == SSP2_DEAD)
				return;
			/* again, but others get their turn: a system sleep first of all */
			scoped_guard(spinlock_irqsave, &hub->state_lock)
				hub->need_reset = true;
			queue_work(system_freezable_wq, &hub->work);
			return;
		}
	} else if (resume) {
		ssp2_send(hub, SSP2_CMD_SET, SSP2_TYPE_HUB, SSP2_AP_RESUME, NULL, 0);
	}
	ssp2_update_all(hub);
}

/* Before a system sleep. Returns whether INT has to wake the phone */
bool ssp2_suspend(struct ssp2_hub *hub, bool prox_wakes)
{
	bool trouble;

	guard(mutex)(&hub->lock);
	hub->asleep = true;
	hub->prox_wakes = prox_wakes;
	if (hub->state == SSP2_BOOTING)		/* between two attempts */
		ssp2_hold(hub, SSP2_PARKED);
	if (hub->state != SSP2_RUNNING)
		return false;

	ssp2_update_all(hub);
	/* from now on it speaks up for proximity only */
	ssp2_send(hub, SSP2_CMD_SET, SSP2_TYPE_HUB, SSP2_AP_SUSPEND, NULL, 0);

	scoped_guard(spinlock_irqsave, &hub->state_lock)
		trouble = hub->need_reset;
	if (!trouble)
		return true;
	/* no reason to stay awake, but it must not wake us for nothing either */
	ssp2_hold(hub, SSP2_PARKED);
	return false;
}

void ssp2_resume(struct ssp2_hub *hub)
{
	guard(mutex)(&hub->lock);
	hub->asleep = false;
	scoped_guard(spinlock_irqsave, &hub->state_lock) {
		if (hub->state == SSP2_PARKED)
			hub->need_reset = true;
		else if (hub->state == SSP2_RUNNING)
			hub->need_resume = true;
		else
			return;
	}
	/* some handshakes: nothing the rest of the phone should wait for */
	queue_work(system_freezable_wq, &hub->work);
}

/*
 * The phone is switched off or restarted. Samsung resets the hub here; it
 * would then wait for somebody to read its greeting and restart every two
 * seconds, if it keeps its power.
 */
void ssp2_quiet(struct ssp2_hub *hub)
{
	ssp2_suspend(hub, false);
}

int ssp2_init(struct ssp2_hub *hub, struct device *dev, const struct ssp2_bus *bus,
	      const struct ssp2_board *board)
{
	static const u8 types[SSP2_NUM_SENSORS] = {
		[SSP2_ACCEL] = SSP2_TYPE_ACCEL,
		[SSP2_GYRO] = SSP2_TYPE_GYRO,
		[SSP2_MAGN] = SSP2_TYPE_MAGN,
		[SSP2_LIGHT] = SSP2_TYPE_LIGHT,
		[SSP2_PRESSURE] = SSP2_TYPE_PRESSURE,
		[SSP2_PROX] = SSP2_TYPE_PROX,
	};
	int i;

	hub->dev = dev;
	hub->bus = bus;
	hub->board = board;
	hub->state = SSP2_STOPPED;
	hub->idle_ms = SSP2_IDLE_MS;
	hub->reset_since = jiffies;
	mutex_init(&hub->lock);
	mutex_init(&hub->transfer_lock);
	spin_lock_init(&hub->state_lock);
	init_completion(&hub->booted);
	init_completion(&hub->answered);
	INIT_WORK(&hub->work, ssp2_work);

	/* each in cache lines of its own: they may go to DMA */
	hub->tx = devm_kzalloc(dev, SSP2_COMMAND_SIZE, GFP_KERNEL);
	hub->rx = devm_kzalloc(dev, SSP2_FRAME_MAX, GFP_KERNEL);
	if (!hub->tx || !hub->rx)
		return -ENOMEM;

	for (i = 0; i < SSP2_NUM_SENSORS; i++) {
		struct ssp2_sensor *s = &hub->sensors[i];

		s->hub = hub;
		s->type = types[i];
		s->buffer_ms = 80;
		spin_lock_init(&s->sample_lock);
		mutex_init(&s->push_lock);
		init_waitqueue_head(&s->wait);
		INIT_DELAYED_WORK(&s->raw_idle, ssp2_raw_idle);
	}
	return 0;
}

/* Start the hub and find its sensors. After an error it is held in reset */
int ssp2_start(struct ssp2_hub *hub)
{
	int tries = 3, ret;

	guard(mutex)(&hub->lock);
	hub->stopping = false;
	do {
		ret = ssp2_revive(hub);
	} while (ret && --tries);
	if (ret)
		ssp2_give_up(hub, ret);
	return ret;
}

/* After ssp2_unregister(): nobody wants anything any more */
void ssp2_stop(struct ssp2_hub *hub)
{
	int i;

	scoped_guard(mutex, &hub->lock) {
		scoped_guard(spinlock_irqsave, &hub->state_lock) {
			hub->stopping = true;
			hub->need_reset = false;
			hub->need_resume = false;
		}
		ssp2_hold(hub, SSP2_STOPPED);
	}
	cancel_work_sync(&hub->work);
	for (i = 0; i < SSP2_NUM_SENSORS; i++)
		cancel_delayed_work_sync(&hub->sensors[i].raw_idle);
}

MODULE_DESCRIPTION("Samsung sensor hub (STM32F410), second protocol");
MODULE_LICENSE("GPL");
