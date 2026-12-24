// SPDX-License-Identifier: GPL-2.0-only
/*
 * Samsung SIPC5 link to a Shannon modem ("CP") in shared memory: starting and
 * stopping it, its commands, interrupts and crashes.
 *
 * Start-up, as in Samsung's modem_ctrl_ss310ap.c and link_device_shmem.c and
 * in the open boot code for the Galaxy S7 (libsamsung-ipc, herolte.c) and S10
 * (benoirczar-ml/galaxy-s10-shannon-modem-aarch64-nura):
 *
 *   daemon  SIPC_IOC_HOLD, writes BOOT, MAIN and NV, SIPC_IOC_START
 *   chip    firmware checked by the secure world, power on
 *   us      "BOOT" in the shared memory, words 0x900d and 0x9f00
 *   CP      0xa00d and 0xaf00, starts its main program, INIT_START
 *   us      ring descriptors, PIF_INIT_DONE
 *   CP      PHONE_START
 *   us      INIT_END, once the daemon has umts_ipc0 and umts_rfs0 open
 *
 * Who runs where: sipc_message(), sipc_crashed() and sipc_tx_flow() come from
 * hard interrupts. Received frames are handled in one NAPI poll; commands and
 * the clean-up after a crash in one ordered, freezable workqueue; everything
 * the daemon asks for under boot_lock.
 */
#include <linux/cleanup.h>
#include <linux/debugfs.h>
#include <linux/delay.h>
#include <linux/fs.h>
#include <linux/module.h>
#include <linux/device.h>
#include <linux/poll.h>
#include <linux/rtnetlink.h>
#include <linux/seq_file.h>
#include <linux/slab.h>
#include <linux/uaccess.h>

#include "sipc.h"
#include "sipc-uapi.h"

#define HANDSHAKE_TIMEOUT	msecs_to_jiffies(3000)
#define ONLINE_TIMEOUT		msecs_to_jiffies(15000)	/* MIF_INIT_TIMEOUT */

static BLOCKING_NOTIFIER_HEAD(sipc_notifiers);

int sipc_register_notifier(struct notifier_block *nb)
{
	return blocking_notifier_chain_register(&sipc_notifiers, nb);
}
EXPORT_SYMBOL_GPL(sipc_register_notifier);

int sipc_unregister_notifier(struct notifier_block *nb)
{
	return blocking_notifier_chain_unregister(&sipc_notifiers, nb);
}
EXPORT_SYMBOL_GPL(sipc_unregister_notifier);

/* ---- state ---- */

const char *sipc_state_name(enum sipc_state state)
{
	static const char * const name[] = {
		[SIPC_OFFLINE] = "offline",
		[SIPC_LOADING] = "loading",
		[SIPC_BOOTING] = "booting",
		[SIPC_ONLINE] = "online",
		[SIPC_CRASHED] = "crashed",
	};

	return name[state];
}

/* Under s->lock. The rings may only be used while booting or online. */
static void set_state(struct sipc *s, enum sipc_state state)
{
	WRITE_ONCE(s->state, state);
	WRITE_ONCE(s->state_seq, s->state_seq + 1);
	if (state != SIPC_BOOTING && state != SIPC_ONLINE)
		smp_store_release(&s->active, false);
	wake_up_interruptible(&s->state_wq);
}

static void change_state(struct sipc *s, enum sipc_state state)
{
	unsigned long flags;

	spin_lock_irqsave(&s->lock, flags);
	set_state(s, state);
	spin_unlock_irqrestore(&s->lock, flags);
}

static void tell(struct sipc *s, enum sipc_event event)
{
	char env[32];
	char *envp[] = { env, NULL };

	snprintf(env, sizeof(env), "SIPC_STATE=%s", sipc_state_name(READ_ONCE(s->state)));
	kobject_uevent_env(&s->dev->kobj, KOBJ_CHANGE, envp);
	blocking_notifier_call_chain(&sipc_notifiers, event, s->dev);
}

/* It went away by itself: the parts that need to sleep */
static void down_work(struct work_struct *w)
{
	struct sipc *s = container_of(w, struct sipc, down_work);
	unsigned int i;

	sipc_net_reset(s);
	sipc_net_link(s);
	for (i = 0; i < s->cfg->num_links; i++)
		if (s->chan[i])
			wake_up_interruptible(&s->chan[i]->wq);
	s->ops->stopped(s->priv);
	tell(s, SIPC_EVENT_STOPPED);
}

static void went_away(struct sipc *s, enum sipc_state state, const char *reason)
{
	unsigned long flags;

	spin_lock_irqsave(&s->lock, flags);
	if (s->state != SIPC_BOOTING && s->state != SIPC_ONLINE) {
		spin_unlock_irqrestore(&s->lock, flags);
		return;
	}
	strscpy(s->reason, reason);
	set_state(s, state);
	/* whoever waits for the start need not wait any longer */
	complete(&s->boot_rx);
	complete(&s->online);
	spin_unlock_irqrestore(&s->lock, flags);
	if (state == SIPC_CRASHED)
		dev_err(s->dev, "modem crashed: %s\n", reason);
	else
		dev_info(s->dev, "modem: %s\n", reason);
	queue_work(s->wq, &s->down_work);
}

void sipc_crashed(struct sipc *s, const char *reason)
{
	went_away(s, SIPC_CRASHED, reason);
}
EXPORT_SYMBOL_GPL(sipc_crashed);

/* It has ended its work and is off, after a power-off request. */
void sipc_switched_off(struct sipc *s)
{
	if (READ_ONCE(s->state) == SIPC_ONLINE)
		went_away(s, SIPC_OFFLINE, "switched off");
}
EXPORT_SYMBOL_GPL(sipc_switched_off);

/* ---- receiving ---- */

static int sipc_poll(struct napi_struct *napi, int budget)
{
	struct sipc *s = container_of(napi, struct sipc, napi);
	unsigned int i;
	int done = 0;

	for (i = 0; i < s->cfg->num_links && done < budget && sipc_active(s); i++) {
		if (s->cfg->links[i].data)
			done += sipc_net_poll(s, i, budget - done);
		else
			done += sipc_chan_poll(s, i, budget - done);
	}
	/*
	 * A frame that comes in after its ring was looked at has set the
	 * interrupt's pending bit; opening the mask delivers it.
	 */
	if (done < budget && napi_complete_done(napi, done))
		s->ops->rx_irq(s->priv, true);
	return done;
}

/* There is room again for frames that were left in a ring. */
void sipc_kick(struct sipc *s)
{
	local_bh_disable();
	if (sipc_active(s))
		napi_schedule(&s->napi);
	local_bh_enable();
}

/* The mailbox interrupt "message" */
void sipc_message(struct sipc *s, u16 msg)
{
	u8 cmd = msg & SIPC_MSG_CMD_MASK;

	if (!(msg & SIPC_MSG_VALID))
		return;
	if (msg & SIPC_MSG_CMD) {
		switch (cmd) {
		case SIPC_CMD_CRASH_RESET:
			sipc_crashed(s, "it reset itself");
			return;
		case SIPC_CMD_CRASH_EXIT:
			sipc_crashed(s, "it reported a crash");
			return;
		default:
			if (kfifo_in_spinlocked(&s->cmds, &cmd, 1, &s->lock))
				queue_work(s->wq, &s->cmd_work);
		}
	} else if (!sipc_active(s)) {
		complete(&s->boot_rx);
	}
	if (sipc_active(s) && napi_schedule_prep(&s->napi)) {
		s->ops->rx_irq(s->priv, false);
		__napi_schedule(&s->napi);
	}
}
EXPORT_SYMBOL_GPL(sipc_message);

/* ---- commands ---- */

static void send_cmd(struct sipc *s, enum sipc_cmd cmd)
{
	s->ops->send(s->priv, SIPC_MSG_VALID | SIPC_MSG_CMD | cmd);
}

/* Wait until nobody uses the rings any more. They must be inactive already. */
static void link_quiet(struct sipc *s)
{
	unsigned int i;

	smp_store_release(&s->active, false);
	napi_synchronize(&s->napi);
	sipc_net_reset(s);
	for (i = 0; i < s->cfg->num_links; i++)
		if (s->chan[i])
			sipc_chan_reset(s->chan[i]);
}

/* The main program is up and wants to know the rings. It may ask again. */
static void cmd_init_start(struct sipc *s)
{
	unsigned long flags;
	int ret;

	if (READ_ONCE(s->state) != SIPC_BOOTING || s->phone_started)
		return;
	link_quiet(s);
	mutex_lock(&s->map_lock);
	s->main_up = true;
	ret = sipc_sbd_init(&s->sbd, s->ipc, s->ipc_size, s->cfg);
	mutex_unlock(&s->map_lock);
	if (ret) {
		dev_err(s->dev, "the rings do not fit: %d\n", ret);
		sipc_crashed(s, "ring layout");
		return;
	}
	spin_lock_irqsave(&s->lock, flags);
	if (s->state == SIPC_BOOTING)
		smp_store_release(&s->active, true);
	spin_unlock_irqrestore(&s->lock, flags);
	if (sipc_active(s))
		send_cmd(s, SIPC_CMD_PIF_INIT_DONE);
}

static bool daemon_listens(struct sipc *s)
{
	unsigned int i, n = 0;

	for (i = 0; i < s->cfg->num_links; i++) {
		struct sipc_chan *c = s->chan[i];

		if (c && (c->ch == SIPC5_CH_FMT0 || c->ch == SIPC5_CH_RFS0) &&
		    atomic_read(&c->opened))
			n++;
	}
	return n == 2;
}

static void maybe_init_end(struct sipc *s)
{
	if (!s->phone_started || s->init_end_sent || !sipc_active(s) || !daemon_listens(s))
		return;
	s->ops->prepare(s->priv, s->ipc);
	s->init_end_sent = true;
	send_cmd(s, SIPC_CMD_INIT_END);
}

static void cmd_phone_start(struct sipc *s)
{
	unsigned long flags;
	bool online = false;

	if (s->phone_started) {
		/* it repeats this until INIT_END arrives */
		if (s->init_end_sent && sipc_active(s))
			send_cmd(s, SIPC_CMD_INIT_END);
		return;
	}
	if (!sipc_active(s))
		return;
	if (sipc_map_reset(s->ipc, SIPC_MAGIC_IPC, 1)) {
		sipc_crashed(s, "shared memory does not keep its contents");
		return;
	}
	spin_lock_irqsave(&s->lock, flags);
	if (s->state == SIPC_BOOTING) {
		s->phone_started = true;
		set_state(s, SIPC_ONLINE);
		online = true;
		complete(&s->online);
	}
	spin_unlock_irqrestore(&s->lock, flags);
	if (!online)
		return;
	/* here, so that it never comes after ops->stopped() */
	s->ops->online(s->priv);
	sipc_net_link(s);
	tell(s, SIPC_EVENT_ONLINE);
}

static void cmd_work(struct work_struct *w)
{
	struct sipc *s = container_of(w, struct sipc, cmd_work);
	u8 cmd;

	while (kfifo_out_spinlocked(&s->cmds, &cmd, 1, &s->lock)) {
		dev_dbg(s->dev, "command %#x in state %s\n", cmd,
			sipc_state_name(READ_ONCE(s->state)));
		switch (cmd) {
		case SIPC_CMD_INIT_START:
			cmd_init_start(s);
			break;
		case SIPC_CMD_PHONE_START:
			cmd_phone_start(s);
			break;
		default:
			dev_info(s->dev, "unknown command %#x from the modem\n", cmd);
		}
	}
	maybe_init_end(s);
}

/* A channel was opened */
void sipc_opened(struct sipc *s)
{
	queue_work(s->wq, &s->cmd_work);
}

/* ---- hold, load, start: under boot_lock ---- */

static void unload(struct sipc *s)
{
	if (s->load)
		s->ops->load_unmap(s->priv, s->load);
	s->load = NULL;
	s->load_size = 0;
}

/* Stop it for good; afterwards nothing of the last run is left. */
static int stop(struct sipc *s)
{
	bool was_up = READ_ONCE(s->state) == SIPC_ONLINE;
	int ret;

	unload(s);
	change_state(s, SIPC_OFFLINE);
	/* what it said until now is dealt with before the chip's part ends */
	flush_workqueue(s->wq);
	ret = s->ops->hold(s->priv);
	/* no interrupt can queue more now */
	flush_workqueue(s->wq);
	link_quiet(s);
	sipc_net_link(s);
	spin_lock_irq(&s->lock);
	kfifo_reset(&s->cmds);
	spin_unlock_irq(&s->lock);
	s->phone_started = false;
	s->init_end_sent = false;
	s->main_up = false;
	if (was_up)
		tell(s, SIPC_EVENT_STOPPED);
	return ret;
}

int sipc_hold(struct sipc *s)
{
	int ret;

	mutex_lock(&s->boot_lock);
	ret = stop(s);
	if (!ret) {
		s->load = s->ops->load_map(s->priv, &s->load_size);
		if (s->load)
			change_state(s, SIPC_LOADING);
		else
			ret = -ENOMEM;
	}
	mutex_unlock(&s->boot_lock);
	return ret;
}

/*
 * Say @word to the boot loader and wait for its answer. The main program may be
 * quicker than we are: once it has asked for the rings, their descriptors lie
 * where the boot loader's ring was, and there is nothing left to read or say.
 */
static int handshake(struct sipc *s, u32 word, u32 want)
{
	unsigned long end = jiffies + HANDSHAKE_TIMEOUT;
	u32 got;
	int ret;

	scoped_guard(mutex, &s->map_lock)
		ret = s->main_up ? 0 : sipc_boot_put(s->ipc, word);
	if (ret)
		return ret;
	for (;;) {
		enum sipc_state state = READ_ONCE(s->state);

		if (state != SIPC_BOOTING && state != SIPC_ONLINE)
			return -EIO;
		scoped_guard(mutex, &s->map_lock) {
			if (s->main_up)
				return 0;
			ret = sipc_boot_get(s->ipc, &got);
		}
		if (!ret)
			break;
		if (ret != -EAGAIN)
			return ret;
		if (time_after(jiffies, end))
			return -ETIMEDOUT;
		/* the answer comes with an interrupt; do not depend on it */
		wait_for_completion_timeout(&s->boot_rx, msecs_to_jiffies(20));
	}
	if (got != want) {
		dev_err(s->dev, "boot loader said %#x to %#x\n", got, word);
		return -EPROTO;
	}
	return 0;
}

static int start(struct sipc *s, u32 boot_size, u32 main_size, unsigned int sim_slots)
{
	const char *step;
	long left;
	int ret;

	unload(s);
	step = "the check of the firmware";
	ret = s->ops->verify(s->priv, boot_size, main_size);
	if (ret)
		goto err;

	reinit_completion(&s->boot_rx);
	reinit_completion(&s->online);
	change_state(s, SIPC_BOOTING);

	/* the boot loader must not find what was said to it last time */
	step = "the shared memory";
	ret = sipc_map_reset(s->ipc, 0, 0);
	if (ret)
		goto err;

	step = "power on";
	ret = s->ops->start(s->priv, sim_slots);
	if (ret)
		goto err;

	step = "the shared memory";
	ret = sipc_map_reset(s->ipc, SIPC_MAGIC_BOOT, 0);
	if (ret)
		goto err;
	s->ops->boot_ready(s->priv);

	step = "the boot loader";
	ret = handshake(s, 0x900d, 0xa00d);
	if (!ret)
		ret = handshake(s, 0x9f00, 0xaf00);
	if (ret)
		goto err;
	s->ops->booted(s->priv);

	step = "the main program";
	left = wait_for_completion_killable_timeout(&s->online, ONLINE_TIMEOUT);
	if (left <= 0) {
		ret = left ?: -ETIMEDOUT;
		goto err;
	}
	if (READ_ONCE(s->state) != SIPC_ONLINE) {
		ret = -EIO;
		goto err;
	}
	dev_info(s->dev, "modem online\n");
	return 0;

err:
	dev_err(s->dev, "start failed at %s: %d\n", step, ret);
	stop(s);
	return ret;
}

int sipc_start(struct sipc *s, u32 boot_size, u32 main_size, unsigned int sim_slots)
{
	int ret;

	mutex_lock(&s->boot_lock);
	if (s->state != SIPC_LOADING) {
		ret = -EBUSY;
	} else if (!boot_size || !main_size || boot_size > s->load_size ||
		   main_size > s->load_size - boot_size || sim_slots < 1 || sim_slots > 2) {
		ret = -EINVAL;
	} else {
		/* a start that is interrupted by sleep would time out */
		pm_stay_awake(s->dev);
		ret = start(s, boot_size, main_size, sim_slots);
		pm_relax(s->dev);
	}
	mutex_unlock(&s->boot_lock);
	return ret;
}

/* ---- /dev/umts_boot0 ---- */

struct boot_file {
	struct sipc *s;
	unsigned int seen;	/* the last state that was read */
};

static int boot_open(struct inode *inode, struct file *f)
{
	struct sipc *s = container_of(f->private_data, struct sipc, boot_misc);
	struct boot_file *b;

	b = kzalloc(sizeof(*b), GFP_KERNEL);
	if (!b)
		return -ENOMEM;
	if (!try_module_get(s->ops->owner)) {
		kfree(b);
		return -ENODEV;
	}
	b->s = s;
	b->seen = READ_ONCE(s->state_seq) - 1;	/* tell the present one, too */
	f->private_data = b;
	return 0;
}

static int boot_release(struct inode *inode, struct file *f)
{
	struct boot_file *b = f->private_data;
	struct sipc *s = b->s;

	/* loading was given up: do not keep 128 MiB mapped for it */
	if (f->f_mode & FMODE_WRITE) {
		mutex_lock(&s->boot_lock);
		if (s->state == SIPC_LOADING) {
			unload(s);
			change_state(s, SIPC_OFFLINE);
		}
		mutex_unlock(&s->boot_lock);
	}
	kfree(b);
	module_put(s->ops->owner);
	return 0;
}

static ssize_t boot_read(struct file *f, char __user *buf, size_t count, loff_t *pos)
{
	struct boot_file *b = f->private_data;
	struct sipc *s = b->s;
	unsigned long flags;
	char line[96];
	size_t len;
	int ret;

	if (READ_ONCE(s->state_seq) == b->seen) {
		if (f->f_flags & O_NONBLOCK)
			return -EAGAIN;
		ret = wait_event_interruptible(s->state_wq,
					       READ_ONCE(s->state_seq) != b->seen);
		if (ret)
			return ret;
	}
	spin_lock_irqsave(&s->lock, flags);
	b->seen = s->state_seq;
	if (s->state == SIPC_CRASHED)
		len = scnprintf(line, sizeof(line), "crashed: %s\n", s->reason);
	else
		len = scnprintf(line, sizeof(line), "%s\n", sipc_state_name(s->state));
	spin_unlock_irqrestore(&s->lock, flags);
	len = min(len, count);
	return copy_to_user(buf, line, len) ? -EFAULT : len;
}

static ssize_t boot_write(struct file *f, const char __user *buf, size_t count, loff_t *pos)
{
	struct boot_file *b = f->private_data;
	struct sipc *s = b->s;
	ssize_t ret;

	mutex_lock(&s->boot_lock);
	if (s->state != SIPC_LOADING) {
		/* the memory belongs to the modem: touching it is an abort */
		ret = -EBUSY;
	} else if (*pos < 0 || *pos >= s->load_size || count > s->load_size - *pos) {
		ret = -ENOSPC;
	} else if (copy_from_user(s->load + *pos, buf, count)) {
		ret = -EFAULT;
	} else {
		*pos += count;
		ret = count;
	}
	mutex_unlock(&s->boot_lock);
	return ret;
}

static long boot_ioctl(struct file *f, unsigned int cmd, unsigned long arg)
{
	struct boot_file *b = f->private_data;
	struct sipc_start st;

	if (!(f->f_mode & FMODE_WRITE))
		return -EPERM;
	switch (cmd) {
	case SIPC_IOC_HOLD:
		return sipc_hold(b->s);
	case SIPC_IOC_START:
		if (copy_from_user(&st, (void __user *)arg, sizeof(st)))
			return -EFAULT;
		if (st.reserved)
			return -EINVAL;
		return sipc_start(b->s, st.boot_size, st.main_size, st.sim_slots);
	}
	return -ENOTTY;
}

static __poll_t boot_poll(struct file *f, poll_table *wait)
{
	struct boot_file *b = f->private_data;

	poll_wait(f, &b->s->state_wq, wait);
	return READ_ONCE(b->s->state_seq) != b->seen ? EPOLLIN | EPOLLRDNORM : 0;
}

static const struct file_operations boot_fops = {
	.owner = THIS_MODULE,
	.open = boot_open,
	.release = boot_release,
	.read = boot_read,
	.write = boot_write,
	.unlocked_ioctl = boot_ioctl,
	.compat_ioctl = compat_ptr_ioctl,
	.poll = boot_poll,
	.llseek = noop_llseek,
};

/* ---- debugfs: sipc/status ---- */

static int status_show(struct seq_file *f, void *unused)
{
	struct sipc *s = f->private;
	unsigned int i;

	seq_printf(f, "state %s, rings %s, bad frames %llu\n",
		   sipc_state_name(READ_ONCE(s->state)),
		   sipc_active(s) ? "in use" : "not in use", s->bad_frames);
	if (s->reason[0])
		seq_printf(f, "last stop: %s\n", s->reason);
	for (i = 0; sipc_active(s) && i < s->sbd.num; i++) {
		const struct sipc_ring *u = &s->sbd.ring[i][SIPC_UL];
		const struct sipc_ring *d = &s->sbd.ring[i][SIPC_DL];
		struct sipc_chan *c = s->chan[i];

		seq_printf(f, "%2u ch %3u %-12s ul %4u/%4u of %4u, dl %4u/%4u of %4u, dropped %llu\n",
			   i, u->ch, s->cfg->links[i].name ?: "-",
			   READ_ONCE(*u->theirs), u->pos, u->len,
			   d->pos, READ_ONCE(*d->theirs), d->len, c ? c->dropped : 0);
	}
	s->ops->show(s->priv, f);
	return 0;
}
DEFINE_SHOW_ATTRIBUTE(status);

/* ---- sleep ---- */

/*
 * The daemon and the workqueue are frozen by now. The modem goes on; its next
 * message wakes the phone and is handled after the resume.
 */
int sipc_suspend(struct sipc *s)
{
	unsigned int i;

	if (READ_ONCE(s->state) == SIPC_BOOTING)
		return -EBUSY;
	rtnl_lock();
	for (i = 0; i < SIPC_MAX_PDN; i++)
		if (rcu_dereference_rtnl(s->ndev[i]))
			netif_device_detach(rcu_dereference_rtnl(s->ndev[i]));
	rtnl_unlock();
	return 0;
}
EXPORT_SYMBOL_GPL(sipc_suspend);

void sipc_resume(struct sipc *s)
{
	unsigned int i;

	rtnl_lock();
	for (i = 0; i < SIPC_MAX_PDN; i++)
		if (rcu_dereference_rtnl(s->ndev[i]))
			netif_device_attach(rcu_dereference_rtnl(s->ndev[i]));
	rtnl_unlock();
}
EXPORT_SYMBOL_GPL(sipc_resume);

/* ---- set-up ---- */

struct sipc *sipc_register(struct device *dev, const struct sipc_config *cfg,
			   const struct sipc_ops *ops, void *priv,
			   void *ipc, size_t ipc_size)
{
	struct sipc *s;
	unsigned int i;
	int ret;

	if (!cfg->num_links || cfg->num_links > SIPC_MAX_LINKS)
		return ERR_PTR(-EINVAL);
	s = kvzalloc(sizeof(*s), GFP_KERNEL);
	if (!s)
		return ERR_PTR(-ENOMEM);
	s->dev = dev;
	s->cfg = cfg;
	s->ops = ops;
	s->priv = priv;
	s->ipc = ipc;
	s->ipc_size = ipc_size;
	s->data_link = -1;
	for (i = 0; i < cfg->num_links; i++)
		if (cfg->links[i].data)
			s->data_link = i;	/* the last one: normal priority */
	if (s->data_link < 0) {
		ret = -EINVAL;
		goto err_free;
	}

	mutex_init(&s->boot_lock);
	mutex_init(&s->map_lock);
	spin_lock_init(&s->lock);
	spin_lock_init(&s->data_lock);
	INIT_KFIFO(s->cmds);
	INIT_WORK(&s->cmd_work, cmd_work);
	INIT_WORK(&s->down_work, down_work);
	init_completion(&s->boot_rx);
	init_completion(&s->online);
	init_waitqueue_head(&s->state_wq);
	hrtimer_setup(&s->data_timer, sipc_net_timer, CLOCK_MONOTONIC, HRTIMER_MODE_REL_SOFT);

	s->wq = alloc_ordered_workqueue("sipc", WQ_FREEZABLE | WQ_HIGHPRI);
	if (!s->wq) {
		ret = -ENOMEM;
		goto err_free;
	}
	s->napi_dev = alloc_netdev_dummy(0);
	if (!s->napi_dev) {
		ret = -ENOMEM;
		goto err_wq;
	}
	netif_napi_add(s->napi_dev, &s->napi, sipc_poll);
	napi_enable(&s->napi);

	for (i = 0; i < cfg->num_links; i++) {
		if (!cfg->links[i].name || cfg->links[i].data)
			continue;
		ret = sipc_chan_add(s, i);
		if (ret)
			goto err_chan;
	}
	ret = sipc_tty_add(s);
	if (ret)
		goto err_chan;

	s->boot_misc.minor = MISC_DYNAMIC_MINOR;
	s->boot_misc.name = "umts_boot0";
	s->boot_misc.fops = &boot_fops;
	s->boot_misc.parent = dev;
	s->boot_misc.mode = 0600;
	ret = misc_register(&s->boot_misc);
	if (ret)
		goto err_tty;

	s->debugfs = debugfs_create_dir("sipc", NULL);
	debugfs_create_file("status", 0400, s->debugfs, s, &status_fops);
	return s;

err_tty:
	sipc_tty_remove(s);
err_chan:
	for (i = 0; i < cfg->num_links; i++)
		sipc_chan_remove(s->chan[i]);
	napi_disable(&s->napi);
	netif_napi_del(&s->napi);
	free_netdev(s->napi_dev);
err_wq:
	destroy_workqueue(s->wq);
err_free:
	kvfree(s);
	return ERR_PTR(ret);
}
EXPORT_SYMBOL_GPL(sipc_register);

/*
 * No file is open: each holds a reference to the chip's module, and the chip's
 * driver cannot be unbound by hand.
 */
void sipc_unregister(struct sipc *s)
{
	unsigned int i;

	debugfs_remove(s->debugfs);
	misc_deregister(&s->boot_misc);
	sipc_tty_remove(s);
	mutex_lock(&s->boot_lock);
	stop(s);
	mutex_unlock(&s->boot_lock);
	sipc_net_remove(s);
	for (i = 0; i < s->cfg->num_links; i++)
		sipc_chan_remove(s->chan[i]);
	napi_disable(&s->napi);
	netif_napi_del(&s->napi);
	free_netdev(s->napi_dev);
	destroy_workqueue(s->wq);
	kvfree(s);
}
EXPORT_SYMBOL_GPL(sipc_unregister);

MODULE_DESCRIPTION("Samsung SIPC5 link to a Shannon modem");
MODULE_LICENSE("GPL");
