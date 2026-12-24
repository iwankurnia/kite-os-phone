/* kite-cover-file.h: the picture that stays on the screen between the login page and the desktop.
 *
 * One file is one still picture for one screen size and a small spinner on it. Written by KiteOS's Python side
 * (kitelock/cover.py), shown by three programs that take turns on the screen: the login screen's compositor
 * (kite-cage), kite-splash (straight into the console's framebuffer, while no compositor runs) and the desktop's
 * compositor (the kite-cover plug-in). They all draw it 1:1, so that nothing moves when one takes over.
 *
 * All numbers are 32 bit, little endian; pixels are B, G, R, unused (cairo's RGB24, DRM's XRGB8888), rows without
 * padding. After the header: width * height pixels, then spin_frames pictures of spin_w * spin_h pixels, each
 * opaque and complete: copied over the still picture at spin_x, spin_y, not blended.
 *
 * Plain C, also included from C++. Header only.
 */
#ifndef KITE_COVER_FILE_H
#define KITE_COVER_FILE_H

#include <fcntl.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#define KITE_COVER_MAGIC "KITECOV1"
#define KITE_COVER_MAX_SIDE 16384u

struct kite_cover_header
{
	char magic[8];
	uint32_t width, height;                    /* device pixels, as the picture stands on the screen (turned) */
	uint32_t spin_x, spin_y, spin_w, spin_h;   /* where the spinner is */
	uint32_t spin_frames, spin_ms;             /* how many pictures, and how long each stays */
};

struct kite_cover
{
	const struct kite_cover_header *head;      /* NULL: not open */
	const uint8_t *still;                      /* width * height * 4 */
	const uint8_t *spin;                       /* spin_frames * spin_w * spin_h * 4 */
	size_t length;
};

static inline void kite_cover_close(struct kite_cover *cover)
{
	if (cover->head)
	{
		munmap((void*)cover->head, cover->length);
	}

	memset(cover, 0, sizeof(*cover));
}

/* 1 when PATH is a whole, sane cover file and COVER is filled in; 0 otherwise, and COVER is empty. The file is
 * replaced by renaming, never written in place, so what is mapped does not change. */
static inline int kite_cover_open(struct kite_cover *cover, const char *path)
{
	memset(cover, 0, sizeof(*cover));
	const int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
	if (fd < 0)
	{
		return 0;
	}

	struct stat st;
	void *data = MAP_FAILED;
	if ((fstat(fd, &st) == 0) && S_ISREG(st.st_mode) && ((uint64_t)st.st_size > sizeof(struct kite_cover_header)))
	{
		data = mmap(NULL, (size_t)st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);
	}

	close(fd);
	if (data == MAP_FAILED)
	{
		return 0;
	}

	const struct kite_cover_header *h = (const struct kite_cover_header*)data;
	const int sane = !memcmp(h->magic, KITE_COVER_MAGIC, 8) &&
		h->width && h->height && (h->width <= KITE_COVER_MAX_SIDE) && (h->height <= KITE_COVER_MAX_SIDE) &&
		(h->spin_w <= h->width) && (h->spin_h <= h->height) &&
		(h->spin_x <= h->width - h->spin_w) && (h->spin_y <= h->height - h->spin_h) &&
		(h->spin_frames <= 240) && (!h->spin_frames || (h->spin_ms >= 10));
	const uint64_t still = 4ull * h->width * h->height;
	const uint64_t spin  = 4ull * h->spin_w * h->spin_h * h->spin_frames;
	if (!sane || (sizeof(*h) + still + spin != (uint64_t)st.st_size))
	{
		munmap(data, (size_t)st.st_size);
		return 0;
	}

	cover->head   = h;
	cover->still  = (const uint8_t*)data + sizeof(*h);
	cover->spin   = cover->still + still;
	cover->length = (size_t)st.st_size;
	return 1;
}

/* Which spinner picture is due MS milliseconds after some fixed moment. */
static inline uint32_t kite_cover_frame(const struct kite_cover *cover, uint64_t ms)
{
	return cover->head->spin_frames ? (uint32_t)((ms / cover->head->spin_ms) % cover->head->spin_frames) : 0;
}

#endif
