// SPDX-License-Identifier: GPL-2.0-only
/*
 * Packet data: rmnet0.. carry raw IP packets of the modem's channels 10..17.
 * All of them share one pair of rings towards the modem and two from it; the
 * size word of a buffer holds the channel in its upper half. See sbd_pio_tx(),
 * set_skb_priv() and rx_multi_pdp() in Samsung's modem_v1.
 */
#include <linux/if_arp.h>
#include <linux/ip.h>
#include <linux/device.h>
#include <linux/rtnetlink.h>

#include "sipc.h"

#define NET_POLL_NS	(1 * NSEC_PER_MSEC)	/* only while the ring is full */
#define NET_WAKE_MS	100

struct sipc_ndev {
	struct sipc *s;
	u8 ch;
};

static struct sipc_ring *data_ring(struct sipc *s)
{
	return &s->sbd.ring[s->data_link][SIPC_UL];
}

/* Stop or wake the queues of all devices. Any context. */
static void net_queues(struct sipc *s, bool stop)
{
	unsigned int i;

	rcu_read_lock();
	for (i = 0; i < SIPC_MAX_PDN; i++) {
		struct net_device *ndev = rcu_dereference(s->ndev[i]);

		if (!ndev)
			continue;
		if (stop)
			netif_stop_queue(ndev);
		else if (netif_running(ndev))
			netif_wake_queue(ndev);
	}
	rcu_read_unlock();
}

/* The modem asks for a pause, or ends it. Hard interrupt. */
void sipc_tx_flow(struct sipc *s, bool stop)
{
	WRITE_ONCE(s->data_stopped, stop);
	/* pairs with sipc_net_timer(): the last of us to look wakes the queues */
	smp_mb();
	if (stop)
		net_queues(s, true);
	else if (!READ_ONCE(s->data_full))
		net_queues(s, false);
}
EXPORT_SYMBOL_GPL(sipc_tx_flow);

/*
 * The modem does not say when it has emptied a buffer, so a full ring is
 * looked at every millisecond until there is room again.
 */
enum hrtimer_restart sipc_net_timer(struct hrtimer *t)
{
	struct sipc *s = container_of(t, struct sipc, data_timer);
	struct sipc_ring *r = data_ring(s);
	int space;

	if (!sipc_active(s))
		return HRTIMER_NORESTART;
	space = sipc_ring_tx_space(r);
	if (space >= 0 && space < r->len / 4) {
		hrtimer_forward_now(t, ns_to_ktime(NET_POLL_NS));
		return HRTIMER_RESTART;
	}
	WRITE_ONCE(s->data_full, false);
	/* pairs with sipc_tx_flow() */
	smp_mb();
	if (!READ_ONCE(s->data_stopped))
		net_queues(s, false);
	return HRTIMER_NORESTART;
}

static netdev_tx_t net_xmit(struct sk_buff *skb, struct net_device *ndev)
{
	struct sipc_ndev *n = netdev_priv(ndev);
	struct sipc *s = n->s;
	struct sipc_ring *r = data_ring(s);
	unsigned int len = skb->len;
	bool full = false;
	u8 *slot;

	spin_lock(&s->data_lock);
	if (!sipc_active(s) || READ_ONCE(s->state) != SIPC_ONLINE) {
		spin_unlock(&s->data_lock);
		goto drop;
	}
	if (!len || len > r->buf_size) {
		spin_unlock(&s->data_lock);
		goto drop;
	}
	slot = sipc_ring_tx_slot(r);
	if (IS_ERR(slot)) {
		if (slot == ERR_PTR(-ENOSPC))
			goto busy;
		spin_unlock(&s->data_lock);
		sipc_crashed(s, "impossible ring pointer");
		goto drop;
	}
	if (skb_copy_bits(skb, 0, slot, len)) {
		spin_unlock(&s->data_lock);
		goto drop;
	}
	sipc_ring_tx_commit(r, len | n->ch << 16);
	if (sipc_ring_tx_space(r) == 0) {
		full = true;
		WRITE_ONCE(s->data_full, true);
		net_queues(s, true);
		hrtimer_start(&s->data_timer, ns_to_ktime(NET_POLL_NS), HRTIMER_MODE_REL_SOFT);
	}
	spin_unlock(&s->data_lock);

	if (full || !netdev_xmit_more() || netif_queue_stopped(ndev))
		s->ops->send(s->priv, SIPC_MSG_DATA);
	dev_sw_netstats_tx_add(ndev, 1, len);
	consume_skb(skb);
	return NETDEV_TX_OK;

busy:
	/* another device filled the ring while this one was on its way */
	WRITE_ONCE(s->data_full, true);
	netif_stop_queue(ndev);
	hrtimer_start(&s->data_timer, ns_to_ktime(NET_POLL_NS), HRTIMER_MODE_REL_SOFT);
	spin_unlock(&s->data_lock);
	s->ops->send(s->priv, SIPC_MSG_DATA);
	return NETDEV_TX_BUSY;

drop:
	DEV_STATS_INC(ndev, tx_dropped);
	dev_kfree_skb_any(skb);
	return NETDEV_TX_OK;
}

static int net_open(struct net_device *ndev)
{
	struct sipc_ndev *n = netdev_priv(ndev);

	if (!READ_ONCE(n->s->data_full) && !READ_ONCE(n->s->data_stopped))
		netif_start_queue(ndev);
	else
		netif_stop_queue(ndev);
	return 0;
}

static int net_stop(struct net_device *ndev)
{
	netif_stop_queue(ndev);
	return 0;
}

static const struct net_device_ops net_ops = {
	.ndo_open = net_open,
	.ndo_stop = net_stop,
	.ndo_start_xmit = net_xmit,
};

static const struct device_type net_type = { .name = "wwan" };

static void net_setup(struct net_device *ndev)
{
	ndev->netdev_ops = &net_ops;
	ndev->type = ARPHRD_RAWIP;
	ndev->flags = IFF_POINTOPOINT | IFF_NOARP | IFF_MULTICAST;
	ndev->hard_header_len = 0;
	ndev->addr_len = 0;
	ndev->mtu = ETH_DATA_LEN;
	ndev->min_mtu = ETH_MIN_MTU;
	ndev->max_mtu = 2000;		/* the buffers hold 2048 */
	ndev->tx_queue_len = 1000;
	ndev->pcpu_stat_type = NETDEV_PCPU_STAT_TSTATS;
	SET_NETDEV_DEVTYPE(ndev, &net_type);
}

/* One ring of packets from the modem. Runs in the NAPI poll. */
int sipc_net_poll(struct sipc *s, unsigned int link, int budget)
{
	struct sipc_ring *r = &s->sbd.ring[link][SIPC_DL];
	int done = 0;

	while (done < budget) {
		struct net_device *ndev = NULL;
		struct sk_buff *skb = NULL;
		const u8 *data;
		unsigned int ch, len;
		u32 word;
		int ret;

		ret = sipc_ring_rx(r, &data, &word);
		if (!ret)
			break;
		if (ret == -EIO) {
			sipc_crashed(s, "impossible ring pointer");
			break;
		}
		done++;
		ch = (word >> 16) & 0xff;
		len = word & 0xffff;
		if (ret == 1 && len && ch >= SIPC_CH_PDN0 && ch < SIPC_CH_PDN0 + SIPC_MAX_PDN)
			ndev = rcu_dereference_bh(s->ndev[ch - SIPC_CH_PDN0]);
		if (ndev && netif_running(ndev))
			skb = napi_alloc_skb(&s->napi, len);
		if (skb)
			skb_put_data(skb, data, len);
		sipc_ring_rx_done(r);

		if (!skb) {
			if (ndev)
				DEV_STATS_INC(ndev, rx_dropped);
			else
				s->bad_frames++;
			continue;
		}
		switch (skb->data[0] >> 4) {
		case 4:
			skb->protocol = htons(ETH_P_IP);
			break;
		case 6:
			skb->protocol = htons(ETH_P_IPV6);
			break;
		default:
			DEV_STATS_INC(ndev, rx_errors);
			kfree_skb(skb);
			continue;
		}
		skb->dev = ndev;
		skb_reset_mac_header(skb);
		skb_reset_network_header(skb);
		dev_sw_netstats_rx_add(ndev, len);
		napi_gro_receive(&s->napi, skb);
	}
	if (done)
		pm_wakeup_dev_event(s->dev, NET_WAKE_MS, false);
	return done;
}

/* Show what became of the modem. Process context. */
void sipc_net_link(struct sipc *s)
{
	unsigned int i;
	bool up;

	/* the state, or the device, was written before we look at the other */
	smp_mb();
	rtnl_lock();
	up = READ_ONCE(s->state) == SIPC_ONLINE;
	for (i = 0; i < SIPC_MAX_PDN; i++) {
		struct net_device *ndev = rcu_dereference_rtnl(s->ndev[i]);

		if (!ndev)
			continue;
		if (up)
			netif_carrier_on(ndev);
		else
			netif_carrier_off(ndev);
	}
	rtnl_unlock();
	if (up)
		net_queues(s, false);
}

/* The rings are out of use; nothing may arm the timer again. */
void sipc_net_reset(struct sipc *s)
{
	spin_lock_bh(&s->data_lock);
	spin_unlock_bh(&s->data_lock);
	hrtimer_cancel(&s->data_timer);
	WRITE_ONCE(s->data_full, false);
	WRITE_ONCE(s->data_stopped, false);
}

int sipc_net_add(struct sipc *s)
{
	unsigned int i;
	int ret;

	for (i = 0; i < min(s->cfg->num_pdn, SIPC_MAX_PDN); i++) {
		struct net_device *ndev;
		struct sipc_ndev *n;
		char name[IFNAMSIZ];

		snprintf(name, sizeof(name), "rmnet%u", i);
		ndev = alloc_netdev(sizeof(*n), name, NET_NAME_PREDICTABLE, net_setup);
		if (!ndev) {
			ret = -ENOMEM;
			goto err;
		}
		n = netdev_priv(ndev);
		n->s = s;
		n->ch = SIPC_CH_PDN0 + i;
		SET_NETDEV_DEV(ndev, s->dev);
		netif_carrier_off(ndev);
		ret = register_netdev(ndev);
		if (ret) {
			free_netdev(ndev);
			goto err;
		}
		rcu_assign_pointer(s->ndev[i], ndev);
	}
	sipc_net_link(s);
	return 0;

err:
	sipc_net_remove(s);
	return ret;
}

void sipc_net_remove(struct sipc *s)
{
	struct net_device *ndev[SIPC_MAX_PDN];
	unsigned int i;

	for (i = 0; i < SIPC_MAX_PDN; i++)
		ndev[i] = rcu_replace_pointer(s->ndev[i], NULL, true);
	/* packets it may still hold together (GRO) belong to these devices */
	synchronize_net();
	napi_synchronize(&s->napi);
	for (i = 0; i < SIPC_MAX_PDN; i++) {
		if (!ndev[i])
			continue;
		unregister_netdev(ndev[i]);
		free_netdev(ndev[i]);
	}
}
