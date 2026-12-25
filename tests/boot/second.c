// SPDX-License-Identifier: GPL-2.0-only
/* uniLoader's second kernel (main/second.c) on a PC: tests/boot/run.sh. The blob on the command line is
 * one that kernel/second-kernel.py has made of the file behind it. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <main/second.h>

static int bad;

static void ok(const char *what, int good)
{
	printf("%s %s\n", good ? "ok  " : "FAIL", what);
	bad += !good;
}

static unsigned char *load(const char *path, long *size, long align)
{
	FILE *f = fopen(path, "rb");
	unsigned char *data;

	if (!f || fseek(f, 0, SEEK_END))
		exit(2);
	*size = ftell(f);
	rewind(f);
	/* of exactly that size: a byte read behind the end is seen */
	data = aligned_alloc(align, (*size + align - 1) / align * align);
	if (fread(data, 1, *size, f) != (size_t)*size)
		exit(2);
	fclose(f);
	return data;
}

int main(int argc, char **argv)
{
	long size, want, i, n, better = 0;
	unsigned char *blob, *raw, *out, *packed;
	struct second *s, copy;

	if (argc != 3)
		return 2;
	blob = load(argv[1], &size, 8);
	raw = load(argv[2], &want, 8);
	s = (struct second *)blob;
	ok("a good one", second_good(s, size));
	ok("its name", !strcmp(s->name, "7.3.11-jackpotlte-kite20261225.1404"));
	ok("shorter than it says", !second_good(s, size - 16));
	ok("nothing but a head", !second_good(s, sizeof(*s)) && !second_good(s, 0));
	memset(&copy, 0, sizeof(copy));
	ok("64 zeros: none", !second_good(&copy, 64) && !second_good(&copy, size));
	copy = *s;
	memset(copy.name, 'x', sizeof(copy.name));
	ok("a name without an end", !second_good(&copy, size));
	copy = *s;
	copy.packed = 0xffffffff;
	ok("absurd sizes", !second_good(&copy, size));
	copy = *s;
	copy.ramdisk = 0xfffffff0;
	ok("others", !second_good(&copy, size));
	copy = *s;
	copy.size = 0;
	ok("no kernel in it", !second_good(&copy, size));

	ok("its checksum", second_sum(s + 1, size - sizeof(*s)) == s->sum);
	blob[size / 2] ^= 1;
	ok("one bit is wrong", second_sum(s + 1, size - sizeof(*s)) != s->sum);
	blob[size / 2] ^= 1;

	/* volume down is bit 6, up bit 5, power bit 7; 0 is pressed */
	ok("volume down", second_keys(0xffffffbf) && second_keys(0xa0));
	ok("no button", !second_keys(0xffffffff) && !second_keys(0xe0));
	ok("volume up", !second_keys(0xc0));
	ok("both, as for Download mode", !second_keys(0x80));
	ok("with power", !second_keys(0x20));
	ok("a register that reads as nothing", !second_keys(0));

	out = malloc(want);
	n = second_unpack(blob + sizeof(*s), s->packed, out, want);
	ok("unpacked as it was", n == want && !memcmp(out, raw, want));
	ok("no room for the last byte", second_unpack(blob + sizeof(*s), s->packed, out, want - 1) == -1);

	/* Damage: whatever comes out, nothing is read or written outside (the sanitizers see that) */
	srand(1);
	packed = malloc(s->packed);
	for (i = 0; i < 3000; i++) {
		long len = i % 3 ? s->packed : rand() % s->packed;
		int j;

		if (len > 200000)
			len = 1 + rand() % 200000;
		memcpy(packed, blob + sizeof(*s), len);
		for (j = rand() % 8; j >= 0; j--)
			packed[rand() % len] = rand();
		unsigned char *exact = malloc(len);

		memcpy(exact, packed, len);
		n = second_unpack(exact, len, out, i & 1 ? want : rand() % 100000);
		better += n > want;
		free(exact);
	}
	ok("3000 damaged ones", !better);
	for (i = 0; i < 3000; i++) {
		unsigned char *exact = malloc(1 + i % 64);

		for (n = 0; n < 1 + i % 64; n++)
			exact[n] = rand();
		second_unpack(exact, 1 + i % 64, out, 1000);
		free(exact);
	}
	ok("and noise", second_unpack(out, 0, out, 0) == -1);
	return bad != 0;
}
