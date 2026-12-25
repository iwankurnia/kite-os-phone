/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The key file: the recovery key, sealed with the PIN. Without it only the paper
 * opens the home, so there are two, in two folders; each has a checksum, is
 * written beside the old one, read back from the storage and opened with the new
 * PIN before it takes the old one's place. "Damaged" is told from "wrong PIN". */
#define _GNU_SOURCE
#include "kite-crypt.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char MAGIC[8] = "KITEKEY1";
static const char *const FOLDERS[2] = { "/var/lib/kite/crypt", "/var/lib/kite/crypt.second" };

/* magic, number, uid, cost, salt, id | nonce, sealed, tag | sha256 of it all */
#define HEAD 80
#define BODY (HEAD + 12 + RECOVERY_LEN + 16)
#define FILE_LEN (BODY + 32)

static void put(uint8_t *p, uint64_t v, int n)
{
	for (int i = 0; i < n; i++)
		p[i] = v >> (8 * i);
}

static uint64_t get(const uint8_t *p, int n)
{
	uint64_t v = 0;

	for (int i = 0; i < n; i++)
		v |= (uint64_t)p[i] << (8 * i);
	return v;
}

static void pack_head(const struct keyfile *k, uint8_t out[HEAD])
{
	memcpy(out, MAGIC, 8);
	put(out + 8, k->number, 8);
	put(out + 16, k->uid, 4);
	put(out + 20, k->cost.kib, 4);
	put(out + 24, k->cost.passes, 4);
	put(out + 28, k->cost.lanes, 4);
	memcpy(out + 32, k->salt, 32);
	memcpy(out + 64, k->id, ID_LEN);
}

static int pack(const struct keyfile *k, uint8_t out[FILE_LEN])
{
	pack_head(k, out);
	memcpy(out + HEAD, k->nonce, 12);
	memcpy(out + HEAD + 12, k->sealed, RECOVERY_LEN);
	memcpy(out + HEAD + 12 + RECOVERY_LEN, k->tag, 16);
	return digest(out, BODY, out + BODY);
}

static int unpack(const uint8_t in[FILE_LEN], struct keyfile *k)
{
	uint8_t hash[32];

	if (memcmp(in, MAGIC, 8) || digest(in, BODY, hash) || memcmp(hash, in + BODY, 32))
		return DAMAGED;
	k->number = get(in + 8, 8);
	k->uid = get(in + 16, 4);
	k->cost.kib = get(in + 20, 4);
	k->cost.passes = get(in + 24, 4);
	k->cost.lanes = get(in + 28, 4);
	memcpy(k->salt, in + 32, 32);
	memcpy(k->id, in + 64, ID_LEN);
	memcpy(k->nonce, in + HEAD, 12);
	memcpy(k->sealed, in + HEAD + 12, RECOVERY_LEN);
	memcpy(k->tag, in + HEAD + 12 + RECOVERY_LEN, 16);
	return OK;
}

int keyfile_make(struct keyfile *k, uid_t uid, uint64_t number, const uint8_t id[ID_LEN], struct cost cost,
		 const char *secret, const char *recovery)
{
	uint8_t head[HEAD], key[32];
	int rc;

	k->number = number;
	k->uid = uid;
	k->cost = cost;
	memcpy(k->id, id, ID_LEN);
	if (random_bytes(k->salt, sizeof(k->salt)) || random_bytes(k->nonce, sizeof(k->nonce)) ||
	    stretch(secret, k->salt, sizeof(k->salt), cost, key, sizeof(key)))
		return FAILED;
	pack_head(k, head);
	rc = seal(key, k->nonce, head, HEAD, (const uint8_t *)recovery, RECOVERY_LEN, k->sealed, k->tag);
	wipe(key, sizeof(key));
	return rc;
}

int keyfile_open(const struct keyfile *k, const char *secret, char recovery[RECOVERY_LEN + 1])
{
	uint8_t head[HEAD], key[32];
	int rc;

	if (stretch(secret, k->salt, sizeof(k->salt), k->cost, key, sizeof(key))) {
		say("the key could not be worked out from the PIN: too little memory?");
		return FAILED;
	}
	pack_head(k, head);
	rc = unseal(key, k->nonce, head, HEAD, k->sealed, RECOVERY_LEN, k->tag, (uint8_t *)recovery);
	wipe(key, sizeof(key));
	recovery[RECOVERY_LEN] = 0;
	return rc;
}

static void path_of(char out[640], int copy, const char *name, const char *ending)
{
	snprintf(out, 640, "%s/%s.key%s", at(FOLDERS[copy]), name, ending);
}

static int load(int copy, const char *name, const char *ending, struct keyfile *k)
{
	uint8_t raw[FILE_LEN + 1];
	char path[640];
	ssize_t n;
	int fd;

	path_of(path, copy, name, ending);
	fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
	if (fd < 0)
		return errno == ENOENT ? PLAIN : DAMAGED;
	n = read_whole(fd, raw, sizeof(raw));
	close(fd);
	return n == FILE_LEN ? unpack(raw, k) : DAMAGED;
}

static bool same(const struct keyfile *a, const struct keyfile *b)
{
	uint8_t x[FILE_LEN], y[FILE_LEN];

	return !pack(a, x) && !pack(b, y) && !memcmp(x, y, FILE_LEN);
}

static void better(const char *name, const uint8_t id[ID_LEN], struct keyfile *k, bool *found)
{
	static const char *const endings[] = { "", ".next" };
	struct keyfile one;

	for (int copy = 0; copy < 2; copy++)
		for (int e = 0; e < 2; e++) {
			if (load(copy, name, endings[e], &one) || memcmp(one.id, id, ID_LEN))
				continue;
			if (!*found || one.number > k->number)
				*k = one;
			*found = true;
		}
}

/* The newest whole file that belongs to this home: the folder's own mark decides, not
 * the account's name or number, which can be changed. GOOD: how many of the two places
 * have exactly it. */
int keyfile_find(const char *name, const uint8_t id[ID_LEN], struct keyfile *k, int *good)
{
	struct keyfile one;
	bool found = false;

	better(name, id, k, &found);
	for (int copy = 0; copy < 2 && !found; copy++) {	/* the account had another name */
		DIR *folder = opendir(at(FOLDERS[copy]));
		struct dirent *entry;

		while (folder && (entry = readdir(folder))) {
			char other[256];
			size_t n = strlen(entry->d_name);

			if (n <= 4 || n >= sizeof(other) || strcmp(entry->d_name + n - 4, ".key"))
				continue;
			memcpy(other, entry->d_name, n - 4);
			other[n - 4] = 0;
			better(other, id, k, &found);
		}
		if (folder)
			closedir(folder);
	}
	if (good) {
		*good = 0;
		for (int copy = 0; found && copy < 2; copy++)
			*good += !load(copy, name, "", &one) && same(&one, k);
	}
	return found ? OK : DAMAGED;
}

bool keyfile_there(const char *name)
{
	char path[640];
	bool there = false;

	for (int copy = 0; copy < 2; copy++) {
		path_of(path, copy, name, "");
		there = there || !access(path, F_OK);
	}
	return there;
}

int keyfile_id(const char *name, uint8_t id[ID_LEN])
{
	struct keyfile one;

	if (load(0, name, "", &one) && load(1, name, "", &one))
		return FAILED;
	memcpy(id, one.id, ID_LEN);
	return OK;
}

/* Beside its place, down to the storage, and read back from there */
static int write_beside(int copy, const char *name, const struct keyfile *k, struct keyfile *back)
{
	uint8_t raw[FILE_LEN];
	char path[640];
	int fd, rc = FAILED;

	if (pack(k, raw) || make_folder(at(FOLDERS[copy]), 0700))
		return FAILED;
	path_of(path, copy, name, ".tmp");
	fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC | O_NOFOLLOW, 0600);
	if (fd < 0)
		return FAILED;
	if (!write_whole(fd, raw, FILE_LEN) && !fsync(fd)) {
		posix_fadvise(fd, 0, 0, POSIX_FADV_DONTNEED);
		rc = OK;
	}
	if (close(fd))
		rc = FAILED;
	if (rc == OK && (load(copy, name, ".tmp", back) || !same(back, k)))
		rc = FAILED;
	if (rc)
		unlink(path);
	return rc;
}

/* FROM takes TO's place; what was there is overwritten */
static int move_in(int copy, const char *name, const char *from, const char *to)
{
	char a[640], b[640];
	int old, rc;

	path_of(a, copy, name, from);
	path_of(b, copy, name, to);
	old = open(b, O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
	rc = rename(a, b) ? FAILED : OK;
	if (!rc && sync_folder(at(FOLDERS[copy])))	/* it counts from now on: no way back to "not changed" */
		say("a key file may not be on the storage yet: %m");
	step("one key file is in its place");
	if (old >= 0) {
		if (!rc)
			overwrite(old);
		close(old);
	}
	return rc;
}

/* A little room of our own, given up when the storage is full: a new PIN after a
 * forgotten one must not fail for want of 8 kB. */
#define SPARE "/var/lib/kite/crypt/spare"
#define SPARE_LEN (64 * 1024)

void keyfile_spare(void)
{
	struct stat st;
	int fd;

	if (make_folder(at(FOLDERS[0]), 0700) || (!stat(at(SPARE), &st) && st.st_size == SPARE_LEN))
		return;
	fd = open(at(SPARE), O_WRONLY | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
	if (fd < 0)
		return;
	if (posix_fallocate(fd, 0, SPARE_LEN) || fsync(fd))
		unlink(at(SPARE));
	close(fd);
}

static bool give_up_spare(void)
{
	int fd;

	if (unlink(at(SPARE)))
		return false;
	fd = open(at(FOLDERS[0]), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	if (fd >= 0) {
		syncfs(fd);		/* only then its blocks can be used again */
		close(fd);
	}
	return true;
}

static int write_both_beside(const char *name, const struct keyfile *k, struct keyfile *back)
{
	int rc = OK;

	for (int copy = 0; copy < 2 && !rc; copy++) {
		rc = write_beside(copy, name, k, back);
		step("a key file is written beside its place");
	}
	return rc;
}

/* Both files anew. Until the first rename nothing has changed; from it on the
 * new PIN is the right one, whatever happens to the second file. */
int keyfile_write(const char *name, const struct keyfile *k, bool next, const char *secret, const char *recovery)
{
	const char *place = next ? ".next" : "";
	char again[RECOVERY_LEN + 1], path[640];
	struct keyfile back;
	int rc = write_both_beside(name, k, &back);

	if (rc && give_up_spare())
		rc = write_both_beside(name, k, &back);
	if (!rc) {
		rc = keyfile_open(&back, secret, again) || memcmp(again, recovery, RECOVERY_LEN) ? FAILED : OK;
		wipe(again, sizeof(again));
	}
	if (rc) {
		say("the new key files could not be written; the old ones are as they were");
		for (int copy = 0; copy < 2; copy++) {
			path_of(path, copy, name, ".tmp");
			unlink(path);
		}
		return FAILED;
	}
	if (move_in(0, name, ".tmp", place))
		return FAILED;
	if (move_in(1, name, ".tmp", place)) {
		if (next)
			return FAILED;
		say("only one of the two key files is new; the next start mends the other");
	}
	return OK;
}

/* The home has been exchanged: the key files that were waiting are the ones */
int keyfile_promote(const char *name)
{
	char path[640];
	int rc = OK;

	for (int copy = 0; copy < 2; copy++) {
		path_of(path, copy, name, ".next");
		if (!access(path, F_OK) && move_in(copy, name, ".next", ""))
			rc = FAILED;
	}
	return rc;
}

void keyfile_drop_next(const char *name)
{
	char path[640];

	for (int copy = 0; copy < 2; copy++) {
		path_of(path, copy, name, ".next");
		unlink(path);
		path_of(path, copy, name, ".tmp");
		unlink(path);
	}
}

static void forget_one(int copy, const char *name, const char *ending)
{
	char path[640];
	int fd;

	path_of(path, copy, name, ending);
	fd = open(path, O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
	if (!unlink(path))
		sync_folder(at(FOLDERS[copy]));
	if (fd >= 0) {
		overwrite(fd);
		close(fd);
	}
}

/* The account is gone: nobody shall try its PIN on what is left */
void keyfile_forget(const char *name)
{
	for (int copy = 0; copy < 2; copy++) {
		forget_one(copy, name, "");
		forget_one(copy, name, ".next");
		forget_one(copy, name, ".tmp");
	}
}

/* The same home under an account's former name: an old PIN shall not open it for ever */
static void forget_others(const char *name, const uint8_t id[ID_LEN])
{
	for (int copy = 0; copy < 2; copy++) {
		DIR *folder = opendir(at(FOLDERS[copy]));
		struct dirent *entry;

		while (folder && (entry = readdir(folder))) {
			struct keyfile one;
			char other[256];
			size_t n = strlen(entry->d_name);

			if (n <= 4 || n >= sizeof(other) || strcmp(entry->d_name + n - 4, ".key"))
				continue;
			memcpy(other, entry->d_name, n - 4);
			other[n - 4] = 0;
			if (strcmp(other, name) && !load(copy, other, "", &one) && !memcmp(one.id, id, ID_LEN))
				forget_one(copy, other, "");
		}
		if (folder)
			closedir(folder);
	}
}

/* Both places get the newest whole file of this home. How many were mended;
 * -1: there is none, or it cannot be written. */
int keyfile_mend(const char *name, const uint8_t id[ID_LEN])
{
	struct keyfile best, one;
	int mended = 0;

	if (keyfile_find(name, id, &best, NULL))
		return -1;
	for (int copy = 0; copy < 2; copy++) {
		if (!load(copy, name, "", &one) && same(&one, &best))
			continue;
		if (write_beside(copy, name, &best, &one) || move_in(copy, name, ".tmp", ""))
			return -1;
		mended++;
	}
	keyfile_drop_next(name);
	forget_others(name, id);
	return mended;
}
