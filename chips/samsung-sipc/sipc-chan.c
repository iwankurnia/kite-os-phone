// SPDX-License-Identifier: GPL-2.0-only
/*
 * SIPC5 control channels: /dev/umts_ipc0 (Samsung's IPC messages), umts_rfs0
 * (the modem's files) and the like.
 *
 * A frame is {0xf8 | flags, channel, length} plus an optional byte or two and
 * the payload; see sipc5.h and modem_io_device.c in Samsung's modem_v1. What
 * the modem sends is not trusted: every length is checked against the buffer
 * it came in, on our copy of the frame.
 *
 * The devices named umts_ipc* give one whole message per read(). The others
 * are byte streams: their messages carry their own length.
 */
#include <linux/fs.h>
#include <linux/pm_wakeup.h>
#include <linux/poll.h>
#include <linux/sizes.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <linux/unaligned.h>

#include "sipc.h"

#define CHAN_QUEUE_MAX	1024	/* frames; more wait in the modem's ring */
#define CHAN_MSG_MAX	SZ_64K	/* a message is 16-bit sized */
#define CHAN_LONG_MAX	SZ_4M	/* a "long" frame of a stream */
#define CHAN_WAKE_MS	500	/* time for the daemon to pick a message up */

/* ---- from the modem ---- */

static void chan_deliver(struct sipc_chan *c, struct sk_buff *skb)
{
	if (!skb->len) {
		kfree_skb(skb);
		return;
	}
	skb_queue_tail(&c->rxq, skb);
	wake_up_interruptible(&c->wq);
	pm_wakeup_dev_event(c->s->dev, CHAN_WAKE_MS, false);
}

static void chan_drop_parts(struct sipc_chan *c)
{
	if (!skb_queue_empty(&c->parts))
		c->dropped++;
	__skb_queue_purge(&c->parts);
	c->parts_len = 0;
}

/* The last part has come: make one message of them. */
static void chan_join(struct sipc_chan *c)
{
	struct sk_buff *skb, *all;

	if (skb_queue_len(&c->parts) == 1) {
		all = __skb_dequeue(&c->parts);
	} else {
		all = alloc_skb(c->parts_len, GFP_ATOMIC | __GFP_NOWARN);
		if (!all) {
			chan_drop_parts(c);
			return;
		}
		while ((skb = __skb_dequeue(&c->parts))) {
			skb_put_data(all, skb->data, skb->len);
			consume_skb(skb);
		}
	}
	c->parts_len = 0;
	chan_deliver(c, all);
}

/* One buffer of the ring, copied to @skb. Takes the skb. */
static void chan_frame(struct sipc_chan *c, struct sk_buff *skb)
{
	const u8 *h = skb->data;
	unsigned int hdr = SIPC5_HDR_LEN;
	bool more = false;
	u8 id = 0;
	u32 len;

	if (c->cont) {
		/* the rest of a long frame, without a header */
		if (skb->len > c->cont)
			skb_trim(skb, c->cont);
		c->cont -= skb->len;
		more = c->more;
		id = c->msg_id;
		goto payload;
	}

	if (skb->len < SIPC5_HDR_LEN || (h[0] & SIPC5_START) != SIPC5_START ||
	    h[1] != c->ch)
		goto bad;
	len = get_unaligned_le16(h + 2);
	if ((h[0] & SIPC5_EXT_MASK) == SIPC5_EXT_MULTI) {
		hdr = 5;
		if (skb->len < hdr)
			goto bad;
		more = h[4] & SIPC5_MULTI_MORE;
		id = h[4] & ~SIPC5_MULTI_MORE;
	} else if ((h[0] & SIPC5_EXT_MASK) == SIPC5_EXT_LEN) {
		hdr = 6;
		if (skb->len < hdr)
			goto bad;
		len = get_unaligned_le32(h + 2);
	}
	if (len < hdr)
		goto bad;
	if (len > skb->len) {
		/* only a frame with a 32-bit length may go on in the next buffer */
		if (hdr != 6 || len > (c->fmt ? CHAN_MSG_MAX : CHAN_LONG_MAX))
			goto bad;
		c->cont = len - skb->len;
	} else {
		skb_trim(skb, len);	/* padding */
	}
	skb_pull(skb, hdr);
	if (c->fmt && !skb_queue_empty(&c->parts) && id != c->msg_id)
		chan_drop_parts(c);
	c->msg_id = id;
	c->more = more;

payload:
	if (!c->fmt) {
		chan_deliver(c, skb);
		return;
	}
	if (c->parts_len + skb->len > CHAN_MSG_MAX) {
		kfree_skb(skb);
		chan_drop_parts(c);
		return;
	}
	c->parts_len += skb->len;
	__skb_queue_tail(&c->parts, skb);
	if (!more && !c->cont)
		chan_join(c);
	return;

bad:
	c->s->bad_frames++;
	dev_warn_ratelimited(c->s->dev, "channel %u: bad frame %*ph (%u bytes)\n",
			     c->ch, min_t(int, skb->len, 8), h, skb->len);
	kfree_skb(skb);
}

/* Empty the ring of a control channel. Runs in the NAPI poll. */
int sipc_chan_poll(struct sipc *s, unsigned int link, int budget)
{
	struct sipc_ring *r = &s->sbd.ring[link][SIPC_DL];
	struct sipc_chan *c = s->chan[link];
	int done = 0;

	while (done < budget) {
		struct sk_buff *skb;
		const u8 *data;
		u32 word;
		int ret;

		if (c && atomic_read(&c->opened) &&
		    skb_queue_len_lockless(&c->rxq) >= CHAN_QUEUE_MAX) {
			set_bit(SIPC_CHAN_STALLED, &c->flags);
			/* pairs with chan_unstall(): one of us sees the other */
			smp_mb__after_atomic();
			if (skb_queue_len_lockless(&c->rxq) >= CHAN_QUEUE_MAX)
				break;
			clear_bit(SIPC_CHAN_STALLED, &c->flags);
		}

		ret = sipc_ring_rx(r, &data, &word);
		if (!ret)
			break;
		if (ret == -EIO) {
			sipc_crashed(s, "impossible ring pointer");
			break;
		}
		done++;
		if (ret == -EMSGSIZE) {
			s->bad_frames++;
		} else if (c && atomic_read(&c->opened)) {
			word &= 0xffff;
			skb = napi_alloc_skb(&s->napi, word);
			if (!skb)
				return budget;	/* try again soon; the frame stays */
			skb_put_data(skb, data, word);
			sipc_ring_rx_done(r);
			chan_frame(c, skb);
			continue;
		} else if (c) {
			/* nobody listens; do not take the rest for a continuation */
			chan_drop_parts(c);
			c->cont = 0;
			c->dropped++;
		}
		sipc_ring_rx_done(r);
	}
	return done;
}

static void chan_unstall(struct sipc_chan *c)
{
	/* pairs with sipc_chan_poll(): the queue got shorter before we look */
	smp_mb();
	if (test_bit(SIPC_CHAN_STALLED, &c->flags) &&
	    test_and_clear_bit(SIPC_CHAN_STALLED, &c->flags))
		sipc_kick(c->s);
}

/* The link is stopped and nobody polls: forget everything of the last run. */
void sipc_chan_reset(struct sipc_chan *c)
{
	/* a writer that saw the link up is done once we hold the lock */
	mutex_lock(&c->tx_lock);
	mutex_unlock(&c->tx_lock);
	skb_queue_purge(&c->rxq);
	__skb_queue_purge(&c->parts);
	c->parts_len = 0;
	c->cont = 0;
	c->more = false;
	clear_bit(SIPC_CHAN_STALLED, &c->flags);
}

/* ---- to the modem ---- */

/* One frame; waits for a free buffer, as the modem does not announce them. */
static int chan_send_frame(struct sipc_chan *c, const u8 *buf, u16 len, bool nonblock)
{
	struct sipc *s = c->s;
	struct sipc_ring *r = &s->sbd.ring[c->link][SIPC_UL];
	unsigned int tries = 0;
	u8 *slot;

	lockdep_assert_held(&c->tx_lock);
	for (;;) {
		if (!sipc_active(s))
			return -EIO;
		slot = sipc_ring_tx_slot(r);
		if (slot != ERR_PTR(-ENOSPC))
			break;
		if (nonblock)
			return -EAGAIN;
		if (++tries > 500)
			return -ETIMEDOUT;
		if (signal_pending(current))
			return -EINTR;
		usleep_range(1000, 2000);
	}
	if (IS_ERR(slot)) {
		sipc_crashed(s, "impossible ring pointer");
		return PTR_ERR(slot);
	}
	slot[0] = SIPC5_START;
	slot[1] = c->ch;
	put_unaligned_le16(len + SIPC5_HDR_LEN, slot + 2);
	memcpy(slot + SIPC5_HDR_LEN, buf, len);
	sipc_ring_tx_commit(r, len + SIPC5_HDR_LEN);
	s->ops->send(s->priv, SIPC_MSG_DATA);
	return 0;
}

ssize_t sipc_chan_send(struct sipc_chan *c, const u8 *buf, size_t len, bool nonblock)
{
	size_t max = c->s->cfg->links[c->link].ul_size - SIPC5_HDR_LEN;
	size_t done = 0;
	int ret = 0;

	if (!len)
		return 0;
	/* a message has to fit in one frame, a stream can be cut anywhere */
	if (c->fmt && len > max)
		return -EMSGSIZE;

	if (mutex_lock_interruptible(&c->tx_lock))
		return -ERESTARTSYS;
	while (done < len) {
		size_t n = min(len - done, max);

		ret = chan_send_frame(c, buf + done, n, nonblock);
		if (ret)
			break;
		done += n;
	}
	mutex_unlock(&c->tx_lock);
	return done ?: ret;
}

/* ---- /dev ---- */

static struct sipc_chan *chan_of(struct file *f)
{
	return f->private_data;
}

static int chan_open(struct inode *inode, struct file *f)
{
	struct sipc_chan *c = container_of(f->private_data, struct sipc_chan, misc);

	/* the chip's driver must not go away under an open file */
	if (!try_module_get(c->s->ops->owner))
		return -ENODEV;
	f->private_data = c;
	if (atomic_inc_return(&c->opened) == 1)
		skb_queue_purge(&c->rxq);	/* came in while the last user left */
	sipc_opened(c->s);
	return stream_open(inode, f);
}

static int chan_release(struct inode *inode, struct file *f)
{
	struct sipc_chan *c = chan_of(f);

	if (atomic_dec_and_test(&c->opened)) {
		skb_queue_purge(&c->rxq);
		chan_unstall(c);
	}
	module_put(c->s->ops->owner);
	return 0;
}

static bool chan_alive(struct sipc_chan *c)
{
	enum sipc_state st = READ_ONCE(c->s->state);

	return st == SIPC_BOOTING || st == SIPC_ONLINE;
}

/* 0 is the end: the modem is not running, and all it said has been read. */
static ssize_t chan_read(struct file *f, char __user *buf, size_t count, loff_t *pos)
{
	struct sipc_chan *c = chan_of(f);
	struct sk_buff *skb;
	ssize_t ret;

	if (!count)
		return 0;
	if (mutex_lock_interruptible(&c->read_lock))
		return -ERESTARTSYS;
	while (!(skb = skb_dequeue(&c->rxq))) {
		mutex_unlock(&c->read_lock);
		if (!chan_alive(c) && skb_queue_empty_lockless(&c->rxq))
			return 0;
		if (f->f_flags & O_NONBLOCK)
			return -EAGAIN;
		ret = wait_event_interruptible(c->wq, !skb_queue_empty_lockless(&c->rxq) ||
					       !chan_alive(c));
		if (ret)
			return ret;
		if (mutex_lock_interruptible(&c->read_lock))
			return -ERESTARTSYS;
	}
	count = min_t(size_t, count, skb->len);
	if (copy_to_user(buf, skb->data, count)) {
		skb_queue_head(&c->rxq, skb);
		ret = -EFAULT;
	} else {
		ret = count;
		if (count < skb->len) {
			skb_pull(skb, count);
			skb_queue_head(&c->rxq, skb);
		} else {
			consume_skb(skb);
		}
	}
	mutex_unlock(&c->read_lock);
	chan_unstall(c);
	return ret;
}

static ssize_t chan_write(struct file *f, const char __user *buf, size_t count, loff_t *pos)
{
	struct sipc_chan *c = chan_of(f);
	ssize_t ret;
	u8 *tmp;

	count = min_t(size_t, count, CHAN_MSG_MAX);
	if (!sipc_active(c->s))
		return -EIO;
	tmp = memdup_user(buf, count);
	if (IS_ERR(tmp))
		return PTR_ERR(tmp);
	ret = sipc_chan_send(c, tmp, count, f->f_flags & O_NONBLOCK);
	kfree(tmp);
	return ret;
}

static __poll_t chan_poll(struct file *f, poll_table *wait)
{
	struct sipc_chan *c = chan_of(f);
	__poll_t mask = 0;

	poll_wait(f, &c->wq, wait);
	if (!skb_queue_empty_lockless(&c->rxq))
		mask |= EPOLLIN | EPOLLRDNORM;
	if (sipc_active(c->s))
		mask |= EPOLLOUT | EPOLLWRNORM;
	return mask;
}

static const struct file_operations chan_fops = {
	.owner = THIS_MODULE,
	.open = chan_open,
	.release = chan_release,
	.read = chan_read,
	.write = chan_write,
	.poll = chan_poll,
};

int sipc_chan_add(struct sipc *s, unsigned int link)
{
	const struct sipc_link_cfg *l = &s->cfg->links[link];
	struct sipc_chan *c;
	int ret;

	c = kzalloc(sizeof(*c), GFP_KERNEL);
	if (!c)
		return -ENOMEM;
	c->s = s;
	c->link = link;
	c->ch = l->ch;
	c->fmt = l->ch >= SIPC5_CH_FMT0 && l->ch <= SIPC5_CH_FMT9;
	mutex_init(&c->read_lock);
	mutex_init(&c->tx_lock);
	init_waitqueue_head(&c->wq);
	skb_queue_head_init(&c->rxq);
	__skb_queue_head_init(&c->parts);

	c->misc.minor = MISC_DYNAMIC_MINOR;
	c->misc.name = l->name;
	c->misc.fops = &chan_fops;
	c->misc.parent = s->dev;
	c->misc.mode = 0600;
	ret = misc_register(&c->misc);
	if (ret) {
		kfree(c);
		return ret;
	}
	s->chan[link] = c;
	return 0;
}

void sipc_chan_remove(struct sipc_chan *c)
{
	if (!c)
		return;
	misc_deregister(&c->misc);
	c->s->chan[c->link] = NULL;
	skb_queue_purge(&c->rxq);
	__skb_queue_purge(&c->parts);
	kfree(c);
}
