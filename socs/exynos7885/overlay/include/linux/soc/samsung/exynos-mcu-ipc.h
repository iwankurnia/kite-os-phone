/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * The mailbox block ("MCU_IPC") between the AP and a processor next to it:
 * on the Exynos 7885 the modem at 0x12080000 and GNSS at 0x120d0000. Registers
 * from Samsung's 4.4 kernel, drivers/misc/mcu_ipc/regs-mcu_ipc.h and mcu_ipc.c,
 * Copyright (c) 2014 Samsung Electronics Co., Ltd.
 *
 * 64 words that both sides read and write, and 16 interrupt sources each way.
 * A block has one driver on our side, so there is no framework around it:
 * ioremap it, take the interrupt, and keep a lock for the read-modify-writes.
 *
 * Only the modem's needs the shared regulator to be up while it is rung
 * (exynos7885-shared-reg.h); Samsung's driver does nothing of the kind for GNSS.
 */
#ifndef EXYNOS_MCU_IPC_H
#define EXYNOS_MCU_IPC_H

#include <linux/bits.h>
#include <linux/io.h>

#define MCU_IPC_SIZE		0x180
#define MCU_IPC_WORDS		64

#define MCU_IPC_MCUCTLR		0x00
#define  MCU_IPC_RESET		BIT(0)
/* interrupts to us: sources 0..15 are bits 16..31 */
#define MCU_IPC_INTCR0		0x0c	/* clear */
#define MCU_IPC_INTMR0		0x10	/* 1: held back */
#define MCU_IPC_INTSR0		0x14	/* pending, held back or not */
/* interrupts to the other side: bits 0..15 */
#define MCU_IPC_INTGR1		0x1c	/* raise */
#define MCU_IPC_INTCR1		0x20
#define MCU_IPC_WORD(n)		(0x80 + 4 * (n))

static inline u32 mcu_ipc_read(void __iomem *base, unsigned int word)
{
	return readl(base + MCU_IPC_WORD(word));
}

static inline void mcu_ipc_write(void __iomem *base, unsigned int word, u32 val)
{
	writel(val, base + MCU_IPC_WORD(word));
}

/* Not atomic: under the driver's lock */
static inline void mcu_ipc_update(void __iomem *base, unsigned int word, u32 mask, u32 val)
{
	mcu_ipc_write(base, word, (mcu_ipc_read(base, word) & ~mask) | val);
}

/* Raise an interrupt on the other side. Shared memory written before is seen. */
static inline void mcu_ipc_ring(void __iomem *base, unsigned int irq)
{
	writel(BIT(irq), base + MCU_IPC_INTGR1);
}

/* Hold back the sources in @masked (bits 0..15), let the others through. */
static inline void mcu_ipc_mask(void __iomem *base, u32 masked)
{
	writel(masked << 16, base + MCU_IPC_INTMR0);
}

/*
 * Take the pending sources that are not in @masked. What happens after this
 * raises the interrupt again, so read the words behind them after it.
 */
static inline u32 mcu_ipc_take(void __iomem *base, u32 masked)
{
	u32 pending = (readl(base + MCU_IPC_INTSR0) >> 16) & ~masked;

	writel(pending << 16, base + MCU_IPC_INTCR0);
	return pending;
}

#endif
