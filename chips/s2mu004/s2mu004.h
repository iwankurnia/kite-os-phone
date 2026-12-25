/* SPDX-License-Identifier: GPL-2.0 */
/*
 * What the drivers of the Samsung S2MU004 share: they are separate devices
 * (charger, MUIC, CC/PD, LED) of one chip.
 */
#ifndef __S2MU004_H
#define __S2MU004_H

#include <linux/mutex.h>
#include <linux/types.h>

/* CHG_CTRL0: what the converter does; the charger and the OTG boost share it */
#define S2MU004_CHG_CTRL0		0x10
#define S2MU004_CHG_MODE_MASK		0x0f
#define S2MU004_CHG_MODE_BUCK		0x1	/* feeds the phone, no charging */
#define S2MU004_CHG_MODE_CHARGING	0x3
#define S2MU004_CHG_MODE_OTG		0x6	/* feeds the USB port */

/* driver data of the 0x3d I2C client, the parent of the charger device */
struct s2mu004_muic {
	struct device *dev;
	struct i2c_client *client;
	struct regmap *regmap;
	struct regulator_dev *rdev;
	/* held from looking at the mode in CHG_CTRL0 until it is changed */
	struct mutex mode_lock;
	bool shut_down;			/* no 5 V for the port any more */
};

/* voltage and current of the USB PD contract; false: there is none */
bool s2mu004_pd_contract(unsigned int *mv, unsigned int *ma);

#endif
