// SPDX-License-Identifier: GPL-2.0-only
/* KUnit tests of the SIPC5 link, against the modem in software of sipc-sim.c */
#include <kunit/device.h>
#include <kunit/test.h>
#include <linux/delay.h>
#include <linux/ip.h>
#include <linux/module.h>
#include <linux/rtnetlink.h>
#include <linux/sizes.h>
#include <linux/unaligned.h>

#include "sipc-sim.h"

#define IPC_SIZE	SIM_IPC_SIZE
#define LOAD_SIZE	SZ_64K
#define DESC		SIM_DESC

/* the links of the Galaxy A8 (2018) */
static const struct sipc_link_cfg test_links[] = {
	{ "t_cass", 35, false, 16, 2048, 16, 2048 },
	{ "t_ipc0", 235, false, 16, 4096, 32, 4096 },
	{ NULL, 236, false, 16, 4096, 32, 4096 },
	{ "t_rfs0", 245, false, 16, 2048, 512, 2048 },
	{ NULL, 1, false, 32, 2048, 64, 2048 },
	{ NULL, 25, false, 16, 2048, 16, 2048 },
	{ NULL, 28, false, 16, 2048, 128, 2048 },
	{ NULL, 10, true, 256, 2048, 256, 2048 },
	{ NULL, 11, true, 512, 2048, 1024, 2048 },
};
#define L_IPC0	1
#define L_RFS0	3
#define L_DATA	8

static const struct sipc_config test_cfg = {
	.links = test_links,
	.num_links = ARRAY_SIZE(test_links),
	.num_pdn = 2,
};

static int sim_init(struct kunit *test)
{
	struct sim *m = kunit_kzalloc(test, sizeof(*m), GFP_KERNEL);
	struct device *dev;

	KUNIT_ASSERT_NOT_NULL(test, m);
	test->priv = m;
	dev = kunit_device_register(test, "sipc-sim");
	KUNIT_ASSERT_FALSE(test, IS_ERR(dev));
	KUNIT_ASSERT_EQ(test, sim_create(m, dev, &test_cfg, LOAD_SIZE), 0);
	return 0;
}

static void sim_exit(struct kunit *test)
{
	if (test->priv)
		sim_destroy(test->priv);
}

/* as if the daemon had opened the two devices */
static void listen(struct sipc *s, bool on)
{
	atomic_set(&s->chan[L_IPC0]->opened, on);
	atomic_set(&s->chan[L_RFS0]->opened, on);
	sipc_opened(s);
}

static void bring_up(struct kunit *test)
{
	struct sim *m = test->priv;

	listen(m->s, true);
	KUNIT_ASSERT_EQ(test, sipc_hold(m->s), 0);
	KUNIT_ASSERT_EQ(test, sipc_start(m->s, 100, 200, 2), 0);
	KUNIT_ASSERT_EQ(test, m->s->state, SIPC_ONLINE);
	flush_workqueue(m->s->wq);
}

static struct sk_buff *next_message(struct sipc_chan *c)
{
	struct sk_buff *skb;
	int i;

	for (i = 0; i < 200; i++) {
		skb = skb_dequeue(&c->rxq);
		if (skb)
			return skb;
		usleep_range(500, 1000);
	}
	return NULL;
}

static bool becomes(struct sipc *s, enum sipc_state state)
{
	int i;

	for (i = 0; i < 200 && READ_ONCE(s->state) != state; i++)
		usleep_range(500, 1000);
	flush_workqueue(s->wq);
	return READ_ONCE(s->state) == state;
}

/* ---- tests ---- */

static void test_boot(struct kunit *test)
{
	struct sim *m = test->priv;
	unsigned int i;
	size_t end = 0;

	KUNIT_EXPECT_EQ(test, sipc_start(m->s, 100, 200, 2), -EBUSY);	/* nothing loaded */
	bring_up(test);
	KUNIT_EXPECT_EQ(test, m->sim_slots, 2);
	KUNIT_EXPECT_EQ(test, m->prepared, 1);
	msleep(20);
	KUNIT_EXPECT_TRUE(test, m->init_end);
	KUNIT_EXPECT_EQ(test, r32(m, 0), 0xaa);
	KUNIT_EXPECT_EQ(test, r32(m, 4), 1);

	/* the numbers the firmware reads: version, links, pointers, sizes */
	KUNIT_EXPECT_EQ(test, r32(m, DESC), 1);
	KUNIT_EXPECT_EQ(test, r32(m, DESC + 4), 9);
	KUNIT_EXPECT_EQ(test, r32(m, DESC + 8), DESC + 1804);
	for (i = 0; i < 9; i++) {
		const struct sipc_link_cfg *l = &test_links[i];
		size_t ul = sim_desc(m, i, SIPC_UL), dl = sim_desc(m, i, SIPC_DL);

		KUNIT_EXPECT_EQ(test, r16(m, ul), l->ch);
		KUNIT_EXPECT_EQ(test, r16(m, ul + 4), 0);
		KUNIT_EXPECT_EQ(test, r16(m, ul + 12), l->ul_len);
		KUNIT_EXPECT_EQ(test, r16(m, ul + 14), i);
		KUNIT_EXPECT_EQ(test, r16(m, ul + 16), l->ul_size);
		KUNIT_EXPECT_EQ(test, r16(m, dl + 4), 1);
		KUNIT_EXPECT_EQ(test, r32(m, dl + 8), 0x81);
		KUNIT_EXPECT_EQ(test, r16(m, dl + 12), l->dl_len);
		/* the buffers follow each other without a gap or an overlap */
		if (!i)
			end = SZ_64K;
		KUNIT_EXPECT_EQ(test, r32(m, sim_vec(m, i, SIPC_UL)), end);
		end += l->ul_len * l->ul_size;
		KUNIT_EXPECT_EQ(test, r32(m, sim_vec(m, i, SIPC_DL)), end);
		end += l->dl_len * l->dl_size;
	}
	KUNIT_EXPECT_LE(test, end, IPC_SIZE);
}

/* INIT_END waits for the daemon */
static void test_daemon_late(struct kunit *test)
{
	struct sim *m = test->priv;

	KUNIT_ASSERT_EQ(test, sipc_hold(m->s), 0);
	KUNIT_ASSERT_EQ(test, sipc_start(m->s, 100, 200, 1), 0);
	msleep(20);
	KUNIT_EXPECT_FALSE(test, m->init_end);
	listen(m->s, true);
	msleep(50);
	KUNIT_EXPECT_TRUE(test, m->init_end);
}

static void test_start_failures(struct kunit *test)
{
	struct sim *m = test->priv;
	struct sipc *s = m->s;

	listen(s, true);
	KUNIT_ASSERT_EQ(test, sipc_hold(s), 0);
	KUNIT_EXPECT_EQ(test, sipc_start(s, 0, 200, 2), -EINVAL);
	KUNIT_EXPECT_EQ(test, sipc_start(s, LOAD_SIZE, 1, 2), -EINVAL);
	KUNIT_EXPECT_EQ(test, sipc_start(s, U32_MAX, U32_MAX, 2), -EINVAL);
	KUNIT_EXPECT_EQ(test, sipc_start(s, 100, 200, 3), -EINVAL);

	m->bad_firmware = true;
	KUNIT_EXPECT_EQ(test, sipc_start(s, 100, 200, 2), -EKEYREJECTED);
	KUNIT_EXPECT_EQ(test, m->starts, 0);
	KUNIT_EXPECT_EQ(test, s->state, SIPC_OFFLINE);
	m->bad_firmware = false;

	m->mute = true;
	KUNIT_ASSERT_EQ(test, sipc_hold(s), 0);
	KUNIT_EXPECT_EQ(test, sipc_start(s, 100, 200, 2), -ETIMEDOUT);
	m->mute = false;

	m->wrong_answer = true;
	KUNIT_ASSERT_EQ(test, sipc_hold(s), 0);
	KUNIT_EXPECT_EQ(test, sipc_start(s, 100, 200, 2), -EPROTO);
	m->wrong_answer = false;

	m->crash_early = true;
	KUNIT_ASSERT_EQ(test, sipc_hold(s), 0);
	KUNIT_EXPECT_EQ(test, sipc_start(s, 100, 200, 2), -EIO);
	KUNIT_EXPECT_EQ(test, s->state, SIPC_OFFLINE);
	m->crash_early = false;

	/* and none of it is in the way of a good start */
	bring_up(test);

	/* a main program that is up before the boot loader's answer was read */
	m->hasty = true;
	bring_up(test);
}

static void test_messages(struct kunit *test)
{
	struct sim *m = test->priv;
	struct sipc_chan *c;
	struct sk_buff *skb;
	u8 *msg = kunit_kmalloc(test, 4096, GFP_KERNEL);
	u8 *got = kunit_kmalloc(test, 4096, GFP_KERNEL);
	u32 word;
	int i;

	KUNIT_ASSERT_NOT_NULL(test, msg);
	KUNIT_ASSERT_NOT_NULL(test, got);
	bring_up(test);
	c = m->s->chan[L_IPC0];
	for (i = 0; i < 4096; i++)
		msg[i] = i * 7;

	/* more than once around the ring, both ways */
	for (i = 0; i < 100; i++) {
		size_t len = 7 + i * 11;

		sim_frame(m, L_IPC0, 0, NULL, 0, msg, len);
		sim_ring(m, SIPC_MSG_DATA);
		skb = next_message(c);
		KUNIT_ASSERT_NOT_NULL(test, skb);
		KUNIT_ASSERT_EQ(test, skb->len, len);
		KUNIT_ASSERT_MEMEQ(test, skb->data, msg, len);
		kfree_skb(skb);

		KUNIT_ASSERT_EQ(test, sipc_chan_send(c, msg, len, false), len);
		KUNIT_ASSERT_EQ(test, sim_get(m, L_IPC0, got, &word), len + 4);
		KUNIT_ASSERT_EQ(test, got[0], 0xf8);
		KUNIT_ASSERT_EQ(test, got[1], 235);
		KUNIT_ASSERT_EQ(test, get_unaligned_le16(got + 2), len + 4);
		KUNIT_ASSERT_MEMEQ(test, got + 4, msg, len);
	}

	/* a message in three parts */
	sim_frame(m, L_IPC0, 3, "\x85", 1, msg, 1000);
	sim_frame(m, L_IPC0, 3, "\x85", 1, msg + 1000, 1000);
	sim_frame(m, L_IPC0, 3, "\x05", 1, msg + 2000, 10);
	sim_ring(m, SIPC_MSG_DATA);
	skb = next_message(c);
	KUNIT_ASSERT_NOT_NULL(test, skb);
	KUNIT_EXPECT_EQ(test, skb->len, 2010);
	KUNIT_EXPECT_MEMEQ(test, skb->data, msg, 2010);
	kfree_skb(skb);

	/* too long for one frame: refused; a full ring: no wait if not wanted */
	KUNIT_EXPECT_EQ(test, sipc_chan_send(c, msg, 4093, false), -EMSGSIZE);
	for (i = 0; i < 15; i++)
		KUNIT_EXPECT_EQ(test, sipc_chan_send(c, msg, 4092, true), 4092);
	KUNIT_EXPECT_EQ(test, sipc_chan_send(c, msg, 10, true), -EAGAIN);
}

/* files: a byte stream in many frames, and long frames over several buffers */
static void test_stream(struct kunit *test)
{
	struct sim *m = test->priv;
	struct sipc_chan *c;
	struct sk_buff *skb;
	u8 *data, *buf = kunit_kmalloc(test, 2048, GFP_KERNEL);
	size_t total = 0, len = 50000;
	u32 word;
	int i;

	data = kunit_kmalloc(test, len, GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, data);
	KUNIT_ASSERT_NOT_NULL(test, buf);
	for (i = 0; i < len; i++)
		data[i] = i * 13 + (i >> 8);
	bring_up(test);
	c = m->s->chan[L_RFS0];

	/* {0xfa, channel, 32-bit length} once, then raw buffers */
	buf[0] = 0xfa;
	buf[1] = 245;
	put_unaligned_le32(len + 6, buf + 2);
	memcpy(buf + 6, data, 2042);
	sim_put(m, L_RFS0, buf, 2048, 2048);
	for (i = 2042; i < len; i += 2048) {
		size_t n = min_t(size_t, len - i, 2048);

		sim_put(m, L_RFS0, data + i, n, n);
	}
	sim_ring(m, SIPC_MSG_DATA);
	while (total < len) {
		skb = next_message(c);
		KUNIT_ASSERT_NOT_NULL(test, skb);
		KUNIT_ASSERT_LE(test, total + skb->len, len);
		KUNIT_ASSERT_MEMEQ(test, skb->data, data + total, skb->len);
		total += skb->len;
		kfree_skb(skb);
	}

	/* a normal frame is understood after it */
	sim_frame(m, L_RFS0, 0, NULL, 0, "tail", 4);
	sim_ring(m, SIPC_MSG_DATA);
	skb = next_message(c);
	KUNIT_ASSERT_NOT_NULL(test, skb);
	KUNIT_EXPECT_MEMEQ(test, skb->data, "tail", 4);
	kfree_skb(skb);

	/* to the modem: cut into frames that fit */
	KUNIT_EXPECT_EQ(test, sipc_chan_send(c, data, 5000, false), 5000);
	for (total = 0; (i = sim_get(m, L_RFS0, buf, &word)) > 0; total += i - 4) {
		KUNIT_ASSERT_LE(test, total + i - 4, 5000);
		KUNIT_EXPECT_MEMEQ(test, buf + 4, data + total, i - 4);
	}
	KUNIT_EXPECT_EQ(test, total, 5000);
}

static void test_garbage(struct kunit *test)
{
	struct sim *m = test->priv;
	struct sipc_chan *c;
	struct sk_buff *skb;
	u64 bad;

	bring_up(test);
	c = m->s->chan[L_IPC0];
	bad = m->s->bad_frames;

	sim_put(m, L_IPC0, "\xf8", 1, 1);				/* no header */
	sim_put(m, L_IPC0, "\x00\xeb\x08\x00....", 8, 8);		/* no start bits */
	sim_put(m, L_IPC0, "\xf8\xec\x08\x00....", 8, 8);		/* other channel */
	sim_put(m, L_IPC0, "\xf8\xeb\x03\x00....", 8, 8);		/* shorter than its header */
	sim_put(m, L_IPC0, "\xf8\xeb\xff\xff....", 8, 8);		/* longer than its buffer */
	sim_put(m, L_IPC0, "\xfa\xeb\xff\xff\xff\xff..", 8, 8);		/* absurd long frame */
	sim_put(m, L_IPC0, "\xfb\xeb\x05\x00", 4, 4);			/* control byte missing */
	sim_put(m, L_IPC0, "\xf8\xeb\x08\x00....", 8, 4097);		/* larger than a buffer */
	sim_put(m, L_IPC0, "\xf8\xeb\x08\x00....", 8, 0xffff);
	sim_frame(m, L_IPC0, 0, NULL, 0, "good", 4);
	sim_ring(m, SIPC_MSG_DATA);

	skb = next_message(c);
	KUNIT_ASSERT_NOT_NULL(test, skb);
	KUNIT_EXPECT_EQ(test, skb->len, 4);
	KUNIT_EXPECT_MEMEQ(test, skb->data, "good", 4);
	kfree_skb(skb);
	KUNIT_EXPECT_EQ(test, m->s->bad_frames - bad, 9);
	KUNIT_EXPECT_EQ(test, m->s->state, SIPC_ONLINE);

	/* it writes over our read pointer: we go by our own */
	w16(m, sim_ptr(m, 2, L_IPC0), 31);
	sim_frame(m, L_IPC0, 0, NULL, 0, "more", 4);
	sim_ring(m, SIPC_MSG_DATA);
	skb = next_message(c);
	KUNIT_ASSERT_NOT_NULL(test, skb);
	KUNIT_EXPECT_MEMEQ(test, skb->data, "more", 4);
	kfree_skb(skb);

	/* a pointer outside its ring is the end of it */
	w16(m, sim_ptr(m, 3, L_IPC0), 32);
	sim_ring(m, SIPC_MSG_DATA);
	KUNIT_EXPECT_TRUE(test, becomes(m->s, SIPC_CRASHED));
	KUNIT_EXPECT_EQ(test, sipc_chan_send(c, "x", 1, false), -EIO);

	bring_up(test);
	w16(m, sim_ptr(m, 0, L_IPC0), 0xffff);
	KUNIT_EXPECT_EQ(test, sipc_chan_send(c, "x", 1, false), -EIO);
	KUNIT_EXPECT_TRUE(test, becomes(m->s, SIPC_CRASHED));
}

/* The daemon does not read: frames wait in the ring and none is lost */
static void test_slow_reader(struct kunit *test)
{
	struct sim *m = test->priv;
	struct sipc_chan *c;
	struct sk_buff *skb;
	int i, sent = 0;

	bring_up(test);
	c = m->s->chan[L_RFS0];
	while (sent < 1500) {
		u16 wp = r16(m, sim_ptr(m, 3, L_RFS0)), rp = r16(m, sim_ptr(m, 2, L_RFS0));

		if ((wp + 1) % 512 == rp)
			break;
		sim_frame(m, L_RFS0, 0, NULL, 0, &sent, 4);
		sent++;
		if (!(sent % 64)) {
			sim_ring(m, SIPC_MSG_DATA);
			usleep_range(2000, 3000);
		}
	}
	sim_ring(m, SIPC_MSG_DATA);
	msleep(20);
	KUNIT_EXPECT_EQ(test, skb_queue_len(&c->rxq), 1024);
	KUNIT_EXPECT_TRUE(test, test_bit(SIPC_CHAN_STALLED, &c->flags));
	for (i = 0; i < sent; i++) {
		skb = next_message(c);
		KUNIT_ASSERT_NOT_NULL(test, skb);
		KUNIT_ASSERT_EQ(test, get_unaligned((int *)skb->data), i);
		kfree_skb(skb);
		if (test_and_clear_bit(SIPC_CHAN_STALLED, &c->flags))
			sipc_kick(m->s);
	}
}

static void test_crash_and_restart(struct kunit *test)
{
	struct sim *m = test->priv;
	int i;

	for (i = 1; i <= 3; i++) {
		bring_up(test);
		sim_frame(m, L_IPC0, 3, "\x81", 1, "half", 4);
		sim_ring(m, SIPC_MSG_DATA);
		sim_cmd(m, i & 1 ? SIPC_CMD_CRASH_EXIT : SIPC_CMD_CRASH_RESET);
		KUNIT_EXPECT_TRUE(test, becomes(m->s, SIPC_CRASHED));
		KUNIT_EXPECT_EQ(test, m->stopped, i);
		KUNIT_EXPECT_FALSE(test, sipc_active(m->s));
	}
	/* half a message of the last run does not end up in the next */
	bring_up(test);
	sim_frame(m, L_IPC0, 0, NULL, 0, "whole", 5);
	sim_ring(m, SIPC_MSG_DATA);
	{
		struct sk_buff *skb = next_message(m->s->chan[L_IPC0]);

		KUNIT_ASSERT_NOT_NULL(test, skb);
		KUNIT_EXPECT_EQ(test, skb->len, 5);
		kfree_skb(skb);
	}
	/* switched off is not a crash */
	sipc_switched_off(m->s);
	KUNIT_EXPECT_TRUE(test, becomes(m->s, SIPC_OFFLINE));
}

static u64 rx_packets(struct net_device *ndev)
{
	struct rtnl_link_stats64 st;

	return dev_get_stats(ndev, &st)->rx_packets;
}

static void test_packets(struct kunit *test)
{
	struct sim *m = test->priv;
	struct sipc *s = m->s;
	struct net_device *ndev;
	struct iphdr ip = { .version = 4, .ihl = 5, .ttl = 1, .protocol = 253 };
	struct sk_buff *skb;
	u8 *buf = kunit_kmalloc(test, 2048, GFP_KERNEL);
	u32 word;
	int i, n;

	KUNIT_ASSERT_NOT_NULL(test, buf);
	KUNIT_ASSERT_EQ(test, sipc_net_add(s), 0);
	ndev = rcu_dereference_protected(s->ndev[1], true);
	KUNIT_ASSERT_NOT_NULL(test, ndev);
	KUNIT_EXPECT_FALSE(test, netif_carrier_ok(ndev));
	bring_up(test);
	KUNIT_EXPECT_TRUE(test, netif_carrier_ok(ndev));
	rtnl_lock();
	KUNIT_EXPECT_EQ(test, dev_open(ndev, NULL), 0);
	rtnl_unlock();

	ip.tot_len = htons(sizeof(ip));
	memcpy(buf, &ip, sizeof(ip));
	for (i = 0; i < 10; i++)
		sim_put(m, L_DATA, buf, sizeof(ip), sizeof(ip) | 11 << 16);
	sim_put(m, L_DATA, buf, sizeof(ip), sizeof(ip) | 10 << 16);	/* rmnet0: down */
	sim_put(m, L_DATA, buf, sizeof(ip), sizeof(ip) | 99 << 16);	/* no such device */
	sim_put(m, L_DATA, buf, sizeof(ip), 11 << 16);			/* empty */
	sim_put(m, L_DATA, buf, sizeof(ip), 0xffff | 11 << 16);		/* too large */
	sim_put(m, L_DATA, "\xff\xff", 2, 2 | 11 << 16);		/* not IP */
	sim_ring(m, SIPC_MSG_DATA);
	msleep(50);
	KUNIT_EXPECT_EQ(test, rx_packets(ndev), 10);
	KUNIT_EXPECT_EQ(test, s->state, SIPC_ONLINE);

	/* fill the ring; the queue stops at the last buffer and starts again */
	for (n = 0; n < 600; n++) {
		netdev_tx_t ret;

		if (netif_queue_stopped(ndev))
			break;
		skb = alloc_skb(100, GFP_KERNEL);
		KUNIT_ASSERT_NOT_NULL(test, skb);
		skb_put_data(skb, &n, sizeof(n));
		local_bh_disable();
		ret = ndev->netdev_ops->ndo_start_xmit(skb, ndev);
		local_bh_enable();
		KUNIT_ASSERT_EQ(test, (int)ret, (int)NETDEV_TX_OK);
	}
	KUNIT_EXPECT_EQ(test, n, 511);
	for (i = 0; i < 511; i++) {
		KUNIT_ASSERT_EQ(test, sim_get(m, L_DATA, buf, &word), 4);
		KUNIT_ASSERT_EQ(test, word >> 16, 11);
		KUNIT_ASSERT_EQ(test, get_unaligned((int *)buf), i);
	}
	msleep(50);
	KUNIT_EXPECT_FALSE(test, netif_queue_stopped(ndev));

	/* the modem asks for a pause */
	sipc_tx_flow(s, true);
	KUNIT_EXPECT_TRUE(test, netif_queue_stopped(ndev));
	sipc_tx_flow(s, false);
	KUNIT_EXPECT_FALSE(test, netif_queue_stopped(ndev));

	sim_cmd(m, SIPC_CMD_CRASH_EXIT);
	KUNIT_EXPECT_TRUE(test, becomes(s, SIPC_CRASHED));
	KUNIT_EXPECT_FALSE(test, netif_carrier_ok(ndev));
	sipc_net_remove(s);
}

/* ---- the table of clock levels ---- */

struct ect_buf {
	u8 b[1024];
	size_t n;
};

static void e32(struct ect_buf *e, u32 v)
{
	put_unaligned_le32(v, e->b + e->n);
	e->n += 4;
}

static void estr(struct ect_buf *e, const char *s)
{
	e32(e, strlen(s));
	strcpy(e->b + e->n, s);
	e->n += ALIGN(strlen(s) + 1, 4);
}

static void test_clk_table(struct kunit *test)
{
	static const char * const name[] = { "dvfs_mif", "dvfs_int", "dvfs_cpucl0", "dvfs_cpucl1" };
	struct ect_buf *e = kunit_kzalloc(test, sizeof(*e), GFP_KERNEL);
	size_t block, where[4], cut;
	__le32 out[64];
	int i, k, ret;

	KUNIT_ASSERT_NOT_NULL(test, e);
	memcpy(e->b, "PARA0001", 8);
	e->n = 12;
	e32(e, 2);
	estr(e, "ASV");
	e32(e, 0);
	estr(e, "DVFS");
	block = e->n + 4;
	e32(e, block);
	e32(e, 3);
	e32(e, 0);
	e32(e, 4);
	for (i = 0; i < 4; i++) {
		estr(e, name[i]);
		where[i] = e->n;
		e32(e, 0);
	}
	for (i = 0; i < 4; i++) {
		put_unaligned_le32(e->n - block, e->b + where[i]);
		for (k = 0; k < 4; k++)
			e32(e, 0);
		e32(e, i & 1 ? 2 : 1);		/* both ways to name the clocks */
		e32(e, 1);
		e32(e, i + 1);
		if (i & 1)
			e32(e, 0x1234);
		else
			estr(e, "clock");
		for (k = i + 1; k > 0; k--) {
			e32(e, i * 1000 + k);
			e32(e, 1);
		}
	}

	ret = sipc_clk_table(e->b, e->n, out, sizeof(out));
	KUNIT_ASSERT_EQ(test, ret, 40 + (3 + 4 + 1 + 2) * 4);
	KUNIT_EXPECT_MEMEQ(test, (char *)out, "CT0", 4);
	KUNIT_EXPECT_EQ(test, le32_to_cpu(out[1]), 4);
	KUNIT_EXPECT_MEMEQ(test, (char *)&out[2], "CL0", 4);
	KUNIT_EXPECT_EQ(test, le32_to_cpu(out[3]), 3);
	KUNIT_EXPECT_MEMEQ(test, (char *)&out[6], "MIF", 4);
	KUNIT_EXPECT_EQ(test, le32_to_cpu(out[7]), 1);
	/* lowest level first */
	KUNIT_EXPECT_EQ(test, le32_to_cpu(out[10]), 2001);
	KUNIT_EXPECT_EQ(test, le32_to_cpu(out[12]), 2003);
	KUNIT_EXPECT_EQ(test, le32_to_cpu(out[17]), 1);

	/* cut short anywhere: an error, never a read past the end (KASAN) */
	for (cut = 0; cut < e->n; cut += 4) {
		u8 *part = kmemdup(e->b, cut ?: 1, GFP_KERNEL);

		KUNIT_ASSERT_NOT_NULL(test, part);
		KUNIT_EXPECT_LT(test, sipc_clk_table(part, cut, out, sizeof(out)), 0);
		kfree(part);
	}
	KUNIT_EXPECT_LT(test, sipc_clk_table(e->b, e->n, out, 60), 0);
}

static struct kunit_case sipc_cases[] = {
	KUNIT_CASE(test_boot),
	KUNIT_CASE(test_daemon_late),
	KUNIT_CASE_SLOW(test_start_failures),
	KUNIT_CASE(test_messages),
	KUNIT_CASE(test_stream),
	KUNIT_CASE(test_garbage),
	KUNIT_CASE(test_slow_reader),
	KUNIT_CASE(test_crash_and_restart),
	KUNIT_CASE(test_packets),
	KUNIT_CASE(test_clk_table),
	{ }
};

static struct kunit_suite sipc_suite = {
	.name = "samsung-sipc",
	.init = sim_init,
	.exit = sim_exit,
	.test_cases = sipc_cases,
};
kunit_test_suite(sipc_suite);
