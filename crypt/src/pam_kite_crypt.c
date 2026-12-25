/* SPDX-License-Identifier: GPL-2.0-or-later */
/* pam_kite_crypt: the PIN of somebody whose home is encrypted. There is no hash of
 * it in /etc/shadow; it is right when it opens the key file, which kite-crypt
 * does. For everybody else the module says "ignore", and pam_unix goes on.
 *
 *   auth      root's programs (the sign-in, sudo) run kite-crypt, which opens the
 *             home when it is shut; others (the lock screen) ask its socket
 *   account   nobody gets in while the home is shut (a finger, a face, an ssh key)
 *   password  passwd: the old PIN, then the new one
 */
#define _GNU_SOURCE
#include "kite-crypt.h"
#include <errno.h>
#include <fcntl.h>
#include <pwd.h>
#include <security/pam_ext.h>
#include <security/pam_modules.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <syslog.h>
#include <unistd.h>

#define TOOL "/usr/sbin/kite-crypt"
#define SOCKET "/run/kite-crypt/socket"
#define LOCKED "/run/kite-crypt/locked"
#define SHORTEST 6

static int send_all(int fd, const char *text)
{
	size_t n = strlen(text);

	while (n) {
		ssize_t put = send(fd, text, n, MSG_NOSIGNAL);

		if (put < 0 && errno == EINTR)
			continue;
		if (put <= 0)
			return -1;
		text += put;
		n -= put;
	}
	return 0;
}

/* kite-crypt VERB NAME with up to two secrets; what it ended with. ANSWER: room for the
 * KEYRING_LEN signs it prints, or NULL */
static int ask_tool(const char *verb, const char *name, const char *one, const char *two, char *answer)
{
	struct sigaction usual = { .sa_handler = SIG_DFL }, before;
	int pair[2], status = -1;
	pid_t pid;

	if (access(TOOL, X_OK))
		return PLAIN;
	if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, pair))
		return FAILED;
	/* a program that ignores its children would take the answer away */
	sigaction(SIGCHLD, &usual, &before);
	pid = fork();
	if (pid == 0) {
		char by[16];		/* who sits before the set-uid program that loaded us */
		char *argv[] = { (char *)TOOL, (char *)verb, (char *)name, "--by", by, NULL };
		char *env[] = { "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL=C", NULL };
		int null = open("/dev/null", O_WRONLY);

		snprintf(by, sizeof(by), "%u", getuid());
		if (dup2(pair[1], 0) < 0 || dup2(answer ? pair[1] : null, 1) < 0)
			_exit(FAILED);
		if (null >= 0)
			dup2(null, 2);
		if (syscall(SYS_close_range, 3, ~0U, 0))
			for (int fd = 3; fd < 1024; fd++)
				close(fd);
		/* passwd and sudo run it as root by set-uid: all of it now */
		if (setgid(0) || setuid(0))
			_exit(FAILED);
		execve(TOOL, argv, env);
		_exit(FAILED);
	}
	close(pair[1]);
	if (pid > 0) {
		send_all(pair[0], one);
		send_all(pair[0], "\n");
		if (two) {
			send_all(pair[0], two);
			send_all(pair[0], "\n");
		}
		shutdown(pair[0], SHUT_WR);
	}
	for (size_t have = 0; pid > 0 && answer && have < KEYRING_LEN;) {
		ssize_t got = read(pair[0], answer + have, KEYRING_LEN - have);

		if (got < 0 && errno == EINTR)
			continue;
		if (got <= 0)
			break;
		have += got;
	}
	close(pair[0]);
	while (pid > 0 && waitpid(pid, &status, 0) < 0)
		if (errno != EINTR)
			break;
	sigaction(SIGCHLD, &before, NULL);
	return pid > 0 && WIFEXITED(status) ? WEXITSTATUS(status) : FAILED;
}

static int ask_socket(const char *name, const char *secret)
{
	static const char *const words[] = { "ok\n", "wrong\n", "plain\n", "damaged\n", "failed\n", "wait\n" };
	struct sockaddr_un to = { .sun_family = AF_UNIX, .sun_path = SOCKET };
	int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0), rc = FAILED;
	char answer[16] = "";
	size_t have = 0;

	if (fd < 0)
		return FAILED;
	if (connect(fd, (struct sockaddr *)&to, sizeof(to))) {
		/* not installed whole, or not a phone: pam_unix knows what to do */
		rc = errno == ENOENT ? PLAIN : FAILED;
	} else if (!send_all(fd, "check\n") && !send_all(fd, name) && !send_all(fd, "\n") && !send_all(fd, secret) &&
		   !send_all(fd, "\n") && !shutdown(fd, SHUT_WR)) {
		while (have < sizeof(answer) - 1) {
			ssize_t got = read(fd, answer + have, sizeof(answer) - 1 - have);

			if (got < 0 && errno == EINTR)
				continue;
			if (got <= 0)
				break;
			have += got;
		}
		answer[have] = 0;
		for (int i = 0; i < 6; i++)
			if (!strcmp(answer, words[i]))
				rc = i;
	}
	close(fd);
	return rc;
}

static int name_of(pam_handle_t *pam, const char **name)
{
	return pam_get_user(pam, name, NULL) == PAM_SUCCESS && *name && **name && !strchr(*name, '/') && !strchr(*name, '\n') &&
	       **name != '.' && **name != '-' && strlen(*name) < 64 ? 0 : -1;
}

/* Without a PIN: is this somebody whose home is encrypted? */
static int is_encrypted(const char *name)
{
	return ask_tool("status", name, "", NULL, NULL) == OK;
}

/* A PIN that was not looked at: said as it is, never as a wrong one. The screens know
 * these words (phonelock/screen.py, kitesettings/password.py). */
static int not_checked(pam_handle_t *pam, const char *name, int rc, int flags)
{
	if (rc == DAMAGED)
		pam_syslog(pam, LOG_CRIT, "no key file of %s can be read", name);
	else
		pam_syslog(pam, LOG_ERR, "the PIN of %s could not be checked", name);
	if (!(flags & PAM_SILENT))
		pam_error(pam, "%s", rc == DAMAGED ? "The key on this phone is damaged. Your PIN may be right: use your recovery key." :
						     "Your PIN could not be checked just now. Try again.");
	return PAM_AUTHINFO_UNAVAIL;
}

static int check(pam_handle_t *pam, const char *name, const char *secret, int flags)
{
	char keyring[KEYRING_LEN + 1] = "";
	int rc = PLAIN;

	if (strlen(secret) >= SECRET_MAX || strchr(secret, '\n'))
		return PAM_IGNORE;	/* it may be somebody else's; ours are shorter */
	if (geteuid() == 0)
		rc = ask_tool("auth", name, secret, NULL, keyring);
	/* also for root's programs in a sandbox, which do not see /home (polkit's) */
	if (rc == PLAIN)
		rc = ask_socket(name, secret);

	switch (rc) {
	case OK:
		/* what comes after us (pam_gnome_keyring) gets the keyring's own password:
		 * the PIN may change, that one never does */
		if (strlen(keyring) == KEYRING_LEN)
			pam_set_item(pam, PAM_AUTHTOK, keyring);
		explicit_bzero(keyring, sizeof(keyring));
		return PAM_SUCCESS;
	case PLAIN:
		return PAM_IGNORE;
	case WRONG:
		return PAM_AUTH_ERR;
	case WAIT:
		return PAM_MAXTRIES;
	default:
		return not_checked(pam, name, rc, flags);
	}
}

PAM_EXTERN int pam_sm_authenticate(pam_handle_t *pam, int flags, int argc, const char **argv)
{
	const char *name, *secret;

	(void)argc;
	(void)argv;
	if (name_of(pam, &name) || pam_get_authtok(pam, PAM_AUTHTOK, &secret, NULL) != PAM_SUCCESS || !secret)
		return PAM_IGNORE;
	return check(pam, name, secret, flags);
}

PAM_EXTERN int pam_sm_setcred(pam_handle_t *pam, int flags, int argc, const char **argv)
{
	(void)pam;
	(void)flags;
	(void)argc;
	(void)argv;
	return PAM_IGNORE;
}

PAM_EXTERN int pam_sm_acct_mgmt(pam_handle_t *pam, int flags, int argc, const char **argv)
{
	const void *service = NULL;
	const char *name;
	char path[128];

	(void)argc;
	(void)argv;
	if (name_of(pam, &name))
		return PAM_IGNORE;
	snprintf(path, sizeof(path), LOCKED "/%s", name);
	if (access(path, F_OK))
		return PAM_IGNORE;
	/* the owner's services wait for alarms and calls in the waiting home */
	if (pam_get_item(pam, PAM_SERVICE, &service) == PAM_SUCCESS && service && !strcmp(service, "systemd-user"))
		return PAM_IGNORE;
	if (!(flags & PAM_SILENT))
		pam_error(pam, "After a restart your PIN is needed once.");
	return PAM_PERM_DENIED;
}

PAM_EXTERN int pam_sm_chauthtok(pam_handle_t *pam, int flags, int argc, const char **argv)
{
	const char *name, *old = NULL, *new = NULL;
	int rc;

	(void)argc;
	(void)argv;
	if (name_of(pam, &name))
		return PAM_IGNORE;
	if (flags & PAM_PRELIM_CHECK) {
		if (!is_encrypted(name))
			return PAM_IGNORE;
		if (flags & PAM_CHANGE_EXPIRED_AUTHTOK)
			return PAM_IGNORE;
		/* root is asked too: the key can only be sealed anew by who can open it */
		rc = pam_get_authtok(pam, PAM_OLDAUTHTOK, &old, "Current password: ");
		if (rc != PAM_SUCCESS || !old)
			return PAM_AUTHTOK_RECOVERY_ERR;
		rc = ask_tool("auth", name, old, NULL, NULL);
		if (rc == OK)
			return PAM_SUCCESS;
		if (rc == WRONG) {
			pam_set_item(pam, PAM_OLDAUTHTOK, NULL);
			return PAM_AUTH_ERR;
		}
		if (rc == WAIT) {
			pam_error(pam, "Too many wrong tries: wait a while.");
			return PAM_MAXTRIES;
		}
		not_checked(pam, name, rc, flags);
		return PAM_AUTHTOK_RECOVERY_ERR;
	}
	if (!(flags & PAM_UPDATE_AUTHTOK))
		return PAM_IGNORE;
	/* for somebody else the new one is asked here all the same: Debian's profiles tell
	 * pam_unix to take it from the module before it when there is one */
	if (!is_encrypted(name))
		return pam_get_authtok(pam, PAM_AUTHTOK, &new, NULL) == PAM_SUCCESS && new ? PAM_IGNORE : PAM_AUTHTOK_ERR;
	if (pam_get_item(pam, PAM_OLDAUTHTOK, (const void **)&old) != PAM_SUCCESS || !old)
		return PAM_AUTHTOK_RECOVERY_ERR;
	rc = pam_get_authtok(pam, PAM_AUTHTOK, &new, NULL);	/* asks twice */
	if (rc != PAM_SUCCESS || !new)
		return PAM_AUTHTOK_ERR;
	if (strlen(new) < SHORTEST) {
		pam_error(pam, "BAD PASSWORD: it is too short, six digits or more");
		return PAM_AUTHTOK_ERR;
	}
	if (strlen(new) >= SECRET_MAX || strchr(new, '\n')) {
		pam_error(pam, "BAD PASSWORD: it is too long");
		return PAM_AUTHTOK_ERR;
	}
	if (!strcmp(old, new)) {
		pam_error(pam, "BAD PASSWORD: it is the same as the old one");
		return PAM_AUTHTOK_ERR;
	}
	rc = ask_tool("change", name, old, new, NULL);
	if (rc == OK) {
		char keyring[KEYRING_LEN + 1] = "";

		/* pam_gnome_keyring comes next and would change the keyring's from old to new:
		 * its password is another and stays */
		if (ask_tool("auth", name, new, NULL, keyring) == OK && strlen(keyring) == KEYRING_LEN) {
			pam_set_item(pam, PAM_OLDAUTHTOK, keyring);
			pam_set_item(pam, PAM_AUTHTOK, keyring);
		}
		explicit_bzero(keyring, sizeof(keyring));
		return PAM_SUCCESS;
	}
	if (rc == DAMAGED)
		not_checked(pam, name, rc, 0);
	else
		pam_error(pam, rc == WRONG ? "The current password is not right." : "The new PIN could not be kept. The old one is still right.");
	return PAM_AUTHTOK_ERR;
}
