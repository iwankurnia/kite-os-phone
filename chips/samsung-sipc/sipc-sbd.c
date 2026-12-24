// SPDX-License-Identifier: GPL-2.0-only
/*
 * SIPC5 shared memory: the rings of "shared buffer descriptors" (SBD) used
 * while the modem runs, and the simple byte ring its boot loader reads.
 *
 * The layout is an interface with the modem's firmware. It follows Samsung's
 * link_device_memory_sbd.c, sbd.h and link_device_memory.h for the Galaxy A8
 * (2018), Copyright (C) 2010-2014 Samsung Electronics.
 *
 * The memory is mapped uncached ("write combining"), so ordering is all that
 * has to be taken care of: data before the pointer that announces it. The
 * modem is not a CPU of ours, hence the dma_*() barriers, not the smp_*().
 */
#include <linux/build_bug.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/sizes.h>
#include <linux/string.h>

#include "sipc.h"

#define DESC_OFFSET	SZ_2K
#define DESC_END	(SZ_64K - SZ_2K)	/* the last 2 KiB are Samsung's "srinfo" */
#define BUF_OFFSET	SZ_64K

struct sbd_ring_desc {
	u16 ch;
	u16 reserved;
	u16 direction;		/* 0 to the modem, 1 from it */
	u16 signaling;		/* 1: interrupts */
	u32 sig_mask;
	u16 length;
	u16 id;
	u16 buff_size;
	u16 payload_offset;
} __packed;

struct sbd_link_desc {
	u32 ul_rbd_offset;
	u32 ul_sbdv_offset;
	u32 dl_rbd_offset;
	u32 dl_sbdv_offset;
} __packed;

struct sbd_global_desc {
	u32 version;
	u32 num_links;
	u32 rbps_offset;
	struct sbd_link_desc link[SIPC_MAX_LINKS];
	struct sbd_ring_desc ring[SIPC_MAX_LINKS][2];
} __packed;

static_assert(sizeof(struct sbd_ring_desc) == 20);
static_assert(sizeof(struct sbd_global_desc) == 12 + 32 * 16 + 64 * 20);

/* Lay out the rings of all links and describe them to the modem. */
int sipc_sbd_init(struct sipc_sbd *sbd, void *ipc, size_t ipc_size,
		  const struct sipc_config *cfg)
{
	struct sbd_global_desc *g = ipc + DESC_OFFSET;
	size_t desc = DESC_OFFSET + sizeof(*g);
	size_t buf = BUF_OFFSET;
	unsigned int n = cfg->num_links, i, k, dir;
	u16 *ptrs;

	if (!n || n > SIPC_MAX_LINKS || ipc_size <= BUF_OFFSET)
		return -EINVAL;

	/* the modem must not find half a table */
	memset(ipc + DESC_OFFSET, 0, DESC_END - DESC_OFFSET);

	/* ul read, ul write, dl read, dl write: one array of n each */
	ptrs = ipc + desc;
	desc += 4 * n * sizeof(u16);

	g->version = 1;
	g->num_links = n;
	g->rbps_offset = (void *)ptrs - ipc;

	for (i = 0; i < n; i++) {
		const struct sipc_link_cfg *l = &cfg->links[i];

		for (dir = SIPC_UL; dir <= SIPC_DL; dir++) {
			struct sipc_ring *r = &sbd->ring[i][dir];
			struct sbd_ring_desc *d = &g->ring[i][dir];
			u16 *rp = &ptrs[(dir * 2) * n + i];
			u16 *wp = &ptrs[(dir * 2 + 1) * n + i];
			u32 *addr;

			r->ch = l->ch;
			r->len = dir == SIPC_UL ? l->ul_len : l->dl_len;
			r->buf_size = dir == SIPC_UL ? l->ul_size : l->dl_size;
			if (r->len < 2 || r->buf_size <= SIPC5_HDR_LEN)
				return -EINVAL;
			if (desc + r->len * 2 * sizeof(u32) > DESC_END ||
			    buf + (size_t)r->len * r->buf_size > ipc_size)
				return -ENOSPC;

			r->pos = 0;
			r->mine = dir == SIPC_UL ? wp : rp;
			r->theirs = dir == SIPC_UL ? rp : wp;
			addr = ipc + desc;
			desc += r->len * sizeof(u32);
			r->size = ipc + desc;
			desc += r->len * sizeof(u32);
			r->buf = ipc + buf;
			for (k = 0; k < r->len; k++)
				addr[k] = buf + (size_t)k * r->buf_size;
			buf += (size_t)r->len * r->buf_size;

			d->ch = l->ch;
			d->direction = dir;
			d->signaling = 1;
			d->sig_mask = SIPC_MSG_DATA;
			d->length = r->len;
			d->id = i;
			d->buff_size = r->buf_size;

			if (dir == SIPC_UL) {
				g->link[i].ul_rbd_offset = (void *)d - ipc;
				g->link[i].ul_sbdv_offset = (void *)addr - ipc;
			} else {
				g->link[i].dl_rbd_offset = (void *)d - ipc;
				g->link[i].dl_sbdv_offset = (void *)addr - ipc;
			}
		}
	}
	sbd->num = n;
	return 0;
}

/* Free buffers of a ring to the modem, or -EIO: its pointer makes no sense. */
int sipc_ring_tx_space(struct sipc_ring *r)
{
	u16 rp = READ_ONCE(*r->theirs);

	if (rp >= r->len)
		return -EIO;
	return (rp + r->len - r->pos - 1) % r->len;
}

/* The next free buffer. One sender at a time. */
u8 *sipc_ring_tx_slot(struct sipc_ring *r)
{
	int space = sipc_ring_tx_space(r);

	if (space <= 0)
		return ERR_PTR(space ?: -ENOSPC);
	/* the modem was done with the buffer before it moved its pointer */
	dma_rmb();
	return r->buf + (size_t)r->pos * r->buf_size;
}

void sipc_ring_tx_commit(struct sipc_ring *r, u32 size_word)
{
	WRITE_ONCE(r->size[r->pos], size_word);
	r->pos = (r->pos + 1) % r->len;
	/* the frame and its size before the pointer */
	dma_wmb();
	WRITE_ONCE(*r->mine, r->pos);
}

/*
 * The oldest frame from the modem: 1 with @data and @size_word set (the lower
 * 16 bits are the length, already checked), 0 if there is none, -EMSGSIZE if
 * its length is impossible, -EIO if the modem's pointer is.
 */
int sipc_ring_rx(struct sipc_ring *r, const u8 **data, u32 *size_word)
{
	u16 wp = READ_ONCE(*r->theirs);
	u32 word;

	if (wp >= r->len)
		return -EIO;
	if (wp == r->pos)
		return 0;
	/* the pointer before what it announces */
	dma_rmb();
	word = READ_ONCE(r->size[r->pos]);
	*size_word = word;
	*data = r->buf + (size_t)r->pos * r->buf_size;
	return (word & 0xffff) > r->buf_size ? -EMSGSIZE : 1;
}

void sipc_ring_rx_done(struct sipc_ring *r)
{
	r->pos = (r->pos + 1) % r->len;
	/* the frame has been read before the modem may reuse its buffer */
	dma_mb();
	WRITE_ONCE(*r->mine, r->pos);
}

/* ------------------------------------------------------------------------
 * The older map at the start of the memory. The boot loader talks through
 * its "raw" rings; later only the magic number matters.
 */
struct sipc_map {
	u32 magic;
	u32 access;
	u32 fmt_tx_head, fmt_tx_tail;
	u32 fmt_rx_head, fmt_rx_tail;
	u32 raw_tx_head, raw_tx_tail;
	u32 raw_rx_head, raw_rx_tail;
} __packed;

#define RAW_TX_OFFSET	0x3000
#define RAW_TX_SIZE	2084864
#define RAW_RX_OFFSET	0x200000
#define RAW_RX_SIZE	2097152

static_assert(sizeof(struct sipc_map) == SIPC_CLK_TABLE_OFFSET);
static_assert(RAW_TX_OFFSET + RAW_TX_SIZE == RAW_RX_OFFSET);

int sipc_map_reset(void *ipc, u32 magic, u32 access)
{
	struct sipc_map *m = ipc;

	WRITE_ONCE(m->access, 0);
	WRITE_ONCE(m->magic, 0);
	dma_wmb();
	WRITE_ONCE(m->fmt_tx_head, 0);
	WRITE_ONCE(m->fmt_tx_tail, 0);
	WRITE_ONCE(m->fmt_rx_head, 0);
	WRITE_ONCE(m->fmt_rx_tail, 0);
	WRITE_ONCE(m->raw_tx_head, 0);
	WRITE_ONCE(m->raw_tx_tail, 0);
	WRITE_ONCE(m->raw_rx_head, 0);
	WRITE_ONCE(m->raw_rx_tail, 0);
	dma_wmb();
	WRITE_ONCE(m->magic, magic);
	WRITE_ONCE(m->access, access);
	dma_mb();
	/* memory that does not hold what we write is not shared memory */
	return READ_ONCE(m->magic) == magic && READ_ONCE(m->access) == access ? 0 : -EIO;
}

/* One word for the boot loader. It polls: no interrupt. */
int sipc_boot_put(void *ipc, u32 word)
{
	struct sipc_map *m = ipc;
	u32 head = READ_ONCE(m->raw_tx_head);
	u8 frame[8] = { SIPC5_START | SIPC5_PADDING, SIPC5_CH_BOOT, sizeof(frame), 0,
			word, word >> 8, word >> 16, word >> 24 };

	/* a handful of words from an empty ring: it never wraps */
	if (head > RAW_TX_SIZE - sizeof(frame))
		return -EIO;
	memcpy(ipc + RAW_TX_OFFSET + head, frame, sizeof(frame));
	dma_wmb();
	WRITE_ONCE(m->raw_tx_head, head + sizeof(frame));
	dma_wmb();
	return 0;
}

int sipc_boot_get(void *ipc, u32 *word)
{
	struct sipc_map *m = ipc;
	u32 in = READ_ONCE(m->raw_rx_head);
	u32 out = READ_ONCE(m->raw_rx_tail);
	u8 frame[8];

	if (in > RAW_RX_SIZE || out > RAW_RX_SIZE - sizeof(frame) || in < out)
		return -EIO;
	if (in - out < sizeof(frame))
		return -EAGAIN;
	dma_rmb();
	memcpy(frame, ipc + RAW_RX_OFFSET + out, sizeof(frame));
	dma_mb();
	WRITE_ONCE(m->raw_rx_tail, out + sizeof(frame));
	if ((frame[0] & SIPC5_START) != SIPC5_START || frame[1] != SIPC5_CH_BOOT ||
	    frame[2] != sizeof(frame) || frame[3])
		return -EPROTO;
	*word = frame[4] | frame[5] << 8 | frame[6] << 16 | (u32)frame[7] << 24;
	return 0;
}
