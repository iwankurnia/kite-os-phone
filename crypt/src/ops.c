/* SPDX-License-Identifier: GPL-2.0-or-later */
/* What can be asked of kite-crypt, each from beginning to end. */
#define _GNU_SOURCE
#include "kite-crypt.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <pwd.h>
#include <shadow.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define PRIVATE "/run/kite-crypt/private"
#define SAVED "/var/lib/kite/crypt"
#ifdef KITE_TEST
#define HOLD_S 2
#else
#define HOLD_S 90		/* the longest answer: a sign-in whose services do not end */
#endif

/* One at a time for each person: a sign-in and a change of the PIN must not meet */
static int hold(const char *name)
{
	char path[640];
	int fd;

	if (make_folder(at("/run/kite-crypt"), 0755) || make_folder(at(PRIVATE), 0700))
		return -1;
	snprintf(path, sizeof(path), "%s/%s.lock", at(PRIVATE), name);
	fd = open(path, O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
	/* not for ever: somebody who hangs with it would keep the person out until a restart */
	for (int i = 0; fd >= 0 && flock(fd, LOCK_EX | LOCK_NB); i++) {
		if ((errno != EWOULDBLOCK && errno != EINTR) || i >= HOLD_S * 20) {
			say("%s: another question has not ended", name);
			close(fd);
			return -1;
		}
		usleep(50 * 1000);
	}
	return fd;
}

/* --------------------------------------------------------- the quick check --
 * In memory only, from the first sign-in to the switch-off: whoever can read it
 * can read the key itself. */
struct quick { uint8_t salt[16], hash[32]; char keyring[KEYRING_LEN + 1]; };
static const struct cost QUICK = { 16 * 1024, 2, 1 };

static void quick_path(const char *name, char out[640])
{
	snprintf(out, 640, "%s/%s.quick", at(PRIVATE), name);
}

static void quick_keep(const char *name, const char *secret, const char *recovery)
{
	struct quick q;
	char path[640];
	int fd;

	quick_path(name, path);
	unlink(path);
	if (random_bytes(q.salt, sizeof(q.salt)) || stretch(secret, q.salt, sizeof(q.salt), QUICK, q.hash, sizeof(q.hash)) ||
	    keyring_from(recovery, q.keyring))
		return;
	fd = open(path, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
	if (fd < 0)
		return;
	if (write_whole(fd, &q, sizeof(q)))
		unlink(path);
	close(fd);
	wipe(&q, sizeof(q));
}

/* PLAIN: there is none */
static int quick_check(const char *name, const char *secret, char keyring[KEYRING_LEN + 1])
{
	uint8_t hash[32], other = 0;
	struct quick q;
	char path[640];
	ssize_t n;
	int fd;

	quick_path(name, path);
	fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
	if (fd < 0)
		return PLAIN;
	n = read_whole(fd, &q, sizeof(q));
	close(fd);
	if (n != sizeof(q) || stretch(secret, q.salt, sizeof(q.salt), QUICK, hash, sizeof(hash)))
		return PLAIN;
	for (size_t i = 0; i < sizeof(hash); i++)
		other |= hash[i] ^ q.hash[i];
	wipe(hash, sizeof(hash));
	if (!other)
		memcpy(keyring, q.keyring, KEYRING_LEN);
	wipe(&q, sizeof(q));
	return other ? WRONG : OK;
}

/* "sam 6" in /var/lib/kite/pins: the sign-in screen shows keys for six digits.
 * Whoever changes the PIN knows how many it has now; the screen cannot. */
static void pins_keep(const char *name, const char *secret)
{
	size_t digits = strspn(secret, "0123456789"), n = strlen(name);
	char text[4096], path[600], new[640], *line, *rest;
	FILE *out;
	int fd;
	ssize_t have = 0;

	if (secret[digits] || digits < 6 || digits > 12)
		digits = 0;
	snprintf(path, sizeof(path), "%s", at("/var/lib/kite/pins"));
	snprintf(new, sizeof(new), "%s.new", path);
	fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd >= 0) {
		have = read_whole(fd, text, sizeof(text) - 1);
		close(fd);
	}
	text[have > 0 ? have : 0] = 0;
	out = fopen(new, "we");
	if (!out)
		return;
	for (line = strtok_r(text, "\n", &rest); line; line = strtok_r(NULL, "\n", &rest))
		if (strncmp(line, name, n) || line[n] != ' ')
			fprintf(out, "%s\n", line);
	if (digits)
		fprintf(out, "%s %zu\n", name, digits);
	fchmod(fileno(out), 0644);
	if (fclose(out) || rename(new, path))
		unlink(new);
}

/* A home that is not open to us: PLAIN when it is not encrypted, FAILED when nobody can
 * tell. Never "not encrypted" or "wrong PIN" for that */
static int unopened(const char *name, int look)
{
	if (look != HOME_ODD && (look != HOME_NONE || !keyfile_there(name)))
		return PLAIN;
	say(look == HOME_ODD ? "the home of %s is encrypted and this kernel cannot open it" : "the home of %s cannot be looked at", name);
	return FAILED;
}

/* --------------------------------------------------------------- sign-in -- */
/* The home opens with this recovery key, or not (WRONG) */
static int open_with(const struct person *p, const char *recovery, const uint8_t id[ID_LEN])
{
	uint8_t master[MASTER_LEN], got[ID_LEN];
	int rc;

	if (master_from(recovery, master))
		return FAILED;
	rc = home_add_key(p, master, got);
	wipe(master, sizeof(master));
	if (rc)
		return rc;
	if (memcmp(got, id, ID_LEN)) {		/* the kernel's word: not the key of this folder */
		home_remove_key(p, got);
		return WRONG;
	}
	return OK;
}

static long between(const struct timespec *a, const struct timespec *b)
{
	return (b->tv_sec - a->tv_sec) * 1000 + (b->tv_nsec - a->tv_nsec) / 1000000;
}

int op_auth(const char *name, const char *secret, char keyring[KEYRING_LEN + 1])
{
	char recovery[RECOVERY_LEN + 1];
	uint8_t id[ID_LEN];
	struct keyfile k;
	struct person p;
	struct timespec began, opened, done;
	int rc = person_find(name, &p), look, lock;
	long before[2];

	clock_gettime(CLOCK_MONOTONIC, &began);
	memset(keyring, 0, KEYRING_LEN + 1);
	if (rc)
		return PLAIN;
	look = home_look(&p, id);
	if (look < HOME_LOCKED)
		return unopened(name, look);
	lock = hold(name);
	if (lock < 0)
		return FAILED;
	rc = tries_begin(&p, before);
	if (rc) {
		close(lock);
		return rc;
	}
	look = home_look(&p, id);
	rc = look == HOME_OPEN ? quick_check(name, secret, keyring) : PLAIN;
	if (rc == PLAIN) {
		rc = keyfile_find(name, id, &k, NULL);
		if (rc)
			say("no key file of %s can be read: only the recovery key opens this home", name);
		else
			rc = keyfile_open(&k, secret, recovery);
		if (!rc) {
			rc = open_with(&p, recovery, id);
			if (rc == WRONG)
				rc = DAMAGED;	/* the PIN was right, the key is not: cannot be */
			if (!rc) {
				quick_keep(name, secret, recovery);
				keyring_from(recovery, keyring);
			}
			wipe(recovery, sizeof(recovery));
		}
	}
	tries_end(&p, before, rc);
	if (!rc && (look == HOME_LOCKED || locked_mark(&p))) {
		clock_gettime(CLOCK_MONOTONIC, &opened);
		waiting_end(&p, true);
		clock_gettime(CLOCK_MONOTONIC, &done);
		say("the home of %s is open: %ld ms for the PIN, %ld ms until its services run", name, between(&began, &opened),
		    between(&opened, &done));
	}
	close(lock);
	return rc;
}

/* -------------------------------------------------------------- the start -- */
/* No hash of the PIN in /etc/shadow, in its backup, nor in the blocks they leave behind */
static void no_hash(const char *name)
{
	const char *argv[] = { "usermod", "-p", "*", "--", name, NULL };
	const char *backup[] = { "cp", "-p", "--remove-destination", "--", "/etc/shadow", "/etc/shadow-", NULL };
	struct spwd *s;
	int old[2];

#ifdef KITE_TEST
	if (getenv("KITE_CRYPT_ROOT"))
		return;
#endif
	s = getspnam(name);
	if (!s || !strcmp(s->sp_pwdp, "*"))
		return;
	old[0] = open("/etc/shadow", O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
	old[1] = open("/etc/shadow-", O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
	if (run(argv, 0) || run(backup, 0))
		say("a hash of the PIN may still be in /etc/shadow");
	sync_folder("/etc");
	for (int i = 0; i < 2; i++)
		if (old[i] >= 0) {
			overwrite(old[i]);	/* only what no longer has a name */
			close(old[i]);
		}
}

struct owned { uint8_t id[ID_LEN]; bool found; };

/* Is this the key of somebody's home? Then both files get that person's present name. */
static void owns(const struct person *p, void *data)
{
	struct owned *o = data;
	uint8_t id[ID_LEN];

	int look = home_look(p, id);

	if (look == HOME_ODD)
		o->found = true;	/* it may be theirs: nobody can tell with this kernel */
	if (look < HOME_LOCKED || memcmp(id, o->id, ID_LEN))
		return;
	o->found = true;
	keyfile_mend(p->name, id);
}

static bool somebody_runs(uid_t uid)
{
	DIR *folder = opendir("/proc");
	struct dirent *entry;
	bool found = false;

	while (folder && !found && (entry = readdir(folder))) {
		struct stat st;

		found = entry->d_name[0] >= '1' && entry->d_name[0] <= '9' && !fstatat(dirfd(folder), entry->d_name, &st, 0) &&
			st.st_uid == uid;
	}
	if (folder)
		closedir(folder);
	return found || !folder;
}

int op_create(const char *name, const char *secret, bool fresh)
{
	char recovery[RECOVERY_LEN + 1] = "";
	uint8_t old[ID_LEN], id[ID_LEN], master[MASTER_LEN];
	struct keyfile k;
	struct person p;
	int rc = person_find(name, &p), look, lock;
	bool skeleton, key = false;

	if (rc)
		return FAILED;
	lock = hold(name);
	if (lock < 0)
		return FAILED;
	look = home_look(&p, old);
	if (look < HOME_PLAIN || !home_can(&p) || (look != HOME_PLAIN && !fresh)) {
		say(look < HOME_PLAIN ? "%s has no home, or one that cannot be looked at" : look == HOME_PLAIN ? "%s: this storage cannot encrypt" :
		    "the home of %s is encrypted already", name);
		close(lock);
		return FAILED;
	}
	/* The first start goes back to "choose a PIN": the home that was made for the
	 * first one has nothing in it yet, and nobody may know that PIN any more */
	skeleton = look != HOME_PLAIN;
	if (skeleton ? access(at("/var/lib/kite/setup/pending"), F_OK) != 0 : somebody_runs(p.uid)) {
		/* throwing a home away is for the first start only, and what a program writes
		 * while the home is copied would be lost */
		say(skeleton ? "the first start is over: the home of %s stays" : "%s is signed in", name);
		close(lock);
		return FAILED;
	}
	if (skeleton)
		waiting_end(&p, false);
	{
		/* key files of this name may be somebody's whose account had it before */
		struct owned o = { .found = false };

		if (look == HOME_PLAIN && !keyfile_id(name, o.id))
			each_person(owns, &o);
	}
	rc = home_tidy(&p);
	keyfile_drop_next(name);
	if (!rc && !recovery_new(recovery) && !master_from(recovery, master)) {
		rc = home_add_key(&p, master, id);
		key = !rc;
	} else {
		rc = FAILED;
	}
	wipe(master, sizeof(master));
	step("the key is in the kernel");
	if (!rc)
		rc = keyfile_make(&k, p.uid, 1, id, measure(), secret, recovery);
	if (!rc)
		rc = keyfile_write(name, &k, true, secret, recovery);
	if (!rc)
		rc = home_prepare(&p, id, skeleton ? at("/etc/skel") : at(p.home), skeleton);
	if (!rc) {
		/* shut, and opened again as after a restart: by the PIN, from the files */
		char again[RECOVERY_LEN + 1];

		rc = home_remove_key(&p, id) || keyfile_find(name, id, &k, NULL) || keyfile_open(&k, secret, again) ||
		     open_with(&p, again, id) || home_try(&p) ? FAILED : OK;
		wipe(again, sizeof(again));
		if (rc)
			say("the new home does not open again; it is not used");
	}
	step("all is ready for the exchange");
	if (!rc)
		rc = home_exchange(&p);
	if (rc) {
		if (key)
			home_remove_key(&p, id);
		home_tidy(&p);
		keyfile_drop_next(name);
		wipe(recovery, sizeof(recovery));
		close(lock);
		return FAILED;
	}
	step("the home is exchanged");
	/* from here on it is done; what fails now is mended at the next start */
	keyfile_promote(name);
	no_hash(name);
	step("the key files are in their places");
	if (skeleton && memcmp(old, id, ID_LEN))
		home_remove_key(&p, old);
	home_tidy(&p);
	{
		char saved[640];

		snprintf(saved, sizeof(saved), "%s/%s.saved", at(SAVED), name);
		unlink(saved);
	}
	quick_keep(name, secret, recovery);
	wipe(recovery, sizeof(recovery));
	pins_keep(name, secret);
	waiting_folder(&p);
	keyfile_spare();
	tries_end(&p, NULL, OK);	/* the files are there before the storage may be full */
	step("done");
	close(lock);
	say("the home of %s is encrypted", name);
	return OK;
}

/* ------------------------------------------------- PIN and recovery key -- */
int op_change(const char *name, const char *old, const char *new)
{
	char recovery[RECOVERY_LEN + 1];
	uint8_t id[ID_LEN];
	struct keyfile k, next;
	struct person p;
	int rc = person_find(name, &p), look, lock;
	long before[2];

	if (rc)
		return PLAIN;
	look = home_look(&p, id);
	if (look < HOME_LOCKED)
		return unopened(name, look);
	lock = hold(name);
	if (lock < 0)
		return FAILED;
	rc = tries_begin(&p, before);
	if (rc) {
		close(lock);
		return rc;
	}
	rc = keyfile_find(name, id, &k, NULL);
	if (!rc)
		rc = keyfile_open(&k, old, recovery);
	tries_end(&p, before, rc);
	if (!rc) {
		char path[640];

		/* first: were we to end half way, the lock screen would go on taking the old one */
		quick_path(name, path);
		unlink(path);
		rc = keyfile_make(&next, p.uid, k.number + 1, id, k.cost, new, recovery) ||
		     keyfile_write(name, &next, false, new, recovery) ? FAILED : OK;
		if (!rc && home_look(&p, id) == HOME_OPEN)
			quick_keep(name, new, recovery);
		wipe(recovery, sizeof(recovery));
		if (!rc)
			pins_keep(name, new);
	}
	step("done");
	close(lock);
	return rc;
}

int op_recover(const char *name, const char *typed, const char *new)
{
	char recovery[RECOVERY_LEN + 1];
	uint8_t id[ID_LEN];
	struct keyfile k, next;
	struct person p;
	int rc = person_find(name, &p), look, lock;
	bool files;

	if (rc)
		return PLAIN;
	rc = recovery_read(typed, recovery);
	if (rc)
		return rc;
	look = home_look(&p, id);
	if (look < HOME_LOCKED)
		return unopened(name, look);
	lock = hold(name);
	if (lock < 0)
		return FAILED;
	rc = open_with(&p, recovery, id);
	if (!rc) {
		files = !keyfile_find(name, id, &k, NULL);
		if (keyfile_make(&next, p.uid, files ? k.number + 1 : 1, id, files ? k.cost : measure(), new, recovery) ||
		    keyfile_write(name, &next, false, new, recovery))
			rc = KEPT;	/* open all the same: somebody has to make room */
		quick_keep(name, new, recovery);
		if (!rc)
			pins_keep(name, new);
		tries_end(&p, NULL, OK);
		waiting_end(&p, true);
	}
	wipe(recovery, sizeof(recovery));
	step("done");
	close(lock);
	return rc;
}

int op_recovery(const char *name, const char *secret, char shown[RECOVERY_LEN + RECOVERY_LEN / 4])
{
	char recovery[RECOVERY_LEN + 1];
	uint8_t id[ID_LEN];
	struct keyfile k;
	struct person p;
	int rc = person_find(name, &p), look, lock;
	long before[2];

	if (rc)
		return PLAIN;
	look = home_look(&p, id);
	if (look < HOME_LOCKED)
		return unopened(name, look);
	lock = hold(name);
	if (lock < 0)
		return FAILED;
	rc = tries_begin(&p, before);
	if (rc) {
		close(lock);
		return rc;
	}
	rc = keyfile_find(name, id, &k, NULL);
	if (!rc)
		rc = keyfile_open(&k, secret, recovery);
	tries_end(&p, before, rc);
	if (!rc)
		recovery_show(recovery, shown);
	wipe(recovery, sizeof(recovery));
	close(lock);
	return rc;
}

/* Somebody has written the recovery key down or saved it: no more reminders */
int op_saved(const char *name)
{
	char path[640];
	struct person p;
	uint8_t id[ID_LEN];
	int fd;

	if (person_find(name, &p) || home_look(&p, id) < HOME_LOCKED || make_folder(at(SAVED), 0700))
		return FAILED;
	snprintf(path, sizeof(path), "%s/%s.saved", at(SAVED), name);
	fd = open(path, O_WRONLY | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
	if (fd < 0)
		return FAILED;
	close(fd);
	return sync_folder(at(SAVED));
}

int op_status(const char *name, int out)
{
	char text[256], path[640];
	uint8_t id[ID_LEN];
	struct keyfile k;
	struct person p;
	int look, good = 0, n;

	if (person_find(name, &p))
		return PLAIN;
	look = home_look(&p, id);
	if (look >= HOME_LOCKED)
		keyfile_find(name, id, &k, &good);
	snprintf(path, sizeof(path), "%s/%s.saved", at(SAVED), name);
	n = snprintf(text, sizeof(text), "encrypted=%s\nopen=%s\nkeyfiles=%d\nsaved=%s\npossible=%s\n",
		     look >= HOME_LOCKED || look == HOME_ODD ? "yes" : "no", look == HOME_LOCKED || look == HOME_ODD ? "no" : "yes", good,
		     access(path, F_OK) ? "no" : "yes", home_can(&p) ? "yes" : "no");
	return write_whole(out, text, n) ? FAILED : look >= HOME_LOCKED || look == HOME_ODD ? OK : PLAIN;
}

/* For the first start, when another name is chosen: before the account is removed
 * its waiting home goes, afterwards what belonged to nobody. The key files of an
 * account that is still there are never touched. */
int op_forget(const char *name)
{
	char path[640];
	struct person p;
	struct owned o = { .found = false };

	if (!*name || strchr(name, '/') || name[0] == '.' || strlen(name) >= sizeof(p.name))
		return FAILED;
	if (getpwnam(name)) {
		if (person_find(name, &p))
			return PLAIN;
		snprintf(path, sizeof(path), "%s/%u/waiting.json", at("/var/lib/kite/waiting"), p.uid);
		unlink(path);		/* written again with the next sign-in, should the account stay */
		return waiting_end(&p, false);
	}
	/* an account that was renamed still opens its home with these files */
	if (!keyfile_id(name, o.id))
		each_person(owns, &o);
	if (o.found) {
		say("the key files of %s belong to somebody's home: they stay", name);
		return FAILED;
	}
	keyfile_forget(name);
	snprintf(path, sizeof(path), "%s/%s.saved", at(SAVED), name);
	unlink(path);
	return OK;
}

/* ------------------------------------------------- start and switch-off -- */
static void at_start(const struct person *p, void *data)
{
	uint8_t id[ID_LEN];
	int look = home_look(p, id), mended;

	(void)data;
	if (look == HOME_PLAIN) {
		/* the power went while the encrypted home was being made: not used yet */
		home_tidy(p);
		keyfile_drop_next(p->name);
	}
	if (look != HOME_LOCKED && look != HOME_OPEN)
		return;
	waiting_folder(p);
	mended = keyfile_mend(p->name, id);
	if (mended > 0)
		say("%d of the two key files of %s mended from the other", mended, p->name);
	if (mended < 0) {
		struct keyfile k;

		if (keyfile_find(p->name, id, &k, NULL))
			say("NO KEY FILE of %s can be read: the recovery key is needed", p->name);
		else
			say("the second key file of %s could not be mended: no room?", p->name);
	} else {
		keyfile_spare();
		home_tidy(p);		/* the unencrypted one that was exchanged */
		no_hash(p->name);
	}
	if (look == HOME_LOCKED)
		waiting_begin(p);
}

int op_boot(void)
{
	make_folder(at("/run/kite-crypt"), 0755);
	make_folder(at(PRIVATE), 0700);
	each_person(at_start, NULL);
	return OK;
}

static void at_end(const struct person *p, void *data)
{
	uint8_t id[ID_LEN];
	char path[640];

	quick_path(p->name, path);
	unlink(path);
	if (home_look(p, id) == HOME_OPEN && home_remove_key(p, id))
		*(int *)data = FAILED;
}

int op_lock(void)
{
	int rc = OK, fd;

	each_person(at_end, &rc);
	/* names and contents that were read stay in memory otherwise */
	fd = open("/proc/sys/vm/drop_caches", O_WRONLY | O_CLOEXEC);
	if (fd >= 0) {
		if (write(fd, "3", 1) != 1)
			say("the caches could not be emptied");
		close(fd);
	}
	return rc;
}
