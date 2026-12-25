/* SPDX-License-Identifier: GPL-2.0-or-later */
/* kite-crypt: a person's home folder, encrypted by the file system (fscrypt v2).
 * docs/ENCRYPTION.md says what for and why so. */
#ifndef KITE_CRYPT_H
#define KITE_CRYPT_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

/* what every command ends with, and what the PAM module goes by */
enum {
	OK = 0,
	WRONG = 1,		/* the PIN, password or recovery key is not the right one */
	PLAIN = 2,		/* this person's home is not encrypted */
	DAMAGED = 3,		/* no key file can be read: only the recovery key opens it */
	FAILED = 4,		/* something else; nothing was changed */
	WAIT = 5,		/* too many wrong ones: not even looked at */
	KEPT = 6,		/* opened with the recovery key, but there was no room to keep the new PIN */
};

#define SECRET_MAX 512
#define RECOVERY_CHARS 30	/* 5 bits each */
#define RECOVERY_CHECK 2
#define RECOVERY_LEN (RECOVERY_CHARS + RECOVERY_CHECK)
#define MASTER_LEN 64
#define ID_LEN 16
#define KEYRING_LEN 64

struct cost { uint32_t kib, passes, lanes; };

/* ---- util.c ---- */
void say(const char *format, ...) __attribute__((format(printf, 1, 2)));
const char *at(const char *path);			/* with the test's folder in front; one of 8 buffers */
void wipe(void *p, size_t n);
int random_bytes(void *p, size_t n);
int run(const char *const argv[], unsigned seconds);	/* 0: it ended well */
int make_folder(const char *path, mode_t mode);
int sync_folder(const char *path);
int write_whole(int fd, const void *p, size_t n);
ssize_t read_whole(int fd, void *p, size_t n);
void overwrite(int fd);
void step(const char *what);				/* tests stop or copy the storage here */

/* ---- secret.c ---- */
int stretch(const char *secret, const uint8_t *salt, size_t salt_len, struct cost cost, uint8_t *key, size_t key_len);
struct cost measure(void);
int seal(const uint8_t key[32], const uint8_t nonce[12], const void *head, size_t head_len, const uint8_t *in, size_t n,
	 uint8_t *out, uint8_t tag[16]);
int unseal(const uint8_t key[32], const uint8_t nonce[12], const void *head, size_t head_len, const uint8_t *in, size_t n,
	   const uint8_t tag[16], uint8_t *out);
int digest(const void *p, size_t n, uint8_t out[32]);
int recovery_new(char out[RECOVERY_LEN + 1]);
int recovery_read(const char *typed, char out[RECOVERY_LEN + 1]);	/* OK, or WRONG: a slip of the pen */
void recovery_show(const char *key, char out[RECOVERY_LEN + RECOVERY_LEN / 4]);
int master_from(const char *recovery, uint8_t master[MASTER_LEN]);
int keyring_from(const char *recovery, char out[KEYRING_LEN + 1]);

/* ---- keyfile.c ---- */
struct keyfile {
	uint64_t number;			/* the newest counts */
	uint32_t uid;
	struct cost cost;
	uint8_t salt[32], id[ID_LEN], nonce[12], sealed[RECOVERY_LEN], tag[16];
};
int keyfile_make(struct keyfile *k, uid_t uid, uint64_t number, const uint8_t id[ID_LEN], struct cost cost,
		 const char *secret, const char *recovery);
int keyfile_open(const struct keyfile *k, const char *secret, char recovery[RECOVERY_LEN + 1]);
bool keyfile_there(const char *name);
int keyfile_id(const char *name, uint8_t id[ID_LEN]);
void keyfile_forget(const char *name);
int keyfile_find(const char *name, const uint8_t id[ID_LEN], struct keyfile *k, int *good);
int keyfile_write(const char *name, const struct keyfile *k, bool next, const char *secret, const char *recovery);
int keyfile_promote(const char *name);
void keyfile_spare(void);
void keyfile_drop_next(const char *name);
int keyfile_mend(const char *name, const uint8_t id[ID_LEN]);	/* files mended, or -1 */

/* ---- home.c ---- */
struct person { char name[64]; uid_t uid; gid_t gid; char home[256], parent[256], base[128]; };
int person_find(const char *name, struct person *p);
enum { HOME_ODD, HOME_NONE, HOME_PLAIN, HOME_LOCKED, HOME_OPEN };	/* ODD: encrypted, but this kernel cannot say more */
int home_look(const struct person *p, uint8_t id[ID_LEN]);
bool home_can(const struct person *p);
int home_add_key(const struct person *p, const uint8_t master[MASTER_LEN], uint8_t id[ID_LEN]);
int home_remove_key(const struct person *p, const uint8_t id[ID_LEN]);
int home_prepare(const struct person *p, const uint8_t id[ID_LEN], const char *from, bool chown_all);
int home_try(const struct person *p);
int home_exchange(const struct person *p);
int home_tidy(const struct person *p);
void each_person(void (*what)(const struct person *p, void *data), void *data);

/* ---- tries.c ---- */
void tries_asker(uid_t uid);
int tries_begin(const struct person *p, long before[2]);
void tries_end(const struct person *p, const long before[2], int rc);

/* ---- wait.c ---- */
int waiting_begin(const struct person *p);
int waiting_end(const struct person *p, bool start_again);
bool locked_mark(const struct person *p);
void locked_set(const struct person *p, bool yes);
void waiting_folder(const struct person *p);

/* ---- ops.c ---- */
int op_create(const char *name, const char *secret, bool fresh);
int op_auth(const char *name, const char *secret, char keyring[KEYRING_LEN + 1]);
int op_change(const char *name, const char *old, const char *new);
int op_recover(const char *name, const char *typed, const char *new);
int op_recovery(const char *name, const char *secret, char shown[RECOVERY_LEN + RECOVERY_LEN / 4]);
int op_saved(const char *name);
int op_status(const char *name, int out);
int op_forget(const char *name);
int op_boot(void);
int op_lock(void);
#endif
