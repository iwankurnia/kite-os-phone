/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Everything that is cryptography, by OpenSSL. */
#include "kite-crypt.h"
#include <openssl/core_names.h>
#include <openssl/evp.h>
#include <openssl/kdf.h>
#include <openssl/params.h>
#include <openssl/thread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define TARGET_MS 1500		/* one try on this phone */
#define KIB_LEAST (64 * 1024)
#define KIB_MOST (256 * 1024)
#define PASSES_LEAST 3
#define PASSES_MOST 64

/* argon2id (RFC 9106). FAILED also when there is not enough memory: that must
 * never be told as a wrong PIN. */
int stretch(const char *secret, const uint8_t *salt, size_t salt_len, struct cost cost, uint8_t *key, size_t key_len)
{
	EVP_KDF *kdf = EVP_KDF_fetch(NULL, "ARGON2ID", NULL);
	EVP_KDF_CTX *ctx = kdf ? EVP_KDF_CTX_new(kdf) : NULL;
	uint32_t threads = cost.lanes;
	int rc = FAILED;

	if (!OSSL_set_max_threads(NULL, threads))
		threads = 1;		/* slower, the same result */
	if (ctx) {
		OSSL_PARAM params[] = {
			OSSL_PARAM_construct_octet_string(OSSL_KDF_PARAM_PASSWORD, (void *)secret, strlen(secret)),
			OSSL_PARAM_construct_octet_string(OSSL_KDF_PARAM_SALT, (void *)salt, salt_len),
			OSSL_PARAM_construct_uint32(OSSL_KDF_PARAM_ITER, &cost.passes),
			OSSL_PARAM_construct_uint32(OSSL_KDF_PARAM_ARGON2_MEMCOST, &cost.kib),
			OSSL_PARAM_construct_uint32(OSSL_KDF_PARAM_ARGON2_LANES, &cost.lanes),
			OSSL_PARAM_construct_uint32(OSSL_KDF_PARAM_THREADS, &threads),
			OSSL_PARAM_construct_end(),
		};

		if (EVP_KDF_derive(ctx, key, key_len, params) == 1)
			rc = OK;
	}
	EVP_KDF_CTX_free(ctx);
	EVP_KDF_free(kdf);
	return rc;
}

/* What a try may cost, measured here and now: never less than the least, however
 * slow the phone is */
struct cost measure(void)
{
	struct cost c = { KIB_LEAST, PASSES_LEAST, 4 };
	uint8_t salt[16] = { 0 }, key[32];
	struct timespec from, to;
	long ms;

#ifdef KITE_TEST
	if (getenv("KITE_CRYPT_CHEAP"))
		return (struct cost){ 1024, 1, 1 };
#endif
	clock_gettime(CLOCK_MONOTONIC, &from);
	if (stretch("how fast is this phone", salt, sizeof(salt), c, key, sizeof(key)))
		return c;
	clock_gettime(CLOCK_MONOTONIC, &to);
	ms = (to.tv_sec - from.tv_sec) * 1000 + (to.tv_nsec - from.tv_nsec) / 1000000;
	if (ms < 1)
		ms = 1;
	/* memory first: it is what a graphics card lacks */
	while (c.kib < KIB_MOST && ms * 2 <= TARGET_MS) {
		c.kib *= 2;
		ms *= 2;
	}
	c.passes = PASSES_LEAST * TARGET_MS / ms;
	if (c.passes < PASSES_LEAST)
		c.passes = PASSES_LEAST;
	if (c.passes > PASSES_MOST)
		c.passes = PASSES_MOST;
	return c;
}

int seal(const uint8_t key[32], const uint8_t nonce[12], const void *head, size_t head_len, const uint8_t *in, size_t n,
	 uint8_t *out, uint8_t tag[16])
{
	EVP_CIPHER_CTX *ctx = EVP_CIPHER_CTX_new();
	int len, rc = FAILED;

	if (ctx && EVP_EncryptInit_ex(ctx, EVP_aes_256_gcm(), NULL, key, nonce) == 1 &&
	    EVP_EncryptUpdate(ctx, NULL, &len, head, head_len) == 1 &&
	    EVP_EncryptUpdate(ctx, out, &len, in, n) == 1 && (size_t)len == n &&
	    EVP_EncryptFinal_ex(ctx, out + len, &len) == 1 &&
	    EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_GET_TAG, 16, tag) == 1)
		rc = OK;
	EVP_CIPHER_CTX_free(ctx);
	return rc;
}

int unseal(const uint8_t key[32], const uint8_t nonce[12], const void *head, size_t head_len, const uint8_t *in, size_t n,
	   const uint8_t tag[16], uint8_t *out)
{
	EVP_CIPHER_CTX *ctx = EVP_CIPHER_CTX_new();
	int len, rc = FAILED;

	if (ctx && EVP_DecryptInit_ex(ctx, EVP_aes_256_gcm(), NULL, key, nonce) == 1 &&
	    EVP_DecryptUpdate(ctx, NULL, &len, head, head_len) == 1 &&
	    EVP_DecryptUpdate(ctx, out, &len, in, n) == 1 && (size_t)len == n &&
	    EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_SET_TAG, 16, (void *)tag) == 1)
		rc = EVP_DecryptFinal_ex(ctx, out + len, &len) == 1 ? OK : WRONG;
	EVP_CIPHER_CTX_free(ctx);
	if (rc != OK)
		wipe(out, n);
	return rc;
}

int digest(const void *p, size_t n, uint8_t out[32])
{
	return EVP_Digest(p, n, out, NULL, EVP_sha256(), NULL) == 1 ? OK : FAILED;
}

/* ------------------------------------------------------ the recovery key --
 * 32 signs in groups of four. No I, O, 0 and 1; small letters, spaces and
 * dashes do not matter, and a 1 can only have been an L. The last two signs
 * are a sum over the others, so that a slip is told from a wrong key. */
static const char SIGNS[33] = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";

static int sum(const char *key, char out[RECOVERY_CHECK])
{
	uint8_t hash[32];

	if (digest(key, RECOVERY_CHARS, hash))
		return FAILED;
	for (int i = 0; i < RECOVERY_CHECK; i++)
		out[i] = SIGNS[hash[i] & 31];
	return OK;
}

int recovery_new(char out[RECOVERY_LEN + 1])
{
	uint8_t bits[RECOVERY_CHARS];

	if (random_bytes(bits, sizeof(bits)))
		return FAILED;
	for (int i = 0; i < RECOVERY_CHARS; i++)
		out[i] = SIGNS[bits[i] & 31];
	wipe(bits, sizeof(bits));
	out[RECOVERY_LEN] = 0;
	return sum(out, out + RECOVERY_CHARS);
}

int recovery_read(const char *typed, char out[RECOVERY_LEN + 1])
{
	char check[RECOVERY_CHECK];
	int n = 0;

	for (; *typed; typed++) {
		char c = *typed;

		if (c == ' ' || c == '-' || c == '\t' || c == '\r' || c == '\n')
			continue;
		if (c >= 'a' && c <= 'z')
			c -= 'a' - 'A';
		if (c == '1' || c == 'I')
			c = 'L';
		if (n == RECOVERY_LEN || !strchr(SIGNS, c)) {
			wipe(out, RECOVERY_LEN + 1);
			return WRONG;
		}
		out[n++] = c;
	}
	out[n] = 0;
	if (n != RECOVERY_LEN || sum(out, check) || memcmp(check, out + RECOVERY_CHARS, RECOVERY_CHECK)) {
		wipe(out, RECOVERY_LEN + 1);
		return WRONG;
	}
	return OK;
}

void recovery_show(const char *key, char out[RECOVERY_LEN + RECOVERY_LEN / 4])
{
	for (int i = 0; i < RECOVERY_LEN; i++) {
		if (i && i % 4 == 0)
			*out++ = '-';
		*out++ = key[i];
	}
	*out = 0;
}

static int derive(const char *recovery, const char *what, uint8_t *out, size_t n)
{
	EVP_KDF *kdf = EVP_KDF_fetch(NULL, "HKDF", NULL);
	EVP_KDF_CTX *ctx = kdf ? EVP_KDF_CTX_new(kdf) : NULL;
	int rc = FAILED;

	if (ctx) {
		OSSL_PARAM params[] = {
			OSSL_PARAM_construct_utf8_string(OSSL_KDF_PARAM_DIGEST, "SHA512", 0),
			OSSL_PARAM_construct_octet_string(OSSL_KDF_PARAM_KEY, (void *)recovery, RECOVERY_CHARS),
			OSSL_PARAM_construct_octet_string(OSSL_KDF_PARAM_SALT, "KiteOS", 6),
			OSSL_PARAM_construct_octet_string(OSSL_KDF_PARAM_INFO, (void *)what, strlen(what)),
			OSSL_PARAM_construct_end(),
		};

		if (EVP_KDF_derive(ctx, out, n, params) == 1)
			rc = OK;
	}
	EVP_KDF_CTX_free(ctx);
	EVP_KDF_free(kdf);
	return rc;
}

int master_from(const char *recovery, uint8_t master[MASTER_LEN])
{
	return derive(recovery, "home folder, 1", master, MASTER_LEN);
}

/* The password of the login keyring (gnome-keyring: the browser's saved passwords
 * hang on it). It never changes: with the PIN itself, a new one that came with the
 * recovery key would have shut the keyring for good. */
int keyring_from(const char *recovery, char out[KEYRING_LEN + 1])
{
	uint8_t raw[KEYRING_LEN / 2];

	if (derive(recovery, "login keyring, 1", raw, sizeof(raw)))
		return FAILED;
	for (size_t i = 0; i < sizeof(raw); i++) {
		out[2 * i] = "0123456789abcdef"[raw[i] >> 4];
		out[2 * i + 1] = "0123456789abcdef"[raw[i] & 15];
	}
	out[KEYRING_LEN] = 0;
	wipe(raw, sizeof(raw));
	return OK;
}
