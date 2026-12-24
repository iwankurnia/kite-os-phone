// SPDX-License-Identifier: GPL-2.0-only
/*
 * Samsung sensor hub, second protocol: the hub on SPI, and its place in the
 * device tree.
 */
#include <linux/device.h>
#include <linux/interrupt.h>
#include <linux/module.h>
#include <linux/mod_devicetable.h>
#include <linux/pm.h>
#include <linux/property.h>
#include <linux/spi/spi.h>
#include <linux/timekeeping.h>

#include "ssp2.h"
#include "ssp2-spi.h"

static bool flash_firmware;
module_param(flash_firmware, bool, 0444);
MODULE_PARM_DESC(flash_firmware,
		 "Write the firmware into the flash of a hub that does not start (default: no)");

static int ssp2_spi_read(struct ssp2_hub *hub, void *buf, size_t len)
{
	struct ssp2_spi *p = hub->bus_data;

	return spi_read(p->spi, buf, len);
}

static int ssp2_spi_write(struct ssp2_hub *hub, const void *buf, size_t len)
{
	struct ssp2_spi *p = hub->bus_data;

	return spi_write(p->spi, buf, len);
}

/* An error reads as "nothing there" */
static int ssp2_spi_get(struct ssp2_hub *hub, enum ssp2_line line)
{
	struct ssp2_spi *p = hub->bus_data;

	return !!gpiod_get_raw_value_cansleep(line == SSP2_LINE_INT ? p->intr : p->ready);
}

static void ssp2_spi_set(struct ssp2_hub *hub, enum ssp2_line line, int value)
{
	struct ssp2_spi *p = hub->bus_data;

	gpiod_set_raw_value_cansleep(line == SSP2_LINE_RESET ? p->reset : p->request, value);
}

static void ssp2_spi_irq(struct ssp2_hub *hub, bool on)
{
	struct ssp2_spi *p = hub->bus_data;

	if (on)
		enable_irq(p->spi->irq);
	else
		disable_irq(p->spi->irq);
}

static const struct ssp2_bus ssp2_spi_bus = {
	.read = ssp2_spi_read,
	.write = ssp2_spi_write,
	.get = ssp2_spi_get,
	.set = ssp2_spi_set,
	.irq = ssp2_spi_irq,
};

static irqreturn_t ssp2_spi_hardirq(int irq, void *data)
{
	struct ssp2_spi *p = data;

	WRITE_ONCE(p->irq_time, ktime_get_ns());
	/*
	 * The phone is on its way into a sleep and SPI may be off already. The
	 * hub repeats what it has to say; somebody has to be awake to hear it.
	 */
	if (READ_ONCE(p->wakes))
		pm_wakeup_event(&p->spi->dev, 1000);
	return IRQ_WAKE_THREAD;
}

static irqreturn_t ssp2_spi_thread(int irq, void *data)
{
	struct ssp2_spi *p = data;

	ssp2_interrupt(&p->hub, READ_ONCE(p->irq_time));
	return IRQ_HANDLED;
}

static int ssp2_spi_parse(struct ssp2_spi *p)
{
	struct device *dev = &p->spi->dev;
	struct ssp2_board *b = &p->board;
	u32 thresholds[4], coef[7];
	int i, ret;

	p->intr = devm_gpiod_get(dev, "mcu-int", GPIOD_IN);
	if (IS_ERR(p->intr))
		return dev_err_probe(dev, PTR_ERR(p->intr), "mcu-int-gpios\n");
	p->ready = devm_gpiod_get(dev, "mcu-ap", GPIOD_IN);
	if (IS_ERR(p->ready))
		return dev_err_probe(dev, PTR_ERR(p->ready), "mcu-ap-gpios\n");
	p->request = devm_gpiod_get(dev, "ap-mcu", GPIOD_OUT_HIGH);
	if (IS_ERR(p->request))
		return dev_err_probe(dev, PTR_ERR(p->request), "ap-mcu-gpios\n");
	p->boot0 = devm_gpiod_get(dev, "mcu-boot0", GPIOD_OUT_LOW);
	if (IS_ERR(p->boot0))
		return dev_err_probe(dev, PTR_ERR(p->boot0), "mcu-boot0-gpios\n");
	p->reset = devm_gpiod_get(dev, "mcu-reset", GPIOD_OUT_LOW);
	if (IS_ERR(p->reset))
		return dev_err_probe(dev, PTR_ERR(p->reset), "mcu-reset-gpios\n");

	ret = device_property_read_u32(dev, "samsung,accel-position", &b->accel_position);
	if (!ret)
		ret = device_property_read_u32(dev, "samsung,magn-position", &b->magn_position);
	if (!ret)
		ret = device_property_read_u32_array(dev, "samsung,proximity-thresholds",
						     thresholds, ARRAY_SIZE(thresholds));
	if (ret)
		return dev_err_probe(dev, ret, "positions and thresholds\n");
	if (b->accel_position > 7 || b->magn_position > 7)
		return dev_err_probe(dev, -EINVAL, "positions are 0 to 7\n");
	for (i = 0; i < ARRAY_SIZE(thresholds); i++) {
		if (!thresholds[i] || thresholds[i] > U8_MAX)
			return dev_err_probe(dev, -EINVAL, "thresholds are 1 to 255\n");
		b->prox_threshold[i] = thresholds[i];
	}

	b->has_light_coef = !device_property_read_u32_array(dev, "samsung,light-coefficients",
							    coef, ARRAY_SIZE(coef));
	for (i = 0; b->has_light_coef && i < ARRAY_SIZE(coef); i++)
		b->light_coef[i] = (s32)coef[i];
	b->has_magn_matrix = !device_property_read_u8_array(dev, "samsung,magn-matrix",
							    b->magn_matrix, sizeof(b->magn_matrix));
	/* identity when there is none */
	return iio_read_mount_matrix(dev, &b->accel_mount);
}

static int ssp2_spi_probe(struct spi_device *spi)
{
	struct device *dev = &spi->dev;
	const char *name;
	struct ssp2_spi *p;
	int ret;

	p = devm_kzalloc(dev, sizeof(*p), GFP_KERNEL);
	if (!p)
		return -ENOMEM;
	p->spi = spi;
	p->hub.bus_data = p;
	spi_set_drvdata(spi, p);

	spi->mode = (spi->mode & ~SPI_MODE_X_MASK) | SPI_MODE_1;
	spi->bits_per_word = 8;
	ret = spi_setup(spi);
	if (ret)
		return ret;
	ret = ssp2_spi_parse(p);
	if (ret)
		return ret;
	ret = ssp2_init(&p->hub, dev, &ssp2_spi_bus, &p->board);
	if (ret)
		return ret;

	/* the hub counts edges: it pulls the line up only after it was read */
	ret = devm_request_threaded_irq(dev, spi->irq, ssp2_spi_hardirq, ssp2_spi_thread,
					IRQF_ONESHOT | IRQF_NO_AUTOEN | IRQF_TRIGGER_FALLING,
					dev_name(dev), p);
	if (ret)
		return dev_err_probe(dev, ret, "interrupt\n");
	device_set_wakeup_capable(dev, true);

	ret = ssp2_start(&p->hub);
	if (ret && flash_firmware) {
		if (device_property_read_string(dev, "firmware-name", &name))
			name = "ssp_stmf410_a2018_P.fw";
		ret = ssp2_flash(p, name);
		if (ret)
			dev_err(dev, "the hub's flash was not written: %d\n", ret);
		else
			ret = ssp2_start(&p->hub);
	}
	if (ret) {
		/* it is held in reset now */
		dev_err(dev, "no sensors; the hub's flash is left as it is\n");
		ssp2_stop(&p->hub);
		return ret;
	}
	dev_info(dev, "firmware %u, sensors:%s%s%s%s%s%s\n", p->hub.version,
		 p->hub.sensors[SSP2_ACCEL].present ? " accelerometer" : "",
		 p->hub.sensors[SSP2_GYRO].present ? " gyroscope" : "",
		 p->hub.sensors[SSP2_MAGN].present ? " magnetometer" : "",
		 p->hub.sensors[SSP2_LIGHT].present ? " light" : "",
		 p->hub.sensors[SSP2_PROX].present ? " proximity" : "",
		 p->hub.sensors[SSP2_PRESSURE].present ? " pressure" : "");

	ret = ssp2_register(&p->hub);
	if (ret)
		ssp2_stop(&p->hub);
	return ret;
}

static void ssp2_spi_remove(struct spi_device *spi)
{
	struct ssp2_spi *p = spi_get_drvdata(spi);

	ssp2_unregister(&p->hub);
	ssp2_stop(&p->hub);
}

static void ssp2_spi_shutdown(struct spi_device *spi)
{
	struct ssp2_spi *p = spi_get_drvdata(spi);

	ssp2_quiet(&p->hub);
}

/*
 * While the hub runs its interrupt always wakes the phone: a message that
 * nobody fetches makes the hub restart again and again. It has nothing to say
 * in a sleep, but for proximity, which stays on only if somebody uses it and
 * power/wakeup of this device says "enabled".
 */
static int ssp2_spi_suspend(struct device *dev)
{
	struct ssp2_spi *p = dev_get_drvdata(dev);

	p->wakes = ssp2_suspend(&p->hub, device_may_wakeup(dev)) && !enable_irq_wake(p->spi->irq);
	return 0;
}

static int ssp2_spi_resume(struct device *dev)
{
	struct ssp2_spi *p = dev_get_drvdata(dev);

	if (p->wakes)
		disable_irq_wake(p->spi->irq);
	p->wakes = false;
	ssp2_resume(&p->hub);
	return 0;
}

static DEFINE_SIMPLE_DEV_PM_OPS(ssp2_spi_pm, ssp2_spi_suspend, ssp2_spi_resume);

static const struct of_device_id ssp2_spi_of_match[] = {
	{ .compatible = "samsung,sensorhub-jackpotlte" },
	{ }
};
MODULE_DEVICE_TABLE(of, ssp2_spi_of_match);

static const struct spi_device_id ssp2_spi_ids[] = {
	{ .name = "sensorhub-jackpotlte" },
	{ }
};
MODULE_DEVICE_TABLE(spi, ssp2_spi_ids);

static struct spi_driver ssp2_spi_driver = {
	.driver = {
		.name = "samsung-ssp-v2",
		.of_match_table = ssp2_spi_of_match,
		.pm = pm_sleep_ptr(&ssp2_spi_pm),
		/* it takes the hub some time to start: nobody shall wait for it */
		.probe_type = PROBE_PREFER_ASYNCHRONOUS,
	},
	.probe = ssp2_spi_probe,
	.remove = ssp2_spi_remove,
	.shutdown = ssp2_spi_shutdown,
	.id_table = ssp2_spi_ids,
};
module_spi_driver(ssp2_spi_driver);
