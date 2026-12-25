// SPDX-License-Identifier: GPL-2.0-only
/* What uniLoader makes of S-Boot's device tree: tests/boot/run.sh */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <libfdt.h>
#include <main/start-mode.h>

static int bad;

static void is(const char *what, const char *got, const char *want)
{
	int ok = !strcmp(got, want);

	printf("%s %s: %s\n", ok ? "ok  " : "FAIL", what, got);
	bad += !ok;
}

/* a tree as a boot loader leaves it; ARGS NULL: no command line; SIZE of ARGS in bytes */
static void *tree(const char *args, int size, int chosen)
{
	static _Alignas(8) char buf[65536];
	int node, i;

	memset(buf, 0, sizeof(buf));
	if (fdt_create_empty_tree(buf, sizeof(buf)))
		exit(2);
	for (i = 0; i < 50; i++) {
		char name[32];

		snprintf(name, sizeof(name), "device@%x", i);
		node = fdt_add_subnode(buf, 0, name);
		fdt_setprop_string(buf, node, "bootargs", "androidboot.mode=charger");
	}
	if (chosen) {
		node = fdt_add_subnode(buf, 0, "chosen");
		if (args)
			fdt_setprop(buf, node, "bootargs", args, size);
	}
	return buf;
}

static const char *mode(const char *args)
{
	return start_mode(tree(args, strlen(args) + 1, 1));
}

int main(void)
{
	static _Alignas(8) char junk[4096];
	static char longer[2048];
	const char *line;
	char *t;
	int i, len;

	is("switched off, charger plugged in",
	   mode("console=ram loglevel=4 androidboot.mode=charger androidboot.serialno=0"), "charger");
	is("the first word", mode("androidboot.mode=charger x"), "charger");
	is("the last word", mode("x androidboot.mode=charger"), "charger");
	is("without its 0", start_mode(tree("androidboot.mode=charger", 24, 1)), "charger");
	is("an ordinary start", mode("console=ram androidboot.serialno=0"), "normal");
	is("another mode", mode("androidboot.mode=recovery"), "normal");
	is("a longer word", mode("androidboot.mode=charger2"), "normal");
	is("within another word", mode("xandroidboot.mode=charger"), "normal");
	is("cut off", start_mode(tree("androidboot.mode=charger", 23, 1)), "normal");
	is("an empty command line", start_mode(tree("", 1, 1)), "normal");
	is("no command line", start_mode(tree(NULL, 0, 1)), "unknown");
	is("no /chosen", start_mode(tree(NULL, 0, 0)), "unknown");
	is("no tree at all", start_mode(junk), "unknown");
	memset(junk, 0xff, sizeof(junk));
	is("something else", start_mode(junk), "unknown");

	/* a tree that something was written over: any answer but a crash (run.sh: with ASan) */
	srand(1);
	for (i = 0; i < 20000; i++) {
		char *b = tree("a androidboot.mode=charger", 27, 1);
		int total = fdt_totalsize(b), n = rand() % 64;
		char *copy = malloc(total);

		memcpy(copy, b, total);
		while (n--)
			copy[rand() % 8 ? 8 + rand() % 3000 : 4 + rand() % 36] = rand();
		/* what the loader reads is bounded by the size the tree gives itself */
		if (fdt_totalsize(copy) <= (unsigned int)total)
			start_mode(copy);
		free(copy);
	}
	is("20000 damaged trees", "survived", "survived");

	t = tree("console=tty0 quiet", 19, 1);
	is("told", start_mode_tell(t, "charger") ? "no" : "yes", "yes");
	line = fdt_getprop(t, fdt_path_offset(t, "/chosen"), "bootargs", &len);
	is("Linux's command line", line, "console=tty0 quiet kite.start=charger");
	bad += len != (int)strlen(line) + 1;
	t = tree(NULL, 0, 1);
	start_mode_tell(t, "unknown");
	is("where there was none", fdt_getprop(t, fdt_path_offset(t, "/chosen"), "bootargs", &len), " kite.start=unknown");
	memset(longer, 'x', sizeof(longer) - 1);
	t = tree(longer, sizeof(longer), 1);
	is("too long to add to", start_mode_tell(t, "charger") ? "refused" : "added", "refused");
	line = fdt_getprop(t, fdt_path_offset(t, "/chosen"), "bootargs", &len);
	is("and left as it was", strcmp(line, longer) ? "changed" : "same", "same");

	/* from a PC's address, which is not in the phone's memory */
	t = tree("quiet", 6, 1);
	sboot_dt = junk;
	start_mode_pass_on(t);
	is("an address outside the memory", fdt_getprop(t, fdt_path_offset(t, "/chosen"), "bootargs", &len), "quiet kite.start=unknown");
	return bad ? 1 : 0;
}
