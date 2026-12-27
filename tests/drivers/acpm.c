/*
 * What the power firmware leaves in its SRAM (drivers/firmware/samsung/exynos-acpm.c, patch 0513): honest tables, tables with a
 * channel or a plugin that is not what this driver expects, and no table at all. The SRAM is as large as the phone's, the
 * address sanitiser says when somebody looks beside it, readl() and writel() when they are asked for less than a whole word.
 */
#include "as-program.h"
#include <unistd.h>

#define IS_ENABLED(x) 1
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define __counted_by_ptr(x)
#define GENMASK(h, l) (((~0U) << (l)) & (~0U >> (31 - (h))))
#define FIELD_GET(m, v) (((v) & (m)) >> __builtin_ctz(m))
#define FIELD_PREP(m, v) (((u32)(v) << __builtin_ctz(m)) & (m))
#define DECLARE_BITMAP(n, b) unsigned long n[((b) + 63) / 64]
#define DIV_ROUND_UP_ULL(a, b) (((a) + (b) - 1) / (b))
#define USEC_PER_MSEC 1000
#define SZ_8K 8192
#define EPROBE_DEFER 517
#define WARN_ON_ONCE(x) (x)
#define ERR_PTR(e) ((void *)(long)(e))
#define IS_ERR_OR_NULL(p) (!(p) || IS_ERR(p))
#define DL_FLAG_AUTOREMOVE_SUPPLIER 0
#define PLATFORM_DEVID_NONE -1
#define module_platform_driver(d)
typedef size_t resource_size_t;
typedef unsigned int __le32;
#define le32_to_cpu(x) (x)
#define mutex_init(m) ((m)->held = 0)
struct mutex { int held; };
static void lock(struct mutex *m) { check(!m->held); m->held = 1; }
static void let_go(struct mutex **m) { (*m)->held = 0; }
#define guard(kind) guard_##kind
#define guard_mutex(m) struct mutex *_held __attribute__((cleanup(let_go), unused)) = (lock(m), (m))
#define scoped_guard(kind, m) for (struct mutex *_held __attribute__((cleanup(let_go))) = (lock(m), (m)), *_once = _held; _once; _once = NULL)

struct module;
struct device_driver { const char *name; const void *of_match_table; struct module *owner; };
struct device { void *of_node; struct device_driver *driver; };
struct platform_device { struct device dev; void *data; };
struct platform_driver { int (*probe)(struct platform_device *p); struct device_driver driver; };
struct of_device_id { const char *compatible; const void *data; };
struct device_node { int unused; };
struct device_link;
struct resource { size_t start; };
struct firmware { size_t size; const u8 *data; };

static struct platform_device a_device;

/* -- the SRAM */
#define SRAM 0x1b000				/* apm_sram in exynos7885.dtsi */
#define INIT 0x4b80
static u8 *sram;
static u32 readl(const void *p)
{
	check((uintptr_t)p % 4 == 0);
	return *(const volatile u32 *)p;
}
static void writel(u32 v, void *p)
{
	check((uintptr_t)p % 4 == 0);
	*(volatile u32 *)p = v;
}
static void __ioread32_copy(void *to, const void *from, size_t n)
{
	for (size_t i = 0; i < n; i++)
		((u32 *)to)[i] = readl((const u32 *)from + i);
}
static void __iowrite32_copy(void *to, const void *from, size_t n)
{
	for (size_t i = 0; i < n; i++)
		writel(((const u32 *)from)[i], (u32 *)to + i);
}
#define readl_poll_timeout(a, v, cond, s, t) ({ (v) = readl(a); (cond) ? 0 : -ETIMEDOUT; })
static u32 get_unaligned_le32(const void *p) { u32 v; memcpy(&v, p, 4); return v; }
static void put_unaligned_le32(u32 v, void *p) { memcpy(p, &v, 4); }

/* -- what is said, and time */
static char said[8192];
#define say(...) snprintf(said + strlen(said), sizeof(said) - strlen(said), __VA_ARGS__)
#define dev_err(d, ...) say(__VA_ARGS__)
#define dev_warn(d, ...) say(__VA_ARGS__)
#define dev_info(d, ...) say(__VA_ARGS__)
#define dev_vdbg(d, ...) do { } while (0)
#define dev_err_ratelimited(d, ...) say(__VA_ARGS__)
#define dev_err_probe(d, e, ...) (say(__VA_ARGS__), (e))
#define dev_name(d) "acpm"
typedef long ktime_t;
static long now;
#define ktime_get() (now)
#define ktime_add_us(t, us) ((t) + (us))
#define ktime_before(a, b) ((a) < (b))
#define udelay(n) (now += (n))
#define smp_store_release(p, v) (*(p) = (v))
#define smp_load_acquire(p) (*(p))

static size_t find_next_zero_bit(const unsigned long *b, size_t n, size_t i)
{
	while (i < n && (b[i / 64] >> (i % 64) & 1))
		i++;
	return i < n ? i : n;
}
#define find_first_zero_bit(b, n) find_next_zero_bit(b, n, 0)
static bool test_and_set_bit_lock(size_t i, unsigned long *b)
{
	bool was = b[i / 64] >> (i % 64) & 1;

	b[i / 64] |= 1UL << (i % 64);
	return was;
}
#define clear_bit_unlock(i, b) ((b)[(i) / 64] &= ~(1UL << ((i) % 64)))

/* -- the mailbox: sixteen, as the phone's; a bell for a channel is a message for the made-up firmware */
struct mbox_client { struct device *dev; };
struct mbox_chan { struct mbox_client *cl; };
struct exynos_mbox_msg { unsigned int chan_id; unsigned int chan_type; };
#define EXYNOS_MBOX_CHAN_TYPE_DOORBELL 0
static struct mbox_chan boxes[16];
static int no_mailbox;			/* what a request says instead */
static struct mbox_chan *mbox_request_channel(struct mbox_client *cl, int index)
{
	if (no_mailbox)
		return ERR_PTR(no_mailbox);
	for (int i = 0; i < 16; i++)
		if (!boxes[i].cl) {
			boxes[i].cl = cl;
			return &boxes[i];
		}
	return ERR_PTR(-EINVAL);
}
static void mbox_free_channel(struct mbox_chan *c) { check(c->cl); c->cl = NULL; }
#define mbox_client_txdone(c, r) do { } while (0)
static int mbox_send_message(struct mbox_chan *c, void *data);

/* -- devices */
#define devm_kzalloc(d, n, f) calloc(1, n)
#define devm_kcalloc(d, n, s, f) calloc(n, s)
#define devm_ioremap(d, start, n) ((void *)sram)
#define resource_size(r) ((resource_size_t)SRAM)
#define of_parse_phandle(n, w, i) ((struct device_node *)&a_device)
#define of_address_to_resource(n, i, r) ((r)->start = 0, 0)
#define of_node_put(n) ((void)(n))
static const void *match;
#define of_device_get_match_data(d) match
static void (*at_end[8])(void *), *at_end_of[8];
static int ends;
static int devm_add_action_or_reset(struct device *d, void (*f)(void *), void *p)
{
	at_end[ends] = f;
	at_end_of[ends++] = p;
	return 0;
}
#define platform_set_drvdata(p, d) ((p)->data = (d))
#define platform_get_drvdata(p) ((p)->data)
static int clocks;
#define platform_device_register_data(d, n, i, p, s) (clocks++, &a_device)
#define platform_device_unregister(p) (clocks--)
#define devm_of_platform_populate(d) 0
#define of_find_device_by_node(n) (&a_device)
#define platform_device_put(p) do { } while (0)
#define put_device(p) do { } while (0)
#define try_module_get(m) 1
#define module_put(m) do { } while (0)
#define device_link_add(a, b, c) ((struct device_link *)&a_device)
#define devres_alloc(f, n, g) (check((f) != NULL), calloc(1, n))
#define devres_add(d, p) do { } while (0)
#define devres_free(p) free(p)
static const u8 image[10] = { 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 };
static char asked_for[128];
static int firmware_request_nowarn(const struct firmware **fw, const char *name, struct device *d)
{
	static const struct firmware found = { sizeof(image), image };

	strcpy(asked_for, name);
	*fw = &found;
	return strcmp(name, "exynos7885_acpm_fvp.fw") ? -ENOENT : 0;
}
#define release_firmware(f) do { } while (0)

#define EXPORT_SYMBOL_GPL(x) struct device
#define HZ_PER_KHZ 1000UL
#define ktime_to_ms(t) ((t) / 1000)
typedef int8_t s8;
#ifndef __packed
#define __packed __attribute__((packed))
#endif
#include "exynos-acpm.c"
#include "exynos-acpm-dvfs.c"
#include "exynos-acpm-pmic.c"
#include "exynos-acpm-tmu.c"

/* -- the firmware */
#define CHANS 6
#define DEAF 99
static struct acpm_shmem *head;
static struct acpm_chan_shmem *table;
static u32 *plugin;
static int answers[64], attached;
static struct platform_device pdev;

static int mbox_send_message(struct mbox_chan *c, void *data)
{
	struct exynos_mbox_msg *m = data;
	struct acpm_chan_shmem *t = &table[m->chan_id];
	u32 *rear = (u32 *)(sram + t->rx_rear), *front = (u32 *)(sram + t->tx_front), *msg;

	check(m->chan_id < CHANS);
	answers[m->chan_id]++;
	if (attached == DEAF)
		return 0;
	msg = (u32 *)(sram + t->rx_base + *rear * t->mlen);
	if (msg[0] & ACPM_PROTOCOL_DP_ATTACH)
		attached++;
	memcpy(sram + t->tx_base + *front * t->mlen, msg, t->mlen);
	*rear = (*rear + 1) % t->qlen;
	*front = (*front + 1) % t->qlen;
	return 0;
}

static void fresh(void)
{
	free(sram);
	sram = calloc(1, SRAM);
	memset(boxes, 0, sizeof(boxes));
	memset(answers, 0, sizeof(answers));
	said[0] = asked_for[0] = 0;
	ends = clocks = attached = no_mailbox = 0;
	pdev.data = NULL;
	match = &acpm_exynos7885;
	head = (void *)(sram + INIT);
	head->reserved[0] = 0x5000;			/* plugins */
	head->reserved[1] = 1;
	head->chans = 0x5100;
	head->num_chans = CHANS;
	table = (void *)(sram + head->chans);
	for (int i = 0; i < CHANS; i++) {
		u32 at = 0x6000 + i * 0x400;

		table[i] = (struct acpm_chan_shmem) { .id = i, .rx_rear = at, .rx_front = at + 4, .rx_base = at + 0x20,
			.tx_rear = at + 8, .tx_front = at + 12, .tx_base = at + 0x200, .qlen = 8, .mlen = 16, .poll_completion = 1 };
	}
	plugin = (u32 *)(sram + 0x5000);
	plugin[ACPM_PLUGIN_ID / 4] = ACPM_PLUGIN_FVP;
	plugin[ACPM_PLUGIN_BASE / 4] = 0x10000 | 1;
	plugin[ACPM_PLUGIN_SIZE / 4] = 0x2000;
	plugin[ACPM_PLUGIN_STAY_ATTACHED / 4] = 1;
	plugin[ACPM_PLUGIN_FW_NAME / 4] = 0x4001;	/* any byte: it is a text */
	strcpy((char *)sram + 0x4001, "exynos7885_acpm_fvp.fw");
}

static int start(void) { return acpm_probe(&pdev); }
static void end(void)
{
	while (ends)
		ends--, at_end[ends](at_end_of[ends]);
	for (int i = 0; i < 16; i++)
		check(!boxes[i].cl);
}
static struct acpm_handle *handle(void) { return &((struct acpm_info *)pdev.data)->handle; }
static int ask(unsigned int chan)
{
	u32 cmd[4] = { 0x40, 1, 2, 3 };
	struct acpm_xfer xfer;
	int ret;

	acpm_set_xfer(&xfer, cmd, 4, chan, true);
	ret = acpm_do_xfer(handle(), &xfer);
	if (!ret)
		check(cmd[1] == 1 && cmd[2] == 2 && cmd[3] == 3);
	return ret;
}
#define dvfs(chan) handle()->ops->dvfs.usable(handle(), chan)

/* all others work, this one is never touched and answers -ENODEV */
static void without(unsigned int left_out)
{
	char words[64];

	check(start() == 0);
	snprintf(words, sizeof(words), "channel %u left out", left_out);
	check(strstr(said, words));
	check(strstr(strstr(said, words) + 1, "channel") == NULL || left_out == 4);
	for (unsigned int i = 0; i < CHANS; i++)
		for (int n = 0; n < 20; n++)		/* more than once around */
			check(ask(i) == (i == left_out ? -ENODEV : 0));
	check(!answers[left_out]);
	check(clocks == 1);
	check(dvfs(1) == (left_out != 1 && left_out != 4));
	end();
}

int main(void)
{
	alarm(60);
	check(sizeof(struct acpm_chan_shmem) == 18 * 4);

	/* honest */
	fresh();
	check(start() == 0);
	check(!strcmp(asked_for, "exynos7885_acpm_fvp.fw"));
	check(attached == 1 && !memcmp(sram + 0x10000, image, sizeof(image)) && clocks == 1 && dvfs(1) && !strstr(said, "left out"));
	for (int n = 0; n < 200; n++)
		check(ask(n % CHANS) == 0);
	check(ask(CHANS) == -EINVAL);
	end();

	/* one that is of another type, unused, or nonsense: each field, each channel */
	for (unsigned int i = 0; i < CHANS; i++) {
		static const size_t fields[] = { offsetof(struct acpm_chan_shmem, rx_rear), offsetof(struct acpm_chan_shmem, rx_front),
			offsetof(struct acpm_chan_shmem, rx_base), offsetof(struct acpm_chan_shmem, tx_rear),
			offsetof(struct acpm_chan_shmem, tx_front), offsetof(struct acpm_chan_shmem, tx_base),
			offsetof(struct acpm_chan_shmem, mlen), offsetof(struct acpm_chan_shmem, qlen) };
		static const u32 values[] = { 0xffffffff, 0x20520000, SRAM + 4, 0x4002 };

		for (size_t f = 0; f < ARRAY_SIZE(fields); f++)
			for (size_t v = 0; v < ARRAY_SIZE(values); v++) {
				if (f == 7 && values[v] == 0x4002)	/* a length may be any number: here one too long */
					continue;
				fresh();
				*(u32 *)((u8 *)&table[i] + fields[f]) = values[v];
				without(i);
			}
		fresh();
		table[i].qlen = 0;
		without(i);
		fresh();
		memset(&table[i], 0xff, sizeof(table[i]));
		without(i);
	}

	/* nothing at all to use, or no table */
	fresh();
	for (int i = 0; i < CHANS; i++)
		table[i].rx_base = SRAM;
	check(start() == -ENODEV && strstr(said, "none of 6"));
	end();
	fresh();
	head->chans = SRAM - 8;
	check(start() == -ENODEV && strstr(said, "no table"));
	end();
	fresh();
	head->num_chans = 0x12345678;
	check(start() == -ENODEV);
	end();
	fresh();
	memset(sram, 0xff, SRAM);
	check(start() == -ENODEV);
	end();

	/* no mailbox yet: later; none for one of them: without it */
	fresh();
	no_mailbox = -EPROBE_DEFER;
	check(start() == -EPROBE_DEFER);
	end();
	fresh();
	for (int i = 0; i < 11; i++)
		boxes[i].cl = (void *)&pdev;
	check(start() == 0 && strstr(said, "channel 5 left out: no mailbox") && ask(5) == -ENODEV && ask(1) == 0);
	for (int i = 0; i < 11; i++)
		boxes[i].cl = NULL;
	end();

	/* the plugin: a name that ends with the SRAM, one that does not end, none, a place outside, no answer */
	fresh();
	strcpy((char *)sram + SRAM - 23, "exynos7885_acpm_fvp.fw");
	plugin[ACPM_PLUGIN_FW_NAME / 4] = SRAM - 23;
	check(start() == 0 && attached == 1 && dvfs(1));
	end();
	fresh();
	memset(sram + SRAM - 23, 'x', 23);
	plugin[ACPM_PLUGIN_FW_NAME / 4] = SRAM - 23;
	check(start() == 0 && !attached && !dvfs(1) && clocks == 1 && strstr(said, "plugin 0 left out"));
	end();
	fresh();
	plugin[ACPM_PLUGIN_FW_NAME / 4] = 0xfffffff0;
	check(start() == 0 && !dvfs(1) && clocks == 1);
	end();
	fresh();
	plugin[ACPM_PLUGIN_BASE / 4] = SRAM - 0x1000;
	check(start() == 0 && !dvfs(1) && clocks == 1 && ask(1) == 0);
	end();
	fresh();
	attached = DEAF;
	check(start() == 0 && !dvfs(1) && clocks == 1 && strstr(said, "attach failed"));
	end();
	fresh();
	head->reserved[0] = 0xfffffff0;
	head->reserved[1] = 0xffffffff;
	check(start() == 0 && clocks == 1);
	end();

	/* positions that run off while in use */
	fresh();
	check(start() == 0);
	*(u32 *)(sram + table[2].rx_front) = 8;
	check(ask(2) == -EIO);
	attached = DEAF;				/* or it would put them right itself */
	*(u32 *)(sram + table[3].tx_front) = 0x10000000;
	check(ask(3) == -EIO);
	*(u32 *)(sram + table[5].tx_rear) = 0xffffffff;
	check(ask(5) == -EIO);
	attached = 0;
	check(ask(0) == 0 && ask(1) == 0);
	end();

	puts("acpm: every channel alone left out, the others go on");
	return 0;
}
