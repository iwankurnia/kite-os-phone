// SPDX-License-Identifier: GPL-2.0-only
/*
 * Exynos 7885 CMU_MFCMSCL: clocks of the video codec and its SysMMU
 *
 * Copyright (C) 2026 The KiteOS project
 *
 * This is not part of drivers/clk/samsung/clk-exynos7885.c for two reasons.
 *
 * The controller loses its registers with the power of its block, and reading
 * them then is a machine check. So it is a device in that power domain, and
 * the clock framework resumes it before it touches a clock.
 *
 * And it leaves the gates alone. The driver there puts every gate it knows
 * under manual control, and opens and closes it itself. The vendor kernel runs
 * this block on hardware gating: every IP asks for its clock over a Q-channel,
 * and the PMU uses the same channels to stop the clocks before it takes the
 * power away. Gates held open by hand would not let it.
 *
 * Registers: cmucal-sfr.c and cmucal-qch.c of the SM-A530F kernel
 * (exynos7885-dev/kernel_samsung_exynos7885, lineage-18.1,
 * drivers/soc/samsung/cal-if/exynos7885). What is kept over a power-down, and
 * the order of putting it back: mfcmscl_save[] in pmucal_local_exynos7885.h.
 */

#include <linux/bits.h>
#include <linux/clk-provider.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/pm_runtime.h>
#include <linux/slab.h>
#include <linux/spinlock.h>

/* CMU_MFCMSCL, 0x12cb0000 */
#define MUX_MFC_USER		0x0100
#define MUX_MSCL_USER		0x0120
#define MUX_USER_SELECT		BIT(4)	/* 0: 26 MHz, 1: from CMU_TOP */
#define MUX_USER_BUSY		BIT(7)
#define CONTROLLER_OPTION	0x0800
#define CONTROLLER_OPTION_MASK	GENMASK(29, 28)	/* power management, auto gating */
#define DIV_APB			0x1800
#define QCH_CON_FIRST		0x3000
#define QCH_CON_MFC		0x3014
#define QCH_CON_SMMU		0x3020
#define QCH_CON_COUNT		10	/* 0x3000..0x3024 */
#define QCH_ENABLE		BIT(0)
#define QCH_CLOCK_REQ		BIT(1)

/* SYSREG_MFCMSCL, 0x12ca0000 */
#define DRCG_EN			0x3000	/* bus clock gating */

struct mfcmscl {
	struct device *dev;
	void __iomem *cmu;
	void __iomem *sysreg;
	spinlock_t lock;	/* QCH_CON registers */
	bool saved;
	u32 div;
	u32 option;
	u32 drcg;
	u32 qch[QCH_CON_COUNT];
};

struct mfcmscl_qch {
	struct clk_hw hw;
	struct mfcmscl *cmu;
	unsigned int offset;
};

#define to_qch(_hw) container_of(_hw, struct mfcmscl_qch, hw)

/* ra_req_enable_qch() of the vendor: only without a Q-channel we ask by hand */
static void mfcmscl_qch_request(struct mfcmscl_qch *qch, bool on)
{
	unsigned long flags;
	u32 val;

	spin_lock_irqsave(&qch->cmu->lock, flags);
	val = readl(qch->cmu->cmu + qch->offset);
	if (!(val & QCH_ENABLE)) {
		if (on)
			val |= QCH_CLOCK_REQ;
		else
			val &= ~QCH_CLOCK_REQ;
		writel(val, qch->cmu->cmu + qch->offset);
	}
	spin_unlock_irqrestore(&qch->cmu->lock, flags);
}

static int mfcmscl_qch_enable(struct clk_hw *hw)
{
	mfcmscl_qch_request(to_qch(hw), true);
	return 0;
}

static void mfcmscl_qch_disable(struct clk_hw *hw)
{
	mfcmscl_qch_request(to_qch(hw), false);
}

static const struct clk_ops mfcmscl_qch_ops = {
	.enable = mfcmscl_qch_enable,
	.disable = mfcmscl_qch_disable,
};

/* A mux that hangs is worth a line in the log, like in the vendor's kernel */
static void mfcmscl_select(struct mfcmscl *cmu, unsigned int offset, bool top)
{
	u32 val;

	val = readl(cmu->cmu + offset) & ~MUX_USER_SELECT;
	if (top)
		val |= MUX_USER_SELECT;
	writel(val, cmu->cmu + offset);
	if (readl_poll_timeout_atomic(cmu->cmu + offset, val,
				      !(val & MUX_USER_BUSY), 1, 100))
		dev_err(cmu->dev, "mux 0x%x does not switch (0x%08x)\n", offset, val);
}

static int mfcmscl_runtime_suspend(struct device *dev)
{
	struct mfcmscl *cmu = dev_get_drvdata(dev);
	int i;

	cmu->div = readl(cmu->cmu + DIV_APB);
	for (i = 0; i < QCH_CON_COUNT; i++)
		cmu->qch[i] = readl(cmu->cmu + QCH_CON_FIRST + i * 4);
	cmu->option = readl(cmu->cmu + CONTROLLER_OPTION) & CONTROLLER_OPTION_MASK;
	cmu->drcg = readl(cmu->sysreg + DRCG_EN);
	cmu->saved = true;

	mfcmscl_select(cmu, MUX_MFC_USER, false);
	mfcmscl_select(cmu, MUX_MSCL_USER, false);
	return 0;
}

static int mfcmscl_runtime_resume(struct device *dev)
{
	struct mfcmscl *cmu = dev_get_drvdata(dev);
	u32 val;
	int i;

	if (cmu->saved) {
		writel(cmu->div, cmu->cmu + DIV_APB);
		/* The vendor's order: from the last register to the first */
		for (i = QCH_CON_COUNT - 1; i >= 0; i--)
			writel(cmu->qch[i], cmu->cmu + QCH_CON_FIRST + i * 4);
		val = readl(cmu->cmu + CONTROLLER_OPTION) & ~CONTROLLER_OPTION_MASK;
		writel(val | cmu->option, cmu->cmu + CONTROLLER_OPTION);
		writel(cmu->drcg, cmu->sysreg + DRCG_EN);
	}

	/*
	 * Both, whoever asks: the codec reaches memory through the bus and the
	 * SysMMU on the MSCL side, and all registers hang on the MSCL clock.
	 */
	mfcmscl_select(cmu, MUX_MSCL_USER, true);
	mfcmscl_select(cmu, MUX_MFC_USER, true);
	return 0;
}

static int mfcmscl_add(struct mfcmscl *cmu, struct clk_hw_onecell_data *clks,
		       unsigned int id, const char *name, const char *parent,
		       unsigned int offset)
{
	const struct clk_parent_data parent_data = { .fw_name = parent };
	const struct clk_init_data init = {
		.name = name,
		.ops = &mfcmscl_qch_ops,
		.parent_data = &parent_data,
		.num_parents = 1,
		.flags = CLK_GET_RATE_NOCACHE,
	};
	struct mfcmscl_qch *qch;
	int ret;

	qch = devm_kzalloc(cmu->dev, sizeof(*qch), GFP_KERNEL);
	if (!qch)
		return -ENOMEM;
	qch->cmu = cmu;
	qch->offset = offset;
	qch->hw.init = &init;
	ret = devm_clk_hw_register(cmu->dev, &qch->hw);
	if (ret)
		return ret;
	clks->hws[id] = &qch->hw;
	return 0;
}

static int mfcmscl_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct clk_hw_onecell_data *clks;
	struct mfcmscl *cmu;
	int ret;

	cmu = devm_kzalloc(dev, sizeof(*cmu), GFP_KERNEL);
	clks = devm_kzalloc(dev, struct_size(clks, hws, 2), GFP_KERNEL);
	if (!cmu || !clks)
		return -ENOMEM;
	cmu->dev = dev;
	spin_lock_init(&cmu->lock);
	cmu->cmu = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(cmu->cmu))
		return PTR_ERR(cmu->cmu);
	cmu->sysreg = devm_platform_ioremap_resource(pdev, 1);
	if (IS_ERR(cmu->sysreg))
		return PTR_ERR(cmu->sysreg);
	platform_set_drvdata(pdev, cmu);

	/* Before the clocks: the framework looks at this when they are added */
	ret = devm_pm_runtime_enable(dev);
	if (ret)
		return ret;
	ret = pm_runtime_resume_and_get(dev);
	if (ret)
		return dev_err_probe(dev, ret, "no power\n");

	/* What the boot loader, or the reset, left. The vendor keeps it as is */
	dev_info(dev, "option %08x, qch mfc %08x, smmu %08x, apb div %08x, drcg %08x\n",
		 readl(cmu->cmu + CONTROLLER_OPTION), readl(cmu->cmu + QCH_CON_MFC),
		 readl(cmu->cmu + QCH_CON_SMMU), readl(cmu->cmu + DIV_APB),
		 readl(cmu->sysreg + DRCG_EN));

	clks->num = 2;
	ret = mfcmscl_add(cmu, clks, 0, "mfcmscl_mfc", "mfc", QCH_CON_MFC);
	if (!ret)
		ret = mfcmscl_add(cmu, clks, 1, "mfcmscl_smmu", "mscl", QCH_CON_SMMU);
	if (!ret)
		ret = devm_of_clk_add_hw_provider(dev, of_clk_hw_onecell_get, clks);
	pm_runtime_put_sync(dev);
	return ret;
}

static const struct dev_pm_ops mfcmscl_pm_ops = {
	RUNTIME_PM_OPS(mfcmscl_runtime_suspend, mfcmscl_runtime_resume, NULL)
	LATE_SYSTEM_SLEEP_PM_OPS(pm_runtime_force_suspend, pm_runtime_force_resume)
};

static const struct of_device_id mfcmscl_of_match[] = {
	{ .compatible = "samsung,exynos7885-cmu-mfcmscl" },
	{ }
};
MODULE_DEVICE_TABLE(of, mfcmscl_of_match);

static struct platform_driver mfcmscl_driver = {
	.driver = {
		.name = "exynos7885-cmu-mfcmscl",
		.of_match_table = mfcmscl_of_match,
		.pm = pm_ptr(&mfcmscl_pm_ops),
		.suppress_bind_attrs = true,
	},
	.probe = mfcmscl_probe,
};
module_platform_driver(mfcmscl_driver);

MODULE_DESCRIPTION("Exynos 7885 CMU_MFCMSCL clock driver");
MODULE_LICENSE("GPL");
