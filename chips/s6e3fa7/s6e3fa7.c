// SPDX-License-Identifier: GPL-2.0-only
/*
 * Samsung S6E3FA7 AMOLED display driver IC: brightness and sleep
 *
 * The IC keeps a copy of the picture and shows it by itself (MIPI command
 * mode). S-Boot has initialised it; this driver takes it into sleep and out
 * again, and sets the brightness. It is a backlight device to the outside: the
 * display driver switches it with its CRTC.
 *
 * Commands and values are those of s6e3fa7_jackpot_lcd_ctrl.c and
 * s6e3fa7_jackpot_param.h in Samsung's kernel for the Galaxy A8 (2018), with one
 * simplification. Samsung computes a gamma table per brightness from data it
 * reads out of the panel, and shortens the time the pixels are lit (AOR) on top.
 * Here the gamma stays at the reference curve, which the IC corrects by its own
 * calibration (420 cd/m2 at full), and only the time changes.
 */

#include <linux/backlight.h>
#include <linux/delay.h>
#include <linux/module.h>
#include <linux/of.h>

#include <drm/drm_mipi_dsi.h>

/* 2220 lines and the porch; AOR says for how many of them the pixels are off */
#define S6E3FA7_LINES		2240
#define S6E3FA7_AOR_MIN		0x010
#define S6E3FA7_AOR_MAX		0x898	/* 98.21 % off, as Samsung's HLPM */

#define S6E3FA7_MAX_BRIGHTNESS	255
#define S6E3FA7_DEF_BRIGHTNESS	100

struct s6e3fa7 {
	struct mipi_dsi_device *dsi;
	struct backlight_device *bl;
	bool awake;
};

#define s6e3fa7_seq(ctx, seq...) ({					\
	static const u8 d[] = { seq };					\
	s6e3fa7_write(ctx, d, sizeof(d));				\
})

static int s6e3fa7_write(struct s6e3fa7 *ctx, const u8 *d, size_t len)
{
	ssize_t ret = mipi_dsi_dcs_write_buffer(ctx->dsi, d, len);

	if (ret < 0)
		dev_err(&ctx->dsi->dev, "command %#04x: %zd\n", d[0], ret);
	return ret < 0 ? ret : 0;
}

/* level 2 registers open and close around everything but the DCS commands */
#define s6e3fa7_open(ctx)	s6e3fa7_seq(ctx, 0xf0, 0x5a, 0x5a)
#define s6e3fa7_close(ctx)	s6e3fa7_seq(ctx, 0xf0, 0xa5, 0xa5)

static int s6e3fa7_set_brightness(struct s6e3fa7 *ctx, unsigned int level)
{
	unsigned int lit = S6E3FA7_LINES * level / S6E3FA7_MAX_BRIGHTNESS;
	unsigned int off = clamp(S6E3FA7_LINES - lit, S6E3FA7_AOR_MIN,
				 S6E3FA7_AOR_MAX);
	const u8 aor[] = { 0xb1, off >> 8, off & 0xff };

	return s6e3fa7_open(ctx) ?:
	       s6e3fa7_write(ctx, aor, sizeof(aor)) ?:
	       s6e3fa7_seq(ctx, 0xf7, 0x03) ?:		/* take it over */
	       s6e3fa7_close(ctx);
}

/* reference gamma, no automatic current limit */
static int s6e3fa7_set_gamma(struct s6e3fa7 *ctx)
{
	return s6e3fa7_open(ctx) ?:
	       s6e3fa7_seq(ctx, 0xca,
			   0x07, 0x00, 0x00, 0x00, 0x00, 0x00, 0x80, 0x80, 0x80,
			   0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80,
			   0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80,
			   0x80, 0x80, 0x80, 0x80, 0x80, 0x80) ?:
	       s6e3fa7_seq(ctx, 0x55, 0x00) ?:
	       s6e3fa7_seq(ctx, 0xf7, 0x03) ?:
	       s6e3fa7_close(ctx);
}

static int s6e3fa7_wake(struct s6e3fa7 *ctx)
{
	int ret;

	ret = s6e3fa7_seq(ctx, 0x11);				/* sleep out */
	if (ret)
		return ret;
	msleep(20);

	ret = s6e3fa7_open(ctx) ?:
	      s6e3fa7_seq(ctx, 0xc4, 0x5b, 0x41, 0x56, 0x0e, 0x00, 0x6f, 0x5a,
			  0x6f, 0x6f) ?:			/* partial update */
	      s6e3fa7_seq(ctx, 0xcc, 0xfc) ?:			/* PCD */
	      s6e3fa7_seq(ctx, 0xed, 0x4c, 0x44) ?:		/* ERR_FG */
	      s6e3fa7_seq(ctx, 0xb9, 0x00, 0x00, 0x14, 0x00, 0x18, 0x00, 0x00,
			  0x00, 0x00, 0x11, 0x01, 0x02, 0x40, 0x02, 0x40) ?:
								/* touch sync */
	      s6e3fa7_seq(ctx, 0xc5, 0x09, 0x10, 0xc8, 0x21, 0x55, 0x11, 0x3a,
			  0x3e) ?:				/* FFC */
	      s6e3fa7_close(ctx) ?:
	      s6e3fa7_set_gamma(ctx) ?:
	      s6e3fa7_set_brightness(ctx, ctx->bl->props.brightness) ?:
	      s6e3fa7_seq(ctx, 0x35, 0x00, 0x00);		/* TE on */
	if (ret)
		return ret;
	msleep(20);

	ret = s6e3fa7_seq(ctx, 0x29);				/* display on */
	if (!ret)
		ctx->awake = true;
	return ret;
}

static int s6e3fa7_sleep(struct s6e3fa7 *ctx)
{
	int ret;

	ret = s6e3fa7_seq(ctx, 0x28) ?:				/* display off */
	      s6e3fa7_seq(ctx, 0x10);				/* sleep in */
	if (ret)
		return ret;
	ctx->awake = false;
	/* its supplies stay on; it must not be spoken to for this long */
	msleep(120);

	return 0;
}

static int s6e3fa7_update_status(struct backlight_device *bl)
{
	struct s6e3fa7 *ctx = bl_get_data(bl);

	if (backlight_is_blank(bl))
		return ctx->awake ? s6e3fa7_sleep(ctx) : 0;
	if (!ctx->awake)
		return s6e3fa7_wake(ctx);
	return s6e3fa7_set_brightness(ctx, bl->props.brightness);
}

static const struct backlight_ops s6e3fa7_backlight_ops = {
	.update_status = s6e3fa7_update_status,
};

static int s6e3fa7_probe(struct mipi_dsi_device *dsi)
{
	const struct backlight_properties props = {
		.type = BACKLIGHT_RAW,
		.scale = BACKLIGHT_SCALE_LINEAR,
		.max_brightness = S6E3FA7_MAX_BRIGHTNESS,
		.brightness = S6E3FA7_DEF_BRIGHTNESS,
	};
	struct device *dev = &dsi->dev;
	struct s6e3fa7 *ctx;
	int ret;

	ctx = devm_kzalloc(dev, sizeof(*ctx), GFP_KERNEL);
	if (!ctx)
		return -ENOMEM;
	ctx->dsi = dsi;
	/* S-Boot shows its logo */
	ctx->awake = true;
	mipi_dsi_set_drvdata(dsi, ctx);

	dsi->lanes = 4;
	dsi->format = MIPI_DSI_FMT_RGB888;

	ret = s6e3fa7_set_gamma(ctx);
	if (ret)
		return ret;

	ctx->bl = devm_backlight_device_register(dev, "panel", dev, ctx,
						 &s6e3fa7_backlight_ops, &props);
	if (IS_ERR(ctx->bl))
		return dev_err_probe(dev, PTR_ERR(ctx->bl), "no backlight\n");
	backlight_update_status(ctx->bl);

	return 0;
}

static const struct of_device_id s6e3fa7_of_match[] = {
	{ .compatible = "samsung,s6e3fa7-jackpot" },
	{ }
};
MODULE_DEVICE_TABLE(of, s6e3fa7_of_match);

static struct mipi_dsi_driver s6e3fa7_driver = {
	.driver = {
		.name = "s6e3fa7",
		.of_match_table = s6e3fa7_of_match,
		.suppress_bind_attrs = true,
	},
	.probe = s6e3fa7_probe,
};
module_mipi_dsi_driver(s6e3fa7_driver);

MODULE_DESCRIPTION("Samsung S6E3FA7 AMOLED brightness and sleep");
MODULE_LICENSE("GPL");
