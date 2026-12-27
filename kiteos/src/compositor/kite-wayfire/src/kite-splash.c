/* kite-splash: the picture on the screen while no compositor runs (owner, 2026-12-22: "make sure desktop is render
 * correctly before login page dismiss, put some loading while waiting, do the same for login/logout").
 *
 *   kite-splash PATTERN [--limit SECONDS] [--fb /dev/fb0] [--vt NUMBER] [--until-off]
 *               [--start [--say WORD]]
 *
 *   kite-splash /var/cache/kite-cover/welcome-%ux%u.cover
 *
 * Between the login screen's compositor and the desktop's (and back) the text console has the screen: black. What the
 * console shows is the framebuffer /dev/fb0, and group video may write to it. So this draws the picture of
 * kite-cover-file.h there, with its spinner, until the next compositor shows the same picture itself. No file for
 * exactly this screen's size, no framebuffer, or one with pixels it does not know: it does nothing.
 *
 * - It goes into the background at once and keeps nothing of who started it (cage waits until the last copy of a pipe
 *   is closed). Its session may end; it goes on.
 * - The console clears the screen when it gets it, and greetd does so once more when it starts a session: a flash of
 *   one colour, on every computer (owner, 2026-12-23: "it glitches a few times"). So the console is told not to draw
 *   meanwhile: /sys/class/graphics/fb0/state = 1, what the kernel itself does around sleep; the group video may set
 *   it (74-kite-splash.rules). The picture is in the framebuffer by then, and stays. The console draws again:
 *     - as soon as a compositor has the screen (its terminal is in graphics mode by then and shows no text),
 *     - when another terminal comes to the front, within TICK ms (Ctrl+Alt+F2 stays readable),
 *     - after QUIET ms, whatever happens; then the picture goes, too, and the terminal's text is there,
 *     - when the program that draws has died, or stands still: a second one of ours only waits for that (KEEPER
 *       seconds); and the other way round.
 *   Where that is not allowed, and between the console's last word and the first look: a few pixels are looked at
 *   every TICK ms; when they are not the picture's any more the whole picture is drawn again.
 * - Who starts it goes on when the picture is there (READY ms at most), so that nothing leaves the screen before.
 * - It ends AFTER ms after a compositor has taken the screen from the console. The sign: the kernel refuses every
 *   ioctl of a DRM driver's framebuffer with EBUSY while a program is DRM master (drm_fb_helper_ioctl()); one that
 *   does not exist gives ENOTTY otherwise, and does nothing. The VT's own mode (KD_TEXT, KD_GRAPHICS) cannot be
 *   asked for: _greetd may not open the terminal, and an inherited one is hung up when its session ends. It does not
 *   end with the sign itself, because the compositor's first frame is still to come then and this picture is what is
 *   seen until it does; written later than that it is not seen and disturbs nothing.
 * - It also ends when another terminal comes to the front (somebody reads or types there), when another kite-splash
 *   starts (the newer one draws), and after the limit, whatever happens. --vt: that terminal is about to come to the
 *   front, which is not somebody (kite-boot-handover, from the boot splash's terminal to the login page's).
 * - --until-off: the computer is being switched off or started again (kite-farewell.service). Between the desktop
 *   and Plymouth's screen, and after that one has ended, the console had the screen: a plain colour with "The system
 *   will power off now!" on it, for a second (filmed, 2026-12-27). So the console is not given back to anybody any
 *   more, not at the limit either, and what is in the framebuffer stays until the power goes.
 * - What it saw goes to the journal, a line for each hand-over: journalctl -t kite-login.
 *
 * --start: the picture of a phone that starts or stops, from its start-up image on (owner, 2026-12-26: "one steady
 * picture"; KiteOS for phones, docs/IMAGE.md). Then, and only then:
 * - The console is kept quiet for the whole limit (START_LIMIT).
 * - No framebuffer yet, or one that goes because the real display driver has come: it waits and goes on with the next.
 * - A driver that nobody has asked for a mode yet still shows what the boot loader drew. When the picture is in its
 *   framebuffer, too, it is asked: nothing is seen of the change.
 * - It takes no more than one part in SHARE of a processor's time, and turns more slowly instead: writing into the
 *   framebuffer's memory costs a page fault for each 4 KB and step, which an emulated machine takes very long for.
 * - It works on when /dev and /sys have been moved to another root (switch_root), with the folders it has open.
 * - A few words under the name: SAY_FILE holds a word (a line), and the file words-%ux%u.words beside the picture has
 *   the words for it, drawn beforehand (words_open()). When nobody says anything for LATE s after the kernel's start,
 *   it says so itself, and STUCK s later what one can do. --say WORD: that one, whatever the file holds. "end" ends it;
 *   "over" is what it writes itself once a compositor has kept the screen: the start is done, and one that is started
 *   later counts from its own beginning.
 *
 * It only ever writes pixels: no terminal, no mode and no DRM device is touched. (Opening /dev/dri/card* while nobody
 * is DRM master would make this program master and lock the compositor out.)
 *
 * Battery: it runs for a second or two at signing in and out. Then: a look at eight pixels every 5 ms and 44 x 44
 * pixels copied 30 times a second.
 */
#define _GNU_SOURCE
#include "kite-cover-file.h"

#include <errno.h>
#include <linux/fb.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>

#define TICK 5u              /* ms between two looks at the screen while the console may clear it */
/* ms after the console got the screen: then the whole picture is drawn again */
static const unsigned settle_at[] = {20, 60, 150};
#define SETTLES (sizeof(settle_at) / sizeof(settle_at[0]))
#ifndef AWAY
#define AWAY 1000u           /* ms Plymouth has, from its terminal in front to its screen */
#endif
#define SLOWEST 100u         /* ms: the longest it sleeps */
#ifndef AFTER
#define AFTER 3000u          /* ms it goes on once a compositor has the screen */
#endif
#define TURN 1000u           /* ms it waits for an older kite-splash to end */
#define LIMIT 15u            /* s */
#ifndef QUIET
#define QUIET 10000u         /* ms: the longest the console is kept from drawing */
#endif
#define KEEPER 13u           /* s after which one that still keeps the console quiet is ended: more than QUIET */
#define READY 1500           /* ms: the longest its starter waits for the picture */
#define PROBES 8
#define START_LIMIT 900u     /* s, with --start */
#define START_WAIT 20000u    /* ms: --start waits that long for a framebuffer it has a picture for */
#ifndef LATE
#define LATE 60000u          /* ms after the kernel's start */
#define STUCK 120000u        /* ms after that */
#define FAR_TOO_LONG 600000u /* ms for the same words of somebody else */
#endif
#define SHARE 8u             /* --start: a step that took a millisecond to draw is followed by so many without one */
#define COPIED 60u           /* ms: a driver has taken over by then what was written into its framebuffer */
#define FADE_IN 400u         /* ms: the spinner, where there was none */
#define WORDS_MAGIC "KITEWRD1"
#define KEY 16u              /* bytes of a word's name, zeros behind it */
#define PATTERN_MAX 3000u
#ifndef ROWS_SIZE
#define ROWS_SIZE (1u << 19)         /* bytes written at a time; the longest rows are 1 << 16 */
#endif

#define ASK _IO('F', 0xff)   /* not an ioctl of any framebuffer driver */

/* The world outside, for tests/kite-splash-draw.c. */
static int real_ioctl(int fd, unsigned long request, void *data)
{
	return ioctl(fd, request, data);
}

static int (*fb_ioctl)(int, unsigned long, void*) = real_ioctl;
static ssize_t (*fb_write)(int, const void*, size_t, off_t) = pwrite;
static const char *active_file = "/sys/class/tty/tty0/active";
static const char *state_file  = NULL;        /* the framebuffer's "state"; NULL: made from the device's name */
static void (*note)(const char *format, ...);

/* --start */
static int starting = 0;
static const char *say_file = "/run/kite/start";
static const char *say_always = NULL;
static int dev_folder = -1, graphics_folder = -1, kernel_log = -1;
static uint32_t quiet_for = QUIET;
static uint32_t keeper_for __attribute__((unused)) = KEEPER;
static uint64_t late_after = LATE, stuck_after = STUCK;

/* What syslog() does, but never waiting: a journal that does not take it must not hold up the screen. */
static void __attribute__((format(printf, 1, 2), unused)) to_journal(const char *format, ...)
{
	char line[256] = "<14>kite-login: ";
	const size_t start = strlen(line);
	struct sockaddr_un to = {.sun_family = AF_UNIX, .sun_path = "/dev/log"};
	va_list list;
	va_start(list, format);
	vsnprintf(line + start, sizeof(line) - start, format, list);
	va_end(list);
	const int fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
	if (fd >= 0)
	{
		if (sendto(fd, line, strlen(line), MSG_NOSIGNAL, (const struct sockaddr*)&to, sizeof(to)) < 0)
		{
			/* nobody keeps it */
		}

		close(fd);
	}
}

/* Nobody keeps a journal yet: the kernel's messages, which it takes over later. */
static void __attribute__((format(printf, 1, 2), unused)) to_kernel(const char *format, ...)
{
	char line[256] = "<6>kite-login: ";
	const size_t start = strlen(line);
	va_list list;
	va_start(list, format);
	vsnprintf(line + start, sizeof(line) - start, format, list);
	va_end(list);
	if (write(kernel_log, line, strlen(line)) < 0)
	{
		/* nobody keeps it */
	}
}

static uint64_t now_ms(void)
{
	/* Everyone who shows the picture counts the spinner's steps on this clock, so it goes on where it was. */
	struct timespec now = {0, 0};
	clock_gettime(CLOCK_MONOTONIC, &now);
	return (uint64_t)now.tv_sec * 1000 + (uint64_t)now.tv_nsec / 1000000;
}

static void pause_ms(uint64_t ms)
{
	const struct timespec time = {(time_t)(ms / 1000), (long)(ms % 1000) * 1000000};
	nanosleep(&time, NULL);
}

/* --------------------------------------------------------------------------------------------- the file's name -- */

/* PATTERN with its one "%ux%u" replaced by the size; 0 when it is not such a pattern. It is never given to printf as
 * a format: it comes from outside. */
static int splash_path(char *path, size_t size, const char *pattern, uint32_t width, uint32_t height)
{
	static const char wanted[] = "%ux%u";
	const char *at = strstr(pattern, wanted);
	if ((pattern[0] != '/') || !at || (strlen(pattern) > PATTERN_MAX))
	{
		return 0;
	}

	const char *rest = at + sizeof(wanted) - 1;
	if (memchr(pattern, '%', (size_t)(at - pattern)) || strchr(rest, '%'))
	{
		return 0;
	}

	const int length = snprintf(path, size, "%.*s%ux%u%s", (int)(at - pattern), pattern, width, height, rest);
	return (length > 0) && ((size_t)length < size);
}

/* ---------------------------------------------------------------------------------------------- the few words -- */

/* All numbers as in kite-cover-file.h. After the header COUNT names of KEY bytes, then COUNT pictures of W * H bytes: how
 * light each pixel is, grey on the black that is there. Made by image/start/make.py of KiteOS for phones. */
struct words_header
{
	char magic[8];
	uint32_t width, height;         /* the screen's */
	uint32_t x, y, w, h, count;
};

struct words
{
	const struct words_header *head;                  /* NULL: there are none */
	size_t length;
	int shown;                      /* which; -1: none */
};

static struct words words = {NULL, 0, -1};

static void words_close(void)
{
	if (words.head)
	{
		munmap((void*)words.head, words.length);
	}

	words.head  = NULL;
	words.shown = -1;
}

static void words_open(const char *path, uint32_t width, uint32_t height)
{
	struct stat st;
	void *data = MAP_FAILED;
	words_close();
	const int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
	if (fd < 0)
	{
		return;
	}

	if (!fstat(fd, &st) && S_ISREG(st.st_mode) && ((uint64_t)st.st_size > sizeof(struct words_header)))
	{
		data = mmap(NULL, (size_t)st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);
	}

	close(fd);
	if (data == MAP_FAILED)
	{
		return;
	}

	const struct words_header *h = data;
	if (memcmp(h->magic, WORDS_MAGIC, 8) || (h->width != width) || (h->height != height) || (h->w > width) ||
		(h->h > height) || (h->x > width - h->w) || (h->y > height - h->h) || (h->count > 64) ||
		(sizeof(*h) + (uint64_t)h->count * (KEY + (uint64_t)h->w * h->h) != (uint64_t)st.st_size))
	{
		munmap(data, (size_t)st.st_size);
		return;
	}

	words.head   = h;
	words.length = (size_t)st.st_size;
}

static int words_find(const char key[KEY])
{
	const char *names = words.head ? (const char*)(words.head + 1) : NULL;
	for (uint32_t i = 0; names && (i < words.head->count); i++)
	{
		if (!memcmp(names + KEY * i, key, KEY))
		{
			return (int)i;
		}
	}

	return -1;
}

/* The pixels of row LINE of the screen that belong to the words, from column head->x on; NULL: none there. */
static const uint8_t *words_row(uint32_t line)
{
	const struct words_header *h = words.head;
	if (!h || (words.shown < 0) || (line < h->y) || (line - h->y >= h->h))
	{
		return NULL;
	}

	return (const uint8_t*)(h + 1) + KEY * (size_t)h->count +
		(size_t)h->w * ((size_t)h->h * (size_t)words.shown + (line - h->y));
}

static void key_set(char key[KEY], const char *name)
{
	memset(key, 0, KEY);
	memcpy(key, name, strnlen(name, KEY));
}

/* What is to be said now, as a number in the file, -1 for nothing. KEY is what somebody said last, SINCE when; BEGUN:
 * when this program did. */
static int words_now(int say_fd, char key[KEY], uint64_t *since, uint64_t now, uint64_t begun)
{
	static int done = 0;            /* the phone has started before this one began */
	char line[KEY + 1] = "";
	const ssize_t length = say_always ? 0 : pread(say_fd, line, KEY, 0);
	char *end = (length > 0) ? memchr(line, '\n', (size_t)length) : NULL;
	if (end)                                           /* else it is being written at this moment */
	{
		memset(end, 0, (size_t)(line + sizeof(line) - end));
		if (memcmp(line, key, KEY))
		{
			memcpy(key, line, KEY);
			*since = now;
		}
	}

	if (!strncmp(key, "end", KEY))
	{
		return -1;
	}

	if (!words.head)
	{
		return -1;
	}

	done = done || !strncmp(key, "over", KEY);
	const int late = !strncmp(key, "late", KEY), none = (words_find(key) < 0);
	const uint64_t from = done ? begun : 0;
	if (!say_always && none && (now - from >= late_after))
	{
		key_set(key, "late");
		*since = now;
		note("splash %d: says that it takes long", (int)getpid());
		if (done || (pwrite(say_fd, "late\n", 5, 0) != 5))
		{
			/* else whoever takes over from this one goes on with it; a login page that ends again and again, too */
		}
	} else if (!say_always && !none && (late ? (now - from >= late_after + stuck_after) :
		(now - *since >= FAR_TOO_LONG)))
	{
		char stuck[KEY];
		key_set(stuck, "stuck");
		return words_find(stuck);
	}

	return words_find(key);
}

/* ---------------------------------------------------------------------------------------------- the framebuffer -- */

struct screen
{
	int fd;
	uint32_t width, height;         /* what is visible */
	uint32_t bytes;                 /* of a pixel: 4, or 2 (5-6-5) */
	uint32_t red, green, blue;      /* 4 bytes: how far each is shifted */
	uint32_t opaque;                /* 4 bytes: bits that are always set (an alpha channel) */
	uint64_t line;                  /* bytes from one row to the next */
	uint64_t start;                 /* where the first visible pixel is */
	uint8_t *map;                   /* the memory itself; NULL: only through write() */
	size_t map_size;
};

static int is_field(const struct fb_bitfield *field, uint32_t offset, uint32_t length)
{
	return (field->offset == offset) && (field->length == length) && !field->msb_right;
}

/* 1 when FD is a framebuffer this can draw into, and SCREEN is filled in. */
static int screen_read(struct screen *screen, int fd)
{
	struct fb_var_screeninfo var;
	struct fb_fix_screeninfo fix;
	memset(&var, 0, sizeof(var));
	memset(&fix, 0, sizeof(fix));
	memset(screen, 0, sizeof(*screen));
	if (fb_ioctl(fd, FBIOGET_VSCREENINFO, &var) || fb_ioctl(fd, FBIOGET_FSCREENINFO, &fix))
	{
		return 0;
	}

	if ((fix.type != FB_TYPE_PACKED_PIXELS) || (fix.visual != FB_VISUAL_TRUECOLOR) || var.grayscale ||
		!var.xres || !var.yres || (var.xres > KITE_COVER_MAX_SIDE) || (var.yres > KITE_COVER_MAX_SIDE))
	{
		return 0;
	}

	if (var.bits_per_pixel == 32)
	{
		const struct fb_bitfield *colours[] = {&var.red, &var.green, &var.blue};
		for (int i = 0; i < 3; i++)
		{
			if ((colours[i]->offset % 8) || !is_field(colours[i], colours[i]->offset & 24, 8))
			{
				return 0;
			}
		}

		if ((var.red.offset == var.green.offset) || (var.green.offset == var.blue.offset) ||
			(var.red.offset == var.blue.offset))
		{
			return 0;
		}

		screen->bytes  = 4;
		screen->red    = var.red.offset;
		screen->green  = var.green.offset;
		screen->blue   = var.blue.offset;
		screen->opaque = ~((0xffu << var.red.offset) | (0xffu << var.green.offset) | (0xffu << var.blue.offset));
	} else if ((var.bits_per_pixel == 16) && is_field(&var.red, 11, 5) && is_field(&var.green, 5, 6) &&
		is_field(&var.blue, 0, 5))
	{
		screen->bytes = 2;
	} else
	{
		return 0;
	}

	screen->fd     = fd;
	screen->width  = var.xres;
	screen->height = var.yres;
	screen->line   = fix.line_length;
	screen->start  = (uint64_t)var.yoffset * fix.line_length + (uint64_t)var.xoffset * screen->bytes;
	return (((uint64_t)var.xoffset + var.xres) * screen->bytes <= fix.line_length) &&
		(!fix.smem_len || (((uint64_t)var.yoffset + var.yres) * fix.line_length <= fix.smem_len));
}

/* A pixel of the file (B, G, R, unused) as this framebuffer has it. */
static uint32_t screen_pixel(const struct screen *screen, const uint8_t *bgr)
{
	const uint32_t blue = bgr[0], green = bgr[1], red = bgr[2];
	if (screen->bytes == 2)
	{
		return ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3);
	}

	return (red << screen->red) | (green << screen->green) | (blue << screen->blue) | screen->opaque;
}

/* The memory of the framebuffer: write() is refused while the console is quiet. */
static void screen_map(struct screen *screen)
{
	const size_t page = (size_t)sysconf(_SC_PAGESIZE);
	const size_t size = (size_t)(screen->start + screen->height * screen->line + page - 1) / page * page;
	void *map = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, screen->fd, 0);
	screen->map      = (map == MAP_FAILED) ? NULL : map;
	screen->map_size = screen->map ? size : 0;
}

static int through_memory;

static int screen_put(const struct screen *screen, const uint8_t *from, size_t size, off_t at)
{
	if (fb_write(screen->fd, from, size, at) == (ssize_t)size)
	{
		return 1;
	}

	if (!screen->map || ((size_t)at + size > screen->map_size))
	{
		return 0;
	}

	memcpy(screen->map + at, from, size);
	through_memory = 1;
	return 1;
}

static int screen_get(const struct screen *screen, uint8_t *to, size_t size, off_t at)
{
	if (pread(screen->fd, to, size, at) == (ssize_t)size)
	{
		return 1;
	}

	if (!screen->map || ((size_t)at + size > screen->map_size))
	{
		return 0;
	}

	memcpy(to, screen->map + at, size);
	return 1;
}

static off_t screen_place(const struct screen *screen, uint32_t x, uint32_t y)
{
	return (off_t)(screen->start + y * screen->line + (uint64_t)x * screen->bytes);
}

static int fading = 256;             /* how much of the spinner is there, of 256 */

/* Row LINE of the picture with step FRAME of its spinner, WIDTH pixels from X on, as the framebuffer has them. */
static void row_convert(const struct screen *screen, const struct kite_cover *cover, uint32_t frame, uint32_t x,
	uint32_t line, uint32_t width, uint8_t *to)
{
	const struct kite_cover_header *head = cover->head;
	const uint8_t *still = cover->still + 4 * (size_t)head->width * line;
	const uint8_t *over  = NULL;
	const uint8_t *said  = words_row(line);
	if (head->spin_frames && (line >= head->spin_y) && (line - head->spin_y < head->spin_h))
	{
		over = cover->spin + 4 * (size_t)head->spin_w * ((size_t)head->spin_h * frame + (line - head->spin_y));
	}

	for (uint32_t at = x; at < x + width; at++, to += screen->bytes)
	{
		const int turning = over && (at >= head->spin_x) && (at - head->spin_x < head->spin_w);
		const uint8_t *from = turning ? over + 4 * (size_t)(at - head->spin_x) : still + 4 * (size_t)at;
		uint8_t mixed[4];
		if (turning && (fading < 256))
		{
			for (int i = 0; i < 4; i++)
			{
				const int before = still[4 * (size_t)at + (size_t)i];
				mixed[i] = (uint8_t)(before + (from[i] - before) * fading / 256);
			}

			from = mixed;
		} else if (said && (at >= words.head->x) && (at - words.head->x < words.head->w) &&
			said[at - words.head->x])
		{
			memset(mixed, said[at - words.head->x], sizeof(mixed));
			from = mixed;
		}

		const uint32_t pixel = screen_pixel(screen, from);
		if (screen->bytes == 2)
		{
			const uint16_t small = (uint16_t)pixel;
			memcpy(to, &small, 2);
		} else
		{
			memcpy(to, &pixel, 4);
		}
	}
}

/* The picture with step FRAME of its spinner, the part of it at X, Y. The spinner is in the rows as they are written,
 * so that its place is never seen without it.
 *
 * pwrite() and not a mapping: many DRM drivers bring to the screen at once what was written that way, and only every
 * 50 ms what was written into a mapping. They work out which part that is, and for one write of exactly one whole row
 * they get nothing (drm_fb_helper_memory_range_to_clip(): the end is column 0 of the next row; Linux 6.12). So rows
 * that follow each other in memory are written many at a time, never one. */
static int draw(const struct screen *screen, const struct kite_cover *cover, uint32_t frame, uint32_t x, uint32_t y,
	uint32_t width, uint32_t height)
{
	static uint8_t rows[ROWS_SIZE];
	const size_t length = (size_t)width * screen->bytes;
	const uint32_t most = (length == screen->line) ? (uint32_t)(sizeof(rows) / length) : 1;
	uint32_t count;
	for (uint32_t done = 0; done < height; done += count)
	{
		count = height - done;
		if (count > most)
		{
			count = (count == most + 1) ? most - (most > 1) : most;       /* one row is never left over */
		}

		for (uint32_t i = 0; i < count; i++)
		{
			row_convert(screen, cover, frame, x, y + done + i, width, rows + i * length);
		}

		if (!screen_put(screen, rows, count * length, screen_place(screen, x, y + done)))
		{
			return 0;
		}
	}

	/* What was written into the memory a driver finds out at its next look, up to 50 ms later: have it look now. */
	if (through_memory)
	{
		through_memory = 0;
		fsync(screen->fd);
	}

	return 1;
}

/* ------------------------------------------------------------------------------- is the picture still there? -- */

struct probes
{
	uint32_t count;
	uint32_t x[PROBES], y[PROBES], pixel[PROBES];
};

static void probe_add(struct probes *probes, uint32_t x, uint32_t y, uint32_t pixel)
{
	probes->x[probes->count]     = x;
	probes->y[probes->count]     = y;
	probes->pixel[probes->count] = pixel;
	probes->count++;
}

/* Pixels all over the picture, beside the spinner, each of another colour as far as there are any: what the console
 * leaves is one colour everywhere (black, or the one it was told), so some of them are wrong then, whichever it is.
 * The first is in the corner where the console would write. */
static void probes_choose(struct probes *probes, const struct screen *screen, const struct kite_cover *cover)
{
	const struct kite_cover_header *head = cover->head;
	probes->count = 0;
	for (uint32_t i = 0; (i < 8192) && (probes->count < PROBES); i++)
	{
		/* steps of the golden ratio in two dimensions: spread evenly however many are taken */
		const uint32_t x = i ? (uint32_t)(((uint64_t)(i * 3242174889u) * head->width) >> 32) : 1 % head->width;
		const uint32_t y = i ? (uint32_t)(((uint64_t)(i * 2447445414u) * head->height) >> 32) : 1 % head->height;
		if ((x >= head->spin_x) && (x - head->spin_x < head->spin_w) && (y >= head->spin_y) &&
			(y - head->spin_y < head->spin_h))
		{
			continue;
		}

		if (words.head && (y >= words.head->y) && (y - words.head->y < words.head->h))
		{
			continue;
		}

		const uint32_t pixel =
			screen_pixel(screen, cover->still + 4 * ((size_t)head->width * y + x)) & ~screen->opaque;
		int known = 0;
		for (uint32_t k = 0; k < probes->count; k++)
		{
			known = known || (probes->pixel[k] == pixel);
		}

		if (!known)
		{
			probe_add(probes, x, y, pixel);
		}
	}
}

/* A framebuffer that cannot be read counts as right: the alternative is to draw everything all the time. */
static int probes_right(const struct probes *probes, const struct screen *screen)
{
	for (uint32_t i = 0; i < probes->count; i++)
	{
		uint32_t pixel = 0;
		uint16_t small = 0;
		void *to = (screen->bytes == 2) ? (void*)&small : (void*)&pixel;
		if (screen_get(screen, to, screen->bytes, screen_place(screen, probes->x[i], probes->y[i])))
		{
			if ((((screen->bytes == 2) ? small : pixel) & ~screen->opaque) != probes->pixel[i])
			{
				return 0;
			}
		}
	}

	return 1;
}

/* ---------------------------------------------------------------------------------------------- a quiet console -- */

/* Set while the console is kept from drawing by this program; shared with the one of ours that waits. */
static int *quiet;
static int until_off;                /* it stays so: the computer is being switched off */

/* Whether it is so now. ON: 0 or 1. */
static int console_quiet(int fd, int on)
{
	char is = 0;
	if (fd < 0)
	{
		return 0;
	}

	if ((pread(fd, &is, 1, 0) != 1) || (is != '0' + on))
	{
		if ((pwrite(fd, on ? "1" : "0", 1, 0) != 1) || (pread(fd, &is, 1, 0) != 1))
		{
			return 0;
		}
	}

	if (is == '0' + on)
	{
		*quiet = on;
	}

	return is == '0' + on;
}

static int state_open(const char *device)
{
	char path[128];
	const char *name = strrchr(device, '/');
	if (!state_file && (graphics_folder >= 0) && name)
	{
		snprintf(path, sizeof(path), "%.64s/state", name + 1);
		return openat(graphics_folder, path, O_RDWR | O_CLOEXEC | O_NOCTTY);
	}

	snprintf(path, sizeof(path), "/sys/class/graphics/%.64s/state", name ? name + 1 : device);
	return open(state_file ? state_file : path, O_RDWR | O_CLOEXEC | O_NOCTTY);
}

/* ------------------------------------------------------------------------------------------------ whose turn -- */

/* One at a time, by two locks on the framebuffer itself: whoever may draw there may lock it, whichever user it is,
 * nothing is left behind, and a lock goes with its program. The one who draws holds the first; the one who wants to
 * draw takes the second, and the one who draws ends when it sees that. */
enum { DRAWS = 0, WANTS = 1 };

static int lock_call(int fd, int command, int place, short type, struct flock *lock)
{
	memset(lock, 0, sizeof(*lock));
	lock->l_type   = type;
	lock->l_whence = SEEK_SET;
	lock->l_start  = place;
	lock->l_len    = 1;
	return fcntl(fd, command, lock);
}

/* 0 only when somebody else has it. */
static int lock_take(int fd, int place)
{
	struct flock lock;
	return !lock_call(fd, F_OFD_SETLK, place, F_WRLCK, &lock) || ((errno != EAGAIN) && (errno != EACCES));
}

static int turn_take(int fd)
{
	struct flock lock;
	uint32_t waited = 0;
	while (!lock_take(fd, WANTS) && (waited < TURN))
	{
		pause_ms(2);
		waited += 2;
	}

	int mine = lock_take(fd, DRAWS);
	while (!mine && (waited < TURN))
	{
		pause_ms(2);
		waited += 2;
		mine = lock_take(fd, DRAWS);
	}

	lock_call(fd, F_OFD_SETLK, WANTS, F_UNLCK, &lock);
	return mine;
}

static int turn_over(int fd)
{
	struct flock lock;
	return !lock_call(fd, F_OFD_GETLK, WANTS, F_WRLCK, &lock) && (lock.l_type != F_UNLCK);
}

/* ------------------------------------------------------------------------------------------ who has the screen -- */

/* The terminal in front ("tty7"); empty when it cannot be told. FD: active_file. */
static void terminal_in_front(int fd, char name[16])
{
	const ssize_t length = (fd < 0) ? 0 : pread(fd, name, 15, 0);
	name[(length > 0) ? length : 0] = 0;
	name[strcspn(name, "\n")] = 0;
}

static int compositor_has_it(int fd)
{
	return (fb_ioctl(fd, ASK, NULL) < 0) && (errno == EBUSY);
}

/* A driver whose framebuffer nobody has asked for yet shows something else: ask for the mode it has. */
static void ask_for_it(int fd)
{
	struct fb_var_screeninfo var;
	memset(&var, 0, sizeof(var));
	if (!fb_ioctl(fd, FBIOGET_VSCREENINFO, &var))
	{
		var.activate = FB_ACTIVATE_NOW | FB_ACTIVATE_FORCE;
		fb_ioctl(fd, FBIOPUT_VSCREENINFO, &var);
	}
}

/* 1 when the screen is another one by now, 0 when its work is done. Draws until it is time to go. SCREEN is of COVER's size. OWN: the terminal that may come to the front besides the
 * one that is there. READY_FD is closed when the picture is in the framebuffer and stays there. ASK: the driver may
 * show something else yet (ask_for_it()). FADE: there was no spinner so far. */
static int show(struct screen screen, const struct kite_cover *cover, int active_fd, int state_fd, uint32_t limit,
	const char *own, int *ready_fd, pid_t keeper, int ask, int fade)
{
	const struct kite_cover_header *head = cover->head;
	const uint32_t step = head->spin_frames ? head->spin_ms : SLOWEST;
	struct probes probes;
	char front[16], first[16];
	const char *why = "its time is over";
	uint64_t now = now_ms();
	const uint64_t begun = now, end = now + (uint64_t)limit * 1000;
	uint64_t taken     = 0;            /* when a compositor took the screen from the console */
	uint64_t since     = 0;            /* when the console got it */
	/* What was drawn while a compositor had the screen is in the framebuffer's memory, as the probes see, but the
	 * kernel never carried it to the screen: stripes, then the spinner alone (filmed, 2026-12-27). So everything is
	 * drawn again when the console gets it, and while the kernel is still changing over. */
	size_t settled     = SETTLES;
	uint64_t away      = 0;            /* when another terminal came to the front, with --until-off */
	int whole          = 1;            /* everything is to be drawn */
	int hush           = screen.map && (state_fd >= 0);       /* keep the console from drawing */
	uint32_t shown = 0, again = 0;
	int asked = !ask, another = 0;
	uint64_t drawn = 0, since_said = now;
	int once_more = starting;          /* to be drawn again now that the console is quiet */
	char said[KEY] = {0};
	const int say_fd = (!starting || say_always) ? -1 : (access(say_file, W_OK) ? open(say_file, O_RDONLY | O_CLOEXEC) :
		open(say_file, O_RDWR | O_CLOEXEC));
	if (say_always)
	{
		key_set(said, say_always);
	}

	if (!hush)
	{
		console_quiet(state_fd, 0);                /* whoever had it so: this one draws by write() */
		*quiet = 0;
	}

	probes_choose(&probes, &screen, cover);
	terminal_in_front(active_fd, first);
	for (; now < end; now = now_ms())
	{
		if (turn_over(screen.fd))
		{
			struct stat st;
			if (*quiet && ((fstat(state_fd, &st) < 0) || !(st.st_mode & S_IWGRP)))
			{
				console_quiet(state_fd, 0);        /* root's alone: the newer one could not end it */
			}

			*quiet = 0;                /* the newer one keeps it quiet, and sees to it that it ends */
			note("splash %d: a newer one goes on", (int)getpid());
			if (say_fd >= 0)
			{
				close(say_fd);
			}

			return 0;
		}

		if ((keeper > 0) && (getppid() != keeper))
		{
			why = "the one that waits for it is gone";
			break;
		}

		if (compositor_has_it(screen.fd))
		{
			if (since && !taken)
			{
				taken = now;
				note("splash %d: a compositor has the screen, %d ms after the console got it, drawn again %u times",
					(int)getpid(), (int)(now - since), again);
			}

			if (taken && *quiet && !until_off)
			{
				console_quiet(state_fd, 0);
				hush = 0;
			}

			if (taken && (now - taken >= AFTER))
			{
				why = "a compositor shows its own";
				if ((say_fd >= 0) && (pwrite(say_fd, "over\n", 5, 0) != 5))
				{
					/* not allowed: the next one may say a little early that it takes long */
				}

				break;
			}
		} else
		{
			if (!since || taken)
			{
				note("splash %d: the console has the screen, %s", (int)getpid(), *quiet ? "quiet" : "drawing");
				since = now;
				again = 0;
				whole = 1;
				settled = starting ? SETTLES : 0;  /* (a phone's: no compositor before it; ONCE_MORE is enough) */
			}

			taken = 0;
			if ((settled < SETTLES) && (now - since >= settle_at[settled]))
			{
				whole = 1;
				settled++;
			}
		}

		if (hush && !until_off && (now - begun >= quiet_for))
		{
			why = "no compositor came";
			break;
		}

		struct screen is;
		if (!screen_read(&is, screen.fd) || (is.width != head->width) || (is.height != head->height) ||
			(is.bytes != screen.bytes) || (is.red != screen.red) || (is.green != screen.green) ||
			(is.blue != screen.blue) || (is.line != screen.line))
		{
			why = "the screen is another one";
			another = 1;
			break;
		}

		is.map      = screen.map;
		is.map_size = screen.map_size;
		screen = is;
		const uint32_t frame = kite_cover_frame(cover, now);
		uint64_t cost = 0;                 /* ms for a step of the spinner */
		fading = (fade && (now - begun < FADE_IN)) ? (int)((now - begun) * 256 / FADE_IN) : 256;
		const int to_say = starting ? words_now(say_fd, said, &since_said, now, begun) : -1;
		const int said_other = to_say != words.shown;
		if (!strncmp(said, "end", KEY))
		{
			why = "it was told to";
			break;
		}

		words.shown = to_say;
		if (!whole && !probes_right(&probes, &screen))
		{
			whole = 1;
			again++;
		}

		terminal_in_front(active_fd, front);       /* right before drawing */
		if (strcmp(front, first))
		{
			if (strcmp(front, own))
			{
				/* Plymouth's shutdown screen, which takes the screen in a moment, or a person who wants to read? */
				if (until_off && !compositor_has_it(screen.fd) && (!away || (now - away < AWAY)))
				{
					away = away ? away : now;
					pause_ms(TICK);
					continue;
				}

				why = "another terminal is in front";
				break;
			}

			strcpy(first, own);
			own = "";
		}

		away = 0;
		if (whole)
		{
			whole = !draw(&screen, cover, frame, 0, 0, head->width, head->height);
			shown = frame;
			drawn = now;
		} else if ((frame != shown) && head->spin_w && head->spin_h)
		{
			const uint64_t from = now_ms();
			draw(&screen, cover, frame, head->spin_x, head->spin_y, head->spin_w, head->spin_h);
			cost  = now_ms() - from;
			shown = frame;
		}

		if (!whole && said_other && words.head)
		{
			draw(&screen, cover, frame, words.head->x, words.head->y, words.head->w, words.head->h);
		}

		/* (With --until-off a compositor that takes the screen may wake the console: the shutdown was called off.) */
		if (hush && !whole && !taken && !console_quiet(state_fd, 1))
		{
			hush = 0;
		}

		if (once_more && !whole)
		{
			once_more = 0;             /* a line the console has written meanwhile may be where nobody looks */
			whole   = *quiet;
		}

		/* Only when the console is quiet: a mode that is set is its time to clear the screen (image test, 2026-12-26) */
		if (!whole && !asked && (now - drawn >= COPIED))
		{
			asked = 1;
			ask_for_it(screen.fd);
		}

		if ((*ready_fd >= 0) && !whole && asked && probes_right(&probes, &screen))
		{
			note("splash %d: the picture is there after %d ms, the console %s", (int)getpid(),
				(int)(now_ms() - begun), *quiet ? "is kept from drawing" : "may draw over it");
			close(*ready_fd);
			*ready_fd = -1;
			continue;                  /* look once more at once: the console may just have drawn */
		}

		uint64_t rest = step - now_ms() % step;
		rest = (rest > SLOWEST) ? SLOWEST : rest;
		if (starting && (cost * SHARE > rest))
		{
			rest = (cost * SHARE > 4 * SLOWEST) ? 4 * SLOWEST : cost * SHARE;
		}

		/* (a phone's start is long, and nobody else draws there: no look between two steps of the spinner) */
		pause_ms((!taken && !(starting && *quiet) && (rest > TICK)) ? TICK : rest);
	}

	if (!compositor_has_it(screen.fd))
	{
		/* (With --until-off as well: whoever is still here after two minutes, or looks at another terminal, wants to
		 * read what the computer is waiting for.) */
		console_quiet(state_fd, 1);        /* from 1 to 0 the console draws its text anew, over the picture */
	} else if (until_off)
	{
		*quiet = 0;                        /* the shutdown screen has it: nobody gives it back */
	}

	if (*quiet)
	{
		console_quiet(state_fd, 0);
	}

	if (say_fd >= 0)
	{
		close(say_fd);
	}

	note("splash %d: ends, %s", (int)getpid(), why);
	return another;
}

/* 1: this screen is not one for the picture, or it has become another one. */
static int splash_once(const char *pattern, const char *device, uint32_t limit, unsigned next, int *ready_fd,
	pid_t keeper, int first_of_all)
{
	char path[PATTERN_MAX + 32], front[16], own[16], coming[16] = "";
	struct screen screen;
	struct kite_cover cover;
	int another = 1;
	const int fd = openat(dev_folder, (dev_folder < 0) ? device : strrchr(device, '/') + 1,
		O_RDWR | O_CLOEXEC | O_NOCTTY | O_NONBLOCK);
	const int active_fd = open(active_file, O_RDONLY | O_CLOEXEC);
	const int state_fd  = state_open(device);
	const char *vt = getenv("XDG_VTNR");               /* this session's terminal, from greetd */
	terminal_in_front(active_fd, front);
	snprintf(own, sizeof(own), "tty%.8s", vt ? vt : "");
	if (next)
	{
		snprintf(coming, sizeof(coming), "tty%u", next & 63u);
	}

	if ((fd >= 0) && vt && front[0] && strcmp(front, own))
	{
		another = 0;                               /* somebody else's terminal is in front */
	} else if ((fd >= 0) && screen_read(&screen, fd) &&
		splash_path(path, sizeof(path), pattern, screen.width, screen.height) && kite_cover_open(&cover, path))
	{
		/* The older one hands over a quiet console and forgets it. From here on it is this one's to end, also should it
		 * die before it has drawn, or get no turn: its keeper sees to that (a console that draws loses nothing by it;
		 * an older one that goes on makes it quiet again). */
		*quiet = 1;
		if ((cover.head->width == screen.width) && (cover.head->height == screen.height))
		{
			another = 0;
			if (starting)
			{
				char beside[PATTERN_MAX];
				const char *name = strrchr(pattern, '/') + 1;
				snprintf(beside, sizeof(beside), "%.*swords-%%ux%%u.words", (int)(name - pattern), pattern);
				if (splash_path(path, sizeof(path), beside, screen.width, screen.height))
				{
					words_open(path, screen.width, screen.height);
				}
			}

			const int nobody = starting && !turn_over(fd) && lock_take(fd, DRAWS);
			if (turn_take(fd))
			{
				screen_map(&screen);
				another = show(screen, &cover, active_fd, state_fd, limit, coming, ready_fd, keeper,
					nobody, nobody && first_of_all);
				if (screen.map)
				{
					munmap(screen.map, screen.map_size);
				}
			}

			words_close();
		}

		kite_cover_close(&cover);
	}

	if (state_fd >= 0)
	{
		close(state_fd);
	}

	if (active_fd >= 0)
	{
		close(active_fd);
	}

	if (fd >= 0)
	{
		close(fd);
	}

	return another;
}

static void splash(const char *pattern, const char *device, uint32_t limit, unsigned next, int ready_fd,
	pid_t keeper)
{
	const uint64_t begun = now_ms();
	uint64_t since = begun;    /* when there was a screen for the picture last */
	int first_of_all = 1;
	for (;;)
	{
		const uint64_t from = now_ms(), gone = (from - begun) / 1000;
		const int another = splash_once(pattern, device, limit - (uint32_t)gone, next, &ready_fd, keeper, first_of_all);
		const uint64_t now = now_ms();
		if (!starting || !another || ((now - begun) / 1000 >= limit) || ((keeper > 0) && (getppid() != keeper)))
		{
			return;
		}

		if (now - from > 50)       /* it was shown for a while */
		{
			since = now;
			first_of_all = 0;
		}

		if (now - since > START_WAIT)
		{
			note("splash %d: ends, there is no screen it has a picture for", (int)getpid());
			return;
		}

		pause_ms(SLOWEST / 4);
	}
}

#ifndef KITE_SPLASH_TEST
static void awake(int number)
{
	(void)number;                                      /* only so that waitpid() returns */
}

static void quit(int number)
{
	(void)number;
	_exit(0);
}

static int usage(void)
{
	fputs("usage: kite-splash /DIR/NAME-%ux%u.cover [--limit SECONDS] [--fb /dev/fb0] [--vt NUMBER] [--until-off]\n"
		"                   [--start [--say WORD]]\n", stderr);
	return 2;
}

int main(int argc, char **argv)
{
	const char *pattern = NULL, *device = "/dev/fb0";
	unsigned long limit = 0, next = 0;
	char path[PATTERN_MAX + 32];
	for (int i = 1; i < argc; i++)
	{
		if (!strcmp(argv[i], "--limit") && (i + 1 < argc))
		{
			char *rest = NULL;
			limit = strtoul(argv[++i], &rest, 10);
			if ((argv[i][0] < '0') || (argv[i][0] > '9') || *rest || !limit || (limit > 3600))
			{
				return usage();
			}
		} else if (!strcmp(argv[i], "--vt") && (i + 1 < argc))
		{
			char *rest = NULL;
			next = strtoul(argv[++i], &rest, 10);
			if ((argv[i][0] < '1') || (argv[i][0] > '9') || *rest || (next > 63))
			{
				return usage();
			}
		} else if (!strcmp(argv[i], "--until-off"))
		{
			until_off = 1;
		} else if (!strcmp(argv[i], "--start"))
		{
			starting = 1;
		} else if (!strcmp(argv[i], "--say") && (i + 1 < argc) && (strlen(argv[i + 1]) < KEY))
		{
			say_always = argv[++i];
		} else if (!strcmp(argv[i], "--fb") && (i + 1 < argc) && (argv[i + 1][0] == '/'))
		{
			device = argv[++i];
		} else if (!pattern && (argv[i][0] == '/'))
		{
			pattern = argv[i];
		} else
		{
			return usage();
		}
	}

	if (!pattern || !splash_path(path, sizeof(path), pattern, 1, 1) || (say_always && !starting))
	{
		return usage();
	}

	if (!limit)
	{
		limit = starting ? START_LIMIT : LIMIT;
	}

	if (starting)
	{
		quiet_for  = (uint32_t)limit * 1000;
		keeper_for = (uint32_t)limit + 5;
	}

	/* Its starter goes on when the other end of this is closed: the picture is there, or there will be none. */
	int ready[2];
	if (pipe(ready))
	{
		return 1;
	}

	/* Twice, so that it is nobody's child and leads no session that could get a terminal. */
	for (int i = 0; i < 2; i++)
	{
		const pid_t child = fork();
		if (child)
		{
			struct pollfd wait = {ready[0], POLLIN, 0};
			close(ready[1]);
			if (!i && (child > 0))
			{
				poll(&wait, 1, READY);
			}

			_exit((child < 0) ? 1 : 0);
		}

		if (!i)
		{
			setsid();
		}
	}

	if (chdir("/"))
	{
		return 1;
	}

	const int gone = fcntl(ready[1], F_DUPFD, 10);
	if (gone < 0)
	{
		return 1;
	}

	if (close_range(0, (unsigned)gone - 1, 0) || close_range((unsigned)gone + 1, ~0u, 0))
	{
		for (int fd = 0; fd < 1024; fd++)
		{
			if (fd != gone)
			{
				close(fd);
			}
		}
	}

	for (int fd = 0; fd < 3; fd++)                     /* nothing else ever becomes 0, 1 or 2 */
	{
		if (open("/dev/null", O_RDWR) < 0)
		{
			return 1;
		}
	}

	note = to_journal;
	if (starting)
	{
		snprintf(path, sizeof(path), "%.*s", (int)(strrchr(device, '/') - device + 1), device);
		dev_folder      = open(path, O_PATH | O_DIRECTORY | O_CLOEXEC);
		graphics_folder = open("/sys/class/graphics", O_PATH | O_DIRECTORY | O_CLOEXEC);
		kernel_log      = open("/dev/kmsg", O_WRONLY | O_CLOEXEC | O_NOCTTY);
		note = (kernel_log < 0) ? to_journal : to_kernel;
	}

	quiet = mmap(NULL, sizeof(*quiet), PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
	if (quiet == MAP_FAILED)
	{
		return 1;
	}

	/* This one only waits: whatever ends the one that draws, the console draws again. Should this one be ended, the
	 * other notices. */
	const pid_t keeper = getpid();
	const pid_t child  = fork();
	if (child < 0)
	{
		return 1;
	}

	if (child)
	{
		int status = 0;
		close(gone);
		signal(SIGTERM, SIG_IGN);
		signal(SIGHUP, SIG_IGN);
		signal(SIGINT, SIG_IGN);
		const struct sigaction once = {.sa_handler = awake};
		sigaction(SIGALRM, &once, NULL);           /* without SA_RESTART */
		alarm(until_off ? (unsigned)limit + KEEPER : keeper_for);
		while ((waitpid(child, &status, 0) < 0) && (errno == EINTR))
		{
			if (*quiet)                        /* it should have ended that long ago: it stands still */
			{
				kill(child, SIGKILL);
			}
		}

		if (*quiet && !until_off)              /* (ended with everything else while the computer goes off: no text) */
		{
			console_quiet(state_open(device), 0);
			if (WIFSIGNALED(status))
			{
				note("splash %d: died (signal %d); the console draws again", (int)child, WTERMSIG(status));
			}
		}

		return 0;
	}

	signal(SIGBUS, quit);                              /* the file was cut short while it is in use */
	splash(pattern, device, (uint32_t)limit, (unsigned)next, gone, keeper);
	return 0;
}
#endif
