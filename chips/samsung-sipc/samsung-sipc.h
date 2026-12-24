/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Samsung SIPC5 link to a Shannon modem ("CP") in shared memory: what the
 * driver of a chip gives to the common part and gets from it.
 *
 * The wire formats come from Samsung's kernel for the Galaxy A8 (2018),
 * drivers/misc/modem_v1 (Copyright (C) 2010-2014 Samsung Electronics, GPL-2.0).
 */
#ifndef SAMSUNG_SIPC_H
#define SAMSUNG_SIPC_H

#include <linux/bits.h>
#include <linux/notifier.h>
#include <linux/types.h>

struct device;
struct module;
struct seq_file;
struct sipc;

/* The 16-bit message in the mailbox (link_device_memory.h) */
#define SIPC_MSG_VALID		BIT(7)
#define SIPC_MSG_CMD		BIT(6)
#define SIPC_MSG_CMD_MASK	GENMASK(5, 0)
#define SIPC_MSG_DATA		(SIPC_MSG_VALID | BIT(0))

enum sipc_cmd {
	SIPC_CMD_INIT_START	= 0x01,	/* CP: ready for the ring descriptors */
	SIPC_CMD_INIT_END	= 0x02,	/* AP: the daemon listens, go ahead */
	SIPC_CMD_KERNEL_PANIC	= 0x06,
	SIPC_CMD_CRASH_RESET	= 0x07,
	SIPC_CMD_PHONE_START	= 0x08,	/* CP: rings accepted */
	SIPC_CMD_CRASH_EXIT	= 0x09,
	SIPC_CMD_PIF_INIT_DONE	= 0x0d,	/* AP: descriptors written */
};

/* What happened to the modem; see sipc_register_notifier() */
enum sipc_event {
	SIPC_EVENT_ONLINE,	/* it runs and talks */
	SIPC_EVENT_STOPPED,	/* it crashed, was reset or switched off */
};

#define SIPC_CH_PDN0		10	/* first packet data channel */
#define SIPC_MAX_PDN		8
#define SIPC_MAX_LINKS		32	/* MAX_LINK_CHANNELS */

/* One pair of rings, in the order the modem is told about them */
struct sipc_link_cfg {
	const char *name;	/* /dev name; NULL: nobody listens, frames are dropped */
	u8 ch;
	bool data;		/* raw IP packets of all packet data channels */
	u16 ul_len, ul_size;	/* buffers and bytes per buffer, to the modem */
	u16 dl_len, dl_size;	/* from the modem */
};

struct sipc_config {
	const struct sipc_link_cfg *links;
	unsigned int num_links;
	unsigned int num_pdn;	/* rmnet devices */
};

/* May sleep unless noted. */
struct sipc_ops {
	struct module *owner;
	/* leave a message in the mailbox and ring the modem; atomic */
	void (*send)(void *priv, u16 msg);
	/* let through or hold back the "message" interrupt; atomic */
	void (*rx_irq)(void *priv, bool on);
	/* stop the modem and make its memory writable */
	int (*hold)(void *priv);
	/* its memory below the shared part, for the firmware */
	void *(*load_map)(void *priv, size_t *size);
	void (*load_unmap)(void *priv, void *mem);
	/* have the secure world check the firmware and lock the memory */
	int (*verify)(void *priv, u32 boot_size, u32 main_size);
	/* power on; returns once the boot loader shows a sign of life */
	int (*start)(void *priv, unsigned int sim_slots);
	/* "BOOT" stands in the shared memory */
	void (*boot_ready)(void *priv);
	/* the boot loader has answered */
	void (*booted)(void *priv);
	void (*online)(void *priv);
	/* fill in what the modem wants to know before it goes on */
	void (*prepare)(void *priv, void *ipc);
	/* it stopped by itself */
	void (*stopped)(void *priv);
	void (*show)(void *priv, struct seq_file *s);
};

struct sipc *sipc_register(struct device *dev, const struct sipc_config *cfg,
			   const struct sipc_ops *ops, void *priv,
			   void *ipc, size_t ipc_size);
void sipc_unregister(struct sipc *s);

/* From the chip's interrupt handlers */
void sipc_message(struct sipc *s, u16 msg);
void sipc_tx_flow(struct sipc *s, bool stop);
void sipc_crashed(struct sipc *s, const char *reason);
void sipc_switched_off(struct sipc *s);

int sipc_suspend(struct sipc *s);
void sipc_resume(struct sipc *s);

/* For the sound driver: called in process context */
int sipc_register_notifier(struct notifier_block *nb);
int sipc_unregister_notifier(struct notifier_block *nb);

/* The table of clock levels for the modem, from Samsung's ECT blob */
#define SIPC_CLK_TABLE_OFFSET	0x28	/* shmem_4mb_phys_map.reserved */
#define SIPC_CLK_TABLE_MAX	(0x7f8 - SIPC_CLK_TABLE_OFFSET)
int sipc_clk_table(const void *ect, size_t ect_size, void *out, size_t out_size);

#endif
