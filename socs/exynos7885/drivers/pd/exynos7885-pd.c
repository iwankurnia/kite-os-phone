// SPDX-License-Identifier: GPL-2.0-only
/*
 * Power domains of the Exynos 7885: ISP, camera, GPU
 *
 * S-Boot leaves them on. Switching one off is a request to the PMU after a few
 * registers that say how its clocks and memories are to go down; its clock
 * controller forgets everything meanwhile and is put back by hand afterwards
 * (pmucal_local.c and exynos7885/pmucal_local_exynos7885.h of Samsung's 4.4
 * kernel). The codec's domain is the kernel's own exynos-pm-domains.c, with the
 * codec's clock driver; it is not touched here. DISPAUD, with the display and the sound DSP, is left out: the
 * display driver depends on what S-Boot programmed there.
 *
 * NOT TRIED ON A PHONE YET. A register of a domain without power hangs the bus,
 * so nothing is switched off until user space allows it, one bit per domain:
 *
 *	echo 4 > /sys/module/exynos7885_pd/parameters/allow_off		GPU only
 */

#include <linux/bits.h>
#include <linux/err.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_domain.h>
#include <linux/pm_runtime.h>
#include <linux/regmap.h>
#include <linux/soc/samsung/exynos-pmu.h>

enum { PD_SAVE, PD_WRITE, PD_SKIP_NEXT_IF, PD_WAIT };

struct pd_reg {
	u32 type;
	u32 addr;
	u32 mask;
	u32 value;
};

#include "exynos7885-pd-regs.h"

#define PD_MAX_REGS		40
#define PD_ON			0xf
#define PD_TIMEOUT_US		1000
#define PD_MAX_BLOCKS		3

/* the domains are numbered from DISPAUD in every group of PMU registers */
#define PD_CONFIGURATION(n)	(0x4020 + (n) * 0x20)
#define PD_STATUS(n)		(0x4024 + (n) * 0x20)
#define PD_OPTION(n)		(0x4028 + (n) * 0x20)
#define PD_MEMORY_OPTION(n)	(0x4a28 + (n) * 0x20)

struct pd_desc {
	const char *name;
	unsigned int index;
	u32 option_mask;
	u32 option;
	const struct pd_reg *regs;
	unsigned int num_regs;
};

/* the number in the device tree and the bit in allow_off */
static const struct pd_desc pd_descs[] = {
	{ "isp", 2, 0x3, 2, isp_regs, ARRAY_SIZE(isp_regs) },
	{ "cam", 3, 0x3, 2, cam_regs, ARRAY_SIZE(cam_regs) },
	{ "g3d", 4, 0x1, 1, g3d_regs, ARRAY_SIZE(g3d_regs) },
};

struct exynos7885_pd {
	struct generic_pm_domain genpd;
	const struct pd_desc *desc;
	struct regmap *pmu;
	/* its clock controller, and the registers next to it */
	struct {
		u32 base;
		void __iomem *va;
	} blocks[PD_MAX_BLOCKS];
	u32 saved[PD_MAX_REGS];
	bool valid;
	/* lets the domain be looked at again when allow_off changes */
	struct platform_device *poke;
};

static struct exynos7885_pd *pds;
static unsigned int allow_off;

/* system power configuration for a domain that is going down: offset, value */
static const struct {
	u16 offset;
	u16 mask;
	u16 value;
} pd_off_seq[] = {
	{ 0x13c4, 0x3, 0x3 },	/* CLKSTOP_OPEN_CMU */
	{ 0x1444, 0x1, 0x0 },	/* FORCE_AUTOCLKGATE_CMU */
	{ 0x1484, 0x1, 0x0 },	/* CLKSTOP_CMU */
	{ 0x14c4, 0x1, 0x0 },	/* DISABLE_PLL_CMU */
	{ 0x1504, 0x3, 0x0 },	/* RESET_LOGIC */
	{ 0x1544, 0x3, 0x0 },	/* MEMORY */
	{ 0x1584, 0x3, 0x0 },	/* RESET_CMU */
	{ 0x1604, 0x1, 0x0 },	/* LPI_RESIDUAL_CMU */
};

static void __iomem *pd_addr(struct exynos7885_pd *pd, u32 addr)
{
	unsigned int i;

	for (i = 0; i < PD_MAX_BLOCKS && pd->blocks[i].va; i++)
		if (pd->blocks[i].base == (addr & ~0xffff))
			return pd->blocks[i].va + (addr & 0xffff);
	return NULL;
}

static int pd_map(struct device *dev, struct exynos7885_pd *pd)
{
	unsigned int i, n = 0;

	for (i = 0; i < pd->desc->num_regs; i++) {
		u32 base = pd->desc->regs[i].addr & ~0xffff;

		if (pd_addr(pd, base))
			continue;
		if (n == PD_MAX_BLOCKS)
			return -ENOSPC;
		pd->blocks[n].va = devm_ioremap(dev, base, SZ_64K);
		if (!pd->blocks[n].va)
			return -ENOMEM;
		pd->blocks[n++].base = base;
	}
	return 0;
}

static int pd_switch(struct exynos7885_pd *pd, u32 val)
{
	unsigned int n = pd->desc->index;
	u32 status;
	int ret;

	regmap_update_bits(pd->pmu, PD_CONFIGURATION(n), PD_ON, val);
	ret = regmap_read_poll_timeout_atomic(pd->pmu, PD_STATUS(n), status,
					      (status & PD_ON) == val, 1,
					      PD_TIMEOUT_US);
	if (ret)
		pr_err("exynos7885-pd: %s does not go %s (%#x)\n",
		       pd->desc->name, val ? "on" : "off", status);
	return ret;
}

static void pd_restore(struct exynos7885_pd *pd)
{
	const struct pd_desc *desc = pd->desc;
	unsigned int i;
	u32 val;

	for (i = 0; i < desc->num_regs; i++) {
		const struct pd_reg *r = &desc->regs[i];
		void __iomem *reg = pd_addr(pd, r->addr);

		switch (r->type) {
		case PD_SAVE:
		case PD_WRITE:
			val = r->type == PD_SAVE ? pd->saved[i] : r->value;
			if (r->mask != U32_MAX)
				val |= readl_relaxed(reg) & ~r->mask;
			writel_relaxed(val, reg);
			break;
		case PD_SKIP_NEXT_IF:
			if ((readl(reg) & r->mask) == r->value)
				i++;
			break;
		case PD_WAIT:
			if (readl_poll_timeout_atomic(reg, val,
						      (val & r->mask) == r->value,
						      1, PD_TIMEOUT_US))
				pr_err("exynos7885-pd: %s: PLL does not lock\n",
				       desc->name);
			break;
		}
	}
	/* the clocks have to run before the first access to the block */
	readl(pd_addr(pd, desc->regs[0].addr));
}

static int pd_power_on(struct generic_pm_domain *genpd)
{
	struct exynos7885_pd *pd = container_of(genpd, struct exynos7885_pd, genpd);
	int ret = pd_switch(pd, PD_ON);

	if (!ret && pd->valid)
		pd_restore(pd);
	return ret;
}

static int pd_power_off(struct generic_pm_domain *genpd)
{
	struct exynos7885_pd *pd = container_of(genpd, struct exynos7885_pd, genpd);
	const struct pd_desc *desc = pd->desc;
	unsigned int i;
	int ret;

	if (!(READ_ONCE(allow_off) & BIT(desc - pd_descs)))
		return -EBUSY;

	for (i = 0; i < desc->num_regs; i++)
		if (desc->regs[i].type == PD_SAVE)
			pd->saved[i] = readl_relaxed(pd_addr(pd, desc->regs[i].addr)) &
				       desc->regs[i].mask;
	pd->valid = true;

	/* pmucal_lpm_init[]: Samsung writes these two at boot */
	regmap_update_bits(pd->pmu, PD_OPTION(desc->index),
			   desc->option_mask, desc->option);
	regmap_update_bits(pd->pmu, PD_MEMORY_OPTION(desc->index), 0x3, 2);

	for (i = 0; i < ARRAY_SIZE(pd_off_seq); i++)
		regmap_update_bits(pd->pmu, pd_off_seq[i].offset + 4 * desc->index,
				   pd_off_seq[i].mask, pd_off_seq[i].value);

	ret = pd_switch(pd, 0);
	if (ret) {
		/* half way down is worse than either end */
		if (!pd_switch(pd, PD_ON))
			pd_restore(pd);
	}
	return ret;
}

static int allow_off_set(const char *val, const struct kernel_param *kp)
{
	int ret = param_set_uint(val, kp);
	unsigned int i;

	if (ret || !pds)
		return ret;
	for (i = 0; i < ARRAY_SIZE(pd_descs); i++)
		if (pds[i].poke && !pm_runtime_resume_and_get(&pds[i].poke->dev))
			pm_runtime_put_sync(&pds[i].poke->dev);
	return 0;
}

static const struct kernel_param_ops allow_off_ops = {
	.set = allow_off_set,
	.get = param_get_uint,
};
module_param_cb(allow_off, &allow_off_ops, &allow_off, 0644);
MODULE_PARM_DESC(allow_off,
		 "Domains that may lose power: 1 ISP, 2 camera, 4 GPU (untested, default 0)");

static int exynos7885_pd_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct genpd_onecell_data *data;
	struct exynos7885_pd *all;
	struct regmap *pmu;
	unsigned int i;
	int ret;

	pmu = exynos_get_pmu_regmap_by_phandle(dev->of_node, "samsung,pmu-syscon");
	if (IS_ERR(pmu))
		return dev_err_probe(dev, PTR_ERR(pmu), "no PMU\n");

	all = devm_kcalloc(dev, ARRAY_SIZE(pd_descs), sizeof(*all), GFP_KERNEL);
	data = devm_kzalloc(dev, sizeof(*data), GFP_KERNEL);
	if (!all || !data)
		return -ENOMEM;
	data->num_domains = ARRAY_SIZE(pd_descs);
	data->domains = devm_kcalloc(dev, data->num_domains,
				     sizeof(*data->domains), GFP_KERNEL);
	if (!data->domains)
		return -ENOMEM;

	for (i = 0; i < ARRAY_SIZE(pd_descs); i++) {
		struct exynos7885_pd *pd = &all[i];
		u32 status = 0;

		BUILD_BUG_ON(ARRAY_SIZE(isp_regs) > PD_MAX_REGS ||
			     ARRAY_SIZE(cam_regs) > PD_MAX_REGS ||
			     ARRAY_SIZE(g3d_regs) > PD_MAX_REGS);
		pd->desc = &pd_descs[i];
		pd->pmu = pmu;
		ret = pd_map(dev, pd);
		if (ret)
			return ret;
		pd->genpd.name = pd->desc->name;
		pd->genpd.power_on = pd_power_on;
		pd->genpd.power_off = pd_power_off;
		/* allow_off decides, not whether every driver has probed */
		pd->genpd.flags = GENPD_FLAG_NO_STAY_ON;
		data->domains[i] = &pd->genpd;

		/* off already means: nobody has saved what to put back */
		regmap_read(pmu, PD_STATUS(pd->desc->index), &status);
		dev_info(dev, "%s is %s\n", pd->desc->name,
			 (status & PD_ON) == PD_ON ? "on" : "off");
		ret = pm_genpd_init(&pd->genpd, NULL, (status & PD_ON) != PD_ON);
		if (ret)
			return ret;
	}

	ret = of_genpd_add_provider_onecell(dev->of_node, data);
	if (ret)
		return ret;

	for (i = 0; i < ARRAY_SIZE(pd_descs); i++) {
		struct platform_device *poke;

		poke = platform_device_register_simple("exynos7885-pd-poke", i,
						       NULL, 0);
		if (IS_ERR(poke))
			continue;
		if (pm_genpd_add_device(&all[i].genpd, &poke->dev)) {
			platform_device_unregister(poke);
			continue;
		}
		pm_runtime_enable(&poke->dev);
		all[i].poke = poke;
	}
	pds = all;

	return 0;
}

static const struct of_device_id exynos7885_pd_of_match[] = {
	{ .compatible = "samsung,exynos7885-pmu-domains" },
	{ }
};

static struct platform_driver exynos7885_pd_driver = {
	.driver = {
		.name = "exynos7885-pd",
		.of_match_table = exynos7885_pd_of_match,
		.suppress_bind_attrs = true,
	},
	.probe = exynos7885_pd_probe,
};

static int __init exynos7885_pd_init(void)
{
	return platform_driver_register(&exynos7885_pd_driver);
}
core_initcall_sync(exynos7885_pd_init);
