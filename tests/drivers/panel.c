/*
 * The panel's driver (chips/s6e3fa7) with a made-up panel: every command it sends is written down and compared with Samsung's
 * tables. "before" prints what is sent without night light; panel-before.txt is that of the driver as it was before it had any.
 */
#include "as-program.h"

struct device { void *data; };
struct of_device_id { const char *compatible; };
struct mipi_dsi_device { struct device dev; int lanes, format; };
struct mipi_dsi_driver {
	struct { const char *name; const struct of_device_id *of_match_table; bool suppress_bind_attrs; } driver;
	int (*probe)(struct mipi_dsi_device *dsi);
};
#define MIPI_DSI_FMT_RGB888 0
#define mipi_dsi_set_drvdata(d, p) ((d)->dev.data = (p))
#define module_mipi_dsi_driver(d) static struct mipi_dsi_driver *the_driver = &d
#define devm_kzalloc(d, n, f) calloc(1, n)
#define dev_err(d, ...) ((void)(d), quiet ? 0 : fprintf(stderr, __VA_ARGS__))
#define dev_err_probe(d, e, ...) (e)

enum { BACKLIGHT_RAW, BACKLIGHT_SCALE_LINEAR };
struct backlight_properties { int type, scale, max_brightness, brightness; bool off; };
struct backlight_device;
struct backlight_ops {
	int (*update_status)(struct backlight_device *bl);
	int (*set_white_point)(struct backlight_device *bl, const u8 white[3]);
};
struct backlight_device { struct backlight_properties props; const struct backlight_ops *ops; void *data; };
static struct backlight_device the_bl;
#define bl_get_data(b) ((b)->data)
#define backlight_is_blank(b) ((b)->props.off)
#define backlight_update_status(b) ((b)->ops->update_status(b))
#define devm_backlight_device_register(d, name, parent, ctx, o, p) \
	(the_bl.props = *(p), the_bl.ops = (o), the_bl.data = (ctx), &the_bl)

static bool quiet;
static struct { u8 d[300]; size_t len; } sent[100];
static size_t count, fail_at = SIZE_MAX;
static bool panel_sleeps;

static ssize_t mipi_dsi_dcs_write_buffer(struct mipi_dsi_device *dsi, const void *d, size_t len)
{
	(void)dsi;
	check(count < ARRAY_SIZE(sent) && len <= sizeof(sent[0].d));
	if (count == fail_at) {
		fail_at = SIZE_MAX;
		return -ETIMEDOUT;
	}
	memcpy(sent[count].d, d, len);
	sent[count++].len = len;
	/* asleep it must not be spoken to, but to wake it */
	check(!panel_sleeps || *(const u8 *)d == 0x11);
	if (*(const u8 *)d == 0x10)
		panel_sleeps = true;
	if (*(const u8 *)d == 0x11)
		panel_sleeps = false;
	return len;
}
#define msleep(n) do { } while (0)

#include "s6e3fa7.c"

/* ------------------------------------------------------------------- Samsung's side --- */
struct mdnie_scr_info { u32 index, cr, wr, wg, wb; };
struct mdnie_trans_info { u32 index, offset, enable; };
struct mdnie_night_info { u32 max_w, max_h; };
#include "samsung-mdnie.h"

static void is(size_t n, const u8 *d, size_t len)
{
	check(n < count);
	if (sent[n].len != len || memcmp(sent[n].d, d, len)) {
		fprintf(stderr, "command %zu is not Samsung's %#x (%zu bytes, his %zu)\n", n, d[0], sent[n].len, len);
		exit(1);
	}
}

/* what mdnie_send_seq() writes for a night level, or for bypass */
static void is_samsungs(size_t at, int level, bool at_once)
{
	u8 one[sizeof(NIGHT_MODE_1)], three[sizeof(NIGHT_MODE_3)];

	memcpy(one, level < 0 ? BYPASS_1 : NIGHT_MODE_1, sizeof(one));
	memcpy(three, level < 0 ? BYPASS_3 : NIGHT_MODE_3, sizeof(three));
	if (level >= 0)		/* night_mode_store() */
		memcpy(one + scr_info.cr, night_mode_data + night_info.max_w * level, night_info.max_w);
	if (at_once)		/* mdnie_find_table() */
		three[trans_info.offset] = 0;
	is(at, LEVEL_UNLOCK, sizeof(LEVEL_UNLOCK));
	is(at + 1, one, sizeof(one));
	is(at + 2, level < 0 ? BYPASS_2 : NIGHT_MODE_2, sizeof(NIGHT_MODE_2));
	is(at + 3, three, sizeof(three));
	is(at + 4, LEVEL_LOCK, sizeof(LEVEL_LOCK));
}

static struct mipi_dsi_device dsi;

static void light(bool on)
{
	the_bl.props.off = !on;
	backlight_update_status(&the_bl);
}

static void bright(int level)
{
	the_bl.props.brightness = level;
	backlight_update_status(&the_bl);
}

static int white(int r, int g, int b)
{
	const u8 w[3] = { r, g, b };

	return the_bl.ops->set_white_point(&the_bl, w);
}

static bool engine(void)	/* did anything go to the colour engine? */
{
	size_t i;

	for (i = 0; i < count; i++)
		if (sent[i].d[0] >= 0xdd && sent[i].d[0] <= 0xdf)
			return true;
	return false;
}

int main(int argc, char **argv)
{
	size_t i, j, n;

	check(!the_driver->probe(&dsi));
	bright(255); bright(1); bright(0); bright(70);
	light(false); light(true); light(true); light(false); light(false); light(true);
	if (argc > 1 && !strcmp(argv[1], "before")) {
		for (i = 0; i < count; i++) {
			for (j = 0; j < sent[i].len; j++)
				printf("%02x%c", sent[i].d[j], j + 1 < sent[i].len ? ' ' : '\n');
		}
		return 0;
	}
	check(!engine());

	/* full white, or something that is no evening white: nothing is sent */
	count = 0;
	check(!white(255, 255, 255) && !white(200, 200, 200) && !white(0, 0, 0) && !white(200, 220, 255) && !white(255, 254, 253));
	check(count == 0);

	/* each of the eleven, from its own colour */
	for (i = 0; i < night_info.max_h; i++) {
		count = 0;
		check(!white(255, night_mode_data[night_info.max_w * i + 2], night_mode_data[night_info.max_w * i + 4]));
		check(count == 5);
		is_samsungs(0, i, false);
	}
	/* the same again: nothing; half as bright, the same colour: nothing */
	count = 0;
	check(!white(255, 0xb2, 0x56) && !white(128, 0x59, 0x2b) && count == 0);
	/* brightness goes on as ever */
	bright(120);
	check(count == 4 && !engine());

	/* what wlsunset makes of 4250 K, KiteOS's middle: Samsung's 4100 K */
	count = 0;
	check(!white(255, 216, 165));
	is_samsungs(0, 6, false);

	/* off and on again: after "display on", and at once */
	count = 0;
	light(false);
	check(!engine());
	light(true);
	for (n = 0; n < count && sent[n].d[0] != 0x29; n++)
		check(sent[n].d[0] < 0xdd || sent[n].d[0] > 0xdf);
	check(n + 6 == count);
	is_samsungs(n + 1, 6, true);

	/* back to the panel's own white: bypass, once, and then never again */
	count = 0;
	check(!white(255, 255, 255) && count == 5);
	is_samsungs(0, -1, false);
	count = 0;
	light(false); light(true); bright(9);
	check(!engine());

	/* changed while it is dark: nothing is said to a panel that sleeps */
	check(!white(255, 0xb2, 0x56));
	light(false);
	count = 0;
	check(!white(255, 255, 255) && count == 0);
	light(true);
	is_samsungs(count - 5, -1, true);
	count = 0;
	light(false); light(true);
	check(!engine());

	/* a command that is not sent: no second try with every picture, but with the next change and after the next sleep */
	quiet = true;
	count = 0;
	fail_at = 2;
	check(white(255, 0xb2, 0x56) == -ETIMEDOUT && count == 2);
	check(!white(255, 0xb2, 0x56) && count == 2);
	bright(33);
	check(count == 6);
	light(false); light(true);
	is_samsungs(count - 5, 10, true);
	/* and one that fails on waking leaves the screen lit */
	light(false);
	count = 0;
	fail_at = 21;
	light(true);
	check(((struct s6e3fa7 *)the_bl.data)->awake);
	count = 0;
	bright(44);
	check(count == 4);
	puts("panel: every command as Samsung's, none without night light");
	return 0;
}
