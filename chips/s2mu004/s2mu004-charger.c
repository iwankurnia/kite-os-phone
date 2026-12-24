// SPDX-License-Identifier: GPL-2.0
/*
 * Charger of the Samsung S2MU004 IF-PMIC (Galaxy A8 2018, SM-A530F).
 *
 * The charger block sits at I2C address 0x3d. The device is created as an MFD
 * cell by the S2MU004 MUIC driver (s2mu004-typec.c), which owns the I2C client;
 * regmap, interrupt and device tree node are the parent's.
 *
 * The chip only knows a charge voltage, two current limits, timers and a
 * watchdog. It does not measure the temperature of the battery, so keeping the
 * battery safe is the work of this driver, as it was of Samsung's:
 *
 *  - charge voltage, currents and end of charge come from the battery node
 *    ("monitored-battery") and are capped at the values below;
 *  - the battery thermistor (io-channel "battery-temp") decides between full
 *    charging, less current, less voltage and none at all. Without a reading
 *    nothing is charged; without a thermistor in the device tree the battery
 *    gets USB current only;
 *  - charging ends at the end-of-charge current and starts again when the
 *    voltage has dropped; the chip's own restart is off;
 *  - a time limit ends a charge that never gets full;
 *  - the chip's 80 s watchdog stops charging if this driver stops running.
 *
 * Nothing is polled without a cable: the chip's interrupt reports VBUS.
 *
 * Register meanings and sequences are from Samsung's 4.4 kernel
 * (drivers/battery_v2/s2mu004_charger.c, its header, and sec_battery.c for the
 * temperature zones); the limits from battery_data_jackpotlte_common.dtsi.
 */

#include <linux/bitfield.h>
#include <linux/delay.h>
#include <linux/i2c.h>
#include <linux/iio/consumer.h>
#include <linux/interrupt.h>
#include <linux/ktime.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/pm_wakeirq.h>
#include <linux/power_supply.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/workqueue.h>

#include "s2mu004.h"

/* interrupts: cleared by reading, a set mask bit silences one */
#define S2MU004_SC_INT1			0x00
#define S2MU004_SC_INT2			0x01
#define S2MU004_SC_INT1_MASK		0x02
#define S2MU004_SC_INT2_MASK		0x03
#define S2MU004_AFC_INT			0x04
#define S2MU004_AFC_INT_MASK		0x05
#define S2MU004_MUIC_INT1		0x06
#define S2MU004_MUIC_INT2		0x07
#define S2MU004_MUIC_INT1_MASK		0x08
#define S2MU004_MUIC_INT2_MASK		0x09
#define S2MU004_INT1_CHGIN		BIT(7)
#define S2MU004_INT1_DONE		BIT(4)
#define S2MU004_INT1_CHG_FAULT		BIT(2)
#define S2MU004_INT2_DET_BAT		BIT(5)

#define S2MU004_CHG_STATUS0		0x0a
#define S2MU004_CHG_STATUS1		0x0b
#define S2MU004_CHG_STATUS3		0x0d
#define S2MU004_CHG_CTRL2		0x12
#define S2MU004_CHG_CTRL5		0x15
#define S2MU004_CHG_CTRL6		0x16
#define S2MU004_CHG_CTRL7		0x17
#define S2MU004_CHG_CTRL8		0x18
#define S2MU004_CHG_CTRL9		0x19
#define S2MU004_CHG_CTRL11		0x1b
#define S2MU004_CHG_CTRL13		0x1d
#define S2MU004_CHG_CTRL14		0x1e
#define S2MU004_CHG_CTRL16		0x20
#define S2MU004_CHG_CTRL17		0x21
#define S2MU004_CHG_SC_CTRL21		0x29
#define S2MU004_CHG_ASYNC		0x30
#define S2MU004_CHG_POOR_INT		0x32
#define S2MU004_MUIC_DEV1		0x62
#define S2MU004_REV_ID			0x82
#define S2MU004_CHG_ASYNC2		0x96
#define S2MU004_CHG_IVR			0xb3

/* CHG_STATUS0: state of the wired input */
#define S2MU004_CHGIN_MASK		GENMASK(7, 5)
#define S2MU004_CHGIN_NONE		0
#define S2MU004_CHGIN_OVP		2
/* CHG_STATUS1: charge phase and fault code */
#define S2MU004_CHG_FAULT_MASK		GENMASK(6, 3)
#define S2MU004_CHG_FAULT_WDT_SUSPEND	3
#define S2MU004_CHG_FAULT_WDT_RESET	4
#define S2MU004_CHG_TOPOFF		BIT(1)
#define S2MU004_CHG_DONE		BIT(0)
/* CHG_STATUS3 */
#define S2MU004_CHG_DETBAT		BIT(0)

#define S2MU004_CHG_EN			BIT(7)		/* CTRL0 */
#define S2MU004_CHG_ILIM_MASK		GENMASK(6, 0)	/* CTRL2: 50 mA + 25 mA/step */
#define S2MU004_CHG_IVR_MASK		GENMASK(5, 4)	/* CTRL5 */
#define S2MU004_CHG_IVR_4500MV		(0x1 << 4)
#define S2MU004_CHG_VF_MASK		GENMASK(5, 0)	/* CTRL6: 3.9 V + 10 mV/step */
#define S2MU004_CHG_RESTART_EN		BIT(7)		/* CTRL7 */
#define S2MU004_CHG_ICOOL_MASK		GENMASK(6, 0)	/* CTRL8 */
#define S2MU004_CHG_ICOOL_MAX		0x11		/* 450 mA */
#define S2MU004_CHG_ICHG_MASK		GENMASK(6, 0)	/* CTRL9: 25 mA + 25 mA/step */
#define S2MU004_CHG_ITOPOFF_MASK	GENMASK(3, 0)	/* CTRL11: 100 mA + 25 mA/step */
#define S2MU004_CHG_IVR_RECOVERY	BIT(5)		/* CTRL13 */
#define S2MU004_CHG_WDT_EN		BIT(1)
#define S2MU004_CHG_WDT_AP_RESET	BIT(0)
#define S2MU004_CHG_WDT_CLR		BIT(0)		/* CTRL14 */
#define S2MU004_CHG_TIMER_MASK		GENMASK(5, 3)	/* CTRL16 */
#define S2MU004_CHG_TIMER_16H		(0x7 << 3)
#define S2MU004_CHG_TOPOFF_TIME_MASK	GENMASK(5, 3)	/* CTRL17 */
#define S2MU004_CHG_TOPOFF_TIME_90M	(0x6 << 3)
#define S2MU004_CHG_WDT_TIME_MASK	GENMASK(2, 0)
#define S2MU004_CHG_WDT_TIME_80S	0x5
/* MUIC: result of the BC1.2 detection */
#define S2MU004_MUIC_DCP		BIT(6)
#define S2MU004_MUIC_CDP		BIT(5)

/* cable-info of the phone's device tree: input and charge current in mA */
#define S2MU004_USB_MA			500
#define S2MU004_CDP_MA			1500
#define S2MU004_DCP_INPUT_MA		1800
#define S2MU004_DCP_CHARGE_MA		2100
#define S2MU004_PD_INPUT_MAX_MA		2000	/* pdic,max_current */
#define S2MU004_PD_MAX_MW		15000	/* battery,pd_charging_charge_power */

/* caps for whatever the battery node says */
#define S2MU004_MAX_CHARGE_MA		2150	/* battery,max_charging_current */
#define S2MU004_MAX_FLOAT_MV		4350	/* battery,chg_float_voltage */
#define S2MU004_MAX_VBAT_MV		4450

/* in the warm and cold zones, battery,swelling_* */
#define S2MU004_REDUCED_FLOAT_MV	4150
#define S2MU004_REDUCED_START_MV	4000
#define S2MU004_WARM_CHARGE_MA		1050
#define S2MU004_COOL_CHARGE_MA		700

/* below the charge voltage by this much: not full / charge again */
#define S2MU004_FULL_MARGIN_MV		100	/* full_condition_vcell 4250 */
#define S2MU004_RECHARGE_MARGIN_MV	70	/* recharge_condition_vcell 4280 */

/* battery,charging_total_time and battery,usb_charging_total_time */
#define S2MU004_FAST_TIME_LIMIT_S	(4 * 3600)
#define S2MU004_SLOW_TIME_LIMIT_S	(10 * 3600)
#define S2MU004_FAST_MA			1000

#define S2MU004_POLL_ONLINE_MS		10000
#define S2MU004_POLL_OFFLINE_MS		60000
#define S2MU004_BC12_SETTLE_MS		1000
#define S2MU004_TEMP_ERRORS		3

/* temperature zones of the battery, coldest first */
enum s2mu004_zone {
	ZONE_FREEZING,		/* no charging */
	ZONE_COLD,		/* less current and voltage */
	ZONE_COOL,		/* less current */
	ZONE_NORMAL,
	ZONE_WARM,		/* less current and voltage */
	ZONE_HOT,		/* no charging */
};

struct s2mu004_chg {
	struct device *dev;
	struct regmap *regmap;
	struct s2mu004_muic *muic;
	struct power_supply *psy;
	struct iio_channel *temp_chan;
	struct delayed_work work;
	/* fallback while no cable is in; does not wake an idle CPU */
	struct delayed_work idle_work;

	unsigned int float_mv, charge_max_ma, term_ma;	/* of the battery */

	struct mutex lock;		/* everything below */
	bool online;
	bool ovp;
	bool present;
	bool charging;
	bool full;
	bool timed_out;
	bool temp_valid;
	int temp;			/* tenths of a degree Celsius */
	unsigned int temp_errors;
	enum s2mu004_zone zone;
	unsigned int input_ma, charge_ma, cv_mv;
	unsigned int charged_s;
	ktime_t last;
	int status, health;
};

static char *s2mu004_chg_supplied_to[] = { "s2mu005-fuel-gauge" };

static bool s2mu004_chg_reduced(enum s2mu004_zone zone)
{
	return zone == ZONE_COLD || zone == ZONE_WARM;
}

/*
 * battery,temp_{high,low}_* and battery,swelling_{high,low}_temp_*: a zone is
 * left at another temperature than it is entered at.
 */
static enum s2mu004_zone s2mu004_chg_next_zone(enum s2mu004_zone zone, int temp)
{
	if (temp >= 500 || (zone == ZONE_HOT && temp > 450))
		return ZONE_HOT;
	if (temp <= 0 || (zone == ZONE_FREEZING && temp < 50))
		return ZONE_FREEZING;
	if (temp >= 410 || (zone >= ZONE_WARM && temp > 390))
		return ZONE_WARM;
	if (temp <= 50 || (zone <= ZONE_COLD && temp < 100))
		return ZONE_COLD;
	if (temp <= 150 || (zone <= ZONE_COOL && temp < 200))
		return ZONE_COOL;
	return ZONE_NORMAL;
}

static void s2mu004_chg_read_temp(struct s2mu004_chg *chg)
{
	int millic, ret;

	if (!chg->temp_chan)
		return;

	ret = iio_read_channel_processed(chg->temp_chan, &millic);
	if (ret < 0) {
		if (++chg->temp_errors == S2MU004_TEMP_ERRORS) {
			dev_err(chg->dev, "no battery temperature (%d): not charging\n",
				ret);
			chg->temp_valid = false;
		}
		return;
	}

	chg->temp_errors = 0;
	chg->temp_valid = true;
	chg->temp = millic / 100;
}

/* voltage (mV) and mean current (mA, positive: charging) from the fuel gauge */
static int s2mu004_chg_gauge(int *vbat_mv, int *avg_ma)
{
	union power_supply_propval v, i;
	struct power_supply *gauge;
	int ret;

	gauge = power_supply_get_by_name("s2mu005-fuel-gauge");
	if (!gauge)
		return -ENODEV;
	ret = power_supply_get_property(gauge, POWER_SUPPLY_PROP_VOLTAGE_NOW, &v);
	if (!ret)
		ret = power_supply_get_property(gauge, POWER_SUPPLY_PROP_CURRENT_AVG, &i);
	power_supply_put(gauge);
	if (ret)
		return ret;

	*vbat_mv = v.intval / 1000;
	*avg_ma = i.intval / 1000;
	return 0;
}

/* what the cable can give, and what may go into the battery from it */
static void s2mu004_chg_cable_limits(struct s2mu004_chg *chg,
				     unsigned int *input_ma, unsigned int *charge_ma)
{
	unsigned int dev1, mv, ma;

	*input_ma = S2MU004_USB_MA;
	*charge_ma = S2MU004_USB_MA;

	if (s2mu004_pd_contract(&mv, &ma) && mv) {
		ma = min(ma, S2MU004_PD_MAX_MW * 1000 / mv);
		*input_ma = min(ma, S2MU004_PD_INPUT_MAX_MA);
		*charge_ma = mv * *input_ma / chg->float_mv;
		return;
	}

	if (regmap_read(chg->regmap, S2MU004_MUIC_DEV1, &dev1))
		return;
	if (dev1 & S2MU004_MUIC_DCP) {
		*input_ma = S2MU004_DCP_INPUT_MA;
		*charge_ma = S2MU004_DCP_CHARGE_MA;
	} else if (dev1 & S2MU004_MUIC_CDP) {
		*input_ma = S2MU004_CDP_MA;
		*charge_ma = S2MU004_CDP_MA;
	}
}

static int s2mu004_chg_set_limits(struct s2mu004_chg *chg, unsigned int input_ma,
				  unsigned int charge_ma, unsigned int cv_mv)
{
	unsigned int ilim, ichg, vf;
	int ret;

	charge_ma = min(charge_ma, min(chg->charge_max_ma, S2MU004_MAX_CHARGE_MA));
	cv_mv = clamp(cv_mv, 3900U, min(chg->float_mv, S2MU004_MAX_FLOAT_MV));
	input_ma = clamp(input_ma, 100U, 2500U);
	charge_ma = max(charge_ma, 100U);

	if (input_ma == chg->input_ma && charge_ma == chg->charge_ma &&
	    cv_mv == chg->cv_mv)
		return 0;

	ilim = (input_ma - 50) / 25;
	ichg = charge_ma / 25 - 1;
	vf = (cv_mv - 3900) / 10;

	/* the limits of the battery first, then what comes in */
	ret = regmap_update_bits(chg->regmap, S2MU004_CHG_CTRL6,
				 S2MU004_CHG_VF_MASK, vf) ?:
	      regmap_update_bits(chg->regmap, S2MU004_CHG_CTRL9,
				 S2MU004_CHG_ICHG_MASK, ichg) ?:
	      regmap_update_bits(chg->regmap, S2MU004_CHG_CTRL8,
				 S2MU004_CHG_ICOOL_MASK,
				 min(ichg, S2MU004_CHG_ICOOL_MAX)) ?:
	      regmap_update_bits(chg->regmap, S2MU004_CHG_CTRL2,
				 S2MU004_CHG_ILIM_MASK, ilim);
	if (ret) {
		chg->input_ma = 0;	/* write them all again next time */
		return ret;
	}

	dev_info(chg->dev, "input %u mA, battery %u mA up to %u mV\n",
		 input_ma, charge_ma, cv_mv);
	chg->input_ma = input_ma;
	chg->charge_ma = charge_ma;
	chg->cv_mv = cv_mv;
	return 0;
}

/* s2mu004_enable_charger_switch(); -EBUSY: the converter feeds the USB port */
static int s2mu004_chg_switch(struct s2mu004_chg *chg, bool on)
{
	struct regmap *map = chg->regmap;
	unsigned int ctrl0;
	int ret;

	guard(mutex)(&chg->muic->mode_lock);

	ret = regmap_read(map, S2MU004_CHG_CTRL0, &ctrl0);
	if (ret)
		return ret;
	if ((ctrl0 & S2MU004_CHG_MODE_MASK) == S2MU004_CHG_MODE_OTG)
		return -EBUSY;

	if (on) {
		if ((ctrl0 & S2MU004_CHG_EN) &&
		    (ctrl0 & S2MU004_CHG_MODE_MASK) == S2MU004_CHG_MODE_CHARGING)
			return 0;
		ret = regmap_update_bits(map, S2MU004_CHG_ASYNC, 0x03, 0x03);
		if (ret)
			return ret;
		msleep(30);
		ret = regmap_update_bits(map, S2MU004_CHG_CTRL0,
					 S2MU004_CHG_MODE_MASK | S2MU004_CHG_EN,
					 S2MU004_CHG_MODE_CHARGING | S2MU004_CHG_EN) ?:
		      regmap_update_bits(map, S2MU004_CHG_CTRL16,
					 S2MU004_CHG_TIMER_MASK, S2MU004_CHG_TIMER_16H);
		msleep(100);
		return ret ?:
		       regmap_update_bits(map, S2MU004_CHG_ASYNC, 0x03, 0x01) ?:
		       regmap_update_bits(map, S2MU004_CHG_ASYNC2, BIT(3), 0);
	}

	if ((ctrl0 & S2MU004_CHG_MODE_MASK) == S2MU004_CHG_MODE_BUCK)
		return 0;
	ret = regmap_update_bits(map, S2MU004_CHG_CTRL0, S2MU004_CHG_MODE_MASK,
				 S2MU004_CHG_MODE_BUCK) ?:
	      regmap_update_bits(map, S2MU004_CHG_ASYNC2, BIT(3), BIT(3));
	msleep(100);
	return ret;
}

/* true: the watchdog has stopped charging and it has to be switched on again */
static bool s2mu004_chg_kick_watchdog(struct s2mu004_chg *chg, unsigned int status1)
{
	unsigned int fault = FIELD_GET(S2MU004_CHG_FAULT_MASK, status1);

	regmap_set_bits(chg->regmap, S2MU004_CHG_CTRL14, S2MU004_CHG_WDT_CLR);
	return fault == S2MU004_CHG_FAULT_WDT_SUSPEND ||
	       fault == S2MU004_CHG_FAULT_WDT_RESET;
}

static void s2mu004_chg_unplugged(struct s2mu004_chg *chg)
{
	chg->charging = false;
	chg->full = false;
	chg->timed_out = false;
	chg->charged_s = 0;
	chg->zone = ZONE_NORMAL;
	/* ready for a cable of which nothing is known yet */
	s2mu004_chg_set_limits(chg, S2MU004_USB_MA, S2MU004_USB_MA, chg->float_mv);
	s2mu004_chg_switch(chg, false);
}

/* decide whether the battery is charged, and with what */
static void s2mu004_chg_control(struct s2mu004_chg *chg, unsigned int status1)
{
	unsigned int input_ma, charge_ma, cv_mv = chg->float_mv, limit_s, start_mv;
	int vbat = 0, avg_ma = 0;
	bool on, gauge, reduced;
	ktime_t now = ktime_get_boottime();
	int ret;

	if (chg->charging)
		chg->charged_s += ktime_ms_delta(now, chg->last) / 1000;
	chg->last = now;

	s2mu004_chg_cable_limits(chg, &input_ma, &charge_ma);
	gauge = !s2mu004_chg_gauge(&vbat, &avg_ma);

	if (chg->temp_chan && chg->temp_valid) {
		enum s2mu004_zone zone = s2mu004_chg_next_zone(chg->zone, chg->temp);

		if (zone != chg->zone) {
			dev_info(chg->dev, "battery at %d.%d C, zone %d -> %d\n",
				 chg->temp / 10, abs(chg->temp % 10), chg->zone, zone);
			/* full and "above the start voltage" differ per zone */
			if (s2mu004_chg_reduced(zone) != s2mu004_chg_reduced(chg->zone)) {
				chg->full = false;
				chg->charging = false;
			}
			chg->zone = zone;
		}
	} else if (!chg->temp_chan) {
		charge_ma = min(charge_ma, S2MU004_USB_MA);
	}

	reduced = s2mu004_chg_reduced(chg->zone);
	if (reduced)
		cv_mv = min(cv_mv, S2MU004_REDUCED_FLOAT_MV);
	if (chg->zone == ZONE_WARM)
		charge_ma = min(charge_ma, S2MU004_WARM_CHARGE_MA);
	else if (chg->zone <= ZONE_COOL)
		charge_ma = min(charge_ma, S2MU004_COOL_CHARGE_MA);
	start_mv = reduced ? S2MU004_REDUCED_START_MV :
			     cv_mv - S2MU004_RECHARGE_MARGIN_MV;

	/* the chip's phase alone also says "top-off" when the phone eats it all */
	if (chg->charging && gauge &&
	    (status1 & (S2MU004_CHG_TOPOFF | S2MU004_CHG_DONE)) &&
	    avg_ma < (int)chg->term_ma && vbat >= (int)cv_mv - S2MU004_FULL_MARGIN_MV)
		chg->full = true;
	else if (chg->charging && !gauge && (status1 & S2MU004_CHG_DONE))
		chg->full = true;
	else if (chg->full && gauge && vbat < (int)start_mv)
		chg->full = false;

	limit_s = charge_ma >= S2MU004_FAST_MA ? S2MU004_FAST_TIME_LIMIT_S :
						 S2MU004_SLOW_TIME_LIMIT_S;
	if (!chg->full && !chg->timed_out && chg->charged_s > limit_s) {
		dev_warn(chg->dev, "still not full after %u s: stopped until the cable is out\n",
			 chg->charged_s);
		chg->timed_out = true;
	}
	/* a new charge after a full battery has its own time */
	if (chg->full)
		chg->charged_s = 0;

	on = chg->present && !chg->ovp && !chg->full && !chg->timed_out &&
	     (!chg->temp_chan || chg->temp_valid) &&
	     chg->zone != ZONE_FREEZING && chg->zone != ZONE_HOT &&
	     (!gauge || vbat < S2MU004_MAX_VBAT_MV);
	/* 4.15 V must not be put on a battery that is above it */
	if (on && reduced && !chg->charging)
		on = gauge && vbat < (int)start_mv;

	ret = s2mu004_chg_set_limits(chg, input_ma, charge_ma, cv_mv);
	if (ret) {
		dev_err_ratelimited(chg->dev, "cannot set the limits: %d\n", ret);
		on = false;
	}

	if (s2mu004_chg_kick_watchdog(chg, status1) && on) {
		dev_info(chg->dev, "charging again after a watchdog fault\n");
		s2mu004_chg_switch(chg, false);
	}
	ret = s2mu004_chg_switch(chg, on);
	if (ret && ret != -EBUSY)
		dev_err_ratelimited(chg->dev, "cannot switch charging: %d\n", ret);
	chg->charging = on && !ret;
}

static int s2mu004_chg_status(struct s2mu004_chg *chg)
{
	if (!chg->online)
		return POWER_SUPPLY_STATUS_DISCHARGING;
	if (chg->full)
		return POWER_SUPPLY_STATUS_FULL;
	return chg->charging ? POWER_SUPPLY_STATUS_CHARGING :
			       POWER_SUPPLY_STATUS_NOT_CHARGING;
}

static int s2mu004_chg_health(struct s2mu004_chg *chg)
{
	if (!chg->present)
		return POWER_SUPPLY_HEALTH_NO_BATTERY;
	if (chg->ovp)
		return POWER_SUPPLY_HEALTH_OVERVOLTAGE;
	if (chg->timed_out)
		return POWER_SUPPLY_HEALTH_SAFETY_TIMER_EXPIRE;
	if (chg->temp_chan && !chg->temp_valid)
		return POWER_SUPPLY_HEALTH_UNSPEC_FAILURE;
	switch (chg->zone) {
	case ZONE_HOT:
		return POWER_SUPPLY_HEALTH_OVERHEAT;
	case ZONE_WARM:
		return POWER_SUPPLY_HEALTH_WARM;
	case ZONE_FREEZING:
		return POWER_SUPPLY_HEALTH_COLD;
	case ZONE_COLD:
	case ZONE_COOL:
		return POWER_SUPPLY_HEALTH_COOL;
	default:
		return POWER_SUPPLY_HEALTH_GOOD;
	}
}

static void s2mu004_chg_work(struct work_struct *work)
{
	struct s2mu004_chg *chg = container_of(to_delayed_work(work),
					       struct s2mu004_chg, work);
	unsigned int s0, s1, s3, ctrl0, chgin;
	int status, health;
	bool online, changed = false;

	mutex_lock(&chg->lock);

	if (regmap_read(chg->regmap, S2MU004_CHG_STATUS0, &s0) ||
	    regmap_read(chg->regmap, S2MU004_CHG_STATUS1, &s1) ||
	    regmap_read(chg->regmap, S2MU004_CHG_STATUS3, &s3) ||
	    regmap_read(chg->regmap, S2MU004_CHG_CTRL0, &ctrl0)) {
		/* the watchdog stops charging if this goes on */
		dev_err_ratelimited(chg->dev, "cannot read the charger\n");
		goto out;
	}

	chgin = FIELD_GET(S2MU004_CHGIN_MASK, s0);
	/* VBUS we make ourselves for a USB device is no charger */
	online = chgin != S2MU004_CHGIN_NONE &&
		 (ctrl0 & S2MU004_CHG_MODE_MASK) != S2MU004_CHG_MODE_OTG;
	chg->ovp = online && chgin == S2MU004_CHGIN_OVP;
	chg->present = s3 & S2MU004_CHG_DETBAT;

	if (online != chg->online) {
		dev_info(chg->dev, "VBUS %s\n", online ? "on" : "off");
		chg->online = online;
		changed = true;
		/* the watchdog and the temperature need this to keep running */
		if (online) {
			pm_stay_awake(chg->dev);
		} else {
			s2mu004_chg_unplugged(chg);
			pm_relax(chg->dev);
		}
	}

	if (online) {
		s2mu004_chg_read_temp(chg);
		s2mu004_chg_control(chg, s1);
	}

	status = s2mu004_chg_status(chg);
	health = s2mu004_chg_health(chg);
	if (status != chg->status || health != chg->health)
		changed = true;
	chg->status = status;
	chg->health = health;
out:
	online = chg->online;
	mutex_unlock(&chg->lock);

	if (changed)
		power_supply_changed(chg->psy);

	if (online)
		mod_delayed_work(system_wq, &chg->work,
				 msecs_to_jiffies(S2MU004_POLL_ONLINE_MS));
	else
		mod_delayed_work(system_wq, &chg->idle_work,
				 msecs_to_jiffies(S2MU004_POLL_OFFLINE_MS));
}

static void s2mu004_chg_idle_work(struct work_struct *work)
{
	struct s2mu004_chg *chg = container_of(to_delayed_work(work),
					       struct s2mu004_chg, idle_work);

	mod_delayed_work(system_wq, &chg->work, 0);
}

static void s2mu004_chg_stop_work(void *data)
{
	struct s2mu004_chg *chg = data;

	/* each queues the other */
	disable_delayed_work_sync(&chg->work);
	disable_delayed_work_sync(&chg->idle_work);
}

static irqreturn_t s2mu004_chg_irq(int irq, void *data)
{
	static const u8 regs[] = { S2MU004_SC_INT1, S2MU004_SC_INT2, S2MU004_AFC_INT,
				   S2MU004_MUIC_INT1, S2MU004_MUIC_INT2 };
	struct s2mu004_chg *chg = data;
	unsigned int val, any = 0, i;

	/* reading clears; all of them, or the line stays low */
	for (i = 0; i < ARRAY_SIZE(regs); i++)
		if (!regmap_read(chg->regmap, regs[i], &val))
			any |= val;
	if (!any)
		return IRQ_NONE;

	pm_wakeup_event(chg->dev, 2 * S2MU004_BC12_SETTLE_MS);
	/* after a cable goes in, the BC1.2 detection still has to finish */
	mod_delayed_work(system_wq, &chg->work, msecs_to_jiffies(S2MU004_BC12_SETTLE_MS));
	return IRQ_HANDLED;
}

static const enum power_supply_property s2mu004_chg_properties[] = {
	POWER_SUPPLY_PROP_ONLINE,
	POWER_SUPPLY_PROP_STATUS,
	POWER_SUPPLY_PROP_HEALTH,
	POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_CHARGE_TYPE,
	POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,
	POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT,
	POWER_SUPPLY_PROP_CONSTANT_CHARGE_VOLTAGE,
	POWER_SUPPLY_PROP_TEMP,
};

static int s2mu004_chg_get_property(struct power_supply *psy,
				    enum power_supply_property psp,
				    union power_supply_propval *val)
{
	struct s2mu004_chg *chg = power_supply_get_drvdata(psy);

	guard(mutex)(&chg->lock);

	switch (psp) {
	case POWER_SUPPLY_PROP_ONLINE:
		val->intval = chg->online;
		return 0;
	case POWER_SUPPLY_PROP_STATUS:
		val->intval = chg->status;
		return 0;
	case POWER_SUPPLY_PROP_HEALTH:
		val->intval = chg->health;
		return 0;
	case POWER_SUPPLY_PROP_PRESENT:
		val->intval = chg->present;
		return 0;
	case POWER_SUPPLY_PROP_CHARGE_TYPE:
		if (!chg->charging)
			val->intval = POWER_SUPPLY_CHARGE_TYPE_NONE;
		else if (chg->charge_ma >= S2MU004_FAST_MA)
			val->intval = POWER_SUPPLY_CHARGE_TYPE_FAST;
		else
			val->intval = POWER_SUPPLY_CHARGE_TYPE_STANDARD;
		return 0;
	case POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT:
		val->intval = chg->input_ma * 1000;
		return 0;
	case POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT:
		val->intval = chg->charge_ma * 1000;
		return 0;
	case POWER_SUPPLY_PROP_CONSTANT_CHARGE_VOLTAGE:
		val->intval = chg->cv_mv * 1000;
		return 0;
	case POWER_SUPPLY_PROP_TEMP:
		if (!chg->temp_chan)
			return -ENODATA;
		/* the work reads it only while a cable is in */
		s2mu004_chg_read_temp(chg);
		if (!chg->temp_valid)
			return -ENODATA;
		val->intval = chg->temp;
		return 0;
	default:
		return -EINVAL;
	}
}

static const struct power_supply_desc s2mu004_chg_desc = {
	.name = "s2mu004-charger",
	.type = POWER_SUPPLY_TYPE_USB,
	.properties = s2mu004_chg_properties,
	.num_properties = ARRAY_SIZE(s2mu004_chg_properties),
	.get_property = s2mu004_chg_get_property,
};

/* s2mu004_chg_init(), without the parts for self-discharge */
static int s2mu004_chg_hw_init(struct s2mu004_chg *chg)
{
	struct regmap *map = chg->regmap;
	unsigned int rev;
	int ret;

	ret = regmap_read(map, S2MU004_REV_ID, &rev);
	if (ret)
		return ret;

	ret = regmap_write(map, S2MU004_SC_INT1_MASK,
			   (u8)~(S2MU004_INT1_CHGIN | S2MU004_INT1_DONE |
				 S2MU004_INT1_CHG_FAULT)) ?:
	      regmap_write(map, S2MU004_SC_INT2_MASK, (u8)~S2MU004_INT2_DET_BAT) ?:
	      regmap_write(map, S2MU004_AFC_INT_MASK, 0xff) ?:
	      regmap_write(map, S2MU004_MUIC_INT1_MASK, 0xff) ?:
	      regmap_write(map, S2MU004_MUIC_INT2_MASK, 0xff) ?:
	      regmap_update_bits(map, S2MU004_CHG_POOR_INT, 0x03, 0x03) ?:
	      regmap_update_bits(map, S2MU004_CHG_CTRL17,
				 S2MU004_CHG_TOPOFF_TIME_MASK | S2MU004_CHG_WDT_TIME_MASK,
				 S2MU004_CHG_TOPOFF_TIME_90M | S2MU004_CHG_WDT_TIME_80S) ?:
	      /* WDT_CLR goes low before the watchdog is switched on */
	      regmap_clear_bits(map, S2MU004_CHG_CTRL14, S2MU004_CHG_WDT_CLR) ?:
	      regmap_update_bits(map, S2MU004_CHG_CTRL13,
				 S2MU004_CHG_WDT_EN | S2MU004_CHG_WDT_AP_RESET |
				 S2MU004_CHG_IVR_RECOVERY,
				 S2MU004_CHG_WDT_EN | S2MU004_CHG_IVR_RECOVERY) ?:
	      /* a weak charger: take less when VBUS falls to 4.5 V */
	      regmap_update_bits(map, S2MU004_CHG_CTRL5, S2MU004_CHG_IVR_MASK,
				 S2MU004_CHG_IVR_4500MV) ?:
	      regmap_write(map, S2MU004_CHG_SC_CTRL21, 0x04) ?:
	      regmap_clear_bits(map, S2MU004_CHG_CTRL7, S2MU004_CHG_RESTART_EN) ?:
	      regmap_update_bits(map, S2MU004_CHG_CTRL11, S2MU004_CHG_ITOPOFF_MASK,
				 (clamp(chg->term_ma, 100U, 475U) - 100) / 25);
	/* the analogue input regulation is not for 9 V on early chips */
	if (!ret && (rev >> 4) < 3)
		ret = regmap_clear_bits(map, S2MU004_CHG_IVR, BIT(3));
	return ret;
}

static void s2mu004_chg_battery_limits(struct s2mu004_chg *chg)
{
	struct power_supply_battery_info *info;

	/* no battery node: what any lithium-ion cell of this size takes */
	chg->float_mv = 4200;
	chg->charge_max_ma = S2MU004_USB_MA;
	chg->term_ma = 150;

	if (power_supply_get_battery_info(chg->psy, &info)) {
		dev_warn(chg->dev, "no battery node: charging slowly\n");
		return;
	}
	if (info->constant_charge_voltage_max_uv > 0)
		chg->float_mv = clamp(info->constant_charge_voltage_max_uv / 1000,
				      3900, S2MU004_MAX_FLOAT_MV);
	if (info->constant_charge_current_max_ua > 0)
		chg->charge_max_ma = min(info->constant_charge_current_max_ua / 1000,
					 S2MU004_MAX_CHARGE_MA);
	if (info->charge_term_current_ua > 0)
		chg->term_ma = info->charge_term_current_ua / 1000;
	power_supply_put_battery_info(chg->psy, info);
}

static int s2mu004_chg_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct fwnode_handle *fwnode = dev_fwnode(dev->parent);
	struct i2c_client *client = to_i2c_client(dev->parent);
	struct power_supply_config psy_cfg = {};
	struct s2mu004_chg *chg;
	int ret;

	chg = devm_kzalloc(dev, sizeof(*chg), GFP_KERNEL);
	if (!chg)
		return -ENOMEM;

	chg->dev = dev;
	chg->muic = i2c_get_clientdata(client);
	chg->regmap = chg->muic->regmap;
	chg->zone = ZONE_NORMAL;
	chg->present = true;
	chg->status = POWER_SUPPLY_STATUS_UNKNOWN;
	chg->health = POWER_SUPPLY_HEALTH_UNKNOWN;
	chg->last = ktime_get_boottime();
	ret = devm_mutex_init(dev, &chg->lock);
	if (ret)
		return ret;
	platform_set_drvdata(pdev, chg);

	chg->temp_chan = devm_fwnode_iio_channel_get_by_name(dev, fwnode, "battery-temp");
	if (IS_ERR(chg->temp_chan)) {
		ret = PTR_ERR(chg->temp_chan);
		if (ret != -ENODEV && ret != -ENOENT)
			return dev_err_probe(dev, ret, "no battery thermistor\n");
		dev_warn(dev, "no battery thermistor described: %u mA at most\n",
			 S2MU004_USB_MA);
		chg->temp_chan = NULL;
	}

	psy_cfg.drv_data = chg;
	psy_cfg.fwnode = fwnode;
	psy_cfg.supplied_to = s2mu004_chg_supplied_to;
	psy_cfg.num_supplicants = ARRAY_SIZE(s2mu004_chg_supplied_to);
	chg->psy = devm_power_supply_register(dev, &s2mu004_chg_desc, &psy_cfg);
	if (IS_ERR(chg->psy))
		return dev_err_probe(dev, PTR_ERR(chg->psy),
				     "failed to register power supply\n");

	s2mu004_chg_battery_limits(chg);
	ret = s2mu004_chg_hw_init(chg);
	if (ret)
		return dev_err_probe(dev, ret, "cannot set up the charger\n");

	ret = devm_device_init_wakeup(dev);
	if (ret)
		return ret;

	INIT_DELAYED_WORK(&chg->work, s2mu004_chg_work);
	INIT_DEFERRABLE_WORK(&chg->idle_work, s2mu004_chg_idle_work);
	ret = devm_add_action_or_reset(dev, s2mu004_chg_stop_work, chg);
	if (ret)
		return ret;

	if (client->irq > 0) {
		ret = devm_request_threaded_irq(dev, client->irq, NULL, s2mu004_chg_irq,
						IRQF_ONESHOT, "s2mu004-charger", chg);
		if (ret)
			return dev_err_probe(dev, ret, "cannot request the interrupt\n");
		ret = devm_pm_set_wake_irq(dev, client->irq);
		if (ret)
			dev_warn(dev, "a cable will not wake the phone: %d\n", ret);
	} else {
		dev_warn(dev, "no interrupt: a cable is noticed within a minute\n");
	}

	mod_delayed_work(system_wq, &chg->work, 0);
	return 0;
}

/*
 * pm_stay_awake() only holds a suspend back for those who asked for that first
 * (/sys/power/wakeup_count), and systemd does not. A phone that slept on the
 * charger would stop charging after 80 s, when the watchdog bites: refuse. The
 * power comes from the wall then, and the screen can be off all the same.
 */
static int s2mu004_chg_suspend(struct device *dev)
{
	struct s2mu004_chg *chg = dev_get_drvdata(dev);

	if (READ_ONCE(chg->online)) {
		dev_info(dev, "charging, no sleep now\n");
		return -EBUSY;
	}
	cancel_delayed_work_sync(&chg->work);
	cancel_delayed_work_sync(&chg->idle_work);

	return 0;
}

static int s2mu004_chg_resume(struct device *dev)
{
	struct s2mu004_chg *chg = dev_get_drvdata(dev);

	mod_delayed_work(system_wq, &chg->work, 0);

	return 0;
}

static DEFINE_SIMPLE_DEV_PM_OPS(s2mu004_chg_pm_ops, s2mu004_chg_suspend,
				s2mu004_chg_resume);

static struct platform_driver s2mu004_chg_driver = {
	.driver = {
		.name = "s2mu004-charger",
		.pm = pm_sleep_ptr(&s2mu004_chg_pm_ops),
	},
	.probe = s2mu004_chg_probe,
};
module_platform_driver(s2mu004_chg_driver);

MODULE_AUTHOR("NotAndrej");
MODULE_DESCRIPTION("Samsung S2MU004 IF-PMIC charger");
MODULE_LICENSE("GPL");
