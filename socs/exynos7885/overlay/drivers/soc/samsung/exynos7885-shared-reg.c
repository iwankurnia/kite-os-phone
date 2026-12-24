// SPDX-License-Identifier: GPL-2.0-only
/*
 * Exynos 7885: the vote for the external regulator the AP shares with the
 * modem and the Wi-Fi block (exynos_pmu_shared_reg_enable() in Samsung's
 * drivers/misc/mcu_ipc/mcu_ipc.c). One bit, more than one user: Wi-Fi during
 * its reset, the modem's driver around each interrupt it sends.
 */
#include <linux/export.h>
#include <linux/err.h>
#include <linux/init.h>
#include <linux/mfd/syscon.h>
#include <linux/regmap.h>
#include <linux/spinlock.h>
#include <linux/soc/samsung/exynos7885-shared-reg.h>

#define EXT_REGULATOR_SHARED_OPTION	0x3648
#define EXT_REGULATOR_VOTE		BIT(2)

static DEFINE_SPINLOCK(shared_reg_lock);
static unsigned int shared_reg_users;
static struct regmap *shared_reg_pmu;

int exynos7885_shared_reg_get(void)
{
	unsigned long flags;
	int ret = 0;

	if (!shared_reg_pmu)
		return -ENODEV;
	spin_lock_irqsave(&shared_reg_lock, flags);
	if (!shared_reg_users)
		ret = regmap_set_bits(shared_reg_pmu, EXT_REGULATOR_SHARED_OPTION,
				      EXT_REGULATOR_VOTE);
	if (!ret)
		shared_reg_users++;
	spin_unlock_irqrestore(&shared_reg_lock, flags);
	return ret;
}
EXPORT_SYMBOL_GPL(exynos7885_shared_reg_get);

void exynos7885_shared_reg_put(void)
{
	unsigned long flags;

	spin_lock_irqsave(&shared_reg_lock, flags);
	if (!WARN_ON_ONCE(!shared_reg_users) && !--shared_reg_users)
		regmap_clear_bits(shared_reg_pmu, EXT_REGULATOR_SHARED_OPTION,
				  EXT_REGULATOR_VOTE);
	spin_unlock_irqrestore(&shared_reg_lock, flags);
}
EXPORT_SYMBOL_GPL(exynos7885_shared_reg_put);

static int __init exynos7885_shared_reg_init(void)
{
	struct regmap *map = syscon_regmap_lookup_by_compatible("samsung,exynos7885-pmu");

	/* a kernel for several chips runs on another one */
	if (!IS_ERR(map))
		shared_reg_pmu = map;
	return 0;
}
subsys_initcall(exynos7885_shared_reg_init);
