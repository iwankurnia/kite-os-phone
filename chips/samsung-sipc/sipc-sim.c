// SPDX-License-Identifier: GPL-2.0-only
/*
 * A modem in software. It does what the boot loader and the firmware are known
 * to do, reading the ring descriptors as the firmware has to, from the shared
 * memory alone, and can be told to misbehave.
 */
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/module.h>
#include <linux/sizes.h>
#include <linux/unaligned.h>
#include <linux/vmalloc.h>

#include "sipc-sim.h"

/* Offsets the firmware works out from the global descriptor */
size_t sim_ptr(struct sim *m, unsigned int which, unsigned int link)
{
	return r32(m, SIM_DESC + 8) + (which * r32(m, SIM_DESC + 4) + link) * 2;
}

size_t sim_desc(struct sim *m, unsigned int link, int dir)
{
	return r32(m, SIM_DESC + 12 + link * 16 + dir * 8);
}

size_t sim_vec(struct sim *m, unsigned int link, int dir)
{
	return r32(m, SIM_DESC + 12 + link * 16 + dir * 8 + 4);
}

/* a "message" interrupt */
void sim_ring(struct sim *m, u16 msg)
{
	unsigned long flags;

	local_irq_save(flags);
	sipc_message(m->s, msg);
	local_irq_restore(flags);
}

void sim_cmd(struct sim *m, u8 cmd)
{
	sim_ring(m, SIPC_MSG_VALID | SIPC_MSG_CMD | cmd);
}

/* put a buffer into a ring to the AP; @word is its size word */
void sim_put(struct sim *m, unsigned int link, const void *data, size_t len, u32 word)
{
	u16 n = r16(m, sim_desc(m, link, SIPC_DL) + 12);
	u16 wp = r16(m, sim_ptr(m, 3, link));
	size_t vec = sim_vec(m, link, SIPC_DL);

	memcpy(m->ipc + r32(m, vec + wp * 4), data, len);
	w32(m, vec + (n + wp) * 4, word);
	smp_wmb();
	w16(m, sim_ptr(m, 3, link), (wp + 1) % n);
}

void sim_frame(struct sim *m, unsigned int link, u8 flags, const void *ext,
		      size_t ext_len, const void *data, size_t len)
{
	u8 *buf = m->frame;

	buf[0] = 0xf8 | flags;
	buf[1] = m->links[link].ch;
	put_unaligned_le16(4 + ext_len + len, buf + 2);
	memcpy(buf + 4, ext, ext_len);
	memcpy(buf + 4 + ext_len, data, len);
	sim_put(m, link, buf, 4 + ext_len + len, 4 + ext_len + len);
}

/* take a buffer from a ring to the modem */
int sim_get(struct sim *m, unsigned int link, u8 *out, u32 *word)
{
	u16 n = r16(m, sim_desc(m, link, SIPC_UL) + 12);
	u16 rp = r16(m, sim_ptr(m, 0, link));
	u16 wp = r16(m, sim_ptr(m, 1, link));
	size_t vec = sim_vec(m, link, SIPC_UL);

	if (rp == wp)
		return -ENOENT;
	smp_rmb();
	*word = r32(m, vec + (n + rp) * 4);
	memcpy(out, m->ipc + r32(m, vec + rp * 4), *word & 0xffff);
	w16(m, sim_ptr(m, 0, link), (rp + 1) % n);
	return *word & 0xffff;
}

static void sim_boot_say(struct sim *m, u32 word)
{
	u32 head = r32(m, 0x20);
	u8 f[8] = { 0xfc, 215, 8, 0 };

	put_unaligned_le32(word, f + 4);
	memcpy(m->ipc + 0x200000 + head, f, 8);
	smp_wmb();
	w32(m, 0x20, head + 8);
	sim_ring(m, SIPC_MSG_VALID | 3);
}

/* The modem's processor */
static int sim_cpu(void *arg)
{
	struct sim *m = arg;
	u32 tail = 0;
	u16 msg;

	while (!kthread_should_stop()) {
		wait_event_timeout(m->wq, kthread_should_stop() || !kfifo_is_empty(&m->in), 1);
		if (!READ_ONCE(m->running)) {
			tail = 0;
			while (kfifo_out_spinlocked(&m->in, &msg, 1, &m->lock))
				;
			continue;
		}
		/* the boot loader polls its ring */
		if (!m->mute && r32(m, 0) == 0x424f4f54 && r32(m, 0x18) >= tail + 8) {
			const u8 *f = m->ipc + 0x3000 + tail;
			u32 word;

			smp_rmb();
			word = get_unaligned_le32(f + 4);
			tail += 8;
			if (f[0] == 0xfc && f[1] == 215 && word == 0x900d) {
				sim_boot_say(m, m->wrong_answer ? 0xdead : 0xa00d);
			} else if (word == 0x9f00) {
				/* hasty: the main program is there before the answer is read */
				if (!m->hasty)
					sim_boot_say(m, 0xaf00);
				if (m->crash_early)
					sim_cmd(m, SIPC_CMD_CRASH_EXIT);
				else
					sim_cmd(m, SIPC_CMD_INIT_START);
			}
		}
		while (kfifo_out_spinlocked(&m->in, &msg, 1, &m->lock)) {
			if (!(msg & SIPC_MSG_CMD))
				m->data_bells++;
			else if ((msg & 0x3f) == SIPC_CMD_PIF_INIT_DONE)
				sim_cmd(m, SIPC_CMD_PHONE_START);
			else if ((msg & 0x3f) == SIPC_CMD_INIT_END) {
				WRITE_ONCE(m->init_end, true);
				if (m->online)
					m->online(m);
			}
		}
		if (m->init_end && m->work)
			m->work(m);
	}
	return 0;
}

/* ---- the chip's part ---- */

static void sim_send(void *p, u16 msg)
{
	struct sim *m = p;

	kfifo_in_spinlocked(&m->in, &msg, 1, &m->lock);
	wake_up(&m->wq);
}

static void sim_rx_irq(void *p, bool on) { }

static int sim_hold(void *p)
{
	struct sim *m = p;

	WRITE_ONCE(m->running, false);
	msleep(20);			/* the processor has seen it */
	m->init_end = false;
	m->holds++;
	return 0;
}

static void *sim_load_map(void *p, size_t *size)
{
	struct sim *m = p;

	*size = m->load_size;
	return m->load;
}

static void sim_load_unmap(void *p, void *mem) { }

static int sim_verify(void *p, u32 boot, u32 main)
{
	struct sim *m = p;

	if (m->bad_firmware || (m->good_firmware && !m->good_firmware(m, boot, main)))
		return -EKEYREJECTED;
	return 0;
}

static int sim_start(void *p, unsigned int slots)
{
	struct sim *m = p;

	m->starts++;
	m->sim_slots = slots;
	WRITE_ONCE(m->running, true);
	return 0;
}

static void sim_nop(void *p) { }
static void sim_prepare(void *p, void *ipc) { ((struct sim *)p)->prepared++; }
static void sim_stopped(void *p) { ((struct sim *)p)->stopped++; }
static void sim_show(void *p, struct seq_file *f) { }

static const struct sipc_ops sim_ops = {
	.owner = THIS_MODULE,
	.send = sim_send,
	.rx_irq = sim_rx_irq,
	.hold = sim_hold,
	.load_map = sim_load_map,
	.load_unmap = sim_load_unmap,
	.verify = sim_verify,
	.start = sim_start,
	.boot_ready = sim_nop,
	.booted = sim_nop,
	.online = sim_nop,
	.prepare = sim_prepare,
	.stopped = sim_stopped,
	.show = sim_show,
};

int sim_create(struct sim *m, struct device *dev, const struct sipc_config *cfg,
	       size_t load_size)
{
	init_waitqueue_head(&m->wq);
	spin_lock_init(&m->lock);
	INIT_KFIFO(m->in);
	m->links = cfg->links;
	m->load_size = load_size;
	m->load = vzalloc(load_size);
	m->ipc = vzalloc(SIM_IPC_SIZE);
	if (!m->load || !m->ipc)
		return -ENOMEM;
	/* what the last kernel left behind */
	memset(m->ipc, 0xa5, SZ_64K);

	m->s = sipc_register(dev, cfg, &sim_ops, m, m->ipc, SIM_IPC_SIZE);
	if (IS_ERR(m->s))
		return PTR_ERR(m->s);
	m->cpu = kthread_run(sim_cpu, m, "sipc-sim");
	return PTR_ERR_OR_ZERO(m->cpu);
}

void sim_destroy(struct sim *m)
{
	if (!IS_ERR_OR_NULL(m->s))
		sipc_unregister(m->s);
	if (!IS_ERR_OR_NULL(m->cpu))
		kthread_stop(m->cpu);
	vfree(m->load);
	vfree(m->ipc);
}
