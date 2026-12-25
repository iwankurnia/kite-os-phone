/* SPDX-License-Identifier: GPL-2.0-or-later */
/* From the start of the phone to the first sign-in: the home is shut, and a small
 * folder in memory lies over it, for alarms and calls. */
#define _GNU_SOURCE
#include "kite-crypt.h"
#include <errno.h>
#include <fcntl.h>
#include <linux/magic.h>
#include <stdio.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/vfs.h>
#include <unistd.h>

#define LOCKED "/run/kite-crypt/locked"	/* NAME: not signed in since the start. Everybody may look. */
#define CAME "/run/kite-crypt/came"	/* UID: what was written meanwhile, for the owner's programs */

static void mark_path(const struct person *p, char out[640])
{
	snprintf(out, 640, "%s/%s", at(LOCKED), p->name);
}

bool locked_mark(const struct person *p)
{
	char path[640];

	mark_path(p, path);
	return !access(path, F_OK);
}

void locked_set(const struct person *p, bool yes)
{
	char path[640];
	int fd;

	mark_path(p, path);
	if (!yes) {
		unlink(path);
		return;
	}
	if (make_folder(at(LOCKED), 0755))
		return;
	fd = open(path, O_WRONLY | O_CREAT | O_CLOEXEC, 0644);
	if (fd >= 0)
		close(fd);
}

/* What waiting needs lies here in the clear; the owner's own programs write it
 * (kite-waiting keep), and only where root has made the folder */
void waiting_folder(const struct person *p)
{
	char path[640];

	snprintf(path, sizeof(path), "%s/%u", at("/var/lib/kite/waiting"), p->uid);
	if (make_folder(at("/var/lib/kite/waiting"), 0755) || make_folder(path, 0700) || lchown(path, p->uid, p->gid))
		say("alarms may not ring before the sign-in of %s: %m", p->name);
}

static bool covered(const struct person *p)
{
	struct statfs fs;

	return !statfs(at(p->home), &fs) && fs.f_type == TMPFS_MAGIC;
}

int waiting_begin(const struct person *p)
{
	char options[96];

	locked_set(p, true);
	if (covered(p))
		return OK;
	snprintf(options, sizeof(options), "size=64m,mode=700,uid=%u,gid=%u", p->uid, p->gid);
	if (mount("kite-waiting", at(p->home), "tmpfs", MS_NOSUID | MS_NODEV, options)) {
		say("no waiting home for %s: %m", p->name);
		return FAILED;
	}
	return OK;
}

/* The key is there. The owner's services have seen the waiting home only: they
 * end, it goes, and they start anew with the real one. */
int waiting_end(const struct person *p, bool start_again)
{
	bool services = !access("/run/systemd/system", F_OK);
	char unit[48], came[640];
	const char *stop[] = { "systemctl", "stop", unit, NULL };
	const char *start[] = { "systemctl", "start", unit, NULL };
	const char *force[] = { "systemctl", "kill", "--signal=KILL", unit, NULL };
	int rc = OK;

	if (!covered(p)) {
		locked_set(p, false);
		return OK;
	}
#ifdef KITE_TEST
	services = false;
#endif
	snprintf(unit, sizeof(unit), "user@%u.service", p->uid);
	if (services && run(stop, 8))
		run(force, 5);
	snprintf(came, sizeof(came), "%s/%u", at(CAME), p->uid);
	if (make_folder(at(CAME), 0755) || (mkdir(came, 0700) && errno != EEXIST) || mount(at(p->home), came, NULL, MS_BIND, NULL))
		say("what was written before the sign-in is lost: %m");
	for (int i = 0; i < 4 && covered(p); i++)
		if (umount2(at(p->home), MNT_DETACH))
			break;
	if (covered(p)) {
		say("the waiting home of %s does not go: %m", p->name);
		rc = FAILED;
	} else {
		locked_set(p, false);
	}
	if (services && start_again)
		run(start, 20);
	return rc;
}
