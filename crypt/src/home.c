/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The home folder and the kernel's file system encryption
 * (Documentation/filesystems/fscrypt.rst). */
#define _GNU_SOURCE
#include "kite-crypt.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/fscrypt.h>
#include <pwd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

int person_find(const char *name, struct person *p)
{
	struct passwd *pw;
	char *slash;

	if (!*name || strlen(name) >= sizeof(p->name) || strchr(name, '/') || name[0] == '.')
		return FAILED;
	pw = getpwnam(name);
	if (!pw || pw->pw_uid < 1000 || pw->pw_uid >= 60000 || strlen(pw->pw_dir) >= sizeof(p->home))
		return PLAIN;		/* root and the system's own accounts have nothing encrypted */
	memset(p, 0, sizeof(*p));
	strcpy(p->name, name);
	p->uid = pw->pw_uid;
	p->gid = pw->pw_gid;
	strcpy(p->home, pw->pw_dir);
	strcpy(p->parent, pw->pw_dir);
	slash = strrchr(p->parent, '/');
	if (!slash || slash == p->parent || !slash[1] || strlen(slash + 1) >= sizeof(p->base))
		return PLAIN;		/* "/", "/nonexistent" */
	strcpy(p->base, slash + 1);
	*slash = 0;
	return OK;
}

/* The folder the homes are in, without what is mounted over them: the waiting
 * home lies over the real one */
static int open_parent(const struct person *p)
{
	int tree = syscall(SYS_open_tree, AT_FDCWD, at(p->parent), OPEN_TREE_CLONE | OPEN_TREE_CLOEXEC), fd;

	if (tree < 0)
		return open(at(p->parent), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	fd = openat(tree, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	close(tree);
	return fd;
}

static int open_home(const struct person *p)
{
	int parent = open_parent(p), fd;

	if (parent < 0)
		return -1;
	fd = openat(parent, p->base, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	close(parent);
	return fd;
}

static void beside(const struct person *p, char out[512])
{
	snprintf(out, 512, "%s/.kite-crypt.%s.new", at(p->parent), p->base);
}

static int get_policy(int fd, struct fscrypt_get_policy_ex_arg *arg)
{
#ifdef KITE_TEST
	if (getenv("KITE_CRYPT_OLD_KERNEL")) {
		errno = EOPNOTSUPP;
		return -1;
	}
#endif
	return ioctl(fd, FS_IOC_GET_ENCRYPTION_POLICY_EX, arg);
}

/* OK, PLAIN, FAILED; DAMAGED: encrypted, and that is all this kernel knows */
static int policy_of(int fd, uint8_t id[ID_LEN])
{
	struct fscrypt_get_policy_ex_arg arg = { .policy_size = sizeof(arg.policy) };

	if (get_policy(fd, &arg)) {
		/* a kernel without encryption says the same of an encrypted folder and of any other.
		 * Taken for not encrypted, its key files would be tidied away */
		struct statx more;

		if (errno != ENODATA && errno != EOPNOTSUPP && errno != ENOTTY)
			return FAILED;
		if (statx(fd, "", AT_EMPTY_PATH, 0, &more) || more.stx_attributes & STATX_ATTR_ENCRYPTED)
			return DAMAGED;
		return PLAIN;
	}
	if (arg.policy.version != FSCRYPT_POLICY_V2)
		return FAILED;
	memcpy(id, arg.policy.v2.master_key_identifier, ID_LEN);
	return OK;
}

static uint32_t key_state(int fd, const uint8_t id[ID_LEN])
{
	struct fscrypt_get_key_status_arg arg = { .key_spec.type = FSCRYPT_KEY_SPEC_TYPE_IDENTIFIER };

	memcpy(arg.key_spec.u.identifier, id, ID_LEN);
	return ioctl(fd, FS_IOC_GET_ENCRYPTION_KEY_STATUS, &arg) ? 0 : arg.status;
}

int home_look(const struct person *p, uint8_t id[ID_LEN])
{
	int fd = open_home(p), rc;

	if (fd < 0)
		return HOME_NONE;
	rc = policy_of(fd, id);
	if (rc == PLAIN)
		rc = HOME_PLAIN;
	else if (rc == DAMAGED)
		rc = HOME_ODD;
	else if (rc)
		rc = HOME_NONE;
	else
		rc = key_state(fd, id) == FSCRYPT_KEY_STATUS_PRESENT ? HOME_OPEN : HOME_LOCKED;
	close(fd);
	return rc;
}

/* Can this file system and this kernel encrypt at all? Asking for the state of a
 * key says so without changing anything. */
bool home_can(const struct person *p)
{
	struct fscrypt_get_key_status_arg arg = { .key_spec.type = FSCRYPT_KEY_SPEC_TYPE_IDENTIFIER };
	int fd = open_parent(p);
	bool can = fd >= 0 && !ioctl(fd, FS_IOC_GET_ENCRYPTION_KEY_STATUS, &arg);

	if (fd >= 0)
		close(fd);
	return can;
}

int home_add_key(const struct person *p, const uint8_t master[MASTER_LEN], uint8_t id[ID_LEN])
{
	struct fscrypt_add_key_arg *arg = calloc(1, sizeof(*arg) + MASTER_LEN);
	int fd = open_parent(p), rc = FAILED;

	if (arg && fd >= 0) {
		arg->key_spec.type = FSCRYPT_KEY_SPEC_TYPE_IDENTIFIER;
		arg->raw_size = MASTER_LEN;
		memcpy(arg->raw, master, MASTER_LEN);
		if (!ioctl(fd, FS_IOC_ADD_ENCRYPTION_KEY, arg)) {
			memcpy(id, arg->key_spec.u.identifier, ID_LEN);
			rc = OK;
		} else {
			say("the kernel does not take the key: %m");
		}
		wipe(arg, sizeof(*arg) + MASTER_LEN);
	}
	free(arg);
	if (fd >= 0)
		close(fd);
	return rc;
}

int home_remove_key(const struct person *p, const uint8_t id[ID_LEN])
{
	struct fscrypt_remove_key_arg arg = { .key_spec.type = FSCRYPT_KEY_SPEC_TYPE_IDENTIFIER };
	int fd = open_parent(p), rc = OK;

	if (fd < 0)
		return FAILED;
	memcpy(arg.key_spec.u.identifier, id, ID_LEN);
	syncfs(fd);
	if (ioctl(fd, FS_IOC_REMOVE_ENCRYPTION_KEY_ALL_USERS, &arg) && errno != ENOKEY) {
		say("the key could not be taken from the kernel: %m");
		rc = FAILED;
	} else if (arg.removal_status_flags & FSCRYPT_KEY_REMOVAL_STATUS_FLAG_FILES_BUSY) {
		say("the key is gone, but files are still open");
	}
	close(fd);
	return rc;
}

/* An encrypted folder beside the home with all of FROM in it. The key is there. */
int home_prepare(const struct person *p, const uint8_t id[ID_LEN], const char *from, bool chown_all)
{
	struct fscrypt_policy_v2 policy = {
		.version = FSCRYPT_POLICY_V2,
		.contents_encryption_mode = FSCRYPT_MODE_AES_256_XTS,
		.filenames_encryption_mode = FSCRYPT_MODE_AES_256_CTS,
		.flags = FSCRYPT_POLICY_FLAGS_PAD_32,
	};
	char new[512], owner[32];
	const char *copy[] = { "cp", "-aT", "--", from, new, NULL };
	const char *own[] = { "chown", "-Rh", "--", owner, new, NULL };
	int fd, rc = FAILED;

	beside(p, new);
	snprintf(owner, sizeof(owner), "%u:%u", p->uid, p->gid);
	memcpy(policy.master_key_identifier, id, ID_LEN);
	if (mkdir(new, 0700))
		return FAILED;
	step("the folder beside the home is made");
	fd = open(new, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0)
		return FAILED;
	if (ioctl(fd, FS_IOC_SET_ENCRYPTION_POLICY, &policy)) {
		say("this file system does not encrypt: %m");
	} else {
		step("the folder is encrypted");
		if (run(copy, 0))
			say("the home could not be copied: no room?");
		else if (chown_all && run(own, 0))
			say("the copy could not be given to its owner");
		/* a home is nobody else's business, whatever the old one allowed */
		else if (!fchmod(fd, 0700) && !syncfs(fd))
			rc = OK;
	}
	close(fd);
	step("the home is copied");
	return rc;
}

/* Is the folder beside really encrypted and really open? */
int home_try(const struct person *p)
{
	struct dirent *entry;
	uint8_t id[ID_LEN];
	char new[512];
	DIR *folder;
	int fd, rc = OK;

	beside(p, new);
	fd = open(new, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0)
		return FAILED;
	if (policy_of(fd, id) || key_state(fd, id) != FSCRYPT_KEY_STATUS_PRESENT || !(folder = fdopendir(fd))) {
		close(fd);
		return FAILED;
	}
	/* a name that opens is a name that was deciphered; the contents have the same key */
	while ((entry = readdir(folder)) && !rc) {
		struct stat st;

		if (fstatat(fd, entry->d_name, &st, AT_SYMLINK_NOFOLLOW))
			rc = FAILED;
		if (!rc && S_ISREG(st.st_mode)) {
			char byte;
			int file = openat(fd, entry->d_name, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);

			if (file < 0 || read(file, &byte, 1) < 0)
				rc = FAILED;
			if (file >= 0)
				close(file);
		}
	}
	closedir(folder);
	return rc;
}

/* The one moment from which on the home is encrypted */
int home_exchange(const struct person *p)
{
	char new[512];

	beside(p, new);
	if (renameat2(AT_FDCWD, new, AT_FDCWD, at(p->home), RENAME_EXCHANGE)) {
		say("the encrypted folder cannot take the home's place: %m");
		return FAILED;
	}
	/* it has happened: from here on "it did not work" would throw the wrong one away */
	if (sync_folder(at(p->parent)))
		say("the exchange of the home may not be on the storage yet: %m");
	return OK;
}

/* What lies beside the home: an unfinished new one, or the old one */
int home_tidy(const struct person *p)
{
	char new[512];
	const char *remove[] = { "rm", "-rf", "--one-file-system", "--", new, NULL };
	struct stat st;

	beside(p, new);
	if (lstat(new, &st))
		return OK;
	if (run(remove, 0))
		return FAILED;
	return sync_folder(at(p->parent));
}

void each_person(void (*what)(const struct person *p, void *data), void *data)
{
	/* the list first: WHAT may ask for an account itself */
	struct person *all = NULL;
	struct passwd *pw;
	int n = 0;

	setpwent();
	while ((pw = getpwent())) {
		struct person *more;

		if (pw->pw_uid < 1000 || pw->pw_uid >= 60000 || strlen(pw->pw_name) >= sizeof(all->name))
			continue;
		more = realloc(all, (n + 1) * sizeof(*all));
		if (!more)
			break;
		all = more;
		strcpy(all[n++].name, pw->pw_name);
	}
	endpwent();
	for (int i = 0; i < n; i++) {
		struct person p;

		if (!person_find(all[i].name, &p))
			what(&p, data);
	}
	free(all);
}
