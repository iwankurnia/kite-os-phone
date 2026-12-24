# SPDX-License-Identifier: GPL-2.0-only
obj-$(CONFIG_SAMSUNG_SIPC)	+= samsung-sipc.o
samsung-sipc-y			:= sipc-core.o sipc-sbd.o sipc-chan.o sipc-net.o sipc-tty.o sipc-ect.o
samsung-sipc-$(CONFIG_SAMSUNG_SIPC_KUNIT_TEST)	+= sipc-test.o sipc-sim.o
samsung-sipc-$(CONFIG_SAMSUNG_SIPC_SIM)	+= sipc-sim-dev.o sipc-sim.o
