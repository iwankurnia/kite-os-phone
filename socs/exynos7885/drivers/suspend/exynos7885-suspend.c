// SPDX-License-Identifier: GPL-2.0-only
/*
 * System sleep states of the Exynos 7885 below s2idle
 *
 * PSCI on this chip is version 0.1 with nothing but CPU_SUSPEND, CPU_OFF and
 * CPU_ON, but Samsung's kernel reaches its system power modes through
 * CPU_SUSPEND all the same: it programs the PMU for the mode, and passes a
 * power state that tells EL3 what is going to happen (exynos-pm.c,
 * exynos-powermode.c, cal-if/pmucal_system.c and
 * psci_suspend_customized_finisher() in arch/arm64/kernel/psci.c of the 4.4
 * kernel). This driver does the same behind the platform suspend interface:
 *
 *   shallow (SICD, power state 0x1): the clocks stop and the DRAM goes into
 *	self-refresh; no block loses its registers. Any interrupt wakes.
 *   deep (SLEEP with DISPAUD on, power state 0x03000000): everything but the
 *	ALIVE and DISPAUD blocks loses power. Samsung uses this mode for a call
 *	with the screen off. Here it stands in for the full SLEEP because the
 *	display driver lives on what S-Boot programmed into DECON and DSIM.
 *
 * NOTHING HERE HAS RUN ON A PHONE. Both states are off until they are asked
 * for, and can then hang the phone (hold power and volume down for 10 s) or
 * lose what was in memory:
 *
 *	echo 1 > /sys/module/exynos7885_suspend/parameters/states	shallow
 *	echo 2 > ...							deep
 *	echo 3 > ...							both
 *
 * The states then show up in /sys/power/mem_sleep. docs/POWER.md has the order
 * to try things in.
 */

#include <linux/bits.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/psci.h>
#include <linux/soc/samsung/exynos-pmu.h>
#include <linux/suspend.h>

#include <asm/suspend.h>

enum pmucal_type {
	PMUCAL_WRITE,
	PMUCAL_SAVE,
	PMUCAL_WAIT,
	PMUCAL_SKIP_IF,
};

struct pmucal_op {
	u32 type;
	u32 addr;
	u32 mask;
	u32 value;
	u16 domain;	/* status register of the domain it is in, or 0 */
	bool saved;
};

#include "exynos7885-pmucal.h"

#define PMU_BASE			0x11c80000

#define PMU_CONNECT_REQ_STATUS		0x00d4
#define PMU_WAKEUP_STAT			0x0600
#define PMU_WAKEUP_STAT2		0x0604
#define PMU_WAKEUP_STAT3		0x0608
#define PMU_WAKEUP_STAT4		0x0640
#define PMU_DOMAIN_ON			0xf

/* psci_power_state_pack(id, type, affinity level) of Samsung's psci.c */
#define PSCI_SYSTEM_IDLE		0x00000001	/* (1, 0, 0) */
#define PSCI_SYSTEM_SLEEP		0x03000000	/* (0, 0, 3) */

/* wakeup-masks in exynos7885.dtsi: a set bit keeps that source out */
static const struct {
	u16 offset;
	u32 sicd;
	u32 sleep;
} wakeup_masks[] = {
	{ 0x64c, 0x400201c0, 0x500f7e7e },
	{ 0x650, 0x00000000, 0xffff02ff },
	{ 0x654, 0x00000000, 0xffff00ff },
	{ 0x644, 0x00000000, 0x00000000 },
};

/*
 * What Samsung's drivers set up themselves on resume and ours take from S-Boot:
 * both temperature sensors (TRIMINFO and results are read-only, writing them
 * does nothing) and the mode of the USI blocks.
 */
static const struct {
	u32 addr;
	u32 count;
} extra_regs[] = {
	{ 0x10070000, 0x100 / 4 },
	{ 0x10074000, 0x100 / 4 },
	{ 0x10032000, 3 },
};
static u32 extra_save[0x100 / 4 * 2 + 3];

/* every 64 KB block the tables touch, mapped when the states are switched on */
static struct {
	u32 base;
	void __iomem *va;
} blocks[48];
static unsigned int num_blocks;

static void __iomem *block_find(u32 addr)
{
	unsigned int i;

	for (i = 0; i < num_blocks; i++)
		if (blocks[i].base == (addr & ~0xffff))
			return blocks[i].va + (addr & 0xffff);
	return NULL;
}

static int block_map(u32 addr)
{
	void __iomem *va;

	if (block_find(addr))
		return 0;
	if (num_blocks == ARRAY_SIZE(blocks))
		return -ENOSPC;
	va = ioremap(addr & ~0xffff, SZ_64K);
	if (!va)
		return -ENOMEM;
	blocks[num_blocks].base = addr & ~0xffff;
	blocks[num_blocks].va = va;
	num_blocks++;
	return 0;
}

static int seq_map(const struct pmucal_op *seq, unsigned int num)
{
	unsigned int i;
	int ret;

	for (i = 0; i < num; i++) {
		ret = block_map(seq[i].addr);
		if (ret)
			return ret;
	}
	return 0;
}

static u32 pmu_read(u32 offset)
{
	return readl_relaxed(block_find(PMU_BASE + offset));
}

static void pmu_write(u32 val, u32 offset)
{
	writel_relaxed(val, block_find(PMU_BASE + offset));
}

/* a register in a block without power hangs the bus for good */
static bool op_reachable(const struct pmucal_op *op)
{
	return !op->domain ||
	       (pmu_read(op->domain) & PMU_DOMAIN_ON) == PMU_DOMAIN_ON;
}

static void op_write(const struct pmucal_op *op)
{
	void __iomem *reg = block_find(op->addr);
	u32 val = op->value;

	if (op->mask != U32_MAX)
		val |= readl_relaxed(reg) & ~op->mask;
	writel_relaxed(val, reg);
}

static void seq_save(struct pmucal_op *seq, unsigned int num)
{
	unsigned int i;

	for (i = 0; i < num; i++) {
		seq[i].saved = seq[i].type == PMUCAL_SAVE && op_reachable(&seq[i]);
		if (seq[i].saved)
			seq[i].value = readl_relaxed(block_find(seq[i].addr)) &
				       seq[i].mask;
	}
}

/* also restores: a saved register is one that is to be written */
static void seq_run(struct pmucal_op *seq, unsigned int num)
{
	unsigned int i;

	for (i = 0; i < num; i++) {
		if (seq[i].type == PMUCAL_SAVE ? !seq[i].saved :
						 seq[i].type != PMUCAL_WRITE)
			continue;
		seq[i].saved = false;
		if (op_reachable(&seq[i]))
			op_write(&seq[i]);
	}
	/* read back: the posted writes have to be there before a WFI */
	pmu_read(PMU_WAKEUP_STAT);
	mb();
}

#define SEQ(s)		s, ARRAY_SIZE(s)

static void extra_copy(bool save)
{
	unsigned int i, j, n = 0;

	for (i = 0; i < ARRAY_SIZE(extra_regs); i++)
		for (j = 0; j < extra_regs[i].count; j++, n++) {
			void __iomem *reg = block_find(extra_regs[i].addr + j * 4);

			if (save)
				extra_save[n] = readl_relaxed(reg);
			else
				writel_relaxed(extra_save[n], reg);
		}
}

static int finisher(unsigned long power_state)
{
	return psci_ops.cpu_suspend(power_state, __pa_symbol(cpu_resume));
}

/* one CPU is left, interrupts are off, syscore has saved GIC and timers */
static int exynos7885_suspend_enter(suspend_state_t state)
{
	bool deep = state == PM_SUSPEND_MEM;
	unsigned int i;
	int early;

	for (i = 0; i < ARRAY_SIZE(wakeup_masks); i++)
		pmu_write(deep ? wakeup_masks[i].sleep : wakeup_masks[i].sicd,
			  wakeup_masks[i].offset);

	if (deep) {
		extra_copy(true);
		seq_save(SEQ(pmucal_sleep_save));
		seq_run(SEQ(pmucal_sleep_enter));
	} else {
		seq_run(SEQ(pmucal_sicd_enter));
	}

	/*
	 * The CPU PM notifier asked for this core to be cut on the next WFI.
	 * That is cpuidle's way; here the PMU's central sequence, armed above,
	 * takes the core together with everything else.
	 */
	exynos7885_pmu_keep_this_cpu();

	/* not 0: something was pending and EL3 came straight back */
	early = cpu_suspend(deep ? PSCI_SYSTEM_SLEEP : PSCI_SYSTEM_IDLE, finisher);

	if (deep) {
		if (early)
			seq_run(SEQ(pmucal_sleep_early));
		else
			seq_run(SEQ(pmucal_sleep_exit));
		seq_run(SEQ(pmucal_sleep_save));
		if (!early)
			extra_copy(false);
	} else {
		if (early)
			seq_run(SEQ(pmucal_sicd_early));
		else
			seq_run(SEQ(pmucal_sicd_exit));
	}

	pr_info("exynos7885-suspend: %s, woken by %08x %08x %08x %08x, requests %08x\n",
		early ? "did not sleep" : "slept",
		pmu_read(PMU_WAKEUP_STAT), pmu_read(PMU_WAKEUP_STAT2),
		pmu_read(PMU_WAKEUP_STAT3), pmu_read(PMU_WAKEUP_STAT4),
		pmu_read(PMU_CONNECT_REQ_STATUS));

	return early ? -EAGAIN : 0;
}

#define STATE_SHALLOW	BIT(0)
#define STATE_DEEP	BIT(1)

static unsigned int states;

static int exynos7885_suspend_valid(suspend_state_t state)
{
	return (state == PM_SUSPEND_STANDBY && (states & STATE_SHALLOW)) ||
	       (state == PM_SUSPEND_MEM && (states & STATE_DEEP));
}

static const struct platform_suspend_ops exynos7885_suspend_ops = {
	.valid = exynos7885_suspend_valid,
	.enter = exynos7885_suspend_enter,
};

static int exynos7885_suspend_map(void)
{
	unsigned int i;
	int ret;

	ret = block_map(PMU_BASE);
	ret = ret ?: seq_map(SEQ(pmucal_init));
	ret = ret ?: seq_map(SEQ(pmucal_sicd_enter));
	ret = ret ?: seq_map(SEQ(pmucal_sicd_exit));
	ret = ret ?: seq_map(SEQ(pmucal_sicd_early));
	ret = ret ?: seq_map(SEQ(pmucal_sleep_enter));
	ret = ret ?: seq_map(SEQ(pmucal_sleep_save));
	ret = ret ?: seq_map(SEQ(pmucal_sleep_exit));
	ret = ret ?: seq_map(SEQ(pmucal_sleep_early));
	for (i = 0; !ret && i < ARRAY_SIZE(extra_regs); i++)
		ret = block_map(extra_regs[i].addr);

	return ret;
}

static DEFINE_MUTEX(setup_lock);

/*
 * Samsung runs this once at boot: how each block answers the PMU, how long the
 * regulators and the crystal take, and the automatic clock gating of the buses.
 * The sleep states need it. It should also save power while awake, so it can be
 * tried on its own; there is no way back but a reboot.
 */
static bool pmu_init;

static int pmu_init_set(const char *val, const struct kernel_param *kp)
{
	bool on;
	int ret = kstrtobool(val, &on);

	if (ret)
		return ret;

	guard(mutex)(&setup_lock);
	if (!on || pmu_init)
		return on == pmu_init ? 0 : -EBUSY;
	if (!of_machine_is_compatible("samsung,exynos7885"))
		return -ENODEV;
	/* on the command line nothing can be mapped yet */
	if (system_state != SYSTEM_RUNNING)
		return -EAGAIN;

	ret = exynos7885_suspend_map();
	if (ret)
		return ret;
	seq_run(SEQ(pmucal_init));
	pmu_init = true;

	return 0;
}

static const struct kernel_param_ops pmu_init_ops = {
	.set = pmu_init_set,
	.get = param_get_bool,
};
module_param_cb(pmu_init, &pmu_init_ops, &pmu_init, 0644);
MODULE_PARM_DESC(pmu_init, "Run Samsung's PMU and clock gating setup (untested, default off)");

static int states_set(const char *val, const struct kernel_param *kp)
{
	unsigned int new;
	int ret = kstrtouint(val, 0, &new);

	if (ret)
		return ret;
	if (new & ~(STATE_SHALLOW | STATE_DEEP))
		return -EINVAL;
	if (new) {
		ret = pmu_init_set("1", NULL);
		if (ret)
			return ret;
	}

	guard(mutex)(&setup_lock);
	/* suspend_set_ops() only ever adds states */
	if (states & ~new)
		return -EBUSY;
	if (states == new)
		return 0;
	states = new;
	suspend_set_ops(&exynos7885_suspend_ops);

	return 0;
}

static const struct kernel_param_ops states_ops = {
	.set = states_set,
	.get = param_get_uint,
};
module_param_cb(states, &states_ops, &states, 0644);
MODULE_PARM_DESC(states, "Offer 1: shallow (SICD), 2: deep (SLEEP), 3: both (untested, default 0)");

MODULE_DESCRIPTION("Exynos 7885 system sleep states");
MODULE_LICENSE("GPL");
