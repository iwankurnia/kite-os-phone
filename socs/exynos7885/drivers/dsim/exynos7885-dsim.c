// SPDX-License-Identifier: GPL-2.0-only
/*
 * Command path of the Exynos 7885 MIPI DSI master
 *
 * S-Boot sets the link up (lanes, PLL, timing) and leaves it running; the DECON
 * driver sends its frames over it. This driver adds what is missing to talk to
 * the panel: a DSI host whose transfers go through the packet FIFOs next to the
 * picture data (dsim_write_data() in dsim_drv.c of Samsung's dpu_7885, register
 * names from regs-dsim.h). It changes nothing in the configuration of the link.
 *
 * Only writes are possible. Reading back needs the bus turn-around and a set-up
 * of the receiver that S-Boot may not have left behind.
 */

#include <linux/bits.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/unaligned.h>

#include <drm/drm_mipi_dsi.h>

#define DSIM_LINK_STATUS3		0x14
#define DSIM_LINK_STATUS3_PLL_STABLE	BIT(0)
#define DSIM_PKTHDR			0x58
#define DSIM_PKTHDR_DATA		GENMASK(24, 0)
#define DSIM_PAYLOAD			0x5c
#define DSIM_FIFOCTRL			0x68
#define DSIM_FIFOCTRL_EMPTY_PH_SFR	BIT(10)
#define DSIM_FIFOCTRL_EMPTY_PL_SFR	BIT(8)
#define DSIM_CMD_CONFIG			0x80
#define DSIM_CMD_CONFIG_PKT_GO_EN	BIT(16)

/* a frame takes 16.7 ms at the most, and a packet waits for its end */
#define DSIM_TIMEOUT_US			50000
/* DSIM_PL_FIFO_THRESHOLD: what the payload FIFO holds */
#define DSIM_MAX_PAYLOAD		2048

struct exynos7885_dsim {
	struct mipi_dsi_host host;
	void __iomem *regs;
	struct mutex lock;
};

static int dsim_wait_empty(struct exynos7885_dsim *dsim)
{
	const u32 empty = DSIM_FIFOCTRL_EMPTY_PH_SFR | DSIM_FIFOCTRL_EMPTY_PL_SFR;
	u32 val;

	return readl_poll_timeout(dsim->regs + DSIM_FIFOCTRL, val,
				  (val & empty) == empty, 20, DSIM_TIMEOUT_US);
}

static void dsim_packet_go(struct exynos7885_dsim *dsim, bool hold)
{
	u32 val = readl(dsim->regs + DSIM_CMD_CONFIG);

	if (hold)
		val |= DSIM_CMD_CONFIG_PKT_GO_EN;
	else
		val &= ~DSIM_CMD_CONFIG_PKT_GO_EN;
	writel(val, dsim->regs + DSIM_CMD_CONFIG);
}

static ssize_t dsim_transfer(struct mipi_dsi_host *host,
			     const struct mipi_dsi_msg *msg)
{
	struct exynos7885_dsim *dsim =
		container_of(host, struct exynos7885_dsim, host);
	struct mipi_dsi_packet packet;
	size_t i;
	u32 val;
	int ret;

	if (msg->rx_len)
		return -EOPNOTSUPP;
	ret = mipi_dsi_create_packet(&packet, msg);
	if (ret)
		return ret;
	if (packet.payload_length > DSIM_MAX_PAYLOAD)
		return -EMSGSIZE;

	guard(mutex)(&dsim->lock);

	ret = dsim_wait_empty(dsim);
	if (ret) {
		dev_err(host->dev, "command FIFO is stuck (%#x)\n",
			readl(dsim->regs + DSIM_FIFOCTRL));
		return ret;
	}

	/* keep the packet back until all of it is there */
	dsim_packet_go(dsim, true);

	for (i = 0; i + 4 <= packet.payload_length; i += 4)
		writel(get_unaligned_le32(packet.payload + i),
		       dsim->regs + DSIM_PAYLOAD);
	if (i < packet.payload_length) {
		val = 0;
		memcpy(&val, packet.payload + i, packet.payload_length - i);
		writel(val, dsim->regs + DSIM_PAYLOAD);
	}

	val = readl(dsim->regs + DSIM_PKTHDR) & ~DSIM_PKTHDR_DATA;
	val |= packet.header[0] | packet.header[1] << 8 | packet.header[2] << 16;
	writel(val, dsim->regs + DSIM_PKTHDR);

	dsim_packet_go(dsim, false);

	ret = dsim_wait_empty(dsim);
	if (ret) {
		dev_err(host->dev, "command %#x was not sent\n", packet.header[1]);
		return ret;
	}

	return msg->tx_len;
}

static int dsim_attach(struct mipi_dsi_host *host, struct mipi_dsi_device *dsi)
{
	return 0;
}

static const struct mipi_dsi_host_ops dsim_ops = {
	.attach = dsim_attach,
	.transfer = dsim_transfer,
};

static int dsim_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct exynos7885_dsim *dsim;

	dsim = devm_kzalloc(dev, sizeof(*dsim), GFP_KERNEL);
	if (!dsim)
		return -ENOMEM;
	mutex_init(&dsim->lock);

	dsim->regs = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(dsim->regs))
		return PTR_ERR(dsim->regs);

	if (!(readl(dsim->regs + DSIM_LINK_STATUS3) & DSIM_LINK_STATUS3_PLL_STABLE))
		return dev_err_probe(dev, -ENODEV, "the link is not running\n");

	dsim->host.dev = dev;
	dsim->host.ops = &dsim_ops;
	platform_set_drvdata(pdev, dsim);

	/* registers the panel below as a mipi_dsi_device */
	return mipi_dsi_host_register(&dsim->host);
}

static const struct of_device_id dsim_of_match[] = {
	{ .compatible = "samsung,exynos7885-dsim" },
	{ }
};

static struct platform_driver dsim_driver = {
	.driver = {
		.name = "exynos7885-dsim",
		.of_match_table = dsim_of_match,
		/* the display would lose its panel under it */
		.suppress_bind_attrs = true,
	},
	.probe = dsim_probe,
};
builtin_platform_driver(dsim_driver);

MODULE_DESCRIPTION("Exynos 7885 DSI command path");
MODULE_LICENSE("GPL");
