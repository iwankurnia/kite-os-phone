/* SPDX-License-Identifier: GPL-2.0-only */
/* Inside the SIPC driver */
#ifndef SIPC_INTERNAL_H
#define SIPC_INTERNAL_H

#include <linux/completion.h>
#include <linux/hrtimer.h>
#include <linux/kfifo.h>
#include <linux/miscdevice.h>
#include <linux/mutex.h>
#include <linux/netdevice.h>
#include <linux/skbuff.h>
#include <linux/spinlock.h>
#include <linux/tty_driver.h>
#include <linux/tty_port.h>
#include <linux/wait.h>
#include <linux/workqueue.h>

#include "samsung-sipc.h"

#define SIPC5_HDR_LEN		4
#define SIPC5_START		0xf8	/* upper bits of the first byte */
#define SIPC5_PADDING		0x04
#define SIPC5_EXT_MASK		0x03
#define SIPC5_EXT_LEN		0x02	/* 32-bit length */
#define SIPC5_EXT_MULTI		0x03	/* part of a message, a control byte follows */
#define SIPC5_MULTI_MORE	0x80
#define SIPC5_CH_BOOT		215
#define SIPC5_CH_FMT0		235	/* control messages: 235..244 */
#define SIPC5_CH_FMT9		244
#define SIPC5_CH_RFS0		245

enum { SIPC_UL, SIPC_DL };

/*
 * One direction of a link. Our own pointer (write for UL, read for DL) is
 * kept in @pos and only copied to shared memory: nothing the modem scribbles
 * over can move it. Its pointer is checked on every use.
 */
struct sipc_ring {
	u16 ch, len, buf_size;
	u16 pos;
	u16 *mine, *theirs;
	u32 *size;
	u8 *buf;
};

struct sipc_sbd {
	unsigned int num;
	struct sipc_ring ring[SIPC_MAX_LINKS][2];
};

int sipc_sbd_init(struct sipc_sbd *sbd, void *ipc, size_t ipc_size,
		  const struct sipc_config *cfg);
int sipc_ring_tx_space(struct sipc_ring *r);
u8 *sipc_ring_tx_slot(struct sipc_ring *r);
void sipc_ring_tx_commit(struct sipc_ring *r, u32 size_word);
int sipc_ring_rx(struct sipc_ring *r, const u8 **data, u32 *size_word);
void sipc_ring_rx_done(struct sipc_ring *r);

#define SIPC_MAGIC_IPC		0xaa
#define SIPC_MAGIC_BOOT		0x424f4f54	/* "BOOT" */
int sipc_map_reset(void *ipc, u32 magic, u32 access);
int sipc_boot_put(void *ipc, u32 word);
int sipc_boot_get(void *ipc, u32 *word);

enum sipc_state {
	SIPC_OFFLINE,
	SIPC_LOADING,
	SIPC_BOOTING,
	SIPC_ONLINE,
	SIPC_CRASHED,
};

#define SIPC_CHAN_STALLED	0	/* the queue is full, frames wait in the ring */

struct sipc_chan {
	struct sipc *s;
	unsigned int link;
	u8 ch;
	bool fmt;		/* deliver whole messages */
	struct miscdevice misc;
	atomic_t opened;
	struct mutex read_lock;
	struct mutex tx_lock;
	wait_queue_head_t wq;
	struct sk_buff_head rxq;
	unsigned long flags;
	/* taking frames apart; only the NAPI poll and a stopped link */
	u32 cont;		/* bytes of a long frame still to come */
	bool more;		/* the message goes on in the next frame */
	u8 msg_id;
	u32 parts_len;
	struct sk_buff_head parts;
	u64 dropped;
};

struct sipc {
	struct device *dev;
	const struct sipc_config *cfg;
	const struct sipc_ops *ops;
	void *priv;
	void *ipc;
	size_t ipc_size;

	struct mutex boot_lock;		/* hold, load, start */
	struct mutex map_lock;		/* the boot loader's ring gives way to the rings */
	bool main_up;			/* ... it has; under map_lock */
	void *load;
	size_t load_size;

	spinlock_t lock;		/* state, reason, cmds */
	enum sipc_state state;
	unsigned int state_seq;
	char reason[64];
	bool active;			/* the rings may be used */
	bool phone_started;
	bool init_end_sent;
	DECLARE_KFIFO(cmds, u8, 16);
	struct workqueue_struct *wq;
	struct work_struct cmd_work;
	struct work_struct down_work;
	struct completion boot_rx;
	struct completion online;
	wait_queue_head_t state_wq;

	struct sipc_sbd sbd;
	struct sipc_chan *chan[SIPC_MAX_LINKS];
	struct net_device *napi_dev;
	struct napi_struct napi;

	/* packet data */
	int data_link;			/* the ring we send on */
	spinlock_t data_lock;
	bool data_full;
	bool data_stopped;		/* by the modem */
	struct hrtimer data_timer;
	struct net_device __rcu *ndev[SIPC_MAX_PDN];

	/* AT port */
	struct miscdevice at_misc;
	struct mutex at_lock;
	bool at_open;
	struct tty_driver *tty_drv;
	struct tty_port tty_port;
	spinlock_t at_fifo_lock;
	DECLARE_KFIFO(at_fifo, u8, 4096);
	wait_queue_head_t at_wq;

	struct miscdevice boot_misc;
	struct dentry *debugfs;
	u64 bad_frames;
};

static inline bool sipc_active(struct sipc *s)
{
	return smp_load_acquire(&s->active);
}

int sipc_hold(struct sipc *s);
int sipc_start(struct sipc *s, u32 boot_size, u32 main_size, unsigned int sim_slots);
void sipc_opened(struct sipc *s);
void sipc_kick(struct sipc *s);
const char *sipc_state_name(enum sipc_state state);

int sipc_chan_add(struct sipc *s, unsigned int link);
void sipc_chan_remove(struct sipc_chan *c);
void sipc_chan_reset(struct sipc_chan *c);
int sipc_chan_poll(struct sipc *s, unsigned int link, int budget);
ssize_t sipc_chan_send(struct sipc_chan *c, const u8 *buf, size_t len, bool nonblock);

int sipc_net_add(struct sipc *s);
void sipc_net_remove(struct sipc *s);
int sipc_net_poll(struct sipc *s, unsigned int link, int budget);
void sipc_net_link(struct sipc *s);
void sipc_net_reset(struct sipc *s);
enum hrtimer_restart sipc_net_timer(struct hrtimer *t);

int sipc_tty_add(struct sipc *s);
void sipc_tty_remove(struct sipc *s);

#endif
