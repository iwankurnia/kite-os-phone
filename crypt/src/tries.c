/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Wrong PINs, and the wait after them. Counted here, where the PIN is checked, and not
 * by whoever asks: passwd, polkit's helper and any program with our socket come this
 * way too. A try is counted before it is made, and taken back when it was right:
 * whoever is cut off in between has tried all the same.
 *
 * /var/lib/kite/tries, as kite-pin-guard has it: NAME.root is what counts, NAME belongs
 * to the person and is a copy for the lock screen to show. "WRONG UNTIL", Unix time. */
#define _GNU_SOURCE
#include "kite-crypt.h"
#include <fcntl.h>
#include <stdio.h>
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

static void path_of(char out[640], int copy, const struct person *p)
{
	/* a second one in memory: a storage that takes no writes must neither stop the count
	 * nor the sign-in */
	snprintf(out, 640, "%s/%s%s.root", at(copy ? "/run/kite-crypt/private" : TRIES), p->name, asker);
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

static void load(const struct person *p, long *wrong, long *until)
{
	char path[640];

	/* that in memory is the newer one, where there is one */
	for (int copy = 1; copy >= 0; copy--) {
		path_of(path, copy, p);
		if (load_one(path, wrong, until))
			return;
	}
	*wrong = *until = 0;
}

static int write_one(const char *path, const char *text, const struct person *owner)
{
	int fd = open(path, O_WRONLY | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600), rc = FAILED;

	if (fd < 0)
		return FAILED;
	if (owner && fchown(fd, owner->uid, owner->gid))
		say("the lock screen cannot see the count: %m");
	if (!write_whole(fd, text, strlen(text)) && !ftruncate(fd, strlen(text)))
		rc = owner || !fsync(fd) ? OK : FAILED;	/* pulling the battery does not give the tries back */
	close(fd);
	return rc;
}

/* FAILED: it is written nowhere, so nothing may be tried */
static int keep(const struct person *p, long wrong, long until)
{
	char path[640], text[64];
	int written = 0;

	snprintf(text, sizeof(text), "%ld %ld\n", wrong, until);
	make_folder(at(TRIES), 0711);
	for (int copy = 0; copy < 2; copy++) {
		path_of(path, copy, p);
		written += !write_one(path, text, NULL);
	}
	if (!asker[0]) {
		snprintf(path, sizeof(path), "%s/%s", at(TRIES), p->name);
		write_one(path, text, p);
	}
	return written ? OK : FAILED;
}

/* OK, and the try is counted; WAIT; or FAILED. BEFORE: for tries_end() */
int tries_begin(const struct person *p, long before[2])
{
	long now = time(NULL), most;

	load(p, &before[0], &before[1]);
	most = wait_after(before[0]);
	if (before[1] - now > most) {		/* the clock was put back: never longer than the wait itself */
		before[1] = now + most;
		keep(p, before[0], before[1]);
	}
	if (before[1] > now)
		return WAIT;
	return keep(p, before[0] + 1, now + wait_after(before[0] + 1));
}

void tries_end(const struct person *p, const long before[2], int rc)
{
	if (rc == OK)
		keep(p, 0, 0);
	else if (rc != WRONG)
		keep(p, before[0], before[1]);	/* it could not be checked: that is nobody's mistake */
}
