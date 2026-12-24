# SPDX-License-Identifier: GPL-2.0-only
obj-$(CONFIG_SAMSUNG_SSP_V2)	+= samsung-ssp-v2.o
samsung-ssp-v2-y		:= ssp2-core.o ssp2-parse.o ssp2-iio.o
samsung-ssp-v2-$(CONFIG_SAMSUNG_SSP_V2_SPI)	+= ssp2-spi.o ssp2-flash.o
samsung-ssp-v2-$(CONFIG_SAMSUNG_SSP_V2_KUNIT_TEST)	+= ssp2-test.o
