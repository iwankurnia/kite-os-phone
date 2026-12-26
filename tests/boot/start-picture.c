// SPDX-License-Identifier: GPL-2.0-only
/* uniLoader's start screen (lib/simplefb/start-picture.c) on a PC: tests/boot/run.sh. Given are loader.bin and the
 * cover of image/start/make.py: what is drawn must be the cover's still picture, pixel for pixel. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <lib/start-picture.h>
#include <main/second.h>

static int bad;

static void ok(const char *what, int good)
{
	printf("%s %s\n", good ? "ok  " : "FAIL", what);
	bad += !good;
}

static unsigned char *load(const char *path, long *size)
{
	FILE *f = fopen(path, "rb");
	unsigned char *data;

	if (!f || fseek(f, 0, SEEK_END))
		exit(2);
	*size = ftell(f);
	rewind(f);
	data = malloc(*size);		/* of exactly that size: a byte read behind the end is seen */
	if (fread(data, 1, *size, f) != (size_t)*size)
		exit(2);
	fclose(f);
	return data;
}

int main(int argc, char **argv)
{
	long size, all, i, n, different = 0, drawn = 0;
	struct start_picture *p, was;
	unsigned int *cover, *still, *work, *screen;
	unsigned char *copy;

	if (argc != 3)
		return 2;
	p = (struct start_picture *)load(argv[1], &size);
	cover = (unsigned int *)load(argv[2], &all);
	still = cover + 10;
	was = *p;
	n = (long)p->width * p->height;
	ok("made for this screen", p->width == cover[2] && p->height == cover[3] && all > 40 + 4 * n);
	ok("good", start_picture_good(p, size, p->width, p->height));
	work = malloc(4ul * p->w * p->h);
	screen = malloc(4 * n);
	memset(screen, 0x5a, 4 * n);
	ok("drawn", !start_picture_draw(p, work, screen));
	for (i = 0; i < n; i++)
		different += screen[i] != (still[i] | 0xff000000u);
	ok("pixel for pixel what KiteOS goes on with", !different);
	printf("     %ld bytes for a part of %u x %u\n", size, p->w, p->h);

	ok("a screen of another size: no", !start_picture_good(p, size, p->width, p->height - 20) &&
	   !start_picture_good(p, size, p->height, p->width));
	ok("cut short: no", !start_picture_good(p, size - 1, p->width, p->height) && !start_picture_good(p, 8, p->width, p->height));
	p->x = p->width - p->w + 1;
	ok("outside the screen: no", !start_picture_good(p, size, p->width, p->height));
	*p = was;
	p->h = 0xffffffffu;
	ok("larger than the screen: no", !start_picture_good(p, size, p->width, p->height));
	*p = was;
	p->magic[7] = '2';
	ok("another format: no", !start_picture_good(p, size, p->width, p->height));
	*p = was;
	copy = calloc(1, 64);
	ok("none (64 zeros): no", !start_picture_good((struct start_picture *)copy, 64, p->width, p->height));

	/* damage anywhere: nothing outside the two buffers is touched (the sanitiser looks), and it comes back */
	copy = malloc(size);
	srand(1);
	for (i = 0; i < 300; i++) {
		memcpy(copy, p, size);
		copy[sizeof(*p) + rand() % (size - sizeof(*p))] ^= 1 + rand() % 255;
		if (start_picture_good((struct start_picture *)copy, size, p->width, p->height))
			drawn += !start_picture_draw((struct start_picture *)copy, work, screen);
	}
	printf("     of 300 damaged ones %ld were drawn, the others refused\n", drawn);
	free(copy);
	return bad != 0;
}
