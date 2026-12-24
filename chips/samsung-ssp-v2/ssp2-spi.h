/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SSP2_SPI_H
#define SSP2_SPI_H

#include <linux/gpio/consumer.h>
#include <linux/spi/spi.h>

#include "ssp2.h"

struct ssp2_spi {
	struct ssp2_hub hub;
	struct ssp2_board board;
	struct spi_device *spi;
	struct gpio_desc *intr, *ready, *request, *reset, *boot0;
	s64 irq_time;
	bool wakes;
};

int ssp2_flash(struct ssp2_spi *p, const char *name);

#endif
