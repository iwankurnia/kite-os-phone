// SPDX-License-Identifier: GPL-2.0
/*
 * RGB notification LED of the Samsung S2MU004 IF-PMIC, as found on the
 * Galaxy A8 (2018) SM-A530F.
 *
 * The S2MU004 has a 4-channel current-sink LED block sharing the charger/MUIC
 * I2C slave (0x3d). The board wires three of the sinks as an RGB indicator
 * (the stock "LED indicator" in the top bezel). Each channel has a 2-bit
 * enable/mode field in LED_EN and an 8-bit current register, and can blink by
 * itself, also while the phone sleeps.
 *
 * The register layout is from the downstream driver (leds-s2mu004-rgb.c) and
 * s2mu004-private.h. This is a small mainline-style driver: it registers a
 * single multicolor LED class device "s2mu004:rgb" with the multi_intensity
 * interface, so /sys/class/leds/s2mu004:rgb/{multi_intensity,brightness,
 * trigger} drive the indicator.
 *
 * "s2mu004:missed" is the same light once more: switched on it blinks blue, half
 * a second in five and a half, as Samsung's light does for a missed
 * notification (MISSED_NOTI). A LED of its own because the kernel's blinking has
 * timers that stand still in a sleep, and because on and off is what logind lets
 * the person at the phone set. Who writes last has the light.
 *
 * The device is registered by the S2MU004 MUIC driver as an MFD cell; it
 * borrows that driver's regmap (the same I2C client).
 */

#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/regmap.h>
#include <linux/led-class-multicolor.h>
#include <dt-bindings/leds/common.h>

#define S2MU004_REG_LED_EN		0x39
#define S2MU004_REG_LED1_CURRENT	0x3a	/* LED1..LED4 at 0x3a..0x3d */
#define S2MU004_LED_NUM			4	/* channels in LED_EN */
/* ramp and duration of each channel in turn, from LED1's at 0x3e */
#define S2MU004_REG_LED_RAMP(ch)	(0x3e + 2 * (ch))
#define S2MU004_REG_LED_DUR(ch)		(0x3f + 2 * (ch))

/* one 2-bit field per channel in LED_EN */
#define S2MU004_LED_EN_FIELD_MASK	0x3
#define S2MU004_LED_OFF			0x0
#define S2MU004_LED_ON			0x1
#define S2MU004_LED_BLINK		0x2
/*
 * 500 ms on in the upper half, 5000 ms off in the lower: LEDBLNK_ON() and
 * LEDBLNK_OFF() of leds-s2mu004-rgb.h
 */
#define S2MU004_LED_DUR_MISSED		0x4a

/* the board wires the first three channels as R, G, B (col == channel) */
#define S2MU004_LED_RED			0
#define S2MU004_LED_GREEN		1
#define S2MU004_LED_BLUE		2

#define S2MU004_RGB_MAX_BRIGHTNESS	255

/*
 * Current register of each colour at full brightness: "ratio" in Samsung's
 * exynos7885-jackpotlte_svcled.dtsi, which also makes equal parts look white.
 * The registers go to 255, far beyond what this LED is given there.
 */
static const u8 s2mu004_rgb_max_current[] = {
	[S2MU004_LED_RED]	= 18,
	[S2MU004_LED_GREEN]	= 7,
	[S2MU004_LED_BLUE]	= 45,
};

struct s2mu004_rgb {
	struct device *dev;
	struct regmap *regmap;
	struct led_classdev_mc mc;
	struct mc_subled subled_info[3];
	struct led_classdev missed;
};

/*
 * Program the three current registers and the channel enable fields from the
 * per-colour brightness the multicolor core just computed. A zero component
 * disables that channel.
 */
static int s2mu004_rgb_apply(struct s2mu004_rgb *rgb,
			     enum led_brightness brightness)
{
	struct led_classdev_mc *mc = &rgb->mc;
	unsigned int en = 0;
	int i, ret;

	led_mc_calc_color_components(mc, brightness);

	for (i = 0; i < mc->num_colors; i++) {
		unsigned int comp = DIV_ROUND_UP(mc->subled_info[i].brightness *
						 s2mu004_rgb_max_current[i],
						 S2MU004_RGB_MAX_BRIGHTNESS);
		unsigned int shift = (S2MU004_LED_NUM - i - 1) * 2;

		ret = regmap_write(rgb->regmap,
				   S2MU004_REG_LED1_CURRENT + i, comp);
		if (ret)
			return ret;

		if (comp)
			en |= S2MU004_LED_ON << shift;
	}

	return regmap_update_bits(rgb->regmap, S2MU004_REG_LED_EN,
				  GENMASK(7, 2), en);
}

static int s2mu004_rgb_brightness_set(struct led_classdev *cdev,
				      enum led_brightness brightness)
{
	struct led_classdev_mc *mc = lcdev_to_mccdev(cdev);
	struct s2mu004_rgb *rgb = container_of(mc, struct s2mu004_rgb, mc);

	return s2mu004_rgb_apply(rgb, brightness);
}

/* s2mu004_rgb_reset() and MISSED_NOTI in store_s2mu004_rgb_pattern() */
static int s2mu004_missed_set(struct led_classdev *cdev,
			      enum led_brightness brightness)
{
	struct s2mu004_rgb *rgb = container_of(cdev, struct s2mu004_rgb, missed);
	const unsigned int ch = S2MU004_LED_BLUE;

	return regmap_update_bits(rgb->regmap, S2MU004_REG_LED_EN,
				  GENMASK(7, 2), 0) ?:
	       !brightness ? 0 :
	       regmap_write(rgb->regmap, S2MU004_REG_LED_RAMP(ch), 0) ?:
	       regmap_write(rgb->regmap, S2MU004_REG_LED_DUR(ch),
			    S2MU004_LED_DUR_MISSED) ?:
	       regmap_write(rgb->regmap, S2MU004_REG_LED1_CURRENT + ch,
			    s2mu004_rgb_max_current[ch]) ?:
	       regmap_update_bits(rgb->regmap, S2MU004_REG_LED_EN, GENMASK(7, 2),
				  S2MU004_LED_BLINK << (S2MU004_LED_NUM - ch - 1) * 2);
}

static int s2mu004_rgb_probe(struct platform_device *pdev)
{
	struct s2mu004_rgb *rgb;
	int ret;

	rgb = devm_kzalloc(&pdev->dev, sizeof(*rgb), GFP_KERNEL);
	if (!rgb)
		return -ENOMEM;

	/*
	 * The MUIC driver created the regmap on the parent I2C client; the LED
	 * block lives in that same address space.
	 */
	rgb->regmap = dev_get_regmap(pdev->dev.parent, NULL);
	if (!rgb->regmap)
		return dev_err_probe(&pdev->dev, -ENODEV,
				     "no parent regmap\n");
	rgb->dev = &pdev->dev;

	rgb->subled_info[S2MU004_LED_RED].color_index = LED_COLOR_ID_RED;
	rgb->subled_info[S2MU004_LED_RED].channel = S2MU004_LED_RED;
	rgb->subled_info[S2MU004_LED_GREEN].color_index = LED_COLOR_ID_GREEN;
	rgb->subled_info[S2MU004_LED_GREEN].channel = S2MU004_LED_GREEN;
	rgb->subled_info[S2MU004_LED_BLUE].color_index = LED_COLOR_ID_BLUE;
	rgb->subled_info[S2MU004_LED_BLUE].channel = S2MU004_LED_BLUE;

	rgb->mc.num_colors = ARRAY_SIZE(rgb->subled_info);
	rgb->mc.subled_info = rgb->subled_info;
	rgb->mc.led_cdev.name = "s2mu004:rgb";
	rgb->mc.led_cdev.max_brightness = S2MU004_RGB_MAX_BRIGHTNESS;
	rgb->mc.led_cdev.brightness_set_blocking = s2mu004_rgb_brightness_set;
	/* no LED_CORE_SUSPENDRESUME: a notification light is for a sleeping phone */

	ret = devm_led_classdev_multicolor_register(&pdev->dev, &rgb->mc);
	if (ret)
		return dev_err_probe(&pdev->dev, ret,
				     "failed to register multicolor LED\n");

	platform_set_drvdata(pdev, rgb);

	/* make sure the boot state is off */
	s2mu004_rgb_apply(rgb, LED_OFF);

	rgb->missed.name = "s2mu004:missed";
	rgb->missed.max_brightness = 1;
	rgb->missed.brightness_set_blocking = s2mu004_missed_set;
	ret = devm_led_classdev_register(&pdev->dev, &rgb->missed);
	if (ret)
		dev_warn(&pdev->dev, "no light for missed notifications: %d\n", ret);

	dev_info(&pdev->dev, "registered s2mu004:rgb notification LED\n");

	return 0;
}

/* the chip runs from the battery: a phone that is off must not go on blinking */
static void s2mu004_rgb_shutdown(struct platform_device *pdev)
{
	struct s2mu004_rgb *rgb = platform_get_drvdata(pdev);

	if (rgb)
		regmap_update_bits(rgb->regmap, S2MU004_REG_LED_EN,
				   GENMASK(7, 2), 0);
}

static struct platform_driver s2mu004_rgb_driver = {
	.probe = s2mu004_rgb_probe,
	.shutdown = s2mu004_rgb_shutdown,
	.driver = {
		.name = "s2mu004-rgb",
	},
};
module_platform_driver(s2mu004_rgb_driver);

MODULE_AUTHOR("NotAndrej");
MODULE_DESCRIPTION("Samsung S2MU004 RGB notification LED");
MODULE_LICENSE("GPL");
