// SPDX-License-Identifier: GPL-2.0-only
/*
 * Real voltages for the energy model of the Exynos 7885's CPUs
 *
 * The scheduler places tasks by energy: capacitance x frequency x voltage
 * squared. The voltage is set by the ACPM firmware, by the speed bin of the
 * chip, and the device tree can only guess at it. The firmware leaves its table
 * in SRAM, though: once a CPU policy exists, and before cpufreq registers the
 * energy model for it, write those voltages into the policy's OPPs. Without a
 * table the estimates of the device tree stay.
 */

#include <linux/cpu.h>
#include <linux/cpufreq.h>
#include <linux/firmware/samsung/exynos-acpm-protocol.h>
#include <linux/init.h>
#include <linux/of.h>
#include <linux/pm_opp.h>
#include <linux/units.h>

/* ACPM's domains: CPUCL0 is the A73 pair, CPUCL1 all six A53s */
#define FV_CPUCL0	2
#define FV_CPUCL1	3

static int cpu_volt_notify(struct notifier_block *nb, unsigned long event,
			   void *data)
{
	struct cpufreq_policy *policy = data;
	struct cpufreq_frequency_table *pos;
	struct device *cpu_dev;
	unsigned int domain, set = 0, missing = 0;

	if (event != CPUFREQ_CREATE_POLICY || !policy->freq_table)
		return NOTIFY_DONE;

	cpu_dev = get_cpu_device(policy->cpu);
	if (!cpu_dev)
		return NOTIFY_DONE;
	domain = cpumask_test_cpu(0, policy->related_cpus) ? FV_CPUCL1 : FV_CPUCL0;

	cpufreq_for_each_valid_entry(pos, policy->freq_table) {
		unsigned long uv = acpm_fv_get_uv(domain, pos->frequency);

		if (uv && !dev_pm_opp_adjust_voltage(cpu_dev,
						     pos->frequency * HZ_PER_KHZ,
						     uv, uv, uv))
			set++;
		else
			missing++;
	}
	dev_info(cpu_dev, "energy model: %u voltages from the firmware, %u estimated\n",
		 set, missing);

	return NOTIFY_OK;
}

static struct notifier_block cpu_volt_nb = {
	.notifier_call = cpu_volt_notify,
};

static int __init cpu_volt_init(void)
{
	if (!of_machine_is_compatible("samsung,exynos7885"))
		return 0;
	return cpufreq_register_notifier(&cpu_volt_nb, CPUFREQ_POLICY_NOTIFIER);
}
subsys_initcall(cpu_volt_init);
