/* SPDX-License-Identifier: GPL-2.0-or-later */
static const char HELP[] =
"kite-crypt: the encryption of a person's home (docs/ENCRYPTION.md). As root.\n"
"\n"
"  kite-crypt status NAME            is it encrypted, open, are both key files good\n"
"  kite-crypt create NAME [--fresh]  encrypt a home; --fresh: throw an encrypted one\n"
"                                    away and begin with an empty one (first start)\n"
"  kite-crypt auth NAME              open it, or check the PIN of an open one\n"
"  kite-crypt change NAME            another PIN or password\n"
"  kite-crypt recovery NAME          show the recovery key\n"
"  kite-crypt recover NAME           open with the recovery key, and a new PIN\n"
"  kite-crypt saved NAME             the recovery key is written down\n"
"  kite-crypt forget NAME            before and after an account is removed\n"
"  kite-crypt boot | lock            at the start; before switching off\n"
"  kite-crypt serve                  one question of an ordinary program (a socket)\n"
"\n"
"Secrets are lines on standard input: the PIN; the old and the new one; the\n"
"recovery key and a new PIN. Ends with 0 done, 1 wrong, 2 not encrypted, 3 no key\n"
"file can be read, 4 did not work, 5 wait, 6 open but the new PIN was not kept.\n";

#define _GNU_SOURCE
#include "kite-crypt.h"
#include <fcntl.h>
#include <pwd.h>
#include <sched.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <unistd.h>

static char input[4 * SECRET_MAX];

/* All of standard input, cut into lines; what is missing is "" */
static void read_lines(char *line[4])
{
	ssize_t n = read_whole(0, input, sizeof(input) - 1);
	char *p = input;

	input[n > 0 ? n : 0] = 0;
	for (int i = 0; i < 4; i++) {
		char *end = strchr(p, '\n');

		line[i] = p;
		if (end) {
			*end = 0;
			p = end + 1;
		} else {
			p += strlen(p);
		}
		if (strlen(line[i]) >= SECRET_MAX)
			line[i][0] = 0;
	}
}

/* A set-uid program runs us where its caller put it: in a control group that belongs to
 * them, which they may freeze or starve of memory while we hold the person's lock, and
 * last in the queue. All that ends here. Where it cannot be (a sandbox), things go on. */
static void apart(void)
{
	static const struct { const char *path, *text; } out[] = {
		{ "/sys/fs/cgroup/cgroup.procs", "0" }, { "/proc/self/oom_score_adj", "0" },
	};
	struct sched_param usual = { 0 };

	for (size_t i = 0; i < sizeof(out) / sizeof(out[0]); i++) {
		int fd = open(out[i].path, O_WRONLY | O_CLOEXEC);

		if (fd < 0)
			continue;
		if (write(fd, out[i].text, 1) != 1)
			say("%s stays as it was: %m", out[i].path);
		close(fd);
	}
	sched_setscheduler(0, SCHED_OTHER, &usual);
	setpriority(PRIO_PROCESS, 0, 0);
	syscall(SYS_ioprio_set, 1 /* this process */, 0, 0);
}

static const char *word(int rc)
{
	static const char *const words[] = { "ok", "wrong", "plain", "damaged", "failed", "wait", "kept" };

	return words[rc >= 0 && rc < 7 ? rc : FAILED];
}

/* A question from an ordinary program: the lock screen asks for its owner's PIN,
 * Settings for the recovery key, the sign-in screen brings the recovery key.
 * VERB, NAME and the secrets, a line each; then the other side has to shut its
 * end. The answer: a word, and what was asked for. */
static int serve(void)
{
	struct ucred who = { .uid = -1 };
	socklen_t size = sizeof(who);
	struct passwd *pw;
	char *line[4], shown[RECOVERY_LEN + RECOVERY_LEN / 4], name[64];
	char keyring[KEYRING_LEN + 1];	/* not for whoever asks here */
	struct timeval patience = { .tv_sec = 10 };
	int rc = FAILED;
	bool own;

	if (getsockopt(0, SOL_SOCKET, SO_PEERCRED, &who, &size))
		return FAILED;
	setsockopt(0, SOL_SOCKET, SO_RCVTIMEO, &patience, sizeof(patience));
	alarm(10);			/* for the whole question: nobody holds a place by saying nothing */
	read_lines(line);
	alarm(140);
	snprintf(name, sizeof(name), "%s", line[1]);
	pw = getpwnam(name);
	own = pw && (pw->pw_uid == who.uid || who.uid == 0);
	shown[0] = 0;
	if (!strcmp(line[0], "status")) {
		dprintf(1, "ok\n");
		op_status(name, 1);
		return OK;
	}
	if (!strcmp(line[0], "recover") && pw && strlen(line[3]) >= 6) {
		/* 150 random bits need no waiting */
		rc = op_recover(name, line[2], line[3]);
	} else if (own && !strcmp(line[0], "saved")) {
		rc = op_saved(name);
	} else if (own && !strcmp(line[0], "check")) {
		rc = op_auth(name, line[2], keyring);
	} else if (own && !strcmp(line[0], "recovery")) {
		rc = op_recovery(name, line[2], shown);
	}
	wipe(keyring, sizeof(keyring));
	wipe(input, sizeof(input));
	dprintf(1, "%s\n%s%s", word(rc), shown, shown[0] ? "\n" : "");
	wipe(shown, sizeof(shown));
	return OK;
}

int main(int argc, char **argv)
{
	const char *what = argc > 1 ? argv[1] : "", *name = argc > 2 ? argv[2] : "";
	char *line[4], shown[RECOVERY_LEN + RECOVERY_LEN / 4];
	static const int deaf[] = { SIGINT, SIGQUIT, SIGHUP, SIGTSTP, SIGTTIN, SIGTTOU };
	static const int limits[] = { RLIMIT_FSIZE, RLIMIT_CPU, RLIMIT_AS, RLIMIT_DATA, RLIMIT_NPROC, RLIMIT_MEMLOCK };
	struct rlimit none = { 0, 0 }, all = { RLIM_INFINITY, RLIM_INFINITY };
	int rc;

	prctl(PR_SET_DUMPABLE, 0);
	/* set-uid programs hand us their caller's limits: with RLIMIT_FSIZE 0 no wrong PIN
	 * could be counted */
	for (size_t i = 0; i < sizeof(limits) / sizeof(limits[0]); i++)
		setrlimit(limits[i], &all);
	setrlimit(RLIMIT_CORE, &none);
	signal(SIGPIPE, SIG_IGN);
	/* passwd and sudo run us on the asker's terminal: their Ctrl+C is not for us */
	for (size_t i = 0; i < sizeof(deaf) / sizeof(deaf[0]); i++)
		signal(deaf[i], SIG_IGN);
	signal(SIGCHLD, SIG_DFL);	/* ignored by who started us, it would hide what our programs say */
	umask(022);
	if (geteuid()) {
		fputs(HELP, stderr);
		return FAILED;
	}
	if (!strcmp(what, "boot"))
		return op_boot();
	if (!strcmp(what, "lock"))
		return op_lock();
	if (!strcmp(what, "serve"))
		return serve();
	if (argc < 3) {
		fputs(HELP, stderr);
		return FAILED;
	}
	if (!strcmp(what, "status"))
		return op_status(name, 1);
	if (!strcmp(what, "forget"))
		return op_forget(name);
	if (!strcmp(what, "saved"))
		return op_saved(name);
	if (argc > 4 && !strcmp(argv[3], "--by")) {
		struct passwd *pw = getpwnam(name);
		unsigned long by = strtoul(argv[4], NULL, 10);

		if (by)
			apart();
		if (by && pw && by != pw->pw_uid)
			tries_asker(by);
	}
	read_lines(line);
	if (!strcmp(what, "auth")) {
		char keyring[KEYRING_LEN + 1];

		rc = op_auth(name, line[0], keyring);
		if (!rc)
			puts(keyring);		/* for the PAM module: the login keyring's password */
		wipe(keyring, sizeof(keyring));
	} else if (!strcmp(what, "create") && line[0][0]) {
		rc = op_create(name, line[0], argc > 3 && !strcmp(argv[3], "--fresh"));
	} else if (!strcmp(what, "change") && line[1][0]) {
		rc = op_change(name, line[0], line[1]);
	} else if (!strcmp(what, "recover") && line[1][0]) {
		rc = op_recover(name, line[0], line[1]);
	} else if (!strcmp(what, "recovery")) {
		rc = op_recovery(name, line[0], shown);
		if (!rc)
			puts(shown);
		wipe(shown, sizeof(shown));
	} else {
		fputs(HELP, stderr);
		rc = FAILED;
	}
	wipe(input, sizeof(input));
	return rc;
}
