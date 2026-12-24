// SPDX-License-Identifier: GPL-2.0-only
/*
 * Samsung sensor hub, second protocol: writing its flash.
 *
 * Only when the owner asks for it (samsung_ssp_v2.flash_firmware=1), and only
 * for a hub that does not run. There is no other way in here.
 *
 * The STM32F410 has a boot loader in ROM that listens on SPI when BOOT0 is high
 * while it starts (ST AN4286). The order is that of Samsung's
 * drivers/sensorhub/stm_v2/ssp_firmware.c for this board, Copyright (C) 2015
 * Samsung Electronics Co. Ltd.
 *
 * Everything that can be checked is checked before the first step that erases.
 */
#include <linux/delay.h>
#include <linux/firmware.h>
#include <linux/power_supply.h>
#include <linux/slab.h>
#include <linux/spi/spi.h>
#include <linux/unaligned.h>

#include "ssp2.h"
#include "ssp2-spi.h"

#define BL_SOF			0x5a
#define BL_ACK			0x79
#define BL_NACK			0x1f
#define BL_GO			0x21
#define BL_WRITE		0x31
#define BL_ERASE		0x44
#define BL_WRITE_UNPROTECT	0x73
#define BL_READ_UNPROTECT	0x92
#define BL_BLOCK		256

#define FLASH_START		0x08000000
#define FLASH_SIZE		0x20000		/* STM32F410TB */
#define RAM_START		0x20000000
#define RAM_SIZE		0x8000

struct bl {
	struct spi_device *spi;
	u8 *buf;	/* the longest thing that is sent: length, a block, checksum */
	u8 *in;		/* one byte, in a cache line of its own: both may go to DMA */
};

static int bl_ack(struct bl *bl, int tries)
{
	u8 *b = bl->buf;
	int ret;

	b[0] = 0;
	while (tries--) {
		struct spi_transfer t = { .tx_buf = b, .rx_buf = bl->in, .len = 1 };

		ret = spi_sync_transfer(bl->spi, &t, 1);
		if (ret)
			return ret;
		if (*bl->in == BL_ACK || *bl->in == BL_NACK) {
			ret = *bl->in == BL_ACK ? 0 : -EPROTO;
			b[0] = BL_ACK;
			return spi_write(bl->spi, b, 1) ?: ret;
		}
		usleep_range(1000, 1100);
	}
	return -ETIMEDOUT;
}

static int bl_command(struct bl *bl, u8 cmd)
{
	bl->buf[0] = BL_SOF;
	bl->buf[1] = cmd;
	bl->buf[2] = ~cmd;
	return spi_write(bl->spi, bl->buf, 3) ?: bl_ack(bl, 40);
}

static int bl_address(struct bl *bl, u32 address)
{
	u8 *b = bl->buf;

	put_unaligned_be32(address, b);
	b[4] = b[0] ^ b[1] ^ b[2] ^ b[3];
	return spi_write(bl->spi, b, 5) ?: bl_ack(bl, 40);
}

static int bl_write(struct bl *bl, u32 address, const u8 *data, size_t len)
{
	u8 *b = bl->buf;
	size_t i;
	int ret;

	ret = bl_command(bl, BL_WRITE) ?: bl_address(bl, address);
	if (ret)
		return ret;
	b[0] = len - 1;
	b[len + 1] = b[0];
	for (i = 0; i < len; i++) {
		b[i + 1] = data[i];
		b[len + 1] ^= data[i];
	}
	ret = spi_write(bl->spi, b, len + 2);
	if (ret)
		return ret;
	usleep_range(100, 150);
	return bl_ack(bl, 40);
}

static int bl_enter(struct bl *bl, struct ssp2_spi *p)
{
	int ret = -EIO, i;

	gpiod_set_raw_value_cansleep(p->boot0, 1);
	usleep_range(100, 150);
	gpiod_set_raw_value_cansleep(p->reset, 0);
	usleep_range(1000, 1500);
	gpiod_set_raw_value_cansleep(p->reset, 1);
	usleep_range(1000, 1500);
	gpiod_set_raw_value_cansleep(p->boot0, 0);
	msleep(35);

	for (i = 0; i < 6; i++) {
		bl->buf[0] = BL_SOF;
		ret = spi_write(bl->spi, bl->buf, 1) ?: bl_ack(bl, 5);
		if (!ret)
			break;
	}
	return ret;
}

/* Is this for our hub, and whole? */
static int ssp2_check_image(struct device *dev, const struct firmware *fw)
{
	u32 stack, start, version;

	if (fw->size < 0x10000 || fw->size > FLASH_SIZE) {
		dev_err(dev, "firmware: %zu bytes cannot be right\n", fw->size);
		return -EINVAL;
	}
	stack = get_unaligned_le32(fw->data);
	start = get_unaligned_le32(fw->data + 4);
	if (stack <= RAM_START || stack > RAM_START + RAM_SIZE || !(start & 1) ||
	    start < FLASH_START || start >= FLASH_START + fw->size) {
		dev_err(dev, "firmware: not a program for this chip\n");
		return -EINVAL;
	}
	/* Samsung's three for this phone end with their version */
	version = get_unaligned_le32(fw->data + fw->size - 4);
	if (version != 18061200 && version != 18120500 && version != 19010800) {
		dev_err(dev, "firmware: version %u is not one of this phone\n", version);
		return -EINVAL;
	}
	return 0;
}

static int ssp2_write_image(struct ssp2_spi *p, struct bl *bl, const struct firmware *fw)
{
	static const u8 all[] = { 0xff, 0xff, 0x00 };
	size_t pos, len;
	int ret, tries;

	ret = bl_enter(bl, p);
	if (ret)
		return ret;

	/* Both may fail when nothing is protected; the first erases the chip */
	if (!(bl_command(bl, BL_READ_UNPROTECT) ?: bl_ack(bl, 14000))) {
		msleep(20);
		ret = bl_enter(bl, p);
		if (ret)
			return ret;
	}
	if (!(bl_command(bl, BL_WRITE_UNPROTECT) ?: bl_ack(bl, 14000))) {
		msleep(500);
		ret = bl_enter(bl, p);
		if (ret)
			return ret;
	}

	ret = bl_command(bl, BL_ERASE);
	if (ret)
		return ret;
	memcpy(bl->buf, all, sizeof(all));
	ret = spi_write(bl->spi, bl->buf, sizeof(all)) ?: bl_ack(bl, 14000);
	if (ret)
		return ret;

	for (pos = 0; pos < fw->size; pos += len) {
		len = min_t(size_t, BL_BLOCK, fw->size - pos);
		for (tries = 3; tries; tries--) {
			ret = bl_write(bl, FLASH_START + pos, fw->data + pos, len);
			if (!ret)
				break;
		}
		if (ret)
			return ret;
	}
	return 0;
}

/* The hub must be held in reset; it is again afterwards */
int ssp2_flash(struct ssp2_spi *p, const char *name)
{
	struct spi_device *spi = p->spi;
	struct device *dev = &spi->dev;
	const struct firmware *fw;
	struct bl bl = { .spi = spi };
	u32 mode = spi->mode;
	int ret, i;

	ret = request_firmware(&fw, name, dev);
	if (ret)
		return ret;
	ret = ssp2_check_image(dev, fw);
	if (ret)
		goto out_release;
	/* a battery that gives up half way leaves a hub without a program */
	if (power_supply_is_system_supplied() <= 0) {
		dev_err(dev, "firmware: connect a charger first\n");
		ret = -EAGAIN;
		goto out_release;
	}
	bl.buf = kmalloc(BL_BLOCK + 2, GFP_KERNEL);
	bl.in = kmalloc(1, GFP_KERNEL);
	if (!bl.buf || !bl.in) {
		ret = -ENOMEM;
		goto out_free;
	}

	dev_warn(dev, "writing the hub's flash with %s: do not switch the phone off\n", name);
	spi->mode = (mode & ~SPI_MODE_X_MASK) | SPI_MODE_0;
	ret = spi_setup(spi);
	for (i = 1; !ret && i <= 3; i++) {
		ret = ssp2_write_image(p, &bl, fw);
		if (!ret)
			break;
		dev_err(dev, "firmware: attempt %d failed: %d\n", i, ret);
		if (i < 3)
			ret = 0;
	}
	spi->mode = mode;
	spi_setup(spi);
	gpiod_set_raw_value_cansleep(p->reset, 0);
out_free:
	kfree(bl.in);
	kfree(bl.buf);
out_release:
	release_firmware(fw);
	return ret;
}
