/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Wrong PINs, and the wait after them. Counted here, where the PIN is checked, and not
 * by whoever asks: passwd, polkit's helper and any program with our socket come this
 * way too. A try is counted before it is made, and taken back when it was right:
 * whoever is cut off in between has tried all the same.
 *
 * /var/lib/kite/tries, as kite-pin-guard has it: NAME.root is what counts, NAME belongs
 * to the person and is a copy for the lock screen to show. "WRONG UNTIL", Unix time.
 * While the phone is on, a copy in memory counts, in seconds since the start: the time of
 * day comes from any network and can be put forward past a wait. */
#define _GNU_SOURCE
#include "kite-crypt.h"
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define TRIES "/var/lib/kite/tries"

static long wait_after(long wrong)
{
	static const long waits[] = { 30, 60, 300, 900, 1800 };

	return wrong < 5 ? 0 : wrong < 10 ? waits[wrong - 5] : 3600;
}

/* Somebody else's wrong guesses (su from another account) are counted for themselves:
 * they must not shut the person out. Set once, by the command line. */
static char asker[24];

void tries_asker(uid_t uid)
{
	snprintf(asker, sizeof(asker), ".by-%u", uid);
}

static long time_of_day(void)
{
	long now = time(NULL);

#ifdef KITE_TEST
	if (getenv("KITE_CRYPT_CLOCK"))
		now += atol(getenv("KITE_CRYPT_CLOCK"));
#endif
	return now;
}

static long since_start(void)
{
	struct timespec now;

	return clock_gettime(CLOCK_BOOTTIME, &now) ? 0 : now.tv_sec;
}

enum { STORAGE, MEMORY };

static void path_of(char out[640], int copy, const struct person *p)
{
	/* the one in memory also for a storage that takes no writes: it must neither stop the
	 * count nor the sign-in */
	snprintf(out, 640, "%s/%s%s.root", at(copy == MEMORY ? "/run/kite-crypt/private" : TRIES), p->name, asker);
}

static bool load_one(const char *path, long *wrong, long *until)
{
	char text[64] = "";
	bool good;
	int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);

	if (fd < 0)
		return false;
	good = read_whole(fd, text, sizeof(text) - 1) > 0 && sscanf(text, "%ld %ld", wrong, until) == 2 && *wrong >= 0 && *until >= 0;
	close(fd);
	return good;
}

static int write_one(const char *path, const char *text, const struct person *owner)
{
	int fd, rc = FAILED;

	/* not waiting for anybody who has a lease on their copy */
	fd = open(path, O_WRONLY | O_CREAT | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK, 0600);
	if (fd < 0)
		return FAILED;
	if (owner && fchown(fd, owner->uid, owner->gid))
		say("the lock screen cannot see the count: %m");
	if (!write_whole(fd, text, strlen(text)) && !ftruncate(fd, strlen(text)))
		rc = owner || !fsync(fd) ? OK : FAILED;	/* pulling the battery does not give the tries back */
	close(fd);
	return rc;
}

/* UNTIL in seconds since the start, as the copy in memory has it */
static int remember(const struct person *p, long wrong, long until)
{
	char path[640], text[64];

	path_of(path, MEMORY, p);
	snprintf(text, sizeof(text), "%ld %ld\n", wrong, until);
	if (!write_one(path, text, NULL))
		return OK;
	unlink(path);		/* an older count would be believed */
	return FAILED;
}

static void load(const struct person *p, long *wrong, long *until)
{
	long now = since_start(), left, most;
	char path[640];

	path_of(path, MEMORY, p);
	if (load_one(path, wrong, until))
		return;
	path_of(path, STORAGE, p);
	if (!load_one(path, wrong, until)) {
		*wrong = *until = 0;
		return;
	}
	/* the first since the start: the wait went on while the phone was off. Never longer
	 * than the wait itself, should the clock have been put back */
	left = *until - time_of_day();
	most = wait_after(*wrong);
	*until = now + (left > most ? most : left > 0 ? left : 0);
	remember(p, *wrong, *until);	/* whatever happens to the clock from here on */
}

/* What the lock screen shows, in its own time */
static void show(const struct person *p, const char *text)
{
	char path[640];

	if (asker[0])
		return;
	snprintf(path, sizeof(path), "%s/%s", at(TRIES), p->name);
	write_one(path, text, p);
}

static void as_text(char text[64], long wrong, long until)
{
	long left = until - since_start();

	snprintf(text, 64, "%ld %ld\n", wrong, left > 0 ? time_of_day() + left : 0);
}

/* FAILED: it is written nowhere, so nothing may be tried */
static int keep(const struct person *p, long wrong, long until)
{
	char path[640], clock[64];
	int written;

	as_text(clock, wrong, until);
	make_folder(at(TRIES), 0711);
	written = !remember(p, wrong, until);
	path_of(path, STORAGE, p);
	written += !write_one(path, clock, NULL);
	show(p, clock);
	return written ? OK : FAILED;
}

/* OK, and the try is counted; WAIT; or FAILED. BEFORE: for tries_end() */
int tries_begin(const struct person *p, long before[2])
{
	long now = since_start();

	load(p, &before[0], &before[1]);
	if (before[1] > now) {
		char text[64];

		as_text(text, before[0], before[1]);	/* the time of day may have changed */
		show(p, text);
		return WAIT;
	}
	return keep(p, before[0] + 1, now + wait_after(before[0] + 1));
}

void tries_end(const struct person *p, const long before[2], int rc)
{
	if (rc == OK)
		keep(p, 0, 0);
	else if (rc != WRONG)
		keep(p, before[0], before[1]);	/* it could not be checked: that is nobody's mistake */
}
