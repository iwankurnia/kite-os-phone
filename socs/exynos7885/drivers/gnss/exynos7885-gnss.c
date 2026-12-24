// SPDX-License-Identifier: GPL-2.0-only
/*
 * Exynos 7885 GNSS block ("KEPLER"): power, mailbox and shared memory
 *
 * Copyright (C) 2026 The KiteOS project
 *
 * The block is a processor of its own. The AP puts its firmware into 4 MiB of
 * shared memory, lets it out of reset, and exchanges framed messages with it
 * through two rings in the same memory. What is in the messages, and the
 * firmware itself, belong to Samsung's closed gpsd. This driver offers gpsd
 * the interface it knows: /dev/gnss_ipc with the ioctls of Samsung's kernel.
 *
 * Written anew, from what these files of the SM-A530F kernel do
 * (exynos7885-dev/kernel_samsung_exynos7885, lineage-18.1):
 *   power	drivers/misc/gnss_if/pmu-gnss.[ch], without CONFIG_GNSS_PMUCAL,
 *		which the phone's configuration leaves off
 *   order	drivers/misc/gnss_if/gnss_keplerctl_device.c, with
 *		USE_SIMPLE_WAKE_LOCK, which gnss_prj.h defines
 *   rings	drivers/misc/gnss_if/gnss_link_device_shmem.[ch]
 *   frames	drivers/misc/gnss_if/include/exynos_ipc.h, gnss_io_device.c
 *   mailbox	drivers/misc/mcu_ipc/{mcu_ipc.c,regs-mcu_ipc.h}; the same kind
 *		of block as the modem's, see exynos7885-cp.c
 *   layout	gnss_pdata in exynos7885-jackpotlte_common.dtsi
 *
 * Different from Samsung's: the block goes back into reset, and its memory
 * back to the system, when the last user closes the device. There, both kept
 * running after gpsd had died.
 */

#include <linux/bitfield.h>
#include <linux/compat.h>
#include <linux/completion.h>
#include <linux/delay.h>
#include <linux/dma-mapping.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/mfd/syscon.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of_reserved_mem.h>
#include <linux/platform_device.h>
#include <linux/poll.h>
#include <linux/regmap.h>
#include <linux/skbuff.h>
#include <linux/soc/samsung/exynos7885-shared-reg.h>
#include <linux/uaccess.h>
#include <linux/unaligned.h>
#include <linux/workqueue.h>

/* ---- PMU ---- */
#define PMU_GNSS_CTRL_NS		0x0040
#define  GNSS_PWRON			BIT(1)
#define  GNSS_RESET_SET			BIT(2)
#define  GNSS_ACTIVE_REQ_CLR		BIT(6)
#define  GNSS_RESET_REQ_CLR		BIT(8)
#define  GNSS_WAKEUP_REQ_CLR		BIT(15)
#define PMU_GNSS_CTRL_S			0x0044
#define  GNSS_START			BIT(3)
#define PMU_CENTRAL_SEQ_CONFIGURATION	0x02c0
#define PMU_CENTRAL_SEQ_STATUS		0x02c4
#define  CENTRAL_SEQ_STATES		GENMASK(23, 16)
#define  CENTRAL_SEQ_DOWN		0x80
#define PMU_RESET_AHEAD			0x1340
#define PMU_CLEANY_BUS			0x1344
#define PMU_LOGIC_RESET			0x1348
#define PMU_TCXO_GATE			0x134c
#define PMU_DISABLE_ISO			0x1350
#define PMU_RESET_ISO			0x1354
#define PMU_MEM_SIZE			0x7250	/* in 4 KiB */
#define PMU_MEM_BASE			0x7254	/* in 4 KiB */
#define PMU_MIF_ACCESS_WIN0		0x7260
#define PMU_PERI_ACCESS_WIN0		0x7278
#define PMU_PERI_ACCESS_WIN1		0x727c

/* ---- mailbox ---- */
#define MBOX_CTRL			0x00
#define  MBOX_CTRL_RESET		BIT(0)
#define MBOX_INTCR0			0x0c	/* clear, bits 31..16 */
#define MBOX_INTMR0			0x10	/* 1: held back */
#define MBOX_INTSR0			0x14
#define MBOX_INTGR1			0x1c	/* raise */
#define MBOX_INTCR1			0x20
#define MBOX_WORD(n)			(0x80 + 4 * (n))

/* AP to GNSS */
#define INT_BCMD			0
#define INT_REQ_FAULT_INFO		1
#define INT_MSG				2
#define INT_ACK_WAKE_SET		3
/* GNSS to AP */
#define IRQ_BCMD			BIT(0)
#define IRQ_RSP_FAULT_INFO		BIT(1)
#define IRQ_MSG				BIT(2)
#define IRQ_WAKE			BIT(15)

#define W_BCMD(n)			(n)	/* four words */
#define BCMD_NO_ANSWER			0x4	/* "BLC_Branch" */
#define BCMD_PENDING			0xff

/* ---- shared memory ---- */
#define SHM_SIZE			0x400000
#define SHM_FIRMWARE_SIZE		0x380000
#define SHM_FAULT			0x200000
#define SHM_FAULT_SIZE			0x180000
#define SHM_IPC				0x380000
#define SHM_IPC_SIZE			0x80000
#define SHM_REGS			(SHM_SIZE - 32 * 4)
#define RX_RING				SHM_IPC
#define RX_RING_SIZE			(SHM_IPC_SIZE / 2)
#define TX_RING				(SHM_IPC + SHM_IPC_SIZE / 2)
#define TX_RING_SIZE			(SHM_IPC_SIZE / 2 - 32 * 4)
#define REG_TX_TAIL			0
#define REG_TX_HEAD			1
#define REG_RX_TAIL			2
#define REG_RX_HEAD			3
#define REG_TX_MSG			4
#define TX_MSG_VALUE			0x82

/* The firmware starts by itself from a command in front of it */
#define AUTO_RUN			0x40001
#define AUTO_RUN_SIZE			0x10

/* ---- frames: 12 bytes of header, data, padding to 4 bytes ---- */
#define FRAME_START			0xabcd
#define FRAME_SINGLE			0xc000
#define FRAME_HEADER			12
#define FRAME_MAX			0xfffc	/* the length has 16 bits */
#define RX_MAX_FRAMES			2048

/* ---- ioctls of Samsung's drivers/misc/gnss_if/gnss_prj.h ---- */
#define GNSS_IOCTL_RESET		_IO('K', 0x00)
#define GNSS_IOCTL_LOAD_FIRMWARE	_IO('K', 0x01)
#define GNSS_IOCTL_REQ_FAULT_INFO	_IO('K', 0x02)
#define GNSS_IOCTL_REQ_BCMD		_IO('K', 0x03)
#define GNSS_IOCTL_READ_FIRMWARE	_IO('K', 0x04)
#define GNSS_IOCTL_CHANGE_SENSOR_GPIO	_IO('K', 0x05)
#define GNSS_IOCTL_CHANGE_TCXO_MODE	_IO('K', 0x06)
#define GNSS_IOCTL_SET_SENSOR_POWER	_IO('K', 0x07)
#define GNSS_IOCTL_RELEASE_RESET	_IO('K', 0x08)

struct gnss_bcmd_args {
	u16 flags;
	u16 cmd_id;
	u32 param1;
	u32 param2;
	u32 ret_val;
};

struct gnss_firmware_args {
	u32 size;
	u32 offset;
	void __user *data;
};

struct gnss_firmware_args32 {
	u32 size;
	u32 offset;
	compat_uptr_t data;
};

enum gnss_state {
	GNSS_OFFLINE,
	GNSS_FAULT,
	GNSS_HELD,	/* in reset, after it has run */
	GNSS_ONLINE,
};

static const char * const gnss_state_names[] = {
	[GNSS_OFFLINE] = "offline",
	[GNSS_FAULT] = "fault",
	[GNSS_HELD] = "reset",
	[GNSS_ONLINE] = "online",
};

struct gnss {
	struct device *dev;
	struct regmap *pmu;
	void __iomem *mbox;
	struct miscdevice misc;

	struct mutex lock;	/* power, memory, users, ioctls */
	unsigned int users;
	struct delayed_work off_work;

	enum gnss_state state;
	u8 *mem;
	dma_addr_t mem_dma;

	struct mutex tx_lock;	/* TX ring */
	u16 tx_seq;
	u8 tx_channel_seq;

	struct mutex rx_lock;	/* RX ring */
	struct sk_buff_head rxq;
	wait_queue_head_t wait;
	unsigned long rx_frames, rx_errors, rx_dropped;

	struct completion bcmd_done;
	struct completion fault_done;
};

static void gnss_set_state(struct gnss *g, enum gnss_state state)
{
	if (g->state != state)
		dev_info(g->dev, "%s -> %s\n", gnss_state_names[g->state],
			 gnss_state_names[state]);
	WRITE_ONCE(g->state, state);
	wake_up_interruptible(&g->wait);
}

/* ---- mailbox ---- */

static void gnss_ring(struct gnss *g, unsigned int irq)
{
	/* writel() orders the shared memory before it */
	writel(BIT(irq), g->mbox + MBOX_INTGR1);
}

/* ---- rings ---- */

static u32 shm_reg_read(struct gnss *g, unsigned int reg)
{
	return READ_ONCE(((u32 *)(g->mem + SHM_REGS))[reg]);
}

static void shm_reg_write(struct gnss *g, unsigned int reg, u32 val)
{
	WRITE_ONCE(((u32 *)(g->mem + SHM_REGS))[reg], val);
}

static void ring_read(struct gnss *g, void *dst, u32 out, u32 len)
{
	u32 first = min(len, RX_RING_SIZE - out);

	memcpy(dst, g->mem + RX_RING + out, first);
	memcpy(dst + first, g->mem + RX_RING, len - first);
}

static void ring_write(struct gnss *g, const void *src, u32 in, u32 len)
{
	u32 first = min(len, TX_RING_SIZE - in);

	memcpy(g->mem + TX_RING + in, src, first);
	memcpy(g->mem + TX_RING, src + first, len - first);
}

/* Everything in the ring comes from the other processor: check it */
static void gnss_receive(struct gnss *g)
{
	u8 header[FRAME_HEADER];
	struct sk_buff *skb;
	u32 in, out, used, len, total;

	guard(mutex)(&g->rx_lock);
	if (!g->mem || READ_ONCE(g->state) != GNSS_ONLINE)
		return;

	in = shm_reg_read(g, REG_RX_HEAD);
	out = shm_reg_read(g, REG_RX_TAIL);
	if (in >= RX_RING_SIZE || out >= RX_RING_SIZE) {
		dev_err_ratelimited(g->dev, "RX ring: head 0x%x, tail 0x%x\n", in, out);
		g->rx_errors++;
		shm_reg_write(g, REG_RX_TAIL, in < RX_RING_SIZE ? in : 0);
		return;
	}
	dma_rmb();	/* the data after the pointer to it */

	while (in != out) {
		used = in > out ? in - out : RX_RING_SIZE - out + in;
		if (used < FRAME_HEADER)
			goto bad;
		ring_read(g, header, out, FRAME_HEADER);
		len = get_unaligned_le16(header + 6);
		total = ALIGN(len, 4);
		if (get_unaligned_le16(header) != FRAME_START ||
		    len < FRAME_HEADER || total > used)
			goto bad;

		skb = alloc_skb(len, GFP_KERNEL);
		if (skb && skb_queue_len(&g->rxq) < RX_MAX_FRAMES) {
			ring_read(g, skb_put(skb, len), out, len);
			skb_pull(skb, FRAME_HEADER);
			skb_queue_tail(&g->rxq, skb);
			g->rx_frames++;
		} else {
			kfree_skb(skb);
			g->rx_dropped++;
		}
		out += total;
		if (out >= RX_RING_SIZE)
			out -= RX_RING_SIZE;
	}
	dma_mb();	/* done with the data before we give the room back */
	shm_reg_write(g, REG_RX_TAIL, out);
	wake_up_interruptible(&g->wait);
	return;

bad:
	dev_err_ratelimited(g->dev, "bad frame at 0x%x, dropping %u bytes\n", out, used);
	g->rx_errors++;
	dma_mb();
	shm_reg_write(g, REG_RX_TAIL, in);
	wake_up_interruptible(&g->wait);
}

static irqreturn_t gnss_mbox_thread(int irq, void *data)
{
	gnss_receive(data);
	return IRQ_HANDLED;
}

static irqreturn_t gnss_mbox_irq(int irq, void *data)
{
	struct gnss *g = data;
	u32 pending = readl(g->mbox + MBOX_INTSR0) >> 16;

	if (!pending)
		return IRQ_NONE;
	writel(pending << 16, g->mbox + MBOX_INTCR0);

	if (pending & IRQ_BCMD)
		complete(&g->bcmd_done);
	if (pending & IRQ_RSP_FAULT_INFO)
		complete(&g->fault_done);
	if (pending & IRQ_WAKE) {
		/* It wants the memory awake. It is, or we would not run */
		gnss_ring(g, INT_ACK_WAKE_SET);
		regmap_set_bits(g->pmu, PMU_GNSS_CTRL_NS, GNSS_WAKEUP_REQ_CLR);
	}
	return pending & IRQ_MSG ? IRQ_WAKE_THREAD : IRQ_HANDLED;
}

/* The firmware asks for the AP's attention outside the mailbox: it crashed */
static irqreturn_t gnss_active_irq(int irq, void *data)
{
	struct gnss *g = data;

	regmap_set_bits(g->pmu, PMU_GNSS_CTRL_NS, GNSS_ACTIVE_REQ_CLR);
	dev_err_ratelimited(g->dev, "fault reported\n");
	gnss_set_state(g, GNSS_FAULT);
	return IRQ_HANDLED;
}

static irqreturn_t gnss_watchdog_irq(int irq, void *data)
{
	struct gnss *g = data;

	regmap_set_bits(g->pmu, PMU_GNSS_CTRL_NS, GNSS_RESET_REQ_CLR);
	dev_err_ratelimited(g->dev, "watchdog\n");
	gnss_set_state(g, GNSS_FAULT);
	return IRQ_HANDLED;
}

/* ---- power. All under g->lock ---- */

static int gnss_get_memory(struct gnss *g)
{
	if (g->mem)
		return 0;
	/* The whole region of the device tree, which others use meanwhile */
	g->mem = dma_alloc_coherent(g->dev, SHM_SIZE, &g->mem_dma, GFP_KERNEL);
	if (!g->mem)
		return -ENOMEM;

	regmap_update_bits(g->pmu, PMU_MEM_SIZE, GENMASK(19, 0), SHM_SIZE / SZ_4K);
	regmap_update_bits(g->pmu, PMU_MEM_BASE, GENMASK(23, 0),
			   lower_32_bits(g->mem_dma) >> 12);
	regmap_write(g->pmu, PMU_MIF_ACCESS_WIN0, 0);
	regmap_write(g->pmu, PMU_PERI_ACCESS_WIN0, 0);
	regmap_write(g->pmu, PMU_PERI_ACCESS_WIN1, 0);
	return 0;
}

static void gnss_reset_rings(struct gnss *g)
{
	guard(mutex)(&g->tx_lock);
	guard(mutex)(&g->rx_lock);
	skb_queue_purge(&g->rxq);
	memset(g->mem + SHM_IPC, 0, SHM_IPC_SIZE);
}

static void gnss_start(struct gnss *g)
{
	bool vote = false;

	/* Before the first message can arrive */
	gnss_set_state(g, GNSS_ONLINE);

	/* The clock and the supply it shares with the modem and Wi-Fi */
	if (!exynos7885_shared_reg_get())
		vote = true;
	regmap_set_bits(g->pmu, PMU_GNSS_CTRL_NS, GNSS_PWRON);
	regmap_set_bits(g->pmu, PMU_GNSS_CTRL_S, GNSS_START);
	if (vote)
		exynos7885_shared_reg_put();
}

static int gnss_hold_reset(struct gnss *g)
{
	unsigned int val;
	int ret;

	if (g->state == GNSS_OFFLINE)
		return 0;
	gnss_set_state(g, GNSS_HELD);

	regmap_write(g->pmu, PMU_RESET_AHEAD, 0);
	regmap_write(g->pmu, PMU_CLEANY_BUS, 0);
	regmap_write(g->pmu, PMU_LOGIC_RESET, 0);
	regmap_write(g->pmu, PMU_TCXO_GATE, 0);
	regmap_write(g->pmu, PMU_DISABLE_ISO, 1);
	regmap_write(g->pmu, PMU_RESET_ISO, 0);
	regmap_write(g->pmu, PMU_CENTRAL_SEQ_CONFIGURATION, 0);
	regmap_set_bits(g->pmu, PMU_GNSS_CTRL_NS, GNSS_RESET_SET);
	usleep_range(80, 100);

	ret = regmap_read_poll_timeout(g->pmu, PMU_CENTRAL_SEQ_STATUS, val,
				       FIELD_GET(CENTRAL_SEQ_STATES, val) == CENTRAL_SEQ_DOWN,
				       100, 20000);
	if (ret)
		dev_warn(g->dev, "not seen to go down (0x%08x)\n", val);

	writel(readl(g->mbox + MBOX_CTRL) | MBOX_CTRL_RESET, g->mbox + MBOX_CTRL);
	udelay(5);
	return ret;
}

static void gnss_off(struct gnss *g)
{
	if (gnss_hold_reset(g)) {
		/*
		 * It may still write to its memory. Rather lose 4 MiB until
		 * the next try than have it write into somebody's data.
		 */
		return;
	}

	mutex_lock(&g->rx_lock);
	skb_queue_purge(&g->rxq);
	if (g->mem) {
		dma_free_coherent(g->dev, SHM_SIZE, g->mem, g->mem_dma);
		g->mem = NULL;
	}
	mutex_unlock(&g->rx_lock);
	gnss_set_state(g, GNSS_OFFLINE);
}

static void gnss_off_work(struct work_struct *work)
{
	struct gnss *g = container_of(to_delayed_work(work), struct gnss, off_work);

	guard(mutex)(&g->lock);
	if (!g->users)
		gnss_off(g);
}

/* ---- ioctls. All under g->lock ---- */

static int gnss_load(struct gnss *g, struct gnss_firmware_args *args)
{
	u32 offset = args->offset;

	if (!offset) {
		__le32 *cmd = (__le32 *)g->mem;

		cmd[0] = cpu_to_le32(AUTO_RUN);
		cmd[1] = 0;
		cmd[2] = cpu_to_le32(args->size);
		cmd[3] = 0;
		offset = AUTO_RUN_SIZE;
	}
	if (offset > SHM_FIRMWARE_SIZE || args->size > SHM_FIRMWARE_SIZE - offset)
		return -EFAULT;
	if (copy_from_user(g->mem + offset, args->data, args->size))
		return -EFAULT;
	return 0;
}

static int gnss_unload(struct gnss *g, struct gnss_firmware_args *args)
{
	if (args->offset > SHM_FIRMWARE_SIZE ||
	    args->size > SHM_FIRMWARE_SIZE - args->offset)
		return -EFAULT;
	if (copy_to_user(args->data, g->mem + args->offset, args->size))
		return -EFAULT;
	return 0;
}

static int gnss_bcmd(struct gnss *g, void __user *arg)
{
	struct gnss_bcmd_args args;
	long left;

	if (copy_from_user(&args, arg, sizeof(args)))
		return -EFAULT;

	reinit_completion(&g->bcmd_done);
	if (g->state == GNSS_HELD || g->state == GNSS_OFFLINE) {
		gnss_reset_rings(g);
		/* What an earlier run left in both directions */
		writel(0xffff, g->mbox + MBOX_INTCR1);
		writel(0xffff0000, g->mbox + MBOX_INTCR0);
		writel(0, g->mbox + MBOX_INTMR0);
	}
	writel(((u32)args.flags << 16) | args.cmd_id, g->mbox + MBOX_WORD(W_BCMD(0)));
	writel(args.param1, g->mbox + MBOX_WORD(W_BCMD(1)));
	writel(args.param2, g->mbox + MBOX_WORD(W_BCMD(2)));
	writel(BCMD_PENDING, g->mbox + MBOX_WORD(W_BCMD(3)));
	gnss_ring(g, INT_BCMD);

	/* The first command, or the first after a reset, lets it run */
	if (g->state == GNSS_HELD || g->state == GNSS_OFFLINE)
		gnss_start(g);

	args.ret_val = 0;
	if (args.cmd_id != BCMD_NO_ANSWER) {
		left = wait_for_completion_interruptible_timeout(&g->bcmd_done,
								 msecs_to_jiffies(200));
		if (left < 0)
			return left;
		if (!left) {
			dev_err(g->dev, "no answer to command 0x%x\n", args.cmd_id);
			return -EIO;
		}
		args.ret_val = readl(g->mbox + MBOX_WORD(W_BCMD(3)));
	}
	return copy_to_user(arg, &args, sizeof(args)) ? -EFAULT : 0;
}

/* Returns the size, as Samsung's kernel does; the caller has room for all */
static int gnss_fault_info(struct gnss *g, void __user *arg)
{
	u32 size;

	reinit_completion(&g->fault_done);
	gnss_ring(g, INT_REQ_FAULT_INFO);
	if (!wait_for_completion_timeout(&g->fault_done, HZ))
		return -EFAULT;
	size = readl(g->mbox + MBOX_WORD(W_BCMD(3)));
	if (size > SHM_FAULT_SIZE)
		return -EFAULT;
	if (copy_to_user(arg, g->mem + SHM_FAULT, size))
		return -EFAULT;
	return size;
}

static struct gnss *file_to_gnss(struct file *file)
{
	return container_of(file->private_data, struct gnss, misc);
}

static long gnss_do_ioctl(struct gnss *g, unsigned int cmd, void __user *arg,
			  struct gnss_firmware_args *fw)
{
	guard(mutex)(&g->lock);
	switch (cmd) {
	case GNSS_IOCTL_RESET:
		gnss_hold_reset(g);
		skb_queue_purge(&g->rxq);
		return 0;
	case GNSS_IOCTL_RELEASE_RESET:
		if (g->state == GNSS_ONLINE)
			return 0;
		writel(0xffff, g->mbox + MBOX_INTCR1);
		writel(0, g->mbox + MBOX_INTMR0);
		gnss_start(g);
		msleep(50);
		return 0;
	case GNSS_IOCTL_LOAD_FIRMWARE:
		return gnss_load(g, fw);
	case GNSS_IOCTL_READ_FIRMWARE:
		return gnss_unload(g, fw);
	case GNSS_IOCTL_REQ_BCMD:
		return gnss_bcmd(g, arg);
	case GNSS_IOCTL_REQ_FAULT_INFO:
		return gnss_fault_info(g, arg);
	/* This phone's device tree has neither pins, nor supply, nor modes */
	case GNSS_IOCTL_CHANGE_SENSOR_GPIO:
	case GNSS_IOCTL_CHANGE_TCXO_MODE:
	case GNSS_IOCTL_SET_SENSOR_POWER:
		return -EFAULT;
	default:
		return -ENOTTY;
	}
}

static long gnss_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct gnss_firmware_args fw = {};

	if ((cmd == GNSS_IOCTL_LOAD_FIRMWARE || cmd == GNSS_IOCTL_READ_FIRMWARE) &&
	    copy_from_user(&fw, (void __user *)arg, sizeof(fw)))
		return -EFAULT;
	return gnss_do_ioctl(file_to_gnss(file), cmd, (void __user *)arg, &fw);
}

#ifdef CONFIG_COMPAT
static long gnss_compat_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct gnss_firmware_args fw = {};
	struct gnss_firmware_args32 fw32;

	if (cmd == GNSS_IOCTL_LOAD_FIRMWARE || cmd == GNSS_IOCTL_READ_FIRMWARE) {
		if (copy_from_user(&fw32, compat_ptr(arg), sizeof(fw32)))
			return -EFAULT;
		fw.size = fw32.size;
		fw.offset = fw32.offset;
		fw.data = compat_ptr(fw32.data);
	}
	return gnss_do_ioctl(file_to_gnss(file), cmd, compat_ptr(arg), &fw);
}
#else
#define gnss_compat_ioctl NULL
#endif

/* ---- file ---- */

static int gnss_open(struct inode *inode, struct file *file)
{
	struct gnss *g = file_to_gnss(file);
	int ret;

	cancel_delayed_work(&g->off_work);
	guard(mutex)(&g->lock);
	ret = gnss_get_memory(g);
	if (ret)
		return ret;
	g->users++;
	return nonseekable_open(inode, file);
}

static int gnss_release(struct inode *inode, struct file *file)
{
	struct gnss *g = file_to_gnss(file);

	guard(mutex)(&g->lock);
	/* A moment's grace, for a program that opens it again */
	if (!--g->users)
		mod_delayed_work(system_wq, &g->off_work, 2 * HZ);
	return 0;
}

/* One frame per read, and 0 without one: Samsung's program polls first */
static ssize_t gnss_read(struct file *file, char __user *buf, size_t count, loff_t *pos)
{
	struct gnss *g = file_to_gnss(file);
	struct sk_buff *skb;
	size_t len;

	if (!count)
		return 0;
	skb = skb_dequeue(&g->rxq);
	if (!skb)
		return 0;
	len = min_t(size_t, skb->len, count);
	if (copy_to_user(buf, skb->data, len)) {
		skb_queue_head(&g->rxq, skb);
		return -EFAULT;
	}
	skb_pull(skb, len);
	if (skb->len)
		skb_queue_head(&g->rxq, skb);
	else
		consume_skb(skb);
	return len;
}

static ssize_t gnss_write(struct file *file, const char __user *buf, size_t count, loff_t *pos)
{
	struct gnss *g = file_to_gnss(file);
	unsigned long timeout = jiffies + HZ;
	u32 in, out, room, total;
	u8 *frame;
	ssize_t ret;

	if (!count)
		return 0;
	if (count > FRAME_MAX - FRAME_HEADER)
		return -EMSGSIZE;
	total = ALIGN(FRAME_HEADER + count, 4);
	frame = kzalloc(total, GFP_KERNEL);
	if (!frame)
		return -ENOMEM;
	if (copy_from_user(frame + FRAME_HEADER, buf, count)) {
		ret = -EFAULT;
		goto free;
	}

	ret = mutex_lock_interruptible(&g->tx_lock);
	if (ret)
		goto free;
	for (;;) {
		/* g->mem stays while the file is open */
		if (READ_ONCE(g->state) != GNSS_ONLINE) {
			ret = -EIO;
			goto unlock;
		}
		in = shm_reg_read(g, REG_TX_HEAD);
		out = shm_reg_read(g, REG_TX_TAIL);
		if (in >= TX_RING_SIZE || out >= TX_RING_SIZE) {
			dev_err_ratelimited(g->dev, "TX ring: head 0x%x, tail 0x%x\n", in, out);
			ret = -EIO;
			goto unlock;
		}
		room = (out > in ? out - in : TX_RING_SIZE - in + out) - 1;
		if (room >= total)
			break;
		/* It does not tell when it has read: rare enough to look again */
		if (file->f_flags & O_NONBLOCK) {
			ret = -EAGAIN;
			goto unlock;
		}
		if (time_after(jiffies, timeout)) {
			ret = -ETIMEDOUT;
			goto unlock;
		}
		if (msleep_interruptible(2)) {
			ret = -ERESTARTSYS;
			goto unlock;
		}
	}

	put_unaligned_le16(FRAME_START, frame);
	put_unaligned_le16(++g->tx_seq, frame + 2);
	put_unaligned_le16(FRAME_SINGLE, frame + 4);
	put_unaligned_le16(FRAME_HEADER + count, frame + 6);
	frame[8] = 0;	/* the one channel */
	frame[9] = ++g->tx_channel_seq;

	ring_write(g, frame, in, total);
	dma_wmb();	/* the data before the pointer to it */
	in += total;
	shm_reg_write(g, REG_TX_HEAD, in >= TX_RING_SIZE ? in - TX_RING_SIZE : in);
	shm_reg_write(g, REG_TX_MSG, TX_MSG_VALUE);
	gnss_ring(g, INT_MSG);
	ret = count;
unlock:
	mutex_unlock(&g->tx_lock);
free:
	kfree(frame);
	return ret;
}

static __poll_t gnss_poll(struct file *file, struct poll_table_struct *wait)
{
	struct gnss *g = file_to_gnss(file);
	enum gnss_state state;

	poll_wait(file, &g->wait, wait);
	state = READ_ONCE(g->state);
	if (!skb_queue_empty_lockless(&g->rxq) && state != GNSS_OFFLINE)
		return EPOLLIN | EPOLLRDNORM;
	if (state == GNSS_OFFLINE || state == GNSS_FAULT)
		return EPOLLHUP;
	return 0;
}

static const struct file_operations gnss_fops = {
	.owner = THIS_MODULE,
	.open = gnss_open,
	.release = gnss_release,
	.read = gnss_read,
	.write = gnss_write,
	.poll = gnss_poll,
	.unlocked_ioctl = gnss_ioctl,
	.compat_ioctl = gnss_compat_ioctl,
};

/* ---- driver ---- */

static ssize_t state_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct gnss *g = dev_get_drvdata(dev);

	return sysfs_emit(buf, "%s\n", gnss_state_names[READ_ONCE(g->state)]);
}
static DEVICE_ATTR_RO(state);

static ssize_t frames_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct gnss *g = dev_get_drvdata(dev);

	return sysfs_emit(buf, "received %lu, dropped %lu, errors %lu, sent %u\n",
			  g->rx_frames, g->rx_dropped, g->rx_errors, g->tx_seq);
}
static DEVICE_ATTR_RO(frames);

static struct attribute *gnss_attrs[] = {
	&dev_attr_state.attr,
	&dev_attr_frames.attr,
	NULL
};
ATTRIBUTE_GROUPS(gnss);

static void gnss_release_memory(void *data)
{
	of_reserved_mem_device_release(data);
}

static int gnss_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct gnss *g;
	int irq, ret;

	g = devm_kzalloc(dev, sizeof(*g), GFP_KERNEL);
	if (!g)
		return -ENOMEM;
	g->dev = dev;
	mutex_init(&g->lock);
	mutex_init(&g->tx_lock);
	mutex_init(&g->rx_lock);
	skb_queue_head_init(&g->rxq);
	init_waitqueue_head(&g->wait);
	init_completion(&g->bcmd_done);
	init_completion(&g->fault_done);
	INIT_DELAYED_WORK(&g->off_work, gnss_off_work);
	platform_set_drvdata(pdev, g);

	g->mbox = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(g->mbox))
		return PTR_ERR(g->mbox);
	g->pmu = syscon_regmap_lookup_by_phandle(dev->of_node, "samsung,pmu-syscon");
	if (IS_ERR(g->pmu))
		return dev_err_probe(dev, PTR_ERR(g->pmu), "no PMU\n");

	ret = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(32));
	if (ret)
		return ret;
	ret = of_reserved_mem_device_init(dev);
	if (ret)
		return dev_err_probe(dev, ret, "no shared memory\n");
	ret = devm_add_action_or_reset(dev, gnss_release_memory, dev);
	if (ret)
		return ret;

	writel(0xffff, g->mbox + MBOX_INTCR1);
	writel(0xffff0000, g->mbox + MBOX_INTCR0);

	irq = platform_get_irq_byname(pdev, "mailbox");
	if (irq < 0)
		return irq;
	ret = devm_request_threaded_irq(dev, irq, gnss_mbox_irq, gnss_mbox_thread,
					0, "gnss", g);
	if (ret)
		return ret;
	irq = platform_get_irq_byname(pdev, "active");
	if (irq < 0)
		return irq;
	ret = devm_request_irq(dev, irq, gnss_active_irq, 0, "gnss-active", g);
	if (ret)
		return ret;
	irq = platform_get_irq_byname(pdev, "watchdog");
	if (irq < 0)
		return irq;
	ret = devm_request_irq(dev, irq, gnss_watchdog_irq, 0, "gnss-watchdog", g);
	if (ret)
		return ret;

	g->misc.minor = MISC_DYNAMIC_MINOR;
	g->misc.name = "gnss_ipc";	/* gpsd has this name built in */
	g->misc.fops = &gnss_fops;
	g->misc.parent = dev;
	return misc_register(&g->misc);
}

static void gnss_remove(struct platform_device *pdev)
{
	struct gnss *g = platform_get_drvdata(pdev);

	/* Nobody has it open: they would hold the module */
	misc_deregister(&g->misc);
	cancel_delayed_work_sync(&g->off_work);
	guard(mutex)(&g->lock);
	gnss_off(g);
}

static int gnss_resume(struct device *dev)
{
	struct gnss *g = dev_get_drvdata(dev);

	/* As Samsung's: whatever woke us, a request of ours is served now */
	if (READ_ONCE(g->state) == GNSS_ONLINE)
		regmap_set_bits(g->pmu, PMU_GNSS_CTRL_NS, GNSS_WAKEUP_REQ_CLR);
	return 0;
}
static DEFINE_SIMPLE_DEV_PM_OPS(gnss_pm_ops, NULL, gnss_resume);

static const struct of_device_id gnss_of_match[] = {
	{ .compatible = "samsung,exynos7885-gnss" },
	{ }
};
MODULE_DEVICE_TABLE(of, gnss_of_match);

static struct platform_driver gnss_driver = {
	.driver = {
		.name = "exynos7885-gnss",
		.of_match_table = gnss_of_match,
		.dev_groups = gnss_groups,
		.pm = pm_sleep_ptr(&gnss_pm_ops),
		.suppress_bind_attrs = true,
	},
	.probe = gnss_probe,
	.remove = gnss_remove,
};
module_platform_driver(gnss_driver);

MODULE_DESCRIPTION("Exynos 7885 GNSS (KEPLER) transport");
MODULE_LICENSE("GPL");
