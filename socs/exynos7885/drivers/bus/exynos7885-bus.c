// SPDX-License-Identifier: GPL-2.0-only
/*
 * Memory bus of the Exynos 7885: as fast as its users need it, no faster
 *
 * The clock of the DRAM and its controller (the MIF domain) is set by the ACPM
 * firmware. Samsung derives a floor for it from the clock of each CPU cluster
 * and of the GPU, with tables in the device tree, and takes the highest one
 * (exynos-dm.c, "mif-perf" in exynos7885.dtsi, gpu_dvfs_table in
 * exynos7885-mali.dtsi). This driver does the same from the notifiers of
 * cpufreq and devfreq: nothing is polled, and an idle phone is left alone.
 *
 * Going up happens at once. Going down waits a moment, since every change stops
 * the memory for a few microseconds and the CPU governor changes its mind often.
 *
 * Other users ask with dev_pm_qos_add_request(DEV_PM_QOS_MIN_FREQUENCY, kHz) on
 * this device; the display and the modem find it over "samsung,mif-bus".
 *
 * The INT domain (the peripheral buses) follows the CPU by a table that only
 * exists in the ECT of the firmware. It stays where S-Boot put it, and goes to
 * Samsung's value for suspend while the phone sleeps.
 */

#include <linux/clk.h>
#include <linux/cpufreq.h>
#include <linux/devfreq.h>
#include <linux/devfreq-governor.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_opp.h>
#include <linux/units.h>
#include <linux/workqueue.h>

/* freq_info in devfreq_mif and devfreq_int of exynos7885.dtsi */
#define MIF_BOOT_HZ		1794000000UL
#define INT_AWAKE_HZ		533000000UL
#define INT_SUSPEND_HZ		107000000UL

#define MIF_MAX_FLOORS		20

static unsigned int down_delay_ms = 40;
module_param(down_delay_ms, uint, 0644);
MODULE_PARM_DESC(down_delay_ms, "How long less is asked for before the memory slows down");

struct floor {
	u32 user_khz;
	u32 mif_khz;
};

enum { USER_CPUCL0, USER_CPUCL1, USER_G3D, NUM_USERS };

static const char * const user_props[NUM_USERS] = {
	"samsung,cpucl0-floors", "samsung,cpucl1-floors", "samsung,g3d-floors",
};

struct exynos7885_bus {
	struct device *dev;
	struct devfreq *devfreq;
	struct devfreq_dev_profile profile;
	struct clk *mif;
	struct clk *intr;
	unsigned long rate;

	/* rising user clock; from the device tree */
	struct floor floors[NUM_USERS][MIF_MAX_FLOORS];
	unsigned int num_floors[NUM_USERS];
	u32 wanted[NUM_USERS];		/* kHz of MIF */

	struct devfreq *gpu;
	struct notifier_block cpufreq_nb;
	struct notifier_block gpu_nb;
	struct delayed_work work;
	bool stopped;
};

static unsigned long bus_demand(struct exynos7885_bus *bus)
{
	unsigned long khz = 0;
	unsigned int i;

	for (i = 0; i < NUM_USERS; i++)
		khz = max_t(unsigned long, khz, READ_ONCE(bus->wanted[i]));

	return khz * HZ_PER_KHZ;
}

static int bus_gov_get_target(struct devfreq *df, unsigned long *freq)
{
	struct exynos7885_bus *bus = dev_get_drvdata(df->dev.parent);

	/* devfreq applies the QoS limits and rounds up to a level */
	*freq = bus_demand(bus);

	return 0;
}

static int bus_gov_event(struct devfreq *df, unsigned int event, void *data)
{
	struct exynos7885_bus *bus = dev_get_drvdata(df->dev.parent);

	switch (event) {
	case DEVFREQ_GOV_START:
	case DEVFREQ_GOV_RESUME:
		WRITE_ONCE(bus->stopped, false);
		queue_delayed_work(system_highpri_wq, &bus->work, 0);
		break;
	case DEVFREQ_GOV_SUSPEND:
	case DEVFREQ_GOV_STOP:
		WRITE_ONCE(bus->stopped, true);
		cancel_delayed_work_sync(&bus->work);
		break;
	}

	return 0;
}

static struct devfreq_governor bus_governor = {
	.name = "exynos7885-bus",
	.flags = DEVFREQ_GOV_FLAG_IMMUTABLE,
	.get_target_freq = bus_gov_get_target,
	.event_handler = bus_gov_event,
};

static void bus_work(struct work_struct *work)
{
	struct exynos7885_bus *bus = container_of(to_delayed_work(work),
						  struct exynos7885_bus, work);
	struct devfreq *df = READ_ONCE(bus->devfreq);

	/* devm_devfreq_add_device() starts the governor before it returns */
	if (!df || READ_ONCE(bus->stopped))
		return;

	mutex_lock(&df->lock);
	update_devfreq(df);
	mutex_unlock(&df->lock);
}

static void bus_user_changed(struct exynos7885_bus *bus, unsigned int user,
			     unsigned long khz)
{
	const struct floor *f = bus->floors[user];
	unsigned int i, n = bus->num_floors[user];
	u32 mif = 0;

	for (i = 0; i < n; i++) {
		mif = f[i].mif_khz;
		if (f[i].user_khz >= khz)
			break;
	}
	if (bus->wanted[user] == mif)
		return;
	WRITE_ONCE(bus->wanted[user], mif);

	if (READ_ONCE(bus->stopped))
		return;
	if (bus_demand(bus) > READ_ONCE(bus->rate))
		mod_delayed_work(system_highpri_wq, &bus->work, 0);
	else
		/* a fall that is already waiting is not put off again */
		queue_delayed_work(system_highpri_wq, &bus->work,
				   msecs_to_jiffies(READ_ONCE(down_delay_ms)));
}

static int bus_cpufreq_notify(struct notifier_block *nb, unsigned long event,
			      void *data)
{
	struct exynos7885_bus *bus =
		container_of(nb, struct exynos7885_bus, cpufreq_nb);
	struct cpufreq_freqs *freqs = data;
	/* cpu0-5 are the A53s (CPUCL1), cpu6-7 the A73s (CPUCL0) */
	unsigned int user = cpumask_test_cpu(0, freqs->policy->related_cpus) ?
			    USER_CPUCL1 : USER_CPUCL0;

	/* up: the memory first; down: the CPU first */
	if ((event == CPUFREQ_PRECHANGE && freqs->new > freqs->old) ||
	    (event == CPUFREQ_POSTCHANGE && freqs->new <= freqs->old))
		bus_user_changed(bus, user, freqs->new);

	return NOTIFY_OK;
}

static int bus_gpu_notify(struct notifier_block *nb, unsigned long event,
			  void *data)
{
	struct exynos7885_bus *bus =
		container_of(nb, struct exynos7885_bus, gpu_nb);
	struct devfreq_freqs *freqs = data;

	if ((event == DEVFREQ_PRECHANGE && freqs->new > freqs->old) ||
	    (event == DEVFREQ_POSTCHANGE && freqs->new <= freqs->old))
		bus_user_changed(bus, USER_G3D, freqs->new / HZ_PER_KHZ);

	return NOTIFY_OK;
}

static int bus_target(struct device *dev, unsigned long *freq, u32 flags)
{
	struct exynos7885_bus *bus = dev_get_drvdata(dev);
	struct dev_pm_opp *opp;
	int ret;

	opp = devfreq_recommended_opp(dev, freq, flags);
	if (IS_ERR(opp))
		return PTR_ERR(opp);
	dev_pm_opp_put(opp);

	if (*freq == bus->rate)
		return 0;

	ret = clk_set_rate(bus->mif, *freq);
	if (!ret)
		WRITE_ONCE(bus->rate, *freq);
	return ret;
}

static int bus_get_cur_freq(struct device *dev, unsigned long *freq)
{
	struct exynos7885_bus *bus = dev_get_drvdata(dev);

	*freq = bus->rate;
	return 0;
}

static int bus_read_floors(struct exynos7885_bus *bus, unsigned int user)
{
	struct device_node *np = bus->dev->of_node;
	int n = of_property_count_u32_elems(np, user_props[user]);

	if (n <= 0 || n % 2 || n / 2 > MIF_MAX_FLOORS)
		return dev_err_probe(bus->dev, -EINVAL, "bad %s\n",
				     user_props[user]);
	bus->num_floors[user] = n / 2;

	return of_property_read_u32_array(np, user_props[user],
					  (u32 *)bus->floors[user], n);
}

static void bus_unregister_cpufreq(void *data)
{
	struct exynos7885_bus *bus = data;

	cpufreq_unregister_notifier(&bus->cpufreq_nb, CPUFREQ_TRANSITION_NOTIFIER);
}

static int bus_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *gpu_np;
	struct exynos7885_bus *bus;
	struct devfreq *df;
	unsigned int i;
	int ret;

	bus = devm_kzalloc(dev, sizeof(*bus), GFP_KERNEL);
	if (!bus)
		return -ENOMEM;
	bus->dev = dev;
	bus->rate = MIF_BOOT_HZ;
	INIT_DELAYED_WORK(&bus->work, bus_work);
	platform_set_drvdata(pdev, bus);

	/* deferred until the ACPM has its firmware from the root file system */
	bus->mif = devm_clk_get(dev, "mif");
	if (IS_ERR(bus->mif))
		return dev_err_probe(dev, PTR_ERR(bus->mif), "no MIF clock\n");
	bus->intr = devm_clk_get(dev, "int");
	if (IS_ERR(bus->intr))
		return dev_err_probe(dev, PTR_ERR(bus->intr), "no INT clock\n");

	gpu_np = of_parse_phandle(dev->of_node, "samsung,gpu", 0);
	if (!gpu_np)
		return dev_err_probe(dev, -EINVAL, "no GPU\n");
	bus->gpu = devfreq_get_devfreq_by_node(gpu_np);
	of_node_put(gpu_np);
	if (IS_ERR(bus->gpu))
		return dev_err_probe(dev, -EPROBE_DEFER, "waiting for the GPU\n");

	for (i = 0; i < NUM_USERS; i++) {
		ret = bus_read_floors(bus, i);
		if (ret)
			return ret;
	}

	ret = devm_pm_opp_of_add_table(dev);
	if (ret)
		return dev_err_probe(dev, ret, "no levels\n");

	/* where everybody is now; the notifiers take it from there */
	bus_user_changed(bus, USER_CPUCL1, cpufreq_quick_get(0));
	bus_user_changed(bus, USER_CPUCL0, cpufreq_quick_get(6));
	bus_user_changed(bus, USER_G3D, bus->gpu->previous_freq / HZ_PER_KHZ);
	cancel_delayed_work_sync(&bus->work);

	bus->profile.initial_freq = bus->rate;
	bus->profile.target = bus_target;
	bus->profile.get_cur_freq = bus_get_cur_freq;

	df = devm_devfreq_add_device(dev, &bus->profile, bus_governor.name, NULL);
	if (IS_ERR(df))
		return dev_err_probe(dev, PTR_ERR(df), "no devfreq\n");
	WRITE_ONCE(bus->devfreq, df);

	bus->cpufreq_nb.notifier_call = bus_cpufreq_notify;
	ret = cpufreq_register_notifier(&bus->cpufreq_nb,
					CPUFREQ_TRANSITION_NOTIFIER);
	if (ret)
		return ret;
	ret = devm_add_action_or_reset(dev, bus_unregister_cpufreq, bus);
	if (ret)
		return ret;

	bus->gpu_nb.notifier_call = bus_gpu_notify;
	ret = devm_devfreq_register_notifier(dev, bus->gpu, &bus->gpu_nb,
					     DEVFREQ_TRANSITION_NOTIFIER);
	if (ret)
		return ret;

	/* a change in between was missed at worst until the next one */
	queue_delayed_work(system_highpri_wq, &bus->work, 0);

	return 0;
}

/* MIF goes to its "opp-suspend" level with all other devfreq devices */
static int bus_suspend_noirq(struct device *dev)
{
	struct exynos7885_bus *bus = dev_get_drvdata(dev);
	int ret = clk_set_rate(bus->intr, INT_SUSPEND_HZ);

	if (ret)
		dev_warn(dev, "INT stays up: %d\n", ret);
	return 0;
}

static int bus_resume_noirq(struct device *dev)
{
	struct exynos7885_bus *bus = dev_get_drvdata(dev);
	int ret = clk_set_rate(bus->intr, INT_AWAKE_HZ);

	if (ret)
		dev_err(dev, "INT stays down: %d\n", ret);
	return 0;
}

static DEFINE_NOIRQ_DEV_PM_OPS(bus_pm_ops, bus_suspend_noirq, bus_resume_noirq);

static const struct of_device_id bus_of_match[] = {
	{ .compatible = "samsung,exynos7885-mif" },
	{ }
};

static struct platform_driver bus_driver = {
	.driver = {
		.name = "exynos7885-bus",
		.of_match_table = bus_of_match,
		.pm = pm_sleep_ptr(&bus_pm_ops),
		.suppress_bind_attrs = true,
	},
	.probe = bus_probe,
};

static int __init bus_init(void)
{
	int ret = devfreq_add_governor(&bus_governor);

	return ret ?: platform_driver_register(&bus_driver);
}
/* after devfreq_init(), a subsys_initcall */
device_initcall(bus_init);

MODULE_DESCRIPTION("Exynos 7885 memory bus scaling");
MODULE_LICENSE("GPL");
