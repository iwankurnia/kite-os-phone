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

static void load(const char *name, long *wrong, long *until)
{
	char path[640], text[64] = "";
	int fd;

	*wrong = *until = 0;
	snprintf(path, sizeof(path), "%s/%s.root", at(TRIES), name);
	fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
	if (fd < 0)
		return;
	if (read_whole(fd, text, sizeof(text) - 1) <= 0 || sscanf(text, "%ld %ld", wrong, until) != 2 || *wrong < 0 || *until < 0)
		*wrong = *until = 0;
	close(fd);
}

static void keep(const struct person *p, long wrong, long until)
{
	char path[640], text[64];
	int n = snprintf(text, sizeof(text), "%ld %ld\n", wrong, until);

	if (make_folder(at(TRIES), 0711))
		return;
	for (int own = 0; own < 2; own++) {
		int fd;

		snprintf(path, sizeof(path), "%s/%s%s", at(TRIES), p->name, own ? "" : ".root");
		fd = open(path, O_WRONLY | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
		if (fd < 0)
			continue;
		if (own && fchown(fd, p->uid, p->gid))
			say("the lock screen cannot see the count: %m");
		if (!write_whole(fd, text, n) && !ftruncate(fd, n) && !own)
			fsync(fd);	/* pulling the battery does not give the tries back */
		close(fd);
	}
}

/* OK, and the try is counted; or WAIT. BEFORE: for tries_end() */
int tries_begin(const struct person *p, long before[2])
{
	long now = time(NULL), most;

	load(p->name, &before[0], &before[1]);
	most = wait_after(before[0]);
	if (before[1] - now > most) {		/* the clock was put back: never longer than the wait itself */
		before[1] = now + most;
		keep(p, before[0], before[1]);
	}
	if (before[1] > now)
		return WAIT;
	keep(p, before[0] + 1, now + wait_after(before[0] + 1));
	return OK;
}

void tries_end(const struct person *p, const long before[2], int rc)
{
	if (rc == OK)
		keep(p, 0, 0);
	else if (rc != WRONG)
		keep(p, before[0], before[1]);	/* it could not be checked: that is nobody's mistake */
}
