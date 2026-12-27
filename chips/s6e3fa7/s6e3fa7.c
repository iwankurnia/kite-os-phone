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
 *
 * The IC also has Samsung's colour engine (mDNIe). Of all it can do only the
 * warm white for the evening is used, with the tables of
 * s6e3fa7_jackpot_mdnie.h and in the order of mdnie_lite.c. Until somebody asks
 * for that, not one command goes to it.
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

	/* evening white: the level wanted, and whether the IC may have one */
	int night;
	bool tinted;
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

/*
 * The colour engine. All of it is from s6e3fa7_jackpot_mdnie.h; tests/drivers
 * compares the bytes. Three commands between the keys of level 2
 * (LEVEL_UNLOCK, LEVEL_LOCK, MDNIE_SET, lines 11283 to 11305).
 */

/* night_mode_data, line 112: green and blue of white, red stays at 0xff */
static const u8 s6e3fa7_night[][2] = {
	{ 0xf9, 0xed },		/* 6500 K */
	{ 0xf6, 0xe5 },		/* 6100 K */
	{ 0xf2, 0xdb },		/* 5700 K */
	{ 0xee, 0xd1 },		/* 5300 K */
	{ 0xea, 0xc6 },		/* 4900 K */
	{ 0xe4, 0xb7 },		/* 4500 K */
	{ 0xde, 0xa7 },		/* 4100 K */
	{ 0xd7, 0x95 },		/* 3700 K */
	{ 0xce, 0x82 },		/* 3300 K */
	{ 0xc3, 0x6d },		/* 2900 K */
	{ 0xb2, 0x56 },		/* 2500 K */
};

#define S6E3FA7_NIGHT_OFF	(-1)

/* NIGHT_MODE_2, line 1043, is BYPASS_2, line 203: every stage in it is off */
static const u8 s6e3fa7_mdnie_2[] = {
	0xde,
	0x00, 0x40, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x04, 0x00,
	0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x04, 0x00,			/* gamut */
	0x06, 0x0c, 0x00, 0x96, 0xf0, 0x01, 0x0e, 0x01, 0x00, 0x66, 0x00, 0x17,
	0x00, 0xff, 0x00, 0x00, 0x07, 0xff, 0x07, 0xff, 0x14, 0x00, 0x02, 0x00,
	0x02, 0x01, 0xf4, 0x08, 0x8a, 0x20, 0x2d, 0x04, 0x0f, 0x01, 0x00,
	0x00, 0x08, 0x10, 0x18, 0x20, 0x28, 0x30, 0x38, 0x40, 0x48, 0x50, 0x58,
	0x60, 0x68, 0x70, 0x78, 0x80, 0x88, 0x90, 0x98, 0xa0, 0xa8, 0xb0, 0xb8,
	0xc0, 0xc8, 0xd0, 0xd8, 0xe0, 0xe8, 0xf0, 0xf8, 0x01, 0x00,	/* curve, x */
	0x00, 0x08, 0x10, 0x18, 0x20, 0x28, 0x30, 0x38, 0x40, 0x48, 0x50, 0x58,
	0x60, 0x68, 0x70, 0x78, 0x80, 0x88, 0x90, 0x98, 0xa0, 0xa8, 0xb0, 0xb8,
	0xc0, 0xc8, 0xd0, 0xd8, 0xe0, 0xe8, 0xf0, 0xf8, 0x01, 0x00,	/* and y */
};

static int s6e3fa7_send_colours(struct s6e3fa7 *ctx, bool at_once)
{
	const bool on = ctx->night != S6E3FA7_NIGHT_OFF;
	const u8 g = on ? s6e3fa7_night[ctx->night][0] : 0xff;
	const u8 b = on ? s6e3fa7_night[ctx->night][1] : 0xff;
	/* NIGHT_MODE_1, line 983, with the 24 bytes of the level from 32 on
	 * (scr_info, line 7; night_mode_store()); with full white BYPASS_1 */
	const u8 cube[] = {
		0xdf,
		0x00, 0x67, 0xa9, 0x0c, 0x0c, 0x0c, 0x0c,
		0x00, 0xaa, 0xab, 0x00, 0xaa, 0xab, 0x00, 0xaa, 0xab, 0x00, 0xaa,
		0xab,
		0xff, 0x00, 0x00, 0xff, 0xff, 0x00, 0xff, 0x00, 0xff, 0xff, 0xff,
		0xff,
		/* red, green, blue of: cyan and red, magenta and green, ... */
		0x00, 0xff, g, 0x00, b, 0x00,
		0xff, 0x00, 0x00, g, b, 0x00,
		0xff, 0x00, g, 0x00, 0x00, b,
		0xff, 0x00, g, 0x00, b, 0x00,		/* white and black */
	};
	/* NIGHT_MODE_3, line 1170, or BYPASS_3, line 330. The IC goes over to new
	 * colours in steps (byte 16); not when it has just been lit, as in
	 * mdnie_find_table() with disable_trans_dimming */
	const u8 last[] = {
		0xdd,
		0x01, 0x00, on ? 0xf0 : 0x00, 0x00, 0x7f,
		0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
		at_once ? 0x00 : 0xff, 0x04, 0x01,
	};
	int ret;

	if (!on && !ctx->tinted)
		return 0;

	ctx->tinted = true;
	ret = s6e3fa7_open(ctx) ?:
	      s6e3fa7_write(ctx, cube, sizeof(cube)) ?:
	      s6e3fa7_write(ctx, s6e3fa7_mdnie_2, sizeof(s6e3fa7_mdnie_2)) ?:
	      s6e3fa7_write(ctx, last, sizeof(last)) ?:
	      s6e3fa7_close(ctx);
	if (!ret)
		ctx->tinted = on;
	return ret;
}

/*
 * The level nearest to a white, or none. Any other colour of white than those
 * between the panel's own and candle light has nothing near it but "none".
 */
static int s6e3fa7_night_level(const u8 white[3])
{
	const int top = max3(white[0], white[1], white[2]);
	int best = S6E3FA7_NIGHT_OFF, g, b, away;
	size_t i;

	if (!top || white[0] != top)
		return best;
	/* the colour only: how bright it is stays the brightness' business */
	g = white[1] * 255 / top;
	b = white[2] * 255 / top;
	away = (255 - g) * (255 - g) + (255 - b) * (255 - b);
	for (i = 0; i < ARRAY_SIZE(s6e3fa7_night); i++) {
		int dg = g - s6e3fa7_night[i][0];
		int db = b - s6e3fa7_night[i][1];

		if (dg * dg + db * db < away) {
			away = dg * dg + db * db;
			best = i;
		}
	}
	return best;
}

static int s6e3fa7_set_white_point(struct backlight_device *bl, const u8 white[3])
{
	struct s6e3fa7 *ctx = bl_get_data(bl);
	int level = s6e3fa7_night_level(white);

	if (level == ctx->night)
		return 0;
	ctx->night = level;

	/* asleep: s6e3fa7_wake() does it */
	return ctx->awake ? s6e3fa7_send_colours(ctx, false) : 0;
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
	if (ret)
		return ret;
	ctx->awake = true;
	/*
	 * Again after each sleep, and after the panel is on, as Samsung's
	 * fb_notifier_callback(). A screen without it is better than none.
	 */
	s6e3fa7_send_colours(ctx, true);
	return 0;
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
	.set_white_point = s6e3fa7_set_white_point,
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
	ctx->night = S6E3FA7_NIGHT_OFF;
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

MODULE_DESCRIPTION("Samsung S6E3FA7 AMOLED brightness, sleep and evening white");
MODULE_LICENSE("GPL");
