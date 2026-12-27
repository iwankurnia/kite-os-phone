/* Checks kite-splash.c with an ordinary file for a framebuffer and stand-ins for the kernel's answers: which name a
 * pattern gives, which framebuffers it takes, every byte it draws, that it draws again what the console cleared, and
 * when it ends. Exit status 0 when every case holds; each failure is printed. Takes about eight seconds. */
#define WIDTH 200u
#define HEIGHT 120u
#define AFTER 300u
#define QUIET 600u
#define AWAY 250u
#define ROWS_SIZE ((HEIGHT - 1) * WIDTH * 4)      /* one row less than the picture has */
#define KITE_SPLASH_TEST
#include "kite-splash.c"

#define SPIN_X 61u
#define SPIN_Y 33u
#define SPIN_W 21u
#define SPIN_H 17u
#define FRAMES 5u
#define STEP 20u

static int failures = 0;
static char folder[] = "/tmp/kite-splash-XXXXXX";

static void expect(int ok, const char *what)
{
	if (!ok)
	{
		fprintf(stderr, "FAIL: %s\n", what);
		failures++;
	}
}

/* ----------------------------------------------------------------------------------------------- stand-ins -- */

/* Shared with the kite-splash that runs in a child. */
struct kernel
{
	struct fb_var_screeninfo var;
	struct fb_fix_screeninfo fix;
	int master;                 /* a compositor is DRM master */
	int broken;                 /* not a framebuffer */
	int refused;                /* so often was it asked for its size while it was none */
	int asked;                  /* for its mode (FBIOPUT_VSCREENINFO) */
	int aloud;                  /* while the console could draw */
	int lone_rows;              /* writes of exactly one whole row: DRM's framebuffers lose them */
};

static volatile struct kernel *kernel;
static int state_is(void);

static int fake_ioctl(int fd, unsigned long request, void *data)
{
	(void)fd;
	if ((request == FBIOPUT_VSCREENINFO) && !kernel->broken && !kernel->master)
	{
		kernel->asked++;
		kernel->aloud += state_is() != '1';
		return 0;
	}

	if (kernel->broken || ((request != FBIOGET_VSCREENINFO) && (request != FBIOGET_FSCREENINFO)))
	{
		kernel->refused += request == FBIOGET_VSCREENINFO;
		errno = (kernel->master && !kernel->broken) ? EBUSY : ENOTTY;
		return -1;
	}

	const struct kernel copy = *(const struct kernel*)(uintptr_t)kernel;
	if (request == FBIOGET_VSCREENINFO)
	{
		memcpy(data, &copy.var, sizeof(copy.var));
	} else
	{
		memcpy(data, &copy.fix, sizeof(copy.fix));
	}

	return 0;
}

/* The framebuffer's "state": '1' while the console is kept from drawing; writes are refused then, as in the kernel. */
static char state_path[64];

static void state_set(const char *value)
{
	const int fd = open(state_path, O_WRONLY | O_CREAT, 0660);
	if ((fd < 0) || (pwrite(fd, value, 2, 0) != 2))
	{
		perror(state_path);
	}

	close(fd);
}

static int state_is(void)
{
	char is    = 0;
	const int fd = open(state_path, O_RDONLY);
	if (pread(fd, &is, 1, 0) != 1)
	{
		is = 0;
	}

	close(fd);
	return is;
}

static int state_soon(char wanted)
{
	for (int i = 0; i < 400; i++)
	{
		if (state_is() == wanted)
		{
			return 1;
		}

		pause_ms(5);
	}

	return 0;
}

static void silent(const char *format, ...)
{
	(void)format;
}

static ssize_t counting_write(int fd, const void *data, size_t length, off_t at)
{
	if (state_is() == '1')
	{
		errno = EPERM;
		return -1;
	}

	const size_t line = kernel->fix.line_length;
	kernel->lone_rows += (length == line) && !((size_t)at % line);
	return pwrite(fd, data, length, at);
}

/* The visible part begins at 8, 3 and the rows are longer than the screen is wide. */
static void framebuffer(uint32_t bits, uint32_t red, uint32_t green, uint32_t blue)
{
	struct kernel k;
	memset(&k, 0, sizeof(k));
	k.var.xres = WIDTH;
	k.var.yres = HEIGHT;
	k.var.xres_virtual   = WIDTH + 16;
	k.var.yres_virtual   = HEIGHT + 8;
	k.var.xoffset        = 8;
	k.var.yoffset        = 3;
	k.var.bits_per_pixel = bits;
	k.var.red.offset     = red;
	k.var.green.offset   = green;
	k.var.blue.offset    = blue;
	k.var.red.length     = k.var.blue.length = (bits == 16) ? 5 : 8;
	k.var.green.length   = (bits == 16) ? 6 : 8;
	k.fix.type        = FB_TYPE_PACKED_PIXELS;
	k.fix.visual      = FB_VISUAL_TRUECOLOR;
	k.fix.line_length = (WIDTH + 16) * bits / 8 + 64;
	k.fix.smem_len    = k.fix.line_length * (HEIGHT + 8);
	*(struct kernel*)(uintptr_t)kernel = k;
}

/* -------------------------------------------------------------------------------------------------- pictures -- */

/* A pixel of picture SEED: B, G, R; FRAME < 0: the still one. */
static void colour(uint32_t seed, int frame, uint32_t x, uint32_t y, uint8_t bgr[3])
{
	const uint32_t n = (x * 7919u + y * 104729u + seed * 31u + (uint32_t)(frame + 1) * 1299709u) * 2654435761u;
	bgr[0] = (uint8_t)(16 + (n >> 24) % 200);
	bgr[1] = (uint8_t)(16 + ((n >> 16) & 255) % 200);
	bgr[2] = (uint8_t)(16 + ((n >> 8) & 255) % 200);
}

static void write_cover(const char *name, uint32_t seed, struct kite_cover_header head, long less)
{
	char path[128];
	snprintf(path, sizeof(path), "%s/%s", folder, name);
	FILE *f = fopen(path, "wb");
	fwrite(&head, sizeof(head), 1, f);
	for (uint32_t y = 0; y < HEIGHT; y++)
	{
		for (uint32_t x = 0; x < WIDTH; x++)
		{
			uint8_t bgr[4] = {0, 0, 0, 0};
			colour(seed, -1, x, y, bgr);
			fwrite(bgr, 4, 1, f);
		}
	}

	for (uint32_t i = 0; i < FRAMES * SPIN_W * SPIN_H; i++)
	{
		uint8_t bgr[4] = {0, 0, 0, 0};
		const uint32_t in = i % (SPIN_W * SPIN_H);
		colour(seed, (int)(i / (SPIN_W * SPIN_H)), SPIN_X + in % SPIN_W, SPIN_Y + in / SPIN_W, bgr);
		fwrite(bgr, 4, 1, f);
	}

	fflush(f);
	if (less && ftruncate(fileno(f), ftell(f) - less))
	{
		perror("ftruncate");
	}

	fclose(f);
}

static struct kite_cover_header header(void)
{
	struct kite_cover_header head = {{0}, WIDTH, HEIGHT, SPIN_X, SPIN_Y, SPIN_W, SPIN_H, FRAMES, STEP};
	memcpy(head.magic, KITE_COVER_MAGIC, 8);
	return head;
}

static uint8_t *memory;             /* what is in the framebuffer */
static size_t memory_size;
static char fb_path[64];
static char active_path[64];

static void front(const char *terminal)
{
	const int fd = open(active_path, O_WRONLY | O_CREAT, 0600);
	if ((fd < 0) || (pwrite(fd, terminal, strlen(terminal), 0) < 0))
	{
		perror(active_path);
	}

	close(fd);
}

/* The spinner's step the framebuffer shows, everything around it being picture SEED and what is not visible still
 * 0xee; -1: anything else. */
static int shows(uint32_t seed)
{
	const struct kernel k = *(const struct kernel*)(uintptr_t)kernel;
	const uint32_t bytes  = k.var.bits_per_pixel / 8;
	const size_t line     = k.fix.line_length;
	int step = -1;
	for (uint32_t frame = 0; frame < FRAMES; frame++)
	{
		int right = 1;
		for (size_t at = 0; right && (at < k.fix.smem_len); at += bytes)
		{
			const uint32_t y = (uint32_t)(at / line), in = (uint32_t)(at % line) / bytes;
			uint32_t is = 0, wanted = (bytes == 2) ? 0xeeeeu : 0xeeeeeeeeu;
			memcpy(&is, memory + at, bytes);
			const uint32_t left = k.var.xoffset, top = k.var.yoffset;
			if ((y >= top) && (y < HEIGHT + top) && (in >= left) && (in < WIDTH + left))
			{
				const uint32_t px = in - left, py = y - top;
				const int turning = (px >= SPIN_X) && (px < SPIN_X + SPIN_W) && (py >= SPIN_Y) &&
					(py < SPIN_Y + SPIN_H);
				uint8_t bgr[3];
				colour(seed, turning ? (int)frame : -1, px, py, bgr);
				wanted = (bytes == 2) ?
					(uint32_t)(((bgr[2] >> 3) << 11) | ((bgr[1] >> 2) << 5) | (bgr[0] >> 3)) :
					(0xffffffffu & ~((0xffu << k.var.red.offset) | (0xffu << k.var.green.offset) |
					(0xffu << k.var.blue.offset))) | ((uint32_t)bgr[2] << k.var.red.offset) |
					((uint32_t)bgr[1] << k.var.green.offset) | ((uint32_t)bgr[0] << k.var.blue.offset);
			}

			right = is == wanted;
		}

		if (right)
		{
			step = (int)frame;
		}
	}

	return step;
}

/* It may be drawing at this moment: a few tries. */
static int shows_soon(uint32_t seed, int not_step)
{
	for (int i = 0; i < 200; i++)
	{
		const int step = shows(seed);
		if ((step >= 0) && (step != not_step))
		{
			return step;
		}

		pause_ms(5);
	}

	return -1;
}

static int untouched(void)
{
	for (size_t i = 0; i < memory_size; i++)
	{
		if (memory[i] != 0xee)
		{
			return 0;
		}
	}

	return 1;
}

static unsigned coming = 0;          /* --vt */
static int ready_fd = -1;

static pid_t start(const char *name, uint32_t limit)
{
	char pattern[128];
	snprintf(pattern, sizeof(pattern), "%s/%s-%%ux%%u.cover", folder, name);
	const pid_t child = fork();
	if (!child)
	{
		quiet = mmap(NULL, sizeof(*quiet), PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
		splash(pattern, fb_path, limit, coming, ready_fd, 0);
		_exit(0);
	}

	return child;
}

/* Milliseconds until CHILD ended, or -1 when that was not within MOST. */
static int ended(pid_t child, int most)
{
	const uint64_t from = now_ms();
	for (;;)
	{
		int status = 0;
		if (waitpid(child, &status, WNOHANG) == child)
		{
			expect(WIFEXITED(status) && !WEXITSTATUS(status), "it ends in good order");
			return (int)(now_ms() - from);
		}

		if (now_ms() - from > (uint64_t)most)
		{
			kill(child, SIGKILL);
			waitpid(child, &status, 0);
			return -1;
		}

		pause_ms(2);
	}
}

/* ----------------------------------------------------------------------------------------------------- cases -- */

static void names(void)
{
	char path[64];
	expect(splash_path(path, sizeof(path), "/a/b-%ux%u.cover", 1920, 1080) && !strcmp(path, "/a/b-1920x1080.cover"),
		"the size in the name");
	const char *bad[] = {"", "a-%ux%u", "/a/b.cover", "/a/%u", "/a/%ux%u-%ux%u", "/a/%s-%ux%u", "/a/%ux%u%n", "/%",
		"/a/%ux%d", "/a/%%ux%u"};
	for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); i++)
	{
		expect(!splash_path(path, sizeof(path), bad[i], 1, 1), bad[i]);
	}

	expect(!splash_path(path, 12, "/a/b-%ux%u.cover", 1920, 1080), "a name that does not fit");
}

static void framebuffers(void)
{
	struct screen screen;
	framebuffer(32, 16, 8, 0);
	expect(screen_read(&screen, 0) && (screen.start == 3 * screen.line + 8 * 4) && (screen.opaque == 0xff000000u),
		"32 bits: B, G, R, unused");
	kernel->var.bits_per_pixel = 24;
	expect(!screen_read(&screen, 0), "24 bits: no");
	framebuffer(32, 16, 8, 0);
	kernel->var.red.length = 10;
	expect(!screen_read(&screen, 0), "ten bits a colour: no");
	framebuffer(32, 16, 8, 0);
	kernel->var.green.offset = 16;
	expect(!screen_read(&screen, 0), "two colours in one place: no");
	framebuffer(32, 16, 8, 0);
	kernel->var.red.offset = 200;
	expect(!screen_read(&screen, 0), "a colour outside the pixel: no");
	framebuffer(16, 10, 5, 0);
	expect(!screen_read(&screen, 0), "5-5-5: no");
	framebuffer(32, 16, 8, 0);
	kernel->fix.line_length = WIDTH * 4;
	expect(!screen_read(&screen, 0), "rows that end before the visible part does: no");
	framebuffer(32, 16, 8, 0);
	kernel->var.yoffset = 9;
	expect(!screen_read(&screen, 0), "below the end of the memory: no");
	framebuffer(32, 16, 8, 0);
	kernel->fix.visual = FB_VISUAL_PSEUDOCOLOR;
	expect(!screen_read(&screen, 0), "a palette: no");
	framebuffer(32, 16, 8, 0);
	kernel->var.xres = 0;
	expect(!screen_read(&screen, 0), "no size: no");
	framebuffer(32, 16, 8, 0);
	kernel->broken = 1;
	expect(!screen_read(&screen, 0), "not a framebuffer: no");
}

static void blank(int value)
{
	memset(memory, value, memory_size);
}

/* What the console does: the visible part in one colour. */
static void console_clears(int value)
{
	const struct kernel k = *(const struct kernel*)(uintptr_t)kernel;
	const uint32_t bytes  = k.var.bits_per_pixel / 8;
	for (uint32_t y = k.var.yoffset; y < HEIGHT + k.var.yoffset; y++)
	{
		memset(memory + y * k.fix.line_length + k.var.xoffset * bytes, value, WIDTH * bytes);
	}
}

static void every_byte(uint32_t bits, uint32_t red, uint32_t green, uint32_t blue, int tight, const char *what)
{
	framebuffer(bits, red, green, blue);
	if (tight)                                      /* rows that follow each other without a gap */
	{
		kernel->var.xoffset     = 0;
		kernel->var.xres_virtual = WIDTH;
		kernel->fix.line_length = WIDTH * bits / 8;
		kernel->fix.smem_len    = kernel->fix.line_length * (HEIGHT + 8);
	}

	blank(0xee);
	const pid_t child = start("a", 10);
	const int first = shows_soon(1, -1);
	expect(first >= 0, what);
	expect(shows_soon(1, first) >= 0, "the spinner turns");
	console_clears(0);
	expect(shows_soon(1, -1) >= 0, "drawn again after the console cleared it");
	console_clears(0x55);
	expect(shows_soon(1, -1) >= 0, "drawn again after the console cleared it to another colour");
	expect(!kernel->lone_rows, "no row is written by itself");
	kill(child, SIGTERM);
	waitpid(child, NULL, 0);
}

/* A picture that is one colour but for a small part, and the console clears to that colour. */
static void probing(void)
{
	static uint8_t pixels[4 * WIDTH * HEIGHT];
	const struct kite_cover_header head = header();
	const struct kite_cover cover = {&head, pixels, pixels, sizeof(pixels)};
	struct screen screen;
	struct probes probes;
	framebuffer(32, 16, 8, 0);
	screen_read(&screen, 0);
	memset(pixels, 0x33, sizeof(pixels));
	probes_choose(&probes, &screen, &cover);
	expect(probes.count == 1, "one colour: one place to look at");
	for (uint32_t y = 90; y < 106; y++)
	{
		memset(pixels + 4 * (WIDTH * y + 90), 0x99, 4 * 20);
	}

	probes_choose(&probes, &screen, &cover);
	expect((probes.count == 2) && (probes.pixel[0] != probes.pixel[1]), "a small part of another colour is found");
	expect((probes.x[0] == 1) && (probes.y[0] == 1), "the corner is looked at");
}

static void ends(void)
{
	framebuffer(32, 16, 8, 0);
	blank(0xee);

	/* the login screen's compositor still has it, then the console, then the desktop's */
	kernel->master = 1;
	pid_t child = start("a", 10);
	expect(shows_soon(1, -1) >= 0, "drawn while a compositor still has the screen");
	pause_ms(400);
	expect(!waitpid(child, NULL, WNOHANG), "waits for the console");
	kernel->master = 0;
	console_clears(0);
	expect(shows_soon(1, -1) >= 0, "drawn when the console gets the screen");
	pause_ms(50);
	kernel->master = 1;
	const int step = shows_soon(1, -1);
	expect(shows_soon(1, step) >= 0, "the spinner goes on until the compositor's first frame");
	expect(ended(child, 3000) >= 0, "ends after the compositor has the screen");

	/* somebody goes to another terminal (blank first: what the last one drew must not count as this one's) */
	kernel->master = 0;
	blank(0xee);
	child = start("a", 10);
	expect(shows_soon(1, -1) >= 0, "drawn");
	front("tty2\n");
	expect(ended(child, 3000) >= 0, "ends when another terminal comes to the front");
	console_clears(0);
	pause_ms(50);
	expect(shows(1) < 0, "and leaves that alone");
	setenv("XDG_VTNR", "7", 1);
	blank(0xee);
	expect((ended(start("a", 10), 3000) >= 0) && untouched(), "another terminal is in front already: nothing");
	front("tty7\n");

	/* the newer one wins */
	child = start("a", 10);
	expect(shows_soon(1, -1) >= 0, "drawn");
	const pid_t newer = start("b", 10);
	expect(ended(child, 3000) >= 0, "ends when another kite-splash starts");
	expect(shows_soon(2, -1) >= 0, "and that one draws");
	pause_ms(100);
	expect(shows_soon(2, -1) >= 0, "and nobody else");
	kill(newer, SIGTERM);
	waitpid(newer, NULL, 0);

	/* nothing happens at all */
	const int limit = ended(start("a", 1), 4000);
	expect(limit >= 900, "ends at the limit, not before");

	/* the screen changes its size */
	child = start("a", 10);
	expect(shows_soon(1, -1) >= 0, "drawn");
	kernel->var.xres = WIDTH - 1;
	expect(ended(child, 3000) >= 0, "ends when the size is another one");
}

/* The console is kept from drawing only while it has the screen between two compositors. */
static void quiet_console(void)
{
	framebuffer(32, 16, 8, 0);
	front("tty7\n");
	blank(0xee);
	state_set("0\n");

	/* from one compositor to the next */
	int ready[2];
	char none;
	kernel->master = 1;
	expect(!pipe(ready), "a pipe");
	ready_fd = ready[1];
	pid_t child = start("a", 10);
	close(ready[1]);
	ready_fd = -1;
	expect((read(ready[0], &none, 1) == 0) && (state_is() == '1') && (shows_soon(1, -1) >= 0),
		"its starter goes on when the picture is there and the console quiet");
	close(ready[0]);
	kernel->master = 0;
	pause_ms(60);
	const int step = shows_soon(1, -1);
	expect((state_is() == '1') && (step >= 0) && (shows_soon(1, step) >= 0), "the spinner turns through the memory");
	state_set("0\n");
	console_clears(0);
	expect(state_soon('1') && (shows_soon(1, -1) >= 0), "quiet and drawn again when somebody woke the console");
	kernel->master = 1;
	expect(state_soon('0'), "the console may draw again once a compositor has the screen");
	expect(ended(child, 3000) >= 0, "and it ends");

	/* no compositor comes */
	kernel->master = 0;
	child = start("a", 10);
	expect(state_soon('1'), "quiet");
	pause_ms(300);
	expect(state_is() == '1', "for a while");
	expect((ended(child, 3000) >= 0) && (state_is() == '0'), "but not for ever: the console has the screen then");

	/* a newer one takes over, and ends it */
	child = start("a", 10);
	expect(state_soon('1'), "quiet");
	const pid_t newer = start("b", 10);
	expect(ended(child, 3000) >= 0, "the older one ends");
	expect(state_soon('1'), "the newer one keeps it quiet");
	expect((ended(newer, 3000) >= 0) && (state_is() == '0'), "and ends that itself");

	/* somebody goes to another terminal; the login page's own terminal is not somebody */
	unsetenv("XDG_VTNR");
	coming = 7;
	front("tty1\n");
	blank(0xee);
	child = start("a", 10);
	expect(state_soon('1'), "quiet");
	front("tty7\n");
	pause_ms(100);
	expect(!waitpid(child, NULL, WNOHANG) && (state_is() == '1'), "the terminal it was told of comes to the front");
	front("tty2\n");
	expect((ended(child, 3000) >= 0) && (state_is() == '0'), "another one: the console draws");
	coming = 0;
	front("tty7\n");

	/* not allowed, or an older kernel */
	chmod(state_path, 0440);
	if (access(state_path, W_OK))
	{
		blank(0xee);
		child = start("a", 10);
		expect((shows_soon(1, -1) >= 0) && (state_is() == '0'), "without it, as before");
		kill(child, SIGTERM);
		waitpid(child, NULL, 0);
	}

	chmod(state_path, 0660);
}

/* ------------------------------------------------------------------------------------- a phone that starts -- */

#define WORDS_X 20u
#define WORDS_Y 70u
#define WORDS_W 150u
#define WORDS_H 30u

static char say_path[64];

static uint8_t letter(int word, uint32_t x, uint32_t y)
{
	return ((x + y + (uint32_t)word) % 3) ? 0 : (uint8_t)(100 + 40 * word);
}

static void write_words(uint32_t width, long less)
{
	const char keys[3][KEY] = {"late", "stuck", "first"};
	const struct words_header head = {{'K', 'I', 'T', 'E', 'W', 'R', 'D', '1'}, width, HEIGHT, WORDS_X, WORDS_Y, WORDS_W, WORDS_H, 3};
	char path[128];
	snprintf(path, sizeof(path), "%s/words-200x120.words", folder);
	FILE *f = fopen(path, "wb");
	fwrite(&head, sizeof(head), 1, f);
	fwrite(keys, sizeof(keys), 1, f);
	for (uint32_t i = 0; i < 3 * WORDS_W * WORDS_H; i++)
	{
		const uint32_t in = i % (WORDS_W * WORDS_H);
		fputc(letter((int)(i / (WORDS_W * WORDS_H)), in % WORDS_W, in / WORDS_W), f);
	}

	fflush(f);
	if (less && ftruncate(fileno(f), ftell(f) - less))
	{
		perror("ftruncate");
	}

	fclose(f);
}

static void say(const char *line)
{
	const int fd = open(say_path, O_WRONLY | O_CREAT | O_TRUNC, 0600);
	if ((fd < 0) || (write(fd, line, strlen(line)) < 0))
	{
		perror(say_path);
	}

	close(fd);
}

static int said_is(const char *line)
{
	char is[16] = "";
	const int fd = open(say_path, O_RDONLY);
	const ssize_t length = read(fd, is, sizeof(is) - 1);
	close(fd);
	return (length > 0) && !strncmp(is, line, strlen(line));      /* the first line counts */
}

/* The box of the words shows WORD (-1: none) on picture 1, within a second. */
static int says(int word)
{
	const struct kernel k = *(const struct kernel*)(uintptr_t)kernel;
	int right = 0;
	for (int i = 0; !right && (i < 200); i++)
	{
		right = 1;
		for (uint32_t n = 0; right && (n < WORDS_W * WORDS_H); n++)
		{
			const uint32_t x = n % WORDS_W, y = n / WORDS_W;
			const uint8_t light = (word < 0) ? 0 : letter(word, x, y);
			uint8_t bgr[3] = {light, light, light};
			if (!light)
			{
				colour(1, -1, WORDS_X + x, WORDS_Y + y, bgr);
			}

			right = !memcmp(memory + (WORDS_Y + y + k.var.yoffset) * k.fix.line_length +
				4 * (WORDS_X + x + k.var.xoffset), bgr, 3);
		}

		pause_ms(right ? 0 : 5);
	}

	return right;
}

static void phone(void)
{
	framebuffer(32, 16, 8, 0);
	front("tty1\n");
	blank(0xee);
	state_set("0\n");
	write_words(WIDTH, 0);
	say("-\n");
	starting   = 1;
	say_file   = say_path;
	quiet_for  = 10000;
	late_after = ~0ull;
	coming     = 7;

	/* it waits for a framebuffer */
	kernel->broken = 1;
	pid_t child = start("a", 10);
	pause_ms(150);
	expect(!waitpid(child, NULL, WNOHANG) && untouched(), "start: no framebuffer yet: it waits");
	kernel->broken = 0;
	expect((shows_soon(1, -1) >= 0) && state_soon('1'), "start: and draws when there is one");
	pause_ms(FADE_IN + 100);
	expect((shows_soon(1, -1) >= 0) && (kernel->asked == 1), "start: the driver is asked for its mode, once");
	pause_ms(400);
	expect(!waitpid(child, NULL, WNOHANG) && (state_is() == '1'), "start: the console stays quiet for longer");

	/* words come and go */
	say("first\n");
	expect(says(2), "start: words");
	console_clears(0);
	expect(says(2), "start: drawn again with the words");
	say("");
	pause_ms(60);
	expect(says(2), "start: half written: they stay");
	say("nonsense and much too long for a word\n");
	pause_ms(60);
	expect(says(2), "start: too long: they stay");
	say("another\n");
	expect(says(-1), "start: a word it does not know: none");
	say("first\n");
	expect(says(2), "start: words again");
	say("-\n");
	expect(says(-1) && (shows_soon(1, -1) >= 0), "start: and gone");

	/* the real display driver comes: another framebuffer, which is black */
	const int refused = kernel->refused;
	kernel->broken = 1;
	for (int i = 0; (kernel->refused == refused) && (i < 3000); i++)
	{
		pause_ms(1);                       /* a drawing that is slow just now looks less often (GitHub, 2026-12-27) */
	}

	expect(kernel->refused != refused, "start: it notices that the framebuffer has gone");
	blank(0xee);
	state_set("0\n");
	kernel->broken = 0;
	expect((shows_soon(1, -1) >= 0) && state_soon('1'), "start: goes on with the next framebuffer");
	pause_ms(COPIED + 100);
	expect(kernel->asked == 2, "start: and asks that one, too");

	expect(!kernel->aloud, "start: only while the console is quiet, which clears the screen then");

	/* the login page's own takes over, with what is said at that moment, and asks nobody */
	say("first\n");
	expect(says(2), "start: words");
	front("tty7\n");
	const pid_t newer = start("a", 10);
	expect(ended(child, 3000) >= 0, "start: the login page's goes on");
	pause_ms(100);
	expect(says(2) && (state_is() == '1') && (kernel->asked == 2), "start: with the same words");
	kernel->master = 1;
	expect(state_soon('0') && (ended(newer, 3000) >= 0), "start: until its compositor has the screen");
	kernel->master = 0;

	expect(said_is("over\n"), "start: and that is written down");
	blank(0xee);
	late_after = 1500;
	child = start("a", 10);
	expect((shows_soon(1, -1) >= 0) && says(-1), "start: one that comes later counts from its own beginning");
	pause_ms(1500);
	expect(says(0) && said_is("over\n"), "start: and tells nobody else");
	say("end\n");
	expect(ended(child, 3000) >= 0, "start: ends");

	/* nobody says anything for too long */
	coming      = 0;
	late_after  = now_ms();
	stuck_after = 400;
	say("-\n");
	blank(0xee);
	child = start("a", 10);
	expect(says(0), "start: it takes long");
	expect(said_is("late\n"), "start: and the next one will know");
	expect(says(1), "start: it does not seem to start");
	say("end\n");
	expect((ended(child, 3000) >= 0) && (state_is() == '0'), "start: told to end: the console draws");
	blank(0xee);
	expect((ended(start("a", 10), 3000) >= 0) && untouched(), "start: told to end before it begins: nothing");

	/* one word, whatever the file holds */
	say_always = "first";
	child = start("a", 10);
	expect(says(2), "start: a word given");
	kill(child, SIGKILL);
	waitpid(child, NULL, 0);
	say_always = NULL;

	/* a damaged file of words, or none: the picture without */
	late_after = ~0ull;
	say("first\n");
	for (int i = 0; i < 3; i++)
	{
		write_words(WIDTH + (i == 0), i);
		blank(0xee);
		state_set("0\n");
		child = start("a", 10);
		expect((shows_soon(1, -1) >= 0) && says(-1), "start: damaged words: the picture without them");
		say("end\n");
		expect(ended(child, 3000) >= 0, "start: ends all the same");
		say("first\n");
	}

	starting  = 0;
	quiet_for = QUIET;
	front("tty7\n");
}

/* --until-off, as kite-farewell.service has it: from the desktop to the shutdown screen. */
static void until_the_end(void)
{
	until_off = 1;
	framebuffer(32, 16, 8, 0);
	front("tty7\n");
	blank(0xee);
	state_set("0\n");
	kernel->master = 1;
	pid_t child = start("a", 10);
	expect(state_soon('1') && (shows_soon(1, -1) >= 0), "drawn, and the console quiet, while the desktop has the screen");
	pause_ms(QUIET + 100);
	expect(!waitpid(child, NULL, WNOHANG) && (state_is() == '1'), "however long that takes");
	console_clears(0x55);                          /* not seen by the probes: they look at the memory */
	kernel->master = 0;
	expect(shows_soon(1, -1) >= 0, "drawn again when the console gets the screen");
	pause_ms(QUIET + 100);
	expect(!waitpid(child, NULL, WNOHANG) && (state_is() == '1'), "no text, however long nobody takes it");
	front("tty63\n");                              /* Plymouth: its terminal first, then the screen */
	pause_ms(AWAY / 2);
	expect(!waitpid(child, NULL, WNOHANG) && (state_is() == '1'), "it waits for whoever came to the front");
	kernel->master = 1;
	expect((ended(child, 3000) >= 0) && (state_is() == '1'), "the shutdown screen has it: no text any more");

	/* a person looks at another terminal */
	kernel->master = 0;
	front("tty7\n");
	state_set("0\n");
	child = start("a", 10);
	expect(state_soon('1'), "quiet");
	front("tty2\n");
	expect((ended(child, 3000) >= 0) && (state_is() == '0'), "somebody who wants to read can read");
	front("tty7\n");

	/* the computer waits for something, and there is no shutdown screen */
	child = start("a", 1);
	expect(state_soon('1'), "quiet");
	expect((ended(child, 3000) >= 0) && (state_is() == '0'), "at its limit the console draws what it is waiting for");

	/* called off: a compositor takes the screen again, and wakes the console */
	child = start("a", 10);
	expect(state_soon('1'), "quiet");
	kernel->master = 1;
	pause_ms(60);
	state_set("0\n");
	pause_ms(100);
	expect(state_is() == '0', "a console that a compositor woke stays awake");
	expect((ended(child, 3000) >= 0) && (state_is() == '0'), "also at the end");

	/* ended with all others at the very end */
	kernel->master = 0;
	child = start("a", 10);
	expect(state_soon('1'), "quiet");
	kill(child, SIGTERM);
	waitpid(child, NULL, 0);
	expect(state_is() == '1', "ended with everything else: no text");
	until_off = 0;
	state_set("0\n");
}

static void nothing(const char *name, const char *what)
{
	framebuffer(32, 16, 8, 0);
	blank(0xee);
	expect((ended(start(name, 10), 3000) >= 0) && untouched(), what);
}

static void bad_files(void)
{
	struct kite_cover_header head = header();
	nothing("none", "no file: nothing");
	write_cover("short-200x120.cover", 1, head, 3);
	nothing("short", "a file cut short: nothing");
	head.width = HEIGHT;
	head.height = WIDTH;
	head.spin_x = head.spin_y = 0;
	write_cover("turned-200x120.cover", 1, head, 0);
	nothing("turned", "a file of another size: nothing");
	head = header();
	head.spin_x = 0xfffffff0u;
	write_cover("outside-200x120.cover", 1, head, 0);
	nothing("outside", "a spinner outside the picture: nothing");
	head = header();
	head.spin_ms = 0;
	write_cover("step-200x120.cover", 1, head, 0);
	nothing("step", "a spinner without a pace: nothing");
	head = header();
	head.width = head.height = 0xffffffffu;
	write_cover("huge-200x120.cover", 1, head, 0);
	nothing("huge", "a size that does not fit in memory: nothing");
	head = header();
	head.magic[7] = '2';
	write_cover("magic-200x120.cover", 1, head, 0);
	nothing("magic", "another format: nothing");
	kernel->broken = 1;
	expect((ended(start("a", 10), 3000) >= 0) && untouched(), "not a framebuffer: nothing");
}

int main(void)
{
	kernel = mmap(NULL, sizeof(*kernel), PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
	if ((kernel == MAP_FAILED) || !mkdtemp(folder))
	{
		perror("kite-splash-draw");
		return 1;
	}

	fb_ioctl   = fake_ioctl;
	state_file = "/nonexistent";
	fb_write = counting_write;
	snprintf(fb_path, sizeof(fb_path), "%s/fb0", folder);
	snprintf(active_path, sizeof(active_path), "%s/active", folder);
	active_file = active_path;
	snprintf(state_path, sizeof(state_path), "%s/state", folder);
	snprintf(say_path, sizeof(say_path), "%s/say", folder);
	note = silent;
	unsetenv("XDG_VTNR");
	front("tty7\n");
	framebuffer(32, 16, 8, 0);
	memory_size  = kernel->fix.smem_len;
	const int fd = open(fb_path, O_RDWR | O_CREAT, 0600);
	if ((fd < 0) || ftruncate(fd, (off_t)memory_size))
	{
		perror(fb_path);
		return 1;
	}

	memory = mmap(NULL, memory_size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
	write_cover("a-200x120.cover", 1, header(), 0);
	write_cover("b-200x120.cover", 2, header(), 0);

	names();
	framebuffers();
	every_byte(32, 16, 8, 0, 0, "every byte, B G R");
	every_byte(32, 16, 8, 0, 1, "every byte, rows without a gap");
	every_byte(32, 0, 8, 16, 0, "every byte, R G B");
	every_byte(32, 24, 16, 8, 0, "every byte, unused first");
	every_byte(16, 11, 5, 0, 0, "every byte, 5-6-5");
	probing();
	ends();
	state_file = state_path;
	quiet_console();
	phone();
	state_set("0\n");
	until_the_end();
	state_file = "/nonexistent";
	bad_files();

	char command[96];
	snprintf(command, sizeof(command), "rm -rf %s", folder);
	if (system(command))
	{
		fprintf(stderr, "%s is left behind\n", folder);
	}

	return failures ? 1 : 0;
}
