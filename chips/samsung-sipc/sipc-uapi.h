/* SPDX-License-Identifier: GPL-2.0-only WITH Linux-syscall-note */
/*
 * /dev/umts_boot0, for the modem daemon:
 *
 *   SIPC_IOC_HOLD	stop the modem; its memory can be written from now on
 *   pwrite()		firmware and NV data, at their offset in that memory
 *   SIPC_IOC_START	check the firmware, start it and wait until it runs
 *   poll(), read()	EPOLLIN on each change of state; read() returns it as
 *			text: "offline", "loading", "booting", "online" or
 *			"crashed: <why>"
 */
#ifndef SIPC_UAPI_H
#define SIPC_UAPI_H

#include <linux/ioctl.h>
#include <linux/types.h>

struct sipc_start {
	__u32 boot_size;	/* BOOT and MAIN of the firmware, in bytes */
	__u32 main_size;
	__u32 sim_slots;	/* 1 or 2, a property of the phone */
	__u32 reserved;		/* 0 */
};

#define SIPC_IOC_HOLD	_IO('S', 0x70)
#define SIPC_IOC_START	_IOW('S', 0x71, struct sipc_start)

#endif
