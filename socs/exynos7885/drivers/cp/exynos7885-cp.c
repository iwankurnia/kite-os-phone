// SPDX-License-Identifier: GPL-2.0-only
/*
 * Exynos 7885 built-in modem ("CP", Shannon 327AP): power, mailbox, memory
 * and the calls into the secure world. The channels are the SIPC driver's.
 *
 * Registers, sequences and their order come from Samsung's 4.4 kernel for the
 * Galaxy A8 (2018), GPL-2.0, Copyright (C) 2010-2016 Samsung Electronics:
 *   mailbox		drivers/misc/mcu_ipc/{mcu_ipc.c,regs-mcu_ipc.h}
 *   status bits	arch/arm64/boot/dts/exynos/modem-s327ap-sipc-pdata.dtsi
 *   power		drivers/soc/samsung/cal-if/exynos7885/pmucal_cp_exynos7885.h,
 *			cal-if/pmucal_cp.c, drivers/soc/samsung/pmu-cp.c
 *   start, crash	drivers/misc/modem_v1/modem_ctrl_ss310ap.c
 *   secure world	drivers/misc/modem_v1/link_device_shmem.c, mcu_ipc/shm_ipc.c
 *   SIM trays		drivers/misc/usim_det/usim_detect.c
 *
 * The modem's memory belongs to it from the moment the secure world has
 * accepted the firmware until SMC_MODE_RE_INIT gives it back. In between the
 * AP must not touch it: that is a bus error, not a wrong value.
 */
#include <linux/arm-smccc.h>
#include <linux/bitfield.h>
#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/hrtimer.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/mfd/syscon.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_reserved_mem.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/pm_qos.h>
#include <linux/device.h>
#include <linux/regmap.h>
#include <linux/seq_file.h>
#include <linux/sizes.h>
#include <linux/slab.h>
#include <linux/timekeeping.h>
#include <linux/unaligned.h>
#include <linux/workqueue.h>
#include <linux/soc/samsung/exynos-mcu-ipc.h>
#include <linux/soc/samsung/exynos7885-shared-reg.h>

/* The sound driver wants to know when to start the modem's voice software. */
#if __has_include(<sound/samsung/abox_modem.h>)
#include <sound/samsung/abox_modem.h>
#else
static inline int abox_modem_reset(void) { return -ENODEV; }
static inline int abox_modem_online(void) { return -ENODEV; }
#endif

#include "../samsung-sipc/samsung-sipc.h"

/* ---- the words of the mailbox and its interrupts ---- */

#define W_AP2CP_MSG		0
#define W_CP2AP_MSG		1
#define W_AP2CP_STATUS		2
#define  AP_AWAKE		BIT(0)		/* the AP holds the shared regulator */
#define  AP_STATUS		GENMASK(4, 1)
#define  AP_ACTIVE		BIT(5)		/* not suspended */
#define  AP_SYS_REV		GENMASK(13, 6)
#define  AP_DUAL_SIM		GENMASK(15, 14)
#define  AP_RAM_LOG		BIT(17)		/* never: it crashes without the memory for it */
#define  AP_SIM_IN(n)		BIT(18 + (n))
#define W_CP2AP_STATUS		3
#define  CP_STATUS		GENMASK(4, 1)
#define  CP_FLOW_STOP		BIT(3)		/* bit 2 of CP_STATUS */
#define  CP_ACTIVE		BIT(5)
#define  CP_WAKELOCK		BIT(6)
#define W_CP2AP_REQ_CPU		5
#define W_CP2AP_REQ_MIF		6
#define W_CP2AP_REQ_INT		7
#define W_AP2CP_TIME		9

/* interrupts to the modem */
#define INT_AP2CP_MSG		0
#define INT_AP2CP_WAKEUP	1
#define INT_AP2CP_ACTIVE	3
#define INT_AP2CP_SIM(n)	(4 + (n))

/* interrupts from it */
#define IRQ_CP2AP_MSG		0
#define IRQ_CP2AP_STATUS	2
#define IRQ_CP2AP_ACTIVE	3
#define IRQ_CP2AP_REQ_CPU	5
#define IRQ_CP2AP_REQ_MIF	6
#define IRQ_CP2AP_REQ_INT	7
#define IRQ_CP2AP_WAKELOCK	8
#define IRQ_CP2AP_USED		(BIT(IRQ_CP2AP_MSG) | BIT(IRQ_CP2AP_STATUS) | \
				 BIT(IRQ_CP2AP_ACTIVE) | BIT(IRQ_CP2AP_REQ_CPU) | \
				 BIT(IRQ_CP2AP_REQ_MIF) | BIT(IRQ_CP2AP_REQ_INT) | \
				 BIT(IRQ_CP2AP_WAKELOCK))

/* ---- power management unit ---- */

#define PMU_CENTRAL_SEQ_CP_CONFIG	0x0280
#define PMU_CENTRAL_SEQ_CP_STATUS	0x0284
#define  CENTRAL_SEQ_CP_STATES		GENMASK(23, 16)
#define PMU_RESET_SEQUENCER_STATUS	0x0504
#define  RESET_SEQUENCER_CP		GENMASK(2, 0)
#define  RESET_SEQUENCER_CP_ON		5
#define PMU_RESET_AHEAD_CP		0x1320
#define PMU_CLEANY_BUS_CP		0x1324
#define PMU_LOGIC_RESET_CP		0x1328
#define PMU_TCXO_GATE_CP		0x132c
#define PMU_CP_DISABLE_ISO		0x1330
#define PMU_CP_RESET_ISO		0x1334
#define PMU_CP_DUMP_PC			0x1338
#define PMU_CLEANY_BUS_CP_CONFIG	0x3920
#define PMU_CLEANY_BUS_CP_STATUS	0x3924

/* two PMU registers that only the secure world may touch */
#define CP_CTRL_S			0
#define  CP_START			BIT(3)
#define CP_CTRL_NS			1
#define  CP_PWRON			BIT(1)
#define  CP_ACTIVE_REQ_CLR		BIT(6)
#define  CP_RESET_REQ_CLR		BIT(8)
#define  SWEEPER_BYPASS_DATA_EN		BIT(16)
#define  SELECT_DUMP_PC_NO_PG		BIT(17)

/* ---- secure world ---- */

#define SMC_CP				0x82000700
#define  SMC_MODE_NORMAL		0	/* check the firmware */
#define  SMC_MODE_RE_INIT		2	/* give the memory back */
#define  SMC_READ_CTRL			3
#define  SMC_WRITE_CTRL			4
#define  SMC_CP_NOT_WORKING		11	/* no firmware was accepted yet */
#define SMC_SSS_CLK			0x82001011
#define  SSS_CLK_ENABLE			0
#define  SSS_CLK_DISABLE		1

/* ---- memory ---- */

#define CP_MAP_TABLE			0xa0	/* in the boot loader's image */
#define CP_MAP_ENTRIES			5
#define VSS_MAGIC			0x500000	/* in the voice area */
#define CHIPID_HPM_ASV14		0x1000902c	/* fused, for the ET DAC */
#define ETDAC_OFFSET			0x7f8	/* in the shared part, before the rings */

#define VOTE_HOLD_NS			(4 * NSEC_PER_MSEC)

struct cp {
	struct device *dev;
	void __iomem *mbox;
	struct regmap *pmu;
	struct sipc *sipc;

	phys_addr_t base;
	size_t size;
	u32 ipc_off, ipc_size, vss_off;
	bool own_map;		/* the firmware has a map of it */
	void *ipc;
	phys_addr_t ect;
	size_t ect_size;

	spinlock_t ctrl_lock;	/* CP_CTRL_S and _NS */
	spinlock_t lock;	/* mailbox words and masks, the vote */
	bool running;		/* its interrupts are wanted */
	u32 masked;		/* sources 0..15 held back */
	bool vote;
	ktime_t last_ring;
	struct hrtimer vote_timer;

	int irq_msg, irq_fail, irq_wdt;
	bool msg_on, fail_on, wdt_on;	/* enabled; under lock */
	struct wakeup_source *ws;
	u32 request[3];		/* CPU, memory and bus clock the modem asked for */

	/* its wish for the memory clock, passed on to exynos7885-bus.c */
	bool has_mem_qos;
	struct dev_pm_qos_request mem_qos;
	struct work_struct mem_work;
	u32 mem_khz[16];	/* the levels it was told, lowest first */
	unsigned int num_mem_khz;

	unsigned int sys_rev;
	struct gpio_desc *sim[2];
	int sim_irq[2];
};

/* ---- secure world ---- */

static unsigned long cp_smc(u32 fn, unsigned long a1, unsigned long a2, unsigned long a3)
{
	struct arm_smccc_res res;

	arm_smccc_smc(fn, a1, a2, a3, 0, 0, 0, 0, &res);
	return res.a0;
}

/* 32 bits in two halves, each in the upper 16 bits of an answer */
static int cp_ctrl_read(u32 reg, u32 *val)
{
	u32 half[2];
	int i;

	for (i = 0; i < 2; i++) {
		half[i] = cp_smc(SMC_CP, SMC_READ_CTRL, i, reg);
		if (half[i] & 0xffff)
			return -EIO;
	}
	*val = half[0] >> 16 | (half[1] & 0xffff0000);
	return 0;
}

static int cp_ctrl_update(struct cp *cp, u32 reg, u32 mask, u32 val)
{
	u32 old;
	int ret;

	/* also called from interrupts */
	scoped_guard(spinlock_irqsave, &cp->ctrl_lock) {
		ret = cp_ctrl_read(reg, &old);
		if (!ret && (int)cp_smc(SMC_CP, SMC_WRITE_CTRL, (old & ~mask) | val, reg) > 0)
			ret = -EIO;
	}
	if (ret)
		dev_err(cp->dev, "secure world refuses CP_CTRL_%s\n",
			reg == CP_CTRL_S ? "S" : "NS");
	return ret;
}

/* ---- mailbox ---- */

static void mbox_set(struct cp *cp, u32 mask, u32 val)
{
	guard(spinlock_irqsave)(&cp->lock);
	mcu_ipc_update(cp->mbox, W_AP2CP_STATUS, mask, val);
}

/* Under cp->lock. True if there was no vote yet. */
static bool cp_vote(struct cp *cp)
{
	lockdep_assert_held(&cp->lock);
	if (cp->vote || exynos7885_shared_reg_get())
		return false;
	cp->vote = true;
	mcu_ipc_update(cp->mbox, W_AP2CP_STATUS, AP_AWAKE, AP_AWAKE);
	return true;
}

/*
 * Raise an interrupt. The modem may be asleep; the regulator both sides vote
 * for has to stay up until it is not. Samsung waits 3 ms in that case, with
 * interrupts off; here the vote is taken back by a timer. Under cp->lock.
 */
static void cp_ring(struct cp *cp, unsigned int irq)
{
	cp->last_ring = ktime_get();
	if (cp_vote(cp))
		hrtimer_start(&cp->vote_timer, ns_to_ktime(VOTE_HOLD_NS), HRTIMER_MODE_REL);
	/* orders the shared memory before it, too */
	mcu_ipc_ring(cp->mbox, irq);
}

static void cp_unvote(struct cp *cp)
{
	lockdep_assert_held(&cp->lock);
	if (!cp->vote)
		return;
	cp->vote = false;
	exynos7885_shared_reg_put();
	mcu_ipc_update(cp->mbox, W_AP2CP_STATUS, AP_AWAKE, 0);
}

static enum hrtimer_restart cp_vote_timer(struct hrtimer *t)
{
	struct cp *cp = container_of(t, struct cp, vote_timer);
	s64 left;

	guard(spinlock_irqsave)(&cp->lock);
	left = VOTE_HOLD_NS - ktime_to_ns(ktime_sub(ktime_get(), cp->last_ring));
	if (cp->vote && left > 0) {
		hrtimer_forward_now(t, ns_to_ktime(left));
		return HRTIMER_RESTART;
	}
	cp_unvote(cp);
	return HRTIMER_NORESTART;
}

static void cp_send(void *priv, u16 msg)
{
	struct cp *cp = priv;

	guard(spinlock_irqsave)(&cp->lock);
	if (!cp->running)
		return;
	mcu_ipc_write(cp->mbox, W_AP2CP_MSG, msg);
	cp_ring(cp, INT_AP2CP_MSG);
}

static void cp_rx_irq(void *priv, bool on)
{
	struct cp *cp = priv;

	guard(spinlock_irqsave)(&cp->lock);
	if (!cp->running)
		return;		/* all are held back */
	if (on)
		cp->masked &= ~BIT(IRQ_CP2AP_MSG);
	else
		cp->masked |= BIT(IRQ_CP2AP_MSG);
	mcu_ipc_mask(cp->mbox, cp->masked);
}

/*
 * The memory has to be fast enough for what the modem is about to write into
 * it. The low byte of its request is a level of the table it got at its start,
 * counted from 1; 0 takes the request back (shmem_qos_work_mif()).
 */
#define MEM_HIGHEST_KHZ		1794000

static void cp_mem_work(struct work_struct *work)
{
	struct cp *cp = container_of(work, struct cp, mem_work);
	unsigned int level = READ_ONCE(cp->request[1]) & 0xff;
	s32 khz = 0;
	int ret;

	/* a level nobody knows is served with the highest: too fast is safe */
	if (level)
		khz = level <= cp->num_mem_khz ? cp->mem_khz[level - 1] : MEM_HIGHEST_KHZ;
	ret = dev_pm_qos_update_request(&cp->mem_qos, khz);
	if (ret < 0)
		dev_err_ratelimited(cp->dev, "memory clock %d kHz: %d\n", khz, ret);
}

/* No modem, no wish */
static void cp_mem_release(struct cp *cp)
{
	WRITE_ONCE(cp->request[1], 0);
	if (cp->has_mem_qos)
		queue_work(system_highpri_wq, &cp->mem_work);
}

static irqreturn_t cp_mbox_irq(int irq, void *data)
{
	struct cp *cp = data;
	u32 pending, status, msg;

	spin_lock(&cp->lock);
	pending = mcu_ipc_take(cp->mbox, cp->masked);
	/* after the clear: a newer word has its own interrupt */
	msg = mcu_ipc_read(cp->mbox, W_CP2AP_MSG);
	status = mcu_ipc_read(cp->mbox, W_CP2AP_STATUS);
	if (pending & BIT(IRQ_CP2AP_REQ_CPU))
		cp->request[0] = mcu_ipc_read(cp->mbox, W_CP2AP_REQ_CPU);
	if (pending & BIT(IRQ_CP2AP_REQ_MIF))
		WRITE_ONCE(cp->request[1], mcu_ipc_read(cp->mbox, W_CP2AP_REQ_MIF));
	if (pending & BIT(IRQ_CP2AP_REQ_INT))
		cp->request[2] = mcu_ipc_read(cp->mbox, W_CP2AP_REQ_INT);
	spin_unlock(&cp->lock);

	if (!pending)
		return IRQ_NONE;

	if ((pending & BIT(IRQ_CP2AP_REQ_MIF)) && cp->has_mem_qos)
		queue_work(system_highpri_wq, &cp->mem_work);
	if (pending & BIT(IRQ_CP2AP_WAKELOCK)) {
		if (status & CP_WAKELOCK)
			__pm_stay_awake(cp->ws);
		else
			__pm_relax(cp->ws);
	}
	if (pending & BIT(IRQ_CP2AP_STATUS))
		sipc_tx_flow(cp->sipc, status & CP_FLOW_STOP);
	if (pending & BIT(IRQ_CP2AP_MSG))
		sipc_message(cp->sipc, msg);
	if ((pending & BIT(IRQ_CP2AP_ACTIVE)) && !(status & CP_ACTIVE))
		sipc_switched_off(cp->sipc);
	return IRQ_HANDLED;
}

/* ---- interrupts next to the mailbox ---- */

/* Under cp->lock */
static void cp_irq_enable(int irq, bool *is_on, bool on)
{
	if (*is_on == on)
		return;
	*is_on = on;
	if (on)
		enable_irq(irq);
	else
		disable_irq_nosync(irq);
}

/* It fell over before its main program was up. */
static irqreturn_t cp_fail_irq(int irq, void *data)
{
	struct cp *cp = data;

	scoped_guard(spinlock, &cp->lock)
		cp_irq_enable(irq, &cp->fail_on, false);
	cp_ctrl_update(cp, CP_CTRL_NS, CP_ACTIVE_REQ_CLR, CP_ACTIVE_REQ_CLR);
	sipc_crashed(cp->sipc, "it failed to start");
	return IRQ_HANDLED;
}

static irqreturn_t cp_wdt_irq(int irq, void *data)
{
	struct cp *cp = data;

	scoped_guard(spinlock, &cp->lock)
		cp_irq_enable(irq, &cp->wdt_on, false);
	cp_ctrl_update(cp, CP_CTRL_NS, CP_RESET_REQ_CLR, CP_RESET_REQ_CLR);
	sipc_crashed(cp->sipc, "its watchdog bit");
	return IRQ_HANDLED;
}

/* ---- SIM trays ---- */

static u32 cp_sim_bits(struct cp *cp)
{
	u32 bits = 0;
	int i;

	for (i = 0; i < ARRAY_SIZE(cp->sim); i++)
		if (cp->sim[i] && gpiod_get_value_cansleep(cp->sim[i]) > 0)
			bits |= AP_SIM_IN(i);
	return bits;
}

static irqreturn_t cp_sim_irq(int irq, void *data)
{
	struct cp *cp = data;
	int i = irq == cp->sim_irq[1];
	u32 bit = AP_SIM_IN(i);
	u32 now;

	msleep(100);		/* the tray bounces */
	now = cp_sim_bits(cp) & bit;

	guard(spinlock_irqsave)(&cp->lock);
	if (cp->running && (mcu_ipc_read(cp->mbox, W_AP2CP_STATUS) & bit) != now) {
		mcu_ipc_update(cp->mbox, W_AP2CP_STATUS, bit, now);
		cp_ring(cp, INT_AP2CP_SIM(i));
	}
	return IRQ_HANDLED;
}

/* ---- power ---- */

static bool cp_is_on(struct cp *cp)
{
	u32 v = 0;

	regmap_read(cp->pmu, PMU_RESET_SEQUENCER_STATUS, &v);
	return FIELD_GET(RESET_SEQUENCER_CP, v) == RESET_SEQUENCER_CP_ON;
}

static int cp_pmu_wait(struct cp *cp, u32 reg, u32 mask, u32 want)
{
	u32 v;
	int ret = regmap_read_poll_timeout(cp->pmu, reg, v, (v & mask) == want, 20, 50000);

	if (ret)
		dev_err(cp->dev, "PMU %#x is %#x\n", reg, v);
	return ret;
}

static int cp_assert_reset(struct cp *cp)
{
	int ret;

	regmap_update_bits(cp->pmu, PMU_CENTRAL_SEQ_CP_CONFIG, BIT(16), 0);
	regmap_update_bits(cp->pmu, PMU_RESET_AHEAD_CP, GENMASK(1, 0), 0);
	regmap_update_bits(cp->pmu, PMU_CLEANY_BUS_CP, BIT(0), 0);
	regmap_update_bits(cp->pmu, PMU_CP_DUMP_PC, BIT(0), 0);
	regmap_update_bits(cp->pmu, PMU_LOGIC_RESET_CP, GENMASK(1, 0), 0);
	regmap_update_bits(cp->pmu, PMU_TCXO_GATE_CP, BIT(0), 0);
	regmap_update_bits(cp->pmu, PMU_CP_DISABLE_ISO, BIT(0), BIT(0));
	regmap_update_bits(cp->pmu, PMU_CP_RESET_ISO, BIT(0), 0);
	ret = cp_ctrl_update(cp, CP_CTRL_NS, CP_PWRON, 0);
	if (ret)
		return ret;
	return cp_pmu_wait(cp, PMU_CENTRAL_SEQ_CP_STATUS, CENTRAL_SEQ_CP_STATES,
			   FIELD_PREP(CENTRAL_SEQ_CP_STATES, 0x80));
}

/* Power on for the first time, or let go after cp_assert_reset(). */
static int cp_release(struct cp *cp)
{
	bool again = cp_is_on(cp);
	int ret;

	if (again) {
		ret = cp_ctrl_update(cp, CP_CTRL_NS, SWEEPER_BYPASS_DATA_EN,
				     SWEEPER_BYPASS_DATA_EN);
		if (ret)
			return ret;
	}
	ret = cp_ctrl_update(cp, CP_CTRL_NS, CP_PWRON, CP_PWRON);
	if (!ret)
		ret = cp_ctrl_update(cp, CP_CTRL_S, CP_START, CP_START);
	if (ret)
		return ret;
	if (!again)
		return cp_pmu_wait(cp, PMU_RESET_SEQUENCER_STATUS, RESET_SEQUENCER_CP,
				   RESET_SEQUENCER_CP_ON);

	ret = cp_pmu_wait(cp, PMU_CENTRAL_SEQ_CP_STATUS, CENTRAL_SEQ_CP_STATES, 0);
	if (ret)
		return ret;
	regmap_update_bits(cp->pmu, PMU_CLEANY_BUS_CP_CONFIG, BIT(0), BIT(0));
	ret = cp_pmu_wait(cp, PMU_CLEANY_BUS_CP_STATUS, GENMASK(17, 16), 0);
	if (ret)
		return ret;
	return cp_ctrl_update(cp, CP_CTRL_NS, SWEEPER_BYPASS_DATA_EN, 0);
}

/*
 * Tell the voice software's reader in the sound DSP that it is gone. The word
 * is in memory both may write while the modem runs (clean_vss_magic_code()).
 */
static void cp_clear_voice(struct cp *cp)
{
	void *p = memremap(cp->base + cp->vss_off + VSS_MAGIC, SZ_4K, MEMREMAP_WC);

	if (p) {
		WRITE_ONCE(*(u32 *)p, 0);
		dma_wmb();
		memunmap(p);
	}
	abox_modem_reset();
}

/* ---- what the SIPC driver asks for ---- */

static int cp_hold(void *priv)
{
	struct cp *cp = priv;
	unsigned long err;
	u32 v;
	int ret;

	scoped_guard(spinlock_irqsave, &cp->lock) {
		cp->running = false;
		cp->masked = 0xffff;
		mcu_ipc_mask(cp->mbox, cp->masked);
		cp_irq_enable(cp->irq_msg, &cp->msg_on, false);
		cp_irq_enable(cp->irq_fail, &cp->fail_on, false);
		cp_irq_enable(cp->irq_wdt, &cp->wdt_on, false);
	}
	synchronize_irq(cp->irq_msg);
	synchronize_irq(cp->irq_fail);
	synchronize_irq(cp->irq_wdt);
	__pm_relax(cp->ws);
	cp_mem_release(cp);

	/* readable means: a firmware was accepted since the phone was switched on */
	if (!cp_ctrl_read(CP_CTRL_NS, &v) && cp_is_on(cp)) {
		scoped_guard(spinlock_irqsave, &cp->lock)
			cp_ring(cp, INT_AP2CP_WAKEUP);
		msleep(5);
		cp_ctrl_update(cp, CP_CTRL_NS, SELECT_DUMP_PC_NO_PG, SELECT_DUMP_PC_NO_PG);
		hrtimer_cancel(&cp->vote_timer);
		scoped_guard(spinlock_irqsave, &cp->lock)
			cp_vote(cp);
		ret = cp_assert_reset(cp);
		scoped_guard(spinlock_irqsave, &cp->lock) {
			cp_unvote(cp);
			writel(readl(cp->mbox + MCU_IPC_MCUCTLR) | MCU_IPC_RESET,
			       cp->mbox + MCU_IPC_MCUCTLR);
			udelay(5);
			mcu_ipc_mask(cp->mbox, cp->masked);
		}
		if (ret)
			return ret;
	} else {
		hrtimer_cancel(&cp->vote_timer);
		scoped_guard(spinlock_irqsave, &cp->lock)
			cp_unvote(cp);
	}
	cp_clear_voice(cp);

	cp_smc(SMC_SSS_CLK, SSS_CLK_ENABLE, 0, 0);
	err = cp_smc(SMC_CP, SMC_MODE_RE_INIT, 0, 0);
	cp_smc(SMC_SSS_CLK, SSS_CLK_DISABLE, 0, 0);
	if (err && err != SMC_CP_NOT_WORKING) {
		dev_err(cp->dev, "secure world keeps the modem's memory: %#lx\n", err);
		return -EACCES;
	}
	return 0;
}

static void *cp_load_map(void *priv, size_t *size)
{
	struct cp *cp = priv;

	*size = cp->ipc_off;
	return memremap(cp->base, cp->ipc_off, MEMREMAP_WC);
}

static void cp_load_unmap(void *priv, void *mem)
{
	memunmap(mem);
}

/*
 * The boot loader's image may hold a map of the modem's memory. If it does,
 * the secure world goes by it, which it has to be told, and it must be the map
 * we go by. Samsung's shm_probe() looks for it in what S-Boot loaded, at 0x200
 * (behind the table of contents) + 0xa0; here it is the image just loaded.
 */
static int cp_check_map(struct cp *cp)
{
	u32 ipc_off = 0, ipc_size = 0, vss_off = 0;
	struct {
		__le32 id, dram_size, ext_size, count;
		struct {
			__le32 tag, addr, size;
		} bin[CP_MAP_ENTRIES];
	} t;
	void *mem;
	u32 i, n;

	cp->own_map = false;
	mem = memremap(cp->base, SZ_4K, MEMREMAP_WC);
	if (!mem)
		return -ENOMEM;
	memcpy(&t, mem + CP_MAP_TABLE, sizeof(t));
	memunmap(mem);

	if (le32_to_cpu(t.id) >> 8 != 0x4d454d)		/* "MEM", version */
		return 0;
	n = min_t(u32, le32_to_cpu(t.count), CP_MAP_ENTRIES);
	for (i = 0; i < n; i++) {
		switch (le32_to_cpu(t.bin[i].tag) & 0xffffff) {
		case 0x495043:	/* "IPC" */
			ipc_off = le32_to_cpu(t.bin[i].addr);
			ipc_size = le32_to_cpu(t.bin[i].size);
			break;
		case 0x565353:	/* "VSS" */
			vss_off = le32_to_cpu(t.bin[i].addr);
			break;
		}
	}
	if (ipc_off != cp->ipc_off || ipc_size < cp->ipc_size || vss_off != cp->vss_off) {
		dev_err(cp->dev, "this firmware wants its shared part at %#x + %#x and voice at %#x; the device tree differs\n",
			ipc_off, ipc_size, vss_off);
		return -EINVAL;
	}
	cp->own_map = true;
	return 0;
}

static int cp_verify(void *priv, u32 boot_size, u32 main_size)
{
	struct cp *cp = priv;
	unsigned long err;
	int ret;

	ret = cp_check_map(cp);
	if (ret)
		return ret;
	/* the firmware is out of the write buffers */
	mb();
	cp_smc(SMC_SSS_CLK, SSS_CLK_ENABLE, 0, 0);
	err = cp_smc(SMC_CP, SMC_MODE_NORMAL | (cp->own_map ? (u32)cp->base : 0),
		     boot_size, main_size);
	cp_smc(SMC_SSS_CLK, SSS_CLK_DISABLE, 0, 0);
	if (err) {
		dev_err(cp->dev, "secure world refuses the firmware: %#lx\n", err);
		return -EKEYREJECTED;
	}
	return 0;
}

static int cp_start(void *priv, unsigned int sim_slots)
{
	struct cp *cp = priv;
	u32 sims = cp_sim_bits(cp);
	u32 v;
	int i, ret;

	scoped_guard(spinlock_irqsave, &cp->lock) {
		for (i = 0; i < MCU_IPC_WORDS; i++)
			mcu_ipc_write(cp->mbox, i, 0);
		writel(0xffff, cp->mbox + MCU_IPC_INTCR1);
		mcu_ipc_take(cp->mbox, 0);
		mcu_ipc_write(cp->mbox, W_AP2CP_STATUS,
			      FIELD_PREP(AP_SYS_REV, cp->sys_rev) |
			      FIELD_PREP(AP_DUAL_SIM, sim_slots - 1) | sims | AP_ACTIVE);
		cp->running = true;
		cp->masked = 0xffff & ~IRQ_CP2AP_USED;
		mcu_ipc_mask(cp->mbox, cp->masked);
		memset(cp->request, 0, sizeof(cp->request));
		cp_irq_enable(cp->irq_msg, &cp->msg_on, true);
		cp_vote(cp);
	}

	ret = cp_release(cp);
	scoped_guard(spinlock_irqsave, &cp->lock)
		cp_unvote(cp);
	if (ret)
		return ret;

	msleep(300);
	ret = readl_poll_timeout(cp->mbox + MCU_IPC_WORD(W_CP2AP_STATUS), v,
				 FIELD_GET(CP_STATUS, v), 10000, 2000000);
	if (ret)
		return ret;
	scoped_guard(spinlock_irqsave, &cp->lock)
		cp_irq_enable(cp->irq_fail, &cp->fail_on, true);
	return 0;
}

static void cp_boot_ready(void *priv)
{
	mbox_set(priv, AP_STATUS, FIELD_PREP(AP_STATUS, 1));
}

static void cp_booted(void *priv)
{
	cp_ctrl_update(priv, CP_CTRL_NS, SELECT_DUMP_PC_NO_PG, 0);
}

static void cp_online(void *priv)
{
	struct cp *cp = priv;

	scoped_guard(spinlock_irqsave, &cp->lock) {
		if (!cp->running)
			return;
		cp_irq_enable(cp->irq_fail, &cp->fail_on, false);
		cp_irq_enable(cp->irq_wdt, &cp->wdt_on, true);
	}
	abox_modem_online();
}

static void cp_stopped(void *priv)
{
	struct cp *cp = priv;

	cp_clear_voice(cp);
	__pm_relax(cp->ws);
	cp_mem_release(cp);
}

/* Keep our own copy of the memory levels: the modem can write to its one */
static void cp_mem_levels(struct cp *cp, const u8 *table, size_t size)
{
	size_t data = 8 + get_unaligned_le32(table + 4) * 8;
	unsigned int i, n;

	cp->num_mem_khz = 0;
	for (i = 0; i < get_unaligned_le32(table + 4); i++) {
		n = get_unaligned_le32(table + 8 + i * 8 + 4);
		if (memcmp(table + 8 + i * 8, "MIF", 3)) {
			data += n * 4;
			continue;
		}
		if (n > ARRAY_SIZE(cp->mem_khz) || data + n * 4 > size)
			return;
		for (i = 0; i < n; i++)
			cp->mem_khz[i] = get_unaligned_le32(table + data + i * 4);
		cp->num_mem_khz = n;
		return;
	}
}

static void cp_prepare(void *priv, void *ipc)
{
	struct cp *cp = priv;
	void __iomem *fuse;
	void *ect, *table;
	int ret = -ENODEV;

	table = kzalloc(SIPC_CLK_TABLE_MAX, GFP_KERNEL);
	ect = table && cp->ect_size ? memremap(cp->ect, cp->ect_size, MEMREMAP_WC) : NULL;
	if (ect) {
		ret = sipc_clk_table(ect, cp->ect_size, table, SIPC_CLK_TABLE_MAX);
		memunmap(ect);
	}
	if (table) {
		cp_mem_levels(cp, table, SIPC_CLK_TABLE_MAX);
		memcpy(ipc + SIPC_CLK_TABLE_OFFSET, table, SIPC_CLK_TABLE_MAX);
	}
	kfree(table);
	if (ret < 0)
		dev_warn(cp->dev, "no table of clock levels for the modem: %d\n", ret);

	fuse = ioremap(CHIPID_HPM_ASV14, 4);
	if (fuse) {
		put_unaligned_le16(0xedac, ipc + ETDAC_OFFSET);
		put_unaligned_le16(0, ipc + ETDAC_OFFSET + 2);
		put_unaligned_le32(readl(fuse) & 0x1fff, ipc + ETDAC_OFFSET + 4);
		iounmap(fuse);
	}
	/* the message that follows is a device write, which orders these */
}

static void cp_show(void *priv, struct seq_file *f)
{
	struct cp *cp = priv;
	u32 v = 0;
	int i;

	seq_puts(f, "mailbox:");
	for (i = 0; i < 10; i++)
		seq_printf(f, " %08x", mcu_ipc_read(cp->mbox, i));
	seq_printf(f, "\npending %08x held back %08x, vote %d\n",
		   readl(cp->mbox + MCU_IPC_INTSR0), readl(cp->mbox + MCU_IPC_INTMR0), cp->vote);
	regmap_read(cp->pmu, PMU_RESET_SEQUENCER_STATUS, &v);
	seq_printf(f, "reset sequencer %#x\n", v);
	for (i = CP_CTRL_S; i <= CP_CTRL_NS; i++)
		if (!cp_ctrl_read(i, &v))
			seq_printf(f, "CP_CTRL_%s %#x\n", i ? "NS" : "S", v);
	seq_printf(f, "asked for: cpu %#x memory %#x bus %#x\n",
		   cp->request[0], cp->request[1], cp->request[2]);
	seq_printf(f, "memory %pap + %#zx, shared part at %#x + %#x, voice at %#x%s\n",
		   &cp->base, cp->size, cp->ipc_off, cp->ipc_size, cp->vss_off,
		   cp->own_map ? " (from the image)" : "");
}

static const struct sipc_ops cp_ops = {
	.owner = THIS_MODULE,
	.send = cp_send,
	.rx_irq = cp_rx_irq,
	.hold = cp_hold,
	.load_map = cp_load_map,
	.load_unmap = cp_load_unmap,
	.verify = cp_verify,
	.start = cp_start,
	.boot_ready = cp_boot_ready,
	.booted = cp_booted,
	.online = cp_online,
	.prepare = cp_prepare,
	.stopped = cp_stopped,
	.show = cp_show,
};

/*
 * modem-s327ap-sipc-pdata.dtsi, in its order. Links Samsung keeps for certain
 * operators (umts_atc0, smd4, umts_ciq0, umts_mdmi) are left out there, too,
 * on phones for other regions.
 */
static const struct sipc_link_cfg cp_links[] = {
	{ NULL,		 35, false,  16, 2048,   16, 2048 },	/* umts_cass */
	{ "umts_ipc0",	235, false,  16, 4096,   32, 4096 },
	{ "umts_ipc1",	236, false,  16, 4096,   32, 4096 },	/* the second SIM */
	{ "umts_rfs0",	245, false,  16, 2048,  512, 2048 },
	{ NULL,		  1, false,  32, 2048,   64, 2048 },	/* umts_csd */
	{ "umts_router", 25, false,  16, 2048,   16, 2048 },	/* the modem's own AT commands */
	{ NULL,		 28, false,  16, 2048,  128, 2048 },	/* umts_dm0 */
	{ NULL,		 10, true,  256, 2048,  256, 2048 },	/* packets, high priority */
	{ NULL,		 11, true,  512, 2048, 1024, 2048 },	/* packets */
};

static const struct sipc_config cp_config = {
	.links = cp_links,
	.num_links = ARRAY_SIZE(cp_links),
	.num_pdn = 2,		/* internet, and one to spare for IMS or MMS */
};

/* ---- set-up ---- */

static int cp_memory(struct cp *cp)
{
	struct device_node *np = cp->dev->of_node;
	struct resource fw, voice, ipc, ect;
	int ret;

	ret = of_reserved_mem_region_to_resource_byname(np, "firmware", &fw);
	if (!ret)
		ret = of_reserved_mem_region_to_resource_byname(np, "voice", &voice);
	if (!ret)
		ret = of_reserved_mem_region_to_resource_byname(np, "ipc", &ipc);
	if (ret)
		return dev_err_probe(cp->dev, ret, "memory-region\n");
	/* one block for the secure world */
	if (voice.start != fw.end + 1 || ipc.start != voice.end + 1 ||
	    ipc.end > U32_MAX || resource_size(&voice) <= VSS_MAGIC)
		return dev_err_probe(cp->dev, -EINVAL, "memory is not in one piece\n");
	cp->base = fw.start;
	cp->size = ipc.end + 1 - fw.start;
	cp->vss_off = voice.start - fw.start;
	cp->ipc_off = ipc.start - fw.start;
	cp->ipc_size = resource_size(&ipc);

	if (!of_reserved_mem_region_to_resource_byname(np, "ect", &ect)) {
		cp->ect = ect.start;
		cp->ect_size = resource_size(&ect);
	}
	return 0;
}

static int cp_gpios(struct cp *cp)
{
	struct gpio_descs *rev;
	int i, v, ret;

	rev = devm_gpiod_get_array_optional(cp->dev, "hw-rev", GPIOD_IN);
	if (IS_ERR(rev))
		return dev_err_probe(cp->dev, PTR_ERR(rev), "hw-rev gpios\n");
	for (i = 0; rev && i < rev->ndescs; i++) {
		v = gpiod_get_value_cansleep(rev->desc[i]);
		if (v > 0)
			cp->sys_rev |= BIT(i);
	}

	for (i = 0; i < ARRAY_SIZE(cp->sim); i++) {
		cp->sim[i] = devm_gpiod_get_index_optional(cp->dev, "sim-detect", i, GPIOD_IN);
		if (IS_ERR(cp->sim[i]))
			return dev_err_probe(cp->dev, PTR_ERR(cp->sim[i]), "sim-detect gpio\n");
		if (!cp->sim[i])
			continue;
		cp->sim_irq[i] = gpiod_to_irq(cp->sim[i]);
		if (cp->sim_irq[i] < 0)
			return dev_err_probe(cp->dev, cp->sim_irq[i], "sim-detect irq\n");
		ret = devm_request_threaded_irq(cp->dev, cp->sim_irq[i], NULL, cp_sim_irq,
						IRQF_TRIGGER_RISING | IRQF_TRIGGER_FALLING |
						IRQF_ONESHOT, "modem-sim", cp);
		if (ret)
			return dev_err_probe(cp->dev, ret, "sim-detect irq\n");
	}
	return 0;
}

static void cp_mem_remove(void *data)
{
	struct cp *cp = data;

	cancel_work_sync(&cp->mem_work);
	dev_pm_qos_remove_request(&cp->mem_qos);
}

/* before the interrupts: they are gone when this is taken back */
static int cp_mem_init(struct cp *cp)
{
	struct platform_device *bus;
	struct device_node *np;
	int ret;

	INIT_WORK(&cp->mem_work, cp_mem_work);
	np = of_parse_phandle(cp->dev->of_node, "samsung,mif-bus", 0);
	if (!np)
		return 0;	/* a memory clock that never moves */
	bus = of_find_device_by_node(np);
	of_node_put(np);
	if (!bus)
		return -EPROBE_DEFER;
	ret = dev_pm_qos_add_request(&bus->dev, &cp->mem_qos,
				     DEV_PM_QOS_MIN_FREQUENCY, 0);
	put_device(&bus->dev);
	if (ret < 0)
		return dev_err_probe(cp->dev, ret, "memory clock\n");
	cp->has_mem_qos = true;
	return devm_add_action_or_reset(cp->dev, cp_mem_remove, cp);
}

static void cp_ws_unregister(void *ws)
{
	wakeup_source_unregister(ws);
}

static int cp_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct cp *cp;
	int ret;

	cp = devm_kzalloc(dev, sizeof(*cp), GFP_KERNEL);
	if (!cp)
		return -ENOMEM;
	cp->dev = dev;
	cp->masked = 0xffff;
	spin_lock_init(&cp->ctrl_lock);
	spin_lock_init(&cp->lock);
	hrtimer_setup(&cp->vote_timer, cp_vote_timer, CLOCK_MONOTONIC, HRTIMER_MODE_REL);
	platform_set_drvdata(pdev, cp);

	ret = cp_memory(cp);
	if (ret)
		return ret;
	cp->pmu = syscon_regmap_lookup_by_phandle(dev->of_node, "samsung,pmu-syscon");
	if (IS_ERR(cp->pmu))
		return dev_err_probe(dev, PTR_ERR(cp->pmu), "PMU\n");
	cp->mbox = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(cp->mbox))
		return PTR_ERR(cp->mbox);

	cp->irq_msg = platform_get_irq_byname(pdev, "mailbox");
	if (cp->irq_msg < 0)
		return cp->irq_msg;
	cp->irq_fail = platform_get_irq_byname(pdev, "active");
	if (cp->irq_fail < 0)
		return cp->irq_fail;
	cp->irq_wdt = platform_get_irq_byname(pdev, "reset-request");
	if (cp->irq_wdt < 0)
		return cp->irq_wdt;

	cp->ws = wakeup_source_register(dev, "modem");
	if (!cp->ws)
		return -ENOMEM;
	ret = devm_add_action_or_reset(dev, cp_ws_unregister, cp->ws);
	if (ret)
		return ret;
	ret = devm_device_init_wakeup(dev);
	if (ret)
		return ret;

	ret = cp_gpios(cp);
	if (ret)
		return ret;
	ret = cp_mem_init(cp);
	if (ret)
		return ret;
	/*
	 * Nothing here touches the hardware: a phone whose modem cannot be
	 * started still starts. The first to do so is SIPC_IOC_HOLD, which also
	 * stops a modem the last kernel left running.
	 */
	ret = devm_request_irq(dev, cp->irq_msg, cp_mbox_irq, IRQF_NO_AUTOEN, "modem", cp);
	if (!ret)
		ret = devm_request_irq(dev, cp->irq_fail, cp_fail_irq, IRQF_NO_AUTOEN,
				       "modem-active", cp);
	if (!ret)
		ret = devm_request_irq(dev, cp->irq_wdt, cp_wdt_irq, IRQF_NO_AUTOEN,
				       "modem-reset", cp);
	if (ret)
		return dev_err_probe(dev, ret, "interrupts\n");
	cp->ipc = devm_memremap(dev, cp->base + cp->ipc_off, cp->ipc_size, MEMREMAP_WC);
	if (IS_ERR(cp->ipc))
		return PTR_ERR(cp->ipc);

	cp->sipc = sipc_register(dev, &cp_config, &cp_ops, cp, cp->ipc, cp->ipc_size);
	if (IS_ERR(cp->sipc))
		return dev_err_probe(dev, PTR_ERR(cp->sipc), "SIPC\n");
	dev_info(dev, "memory %pap + %#zx, board revision %u\n", &cp->base, cp->size, cp->sys_rev);
	return 0;
}

static void cp_remove(struct platform_device *pdev)
{
	struct cp *cp = platform_get_drvdata(pdev);

	sipc_unregister(cp->sipc);	/* ends with cp_hold() */
	hrtimer_cancel(&cp->vote_timer);
}

/*
 * The daemon has asked the modem to write its data back and to switch off by
 * now. Whatever still runs ends with the power.
 */
static void cp_shutdown(struct platform_device *pdev)
{
	struct cp *cp = platform_get_drvdata(pdev);

	scoped_guard(spinlock_irqsave, &cp->lock) {
		if (!cp->running)
			return;
		cp->running = false;
		cp->masked = 0xffff;
		mcu_ipc_mask(cp->mbox, cp->masked);
	}
	cp_clear_voice(cp);
}

/* ---- sleep ---- */

/* The time, and whether the AP is awake: the modem keeps quiet if it is not. */
static void cp_tell_sleep(struct cp *cp, bool awake)
{
	struct timespec64 ts;

	ktime_get_real_ts64(&ts);
	guard(spinlock_irqsave)(&cp->lock);
	if (!cp->running)
		return;
	mcu_ipc_write(cp->mbox, W_AP2CP_TIME,
		      (u32)(ts.tv_sec % 3600) << 20 | ts.tv_nsec / NSEC_PER_USEC);
	mcu_ipc_update(cp->mbox, W_AP2CP_STATUS, AP_ACTIVE, awake ? AP_ACTIVE : 0);
	cp_ring(cp, INT_AP2CP_ACTIVE);
}

static void cp_wake_irqs(struct cp *cp, bool on)
{
	int irq[] = { cp->irq_msg, cp->irq_fail, cp->irq_wdt, cp->sim_irq[0], cp->sim_irq[1] };
	int i;

	for (i = 0; i < ARRAY_SIZE(irq); i++) {
		if (irq[i] <= 0)
			continue;
		if (on)
			enable_irq_wake(irq[i]);
		else
			disable_irq_wake(irq[i]);
	}
}

static int cp_suspend(struct device *dev)
{
	struct cp *cp = dev_get_drvdata(dev);
	int ret = sipc_suspend(cp->sipc);

	if (ret)
		return ret;
	cp_tell_sleep(cp, false);
	usleep_range(VOTE_HOLD_NS / 1000, VOTE_HOLD_NS / 1000 + 500);
	/* timers stop with us; do not leave the regulator on for the night */
	hrtimer_cancel(&cp->vote_timer);
	scoped_guard(spinlock_irqsave, &cp->lock)
		cp_unvote(cp);
	if (device_may_wakeup(dev))
		cp_wake_irqs(cp, true);
	return 0;
}

static int cp_resume(struct device *dev)
{
	struct cp *cp = dev_get_drvdata(dev);

	if (device_may_wakeup(dev))
		cp_wake_irqs(cp, false);
	cp_tell_sleep(cp, true);
	sipc_resume(cp->sipc);
	return 0;
}

static DEFINE_SIMPLE_DEV_PM_OPS(cp_pm_ops, cp_suspend, cp_resume);

static const struct of_device_id cp_of_match[] = {
	{ .compatible = "samsung,exynos7885-cp" },
	{ }
};
MODULE_DEVICE_TABLE(of, cp_of_match);

static struct platform_driver cp_driver = {
	.probe = cp_probe,
	.remove = cp_remove,
	.shutdown = cp_shutdown,
	.driver = {
		.name = "exynos7885-cp",
		.of_match_table = cp_of_match,
		.pm = pm_sleep_ptr(&cp_pm_ops),
		/* open files would outlive the device */
		.suppress_bind_attrs = true,
	},
};
module_platform_driver(cp_driver);

MODULE_DESCRIPTION("Exynos 7885 built-in modem");
MODULE_LICENSE("GPL");
