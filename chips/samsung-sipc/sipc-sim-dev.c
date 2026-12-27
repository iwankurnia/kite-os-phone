// SPDX-License-Identifier: GPL-2.0-only
/*
 * The modem in software as a device, for the whole chain in user-mode Linux:
 * this driver, kite-modemd and ModemManager. It registers with a made-up
 * network, answers a ping over its packet channel, takes and sends texts, and
 * does on request what modems do at the worst moment:
 *
 *   echo crash > /sys/module/samsung_sipc/parameters/sim	(or sms, call, second, end)
 *
 * What a network and a SIM card can refuse is said the same way:
 *
 *   locked		the card asks for its PIN (1234; after three wrong ones for the
 *			PUK 12345678) from now on, as after a start
 *   gone, denied, abroad, home	no network, one that does not let us in, roaming, all well
 *   weak, strong	the signal
 *   apn-none		no access point is right; any other time only "test.apn" is
 */
#include <linux/icmp.h>
#include <linux/if_arp.h>
#include <linux/ip.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/sizes.h>
#include <linux/slab.h>
#include <linux/unaligned.h>
#include <net/checksum.h>

#include "sipc-sim.h"

/* As in the driver for the Exynos 7885 */
static const struct sipc_link_cfg dev_links[] = {
	{ NULL,		 35, false,  16, 2048,   16, 2048 },
	{ "umts_ipc0",	235, false,  16, 4096,   32, 4096 },
	{ "umts_ipc1",	236, false,  16, 4096,   32, 4096 },
	{ "umts_rfs0",	245, false,  16, 2048,  512, 2048 },
	{ NULL,		  1, false,  32, 2048,   64, 2048 },
	{ "umts_router", 25, false,  16, 2048,   16, 2048 },
	{ NULL,		 28, false,  16, 2048,  128, 2048 },
	{ NULL,		 10, true,  256, 2048,  256, 2048 },
	{ NULL,		 11, true,  512, 2048, 1024, 2048 },
};
#define L_IPC	1
#define L_RFS	3
#define L_DATA	8

static const struct sipc_config dev_cfg = {
	.links = dev_links,
	.num_links = ARRAY_SIZE(dev_links),
	.num_pdn = 2,
};

#define NV_AT		SZ_1M		/* where the test's image puts it */
#define NV_LEN		5000
#define NV_OFFSET	0x80000

enum {
	DO_CRASH, DO_SMS, DO_CALL, DO_END, DO_SECOND, DO_LOCKED, DO_GONE, DO_DENIED, DO_ABROAD, DO_HOME,
	DO_WEAK, DO_STRONG, DO_APN_NONE,
};

static struct sim dev_sim;
static unsigned long dev_do;
static u8 dev_mseq, dev_buf[4096];
static bool dev_radio;
static u8 *dev_nv;
static size_t dev_nv_got;
/* its calls, by their number: 0 none, 1 active, 2 held, 3 dialling, 5 rings, 6 waits */
#define MT		0x80
static u8 dev_call[2], dev_call_id[2];
/* its SIM card, and what the network thinks of it (as in NET_REGIST: 2 home, 3 searching, 4 refused, 6 roaming) */
static char dev_pin[9] = "1234";
static bool dev_pin_on, dev_pin_wanted, dev_apn_none, dev_apn_good;
static u8 dev_pin_tries = 3, dev_where = 2, dev_dbm = 71;

static void say(struct sim *m, u8 aseq, u16 cmd, u8 kind, const void *data, size_t len)
{
	u8 *b = dev_buf;

	put_unaligned_le16(7 + len, b);
	b[2] = ++dev_mseq;
	b[3] = aseq;
	put_unaligned_be16(cmd, b + 4);
	b[6] = kind;
	memcpy(b + 7, data, len);
	sim_frame(m, L_IPC, 0, NULL, 0, b, 7 + len);
	sim_ring(m, SIPC_MSG_DATA);
}
#define SAY(m, aseq, cmd, kind, ...) do {				\
	static const u8 d[] = { __VA_ARGS__ };				\
	say(m, aseq, cmd, kind, d, sizeof(d));				\
} while (0)

/* a message of the file service, in frames */
static void files(struct sim *m, u8 cmd, u32 a, u32 b, const u8 *data, size_t len)
{
	size_t total = 14 + len, at = 0;
	u8 *msg = kzalloc(total, GFP_KERNEL);

	if (!msg)
		return;
	put_unaligned_le32(total, msg);
	msg[4] = cmd;
	msg[5] = 1;
	put_unaligned_le32(a, msg + 6);
	put_unaligned_le32(b, msg + 10);
	memcpy(msg + 14, data, len);
	while (at < total) {
		size_t n = min_t(size_t, total - at, 2044);

		sim_frame(m, L_RFS, 0, NULL, 0, msg + at, n);
		at += n;
	}
	sim_ring(m, SIPC_MSG_DATA);
	kfree(msg);
}

static void files_answer(struct sim *m, const u8 *d, size_t len)
{
	/* what we asked to be written comes back in pieces */
	if (dev_nv_got || (len > 15 && d[4] == 1)) {
		size_t skip = dev_nv_got ? 0 : 15;

		if (dev_nv_got + len - skip > NV_LEN ||
		    memcmp(dev_nv + dev_nv_got, d + skip, len - skip)) {
			pr_err("sipc-sim: NV data came back wrong\n");
			dev_nv_got = 0;
			return;
		}
		dev_nv_got += len - skip;
		if (dev_nv_got == NV_LEN) {
			pr_info("sipc-sim: NV data written and read back\n");
			dev_nv_got = 0;
		}
	} else if (len == 15 && d[4] == 2) {
		pr_info("sipc-sim: NV write %s\n", d[6] ? "done" : "refused");
		files(m, 1, NV_OFFSET, NV_LEN, NULL, 0);
	} else if (len == 14 && d[4] == 0x0b) {
		pr_info("sipc-sim: file answer %d\n", (int)get_unaligned_le32(d + 10));
	}
}

static void regist(struct sim *m, u8 domain, u8 status)
{
	u8 d[13] = { 0x21, domain, status, 0, 0x34, 0x12, 0x78, 0x56, 0x34, 0x02, 0, 0xcd, 0xab };

	say(m, 0, 0x0805, 3, d, sizeof(d));
}

/* the network, as it is now */
static void network(struct sim *m)
{
	u8 stat = dev_radio ? dev_where : 1;

	regist(m, 2, stat);
	regist(m, 3, stat);
	if (stat == 2 || stat == 6) {
		say(m, 0, 0x0706, 3, &dev_dbm, 1);
		say(m, 0, 0x080c, 3, "\1\2" "00101#\5Sim Net", 16);
	}
}

/* SEC_PIN_STATUS: {state, lock}; 0x82: open */
static void sim_card(struct sim *m, u8 seq, u8 kind)
{
	u8 d[2] = { 0x82, 0 };

	if (dev_pin_wanted) {
		d[0] = 1;
		d[1] = dev_pin_tries ? 1 : 2;
	}
	say(m, seq, 0x0501, kind, d, sizeof(d));
	if (!dev_pin_wanted)
		SAY(m, 0, 0x050c, 3, 10, 0x98, 0x10, 0, 0, 0, 0, 0, 0, 0, 1);
}

/* a PIN of @len at @p: right, or one try less */
static bool pin_good(const u8 *p, u8 len)
{
	if (dev_pin_tries && len == strlen(dev_pin) && !memcmp(p, dev_pin, len)) {
		dev_pin_tries = 3;
		return true;
	}
	if (dev_pin_tries && !--dev_pin_tries)
		dev_pin_wanted = true;
	return false;
}

static void pin_new(const u8 *p, u8 len)
{
	len = min_t(u8, len, sizeof(dev_pin) - 1);
	memcpy(dev_pin, p, len);
	dev_pin[len] = 0;
}

static void call_list(struct sim *m, u8 seq)
{
	/* made-up numbers: +99900000002 rings, +99900000003 is the second one */
	u8 d[1 + 2 * 19] = { 0 }, *p = d + 1;
	int i;

	for (i = 0; i < 2; i++) {
		bool mt = dev_call_id[i] & MT;

		if (!dev_call[i])
			continue;
		d[0]++;
		p[1] = 1;
		p[2] = dev_call_id[i];
		p[3] = mt ? 2 : 1;
		p[4] = dev_call[i];
		p[6] = 11;
		memcpy(p + 8, i ? "99900000003" : "99900000002", 11);
		p += 19;
	}
	say(m, seq, 0x0206, 2, d, p - d);
}

static void call_ends(struct sim *m, int i)
{
	u8 d[6] = { 0, 1, dev_call_id[i], 4, 0, 5 };

	if (dev_call[i]) {
		dev_call[i] = 0;
		say(m, 0, 0x0205, 3, d, sizeof(d));
	}
}

/* SS_MANAGE_CALL: {type, call, ...}, 85 bytes. Says nothing about what became of it:
 * the daemon has to ask.
 */
static void calls_manage(struct sim *m, const u8 *d)
{
	int i, waits = -1;

	for (i = 0; i < 2; i++)
		if (dev_call[i] == 6)
			waits = i;
	pr_info("sipc-sim: calls, type %u, call %#x\n", d[0], d[1]);
	for (i = 0; i < 2; i++) {
		u8 was = dev_call[i];

		if (d[0] == 1 && (was == 6 || (was == 2 && waits < 0)))
			call_ends(m, i);
		else if (d[0] == 2 && was == 1)
			call_ends(m, i);
		else if (d[0] == 3 && was && dev_call_id[i] == d[1])
			call_ends(m, i);
		else if (d[0] == 4 && was == 1)
			dev_call[i] = 2;
		else if ((d[0] == 2 || d[0] == 4) && (was == 6 || (was == 2 && waits < 0)))
			dev_call[i] = 1;
	}
}

/* A request from the daemon. Takes the message lengths of a Galaxy J4 only. */
static void request(struct sim *m, const u8 *b, size_t len)
{
	u16 cmd = get_unaligned_be16(b + 4);
	u8 seq = b[2], kind = b[6];
	const u8 *d = b + 7;
	bool ok = true;

	len -= 7;
	if (cmd == 0x0401)
		ok = len > 4 && d[3] == len - 4;
	else if (cmd == 0x0d01)
		ok = len == 127;
	else if (cmd == 0x0d04)
		ok = len == 103;
	else if (cmd == 0x0c07)
		ok = len == 85 && d[0] >= 1 && d[0] <= 4 && (dev_call[0] || dev_call[1]);
	else if (cmd == 0x0201)
		ok = len == 92 && !(dev_call[0] == 1 || dev_call[1] == 1);
	else if (cmd == 0x0501 && kind == 3 && dev_pin_tries)		/* {3, length, 0, PIN} */
		ok = len == 19 && pin_good(d + 3, d[1]);
	else if (cmd == 0x0501 && kind == 3)				/* the new PIN, then the PUK */
		ok = len == 19 && d[2] == 8 && !memcmp(d + 11, "12345678", 8);
	else if (cmd == 0x0502 && kind == 3)				/* {3, on, length, PIN} */
		ok = len == 42 && pin_good(d + 3, d[2]);
	else if (cmd == 0x0503)						/* {3, lengths, old, new} */
		ok = len == 81 && dev_pin_on && pin_good(d + 3, d[1]);
	else if (cmd == 0x0802)
		ok = len == 8 && (d[0] == 2 || !memcmp(d + 1, "00101#", 6) || !memcmp(d + 1, "00102#", 6));
	if (kind != 2) {
		u8 r[5] = { b[4], b[5], kind, ok ? 0 : 1, 0x80 };

		say(m, seq, 0x8001, 2, r, sizeof(r));
		if (!ok && (cmd >> 8) == 5 && !dev_pin_tries)
			sim_card(m, 0, 3);
		if (!ok)
			return;
	}
	switch (cmd << 4 | kind) {
	case 0x01072:
		say(m, seq, cmd, 2, dev_radio ? "\2" : "\1", 1);
		break;
	case 0x01071:
		dev_radio = d[0] == 2;
		say(m, 0, cmd, 3, dev_radio ? "\2" : "\1", 1);
		network(m);
		break;
	case 0x01021:
		pr_info("sipc-sim: asked to switch off\n");
		WRITE_ONCE(m->running, false);
		sipc_switched_off(m->s);
		break;
	case 0x05012:
		sim_card(m, seq, 2);
		break;
	case 0x05013:
		if (!dev_pin_tries) {
			dev_pin_tries = 3;
			pin_new(d + 3, d[1]);
		}
		dev_pin_wanted = false;
		sim_card(m, 0, 3);
		break;
	case 0x05022: {
		u8 r[2] = { 3, dev_pin_on };

		say(m, seq, cmd, 2, r, sizeof(r));
		break;
	}
	case 0x05023:
		dev_pin_on = d[1];
		break;
	case 0x05033:
		pin_new(d + 42, d[2]);
		break;
	case 0x05082: {
		/* {number, lock, 1 PIN or 2 PUK, tries} */
		u8 r[4] = { 1, 3, dev_pin_tries ? 1 : 2, dev_pin_tries ?: 10 };

		say(m, seq, cmd, 2, r, sizeof(r));
		break;
	}
	case 0x08042:
		say(m, seq, cmd, 2, "\3" "\x03" "00101#\4\0\0" "\x02" "00102#\4\0\0" "\x04" "00103#\4\0\0", 31);
		break;
	case 0x08023:
		network(m);
		break;
	case 0x0d013:
		dev_apn_good = !dev_apn_none && !strncmp(d + 3, "test.apn", 9);
		break;
	case 0x0a022:
		say(m, seq, cmd, 2, "\17" "001010000000000", 16);
		break;
	case 0x0a032:
		say(m, seq, cmd, 2, "\1\21" "00000000000000001", 19);
		break;
	case 0x08032:
		SAY(m, seq, cmd, 2, 0, 0, 2, '0', '0', '1', '0', '1', '#', 0x34, 0x12, 0);
		break;
	case 0x040a2:
		SAY(m, seq, cmd, 2, 7, 0x91, 0x99, 0, 0, 0, 0, 0);
		break;
	case 0x04011:
		pr_info("sipc-sim: text of %zu bytes on its way\n", len - 4);
		SAY(m, seq, cmd, 2, 2, 0, 0, 42, 0);
		break;
	case 0x04061:
		pr_info("sipc-sim: text taken, type %u, ack %#x, id %u, %u\n", d[0],
			get_unaligned_le16(d + 1), d[3], d[4]);
		break;
	case 0x0d043:
		if (d[0] && !dev_apn_good)
			/* 27: missing or unknown APN (3GPP TS 24.008) */
			SAY(m, 0, 0x0d10, 3, 1, 3, 27, 0);
		else if (d[0])
			SAY(m, 0, 0x0d09, 3, 1, 7, 0, 10, 20, 30, 41, 10, 20, 30, 40, 0, 0, 0, 0);
		else
			SAY(m, 0, 0x0d10, 3, 1, 3, 2, 0);
		break;
	case 0x02041:
		dev_call[0] = 1;
		SAY(m, 0, 0x0205, 3, 0, 1, 0x80, 3, 0, 0);
		break;
	case 0x02011:
		dev_call[0] = 1;
		dev_call_id[0] = 0;
		SAY(m, 0, 0x0205, 3, 0, 1, 0, 1, 0, 0);
		SAY(m, 0, 0x0205, 3, 0, 1, 0, 3, 0, 0);
		break;
	case 0x02031:
		set_bit(DO_END, &dev_do);
		break;
	case 0x02062:
		call_list(m, seq);
		break;
	case 0x0c073:
		calls_manage(m, d);
		break;
	}
}

/* Answer an echo request; that is all this network can do. */
static void packet(struct sim *m, u8 *p, u32 word)
{
	unsigned int len = word & 0xffff;
	struct iphdr *ip = (void *)p;
	struct icmphdr *icmp = (void *)(p + sizeof(*ip));

	if (len < sizeof(*ip) + sizeof(*icmp) || ip->version != 4 || ip->ihl != 5 ||
	    ip->protocol != IPPROTO_ICMP || icmp->type != ICMP_ECHO)
		return;
	swap(ip->saddr, ip->daddr);
	icmp->type = ICMP_ECHOREPLY;
	icmp->checksum = 0;
	icmp->checksum = ip_compute_csum(icmp, len - sizeof(*ip));
	sim_put(m, L_DATA, p, len, word);
	sim_ring(m, SIPC_MSG_DATA);
}

static void dev_online(struct sim *m)
{
	int i;

	dev_radio = false;
	dev_nv_got = 0;
	memset(dev_call, 0, sizeof(dev_call));
	for (i = 0; i < NV_LEN; i++)
		dev_nv[i] = i * 31 + m->starts;
	files(m, 0x0b, 4, 0, "", 1);
	files(m, 2, NV_OFFSET, NV_LEN, dev_nv, NV_LEN);
	say(m, 0, 0x0101, 3, "", 0);
	say(m, 0, 0x0407, 3, "", 0);
}

static void dev_work(struct sim *m)
{
	static u8 b[4096] __aligned(4);
	static u8 msg[4096];
	static size_t have;
	u32 word;
	int n;

	while ((n = sim_get(m, L_IPC, b, &word)) > 0) {
		/* one message, one frame */
		have = n - 4;
		memcpy(msg, b + 4, have);
		if (have >= 7 && get_unaligned_le16(msg) == have)
			request(m, msg, have);
		else
			pr_err("sipc-sim: %d bytes that are no message\n", n);
	}
	while ((n = sim_get(m, L_RFS, b, &word)) > 0)
		files_answer(m, b + 4, n - 4);
	while ((n = sim_get(m, L_DATA, b, &word)) > 0)
		packet(m, b, word);

	if (test_and_clear_bit(DO_LOCKED, &dev_do)) {
		dev_pin_on = true;
		dev_pin_wanted = true;
		sim_card(m, 0, 3);
	}
	if (test_and_clear_bit(DO_GONE, &dev_do)) {
		dev_where = 3;
		network(m);
	}
	if (test_and_clear_bit(DO_DENIED, &dev_do)) {
		dev_where = 4;
		network(m);
	}
	if (test_and_clear_bit(DO_ABROAD, &dev_do)) {
		dev_where = 6;
		network(m);
	}
	if (test_and_clear_bit(DO_HOME, &dev_do)) {
		dev_where = 2;
		dev_apn_none = false;
		network(m);
	}
	if (test_and_clear_bit(DO_WEAK, &dev_do)) {
		dev_dbm = 109;
		network(m);
	}
	if (test_and_clear_bit(DO_STRONG, &dev_do)) {
		dev_dbm = 71;
		network(m);
	}
	if (test_and_clear_bit(DO_APN_NONE, &dev_do))
		dev_apn_none = true;
	if (test_and_clear_bit(DO_CRASH, &dev_do))
		sim_cmd(m, SIPC_CMD_CRASH_EXIT);
	if (test_and_clear_bit(DO_SMS, &dev_do))
		/* "Kite" from +99 000000001 */
		SAY(m, 0, 0x0402, 3, 2, 1, 0xff, 0xff, 7, 31,
		    7, 0x91, 0x99, 0, 0, 0, 0, 0,
		    4, 11, 0x91, 0x99, 0, 0, 0, 0, 0xf1, 0, 0,
		    0x62, 0x21, 0x42, 0x21, 0, 0, 0x82, 4, 0xcb, 0x34, 0xbd, 0x0c);
	if (test_and_clear_bit(DO_CALL, &dev_do)) {
		dev_call[0] = 5;
		dev_call_id[0] = MT;
		SAY(m, 0, 0x0202, 3, 0, 1, 0x80, 1);
	}
	if (test_and_clear_bit(DO_SECOND, &dev_do)) {
		dev_call[1] = 6;
		dev_call_id[1] = MT | 1;
		SAY(m, 0, 0x0202, 3, 0, 1, 0x81, 1);
	}
	if (test_and_clear_bit(DO_END, &dev_do)) {
		/* the active one; a lone one whatever it is */
		call_ends(m, dev_call[1] == 1 || !dev_call[0] ? 1 : 0);
	}
}

/* The image and the NV data the test has made: {name, 0, 1, 2, ...} */
static bool dev_good_firmware(struct sim *m, u32 boot, u32 main)
{
	const u8 *l = m->load;
	u32 i;

	if (boot != 0x1718 || main != 100000 || memcmp(l, "BOOT", 4) ||
	    memcmp(l + SZ_64K, "MAIN", 4) || memcmp(l + NV_AT, "NVNV", 4)) {
		pr_err("sipc-sim: firmware is not where it should be\n");
		return false;
	}
	for (i = 4; i < main; i++)
		if (l[SZ_64K + i] != (u8)i)
			return false;
	for (i = 4; i < SZ_512K; i++)
		if (l[NV_AT + i] != (u8)i)
			return false;
	pr_info("sipc-sim: firmware and NV data are complete\n");
	return true;
}

static int sim_param(const char *val, const struct kernel_param *kp)
{
	static const char * const what[] = {
		[DO_CRASH] = "crash", [DO_SMS] = "sms", [DO_CALL] = "call", [DO_END] = "end",
		[DO_SECOND] = "second", [DO_LOCKED] = "locked", [DO_GONE] = "gone", [DO_DENIED] = "denied",
		[DO_ABROAD] = "abroad", [DO_HOME] = "home", [DO_WEAK] = "weak", [DO_STRONG] = "strong",
		[DO_APN_NONE] = "apn-none",
	};
	int i = sysfs_match_string(what, val);

	if (i < 0)
		return i;
	set_bit(i, &dev_do);
	return 0;
}

static const struct kernel_param_ops sim_param_ops = { .set = sim_param };
module_param_cb(sim, &sim_param_ops, NULL, 0200);

static int dev_probe(struct platform_device *pdev)
{
	dev_sim.good_firmware = dev_good_firmware;
	dev_sim.online = dev_online;
	dev_sim.work = dev_work;
	return sim_create(&dev_sim, &pdev->dev, &dev_cfg, 2 * SZ_1M);
}

/* ModemManager looks at the driver of the device its ports belong to */
static struct platform_driver dev_driver = {
	.probe = dev_probe,
	.driver = { .name = "sipc-sim", .suppress_bind_attrs = true },
};

static int __init sim_dev_init(void)
{
	int ret;

	dev_nv = kmalloc(NV_LEN, GFP_KERNEL);
	if (!dev_nv)
		return -ENOMEM;
	ret = platform_driver_register(&dev_driver);
	if (ret)
		return ret;
	return PTR_ERR_OR_ZERO(platform_device_register_simple("sipc-sim", -1, NULL, 0));
}
late_initcall(sim_dev_init);
