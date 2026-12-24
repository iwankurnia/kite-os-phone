/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef EXYNOS7885_SHARED_REG_H
#define EXYNOS7885_SHARED_REG_H

/*
 * The AP's vote for the regulator it shares with the modem and the Wi-Fi
 * block. Counted; may be called in any context.
 */
int exynos7885_shared_reg_get(void);
void exynos7885_shared_reg_put(void);

#endif
