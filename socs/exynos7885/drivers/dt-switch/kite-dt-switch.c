// SPDX-License-Identifier: GPL-2.0-only
/*
 * Enable device tree nodes on a running system
 *
 * Copyright (C) 2026 The KiteOS project
 *
 * Hardware that has never run on this kernel may stop the whole phone, for
 * example by a register read in a block without power. Such nodes carry
 *
 *	status = "disabled";
 *	kite,switch = "name";
 *
 * and "modprobe kite-dt-switch set=name" enables them in the order of the
 * device tree. Nothing on the storage changes: a restart undoes it. Once the
 * hardware has proven itself, the node becomes "okay" and loses the property.
 *
 * There is no way back without a restart: the module stays loaded.
 */

#include <linux/module.h>
#include <linux/of.h>

static char *set[4];
static int sets;
module_param_array(set, charp, &sets, 0444);
MODULE_PARM_DESC(set, "The sets of nodes to enable (kite,switch in the device tree), separated by commas");

static struct of_changeset changes;

static bool __init kite_dt_switch_wanted(struct device_node *np)
{
	int i;

	for (i = 0; i < sets; i++)
		if (of_property_match_string(np, "kite,switch", set[i]) >= 0)
			return !of_device_is_available(np);
	return false;
}

static int __init kite_dt_switch_init(void)
{
	struct device_node *np;
	int count = 0, ret = 0;

	if (!sets) {
		pr_err("kite-dt-switch: which one? Give set=name\n");
		return -EINVAL;
	}

	of_changeset_init(&changes);
	for_each_node_with_property(np, "kite,switch") {
		if (!kite_dt_switch_wanted(np))
			continue;
		ret = of_changeset_update_prop_string(&changes, np, "status", "okay");
		if (ret) {
			of_node_put(np);
			goto destroy;
		}
		pr_info("kite-dt-switch: %pOF\n", np);
		count++;
	}
	if (!count) {
		pr_err("kite-dt-switch: nothing to enable\n");
		ret = -ENODEV;
		goto destroy;
	}

	/* The devices appear, and their drivers probe, in here */
	ret = of_changeset_apply(&changes);
	if (ret)
		goto destroy;
	return 0;

destroy:
	of_changeset_destroy(&changes);
	return ret;
}
module_init(kite_dt_switch_init);
/* No module_exit(): the live tree points into our changeset */

MODULE_DESCRIPTION("Enable device tree nodes on a running system");
MODULE_LICENSE("GPL");
