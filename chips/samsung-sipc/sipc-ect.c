// SPDX-License-Identifier: GPL-2.0-only
/*
 * The clock levels the modem may ask for, by number. It gets them in a table
 * (write_clk_table_to_shmem() in Samsung's link_device_shmem.c) made from the
 * "Exynos characteristic table" (ECT) S-Boot leaves in memory. The format is
 * that of Samsung's ect_parser.c; every offset in it is checked here.
 */
#include <linux/errno.h>
#include <linux/export.h>
#include <linux/kernel.h>
#include <linux/string.h>
#include <linux/unaligned.h>

#include "samsung-sipc.h"

struct ect {
	const u8 *base;
	size_t size;
	size_t pos;
	bool bad;
};

static u32 ect_u32(struct ect *e)
{
	u32 v;

	if (e->bad || e->size < 4 || e->pos > e->size - 4) {
		e->bad = true;
		return 0;
	}
	v = get_unaligned_le32(e->base + e->pos);
	e->pos += 4;
	return v;
}

/* A string: its length, the bytes with a final 0, padding to 4 bytes */
static const char *ect_string(struct ect *e, u32 *len)
{
	const char *s;

	*len = ect_u32(e);
	if (e->bad || *len >= e->size - e->pos) {
		e->bad = true;
		return NULL;
	}
	s = e->base + e->pos;
	e->pos += ALIGN(*len + 1, 4);
	return s;
}

/* Go to the entry called @name of a list of @n names with offsets */
static int ect_find(struct ect *e, u32 n, const char *name, size_t from)
{
	while (n--) {
		u32 len, offset;
		const char *s = ect_string(e, &len);

		offset = ect_u32(e);
		if (e->bad)
			return -EINVAL;
		if (len == strlen(name) && !memcmp(s, name, len)) {
			if (offset >= e->size - from)
				return -EINVAL;
			e->pos = from + offset;
			return 0;
		}
	}
	return -ENOENT;
}

/* The levels of one domain, lowest first. Returns how many. */
static int ect_levels(struct ect e, u32 version, u32 domains, size_t block,
		      const char *name, __le32 *out, u32 max)
{
	u32 mode = 1, clocks, levels, i;
	int ret;

	ret = ect_find(&e, domains, name, block);
	if (ret)
		return ret;
	ect_u32(&e);				/* highest, lowest frequency */
	ect_u32(&e);
	if (version >= 2) {			/* levels at boot and resume */
		ect_u32(&e);
		ect_u32(&e);
	}
	if (version >= 3)
		mode = ect_u32(&e);
	clocks = ect_u32(&e);
	levels = ect_u32(&e);
	if (e.bad || levels > max || clocks > e.size)
		return -EINVAL;
	for (i = 0; i < clocks && !e.bad; i++) {
		u32 len;

		if (mode == 2)
			ect_u32(&e);
		else
			ect_string(&e, &len);
	}
	/* {level, enabled}, highest first */
	for (i = 0; i < levels; i++) {
		put_unaligned_le32(ect_u32(&e), &out[levels - 1 - i]);
		ect_u32(&e);
	}
	return e.bad ? -EINVAL : levels;
}

int sipc_clk_table(const void *ect, size_t ect_size, void *out, size_t out_size)
{
	static const struct {
		char tag[4];
		const char *name;
	} domain[] = {
		{ "CL0", "dvfs_cpucl0" },
		{ "CL1", "dvfs_cpucl1" },
		{ "MIF", "dvfs_mif" },
		{ "INT", "dvfs_int" },
	};
	const size_t head = 8 + ARRAY_SIZE(domain) * 8;
	struct ect e = { .base = ect, .size = ect_size };
	u32 blocks, version, domains, i;
	size_t block, used = head;
	int ret;

	if (out_size < head)
		return -ENOSPC;
	memset(out, 0, out_size);

	if (ect_size < 16 || memcmp(ect, "PARA", 4))
		return -EINVAL;
	e.pos = 12;				/* sign, version, size */
	blocks = ect_u32(&e);
	ret = ect_find(&e, blocks, "DVFS", 0);
	if (ret)
		return ret;
	block = e.pos;
	version = ect_u32(&e);
	ect_u32(&e);
	domains = ect_u32(&e);

	for (i = 0; i < ARRAY_SIZE(domain); i++) {
		ret = ect_levels(e, version, domains, block, domain[i].name,
				 out + used, (out_size - used) / 4);
		if (ret < 0) {
			/* a table with a hole would mislead the modem */
			memset(out, 0, out_size);
			return ret;
		}
		memcpy(out + 8 + i * 8, domain[i].tag, 4);
		put_unaligned_le32(ret, out + 8 + i * 8 + 4);
		used += ret * 4;
	}
	memcpy(out, "CT0", 4);
	put_unaligned_le32(ARRAY_SIZE(domain), out + 4);
	return used;
}
EXPORT_SYMBOL_GPL(sipc_clk_table);
