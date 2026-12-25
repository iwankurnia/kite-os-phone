/* SPDX-License-Identifier: GPL-2.0-or-later */
#define _GNU_SOURCE
#include "kite-crypt.h"
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <syslog.h>
#include <time.h>
#include <unistd.h>

/* To the journal, for whoever looks after the phone. Never a secret. A unit's error
 * output goes there by itself; PAM's module has none. */
void say(const char *format, ...)
{
	va_list args;

	if (!getenv("JOURNAL_STREAM")) {
		openlog("kite-crypt", LOG_NDELAY, LOG_AUTH);
		va_start(args, format);
		vsyslog(LOG_NOTICE, format, args);
		va_end(args);
	}
	fputs("kite-crypt: ", stderr);
	va_start(args, format);
	vfprintf(stderr, format, args);
	va_end(args);
	fputc('\n', stderr);
}

const char *at(const char *path)
{
	static char buffers[8][512];
	static int next;
	const char *root = "";
	char *out = buffers[next++ % 8];

#ifdef KITE_TEST
	if (getenv("KITE_CRYPT_ROOT"))
		root = getenv("KITE_CRYPT_ROOT");
#endif
	if ((size_t)snprintf(out, sizeof(buffers[0]), "%s%s", root, path) >= sizeof(buffers[0]))
		out[0] = 0;	/* no path is that long; nothing opens "" */
	return out;
}

void wipe(void *p, size_t n)
{
	explicit_bzero(p, n);
}

int random_bytes(void *p, size_t n)
{
	uint8_t *at = p;

	while (n) {
		ssize_t got = getrandom(at, n, 0);

		if (got < 0) {
			if (errno == EINTR)
				continue;
			return FAILED;
		}
		at += got;
		n -= got;
	}
	return OK;
}

/* A program of the system, without a shell and with a clean environment. Its
 * words go to our error output: our own output may be somebody's answer. */
int run(const char *const argv[], unsigned seconds)
{
	static char *const env[] = { "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL=C", NULL };
	pid_t pid = fork();
	int status, pidfd;
	struct pollfd ends;

	if (pid < 0)
		return -1;
	if (pid == 0) {
		int null = open("/dev/null", O_RDONLY);

		if (null >= 0)
			dup2(null, 0);
		dup2(2, 1);
		signal(SIGPIPE, SIG_DFL);
		if (syscall(SYS_close_range, 3, ~0U, 0))
			for (int fd = 3; fd < 1024; fd++)
				close(fd);
		execvpe(argv[0], (char *const *)argv, env);
		_exit(127);
	}
	pidfd = syscall(SYS_pidfd_open, pid, 0);
	ends = (struct pollfd){ .fd = pidfd, .events = POLLIN };
	if (seconds && pidfd >= 0) {
		struct timespec from, now;
		int left = seconds * 1000;

		clock_gettime(CLOCK_MONOTONIC, &from);
		while (poll(&ends, 1, left) < 0 && errno == EINTR) {
			clock_gettime(CLOCK_MONOTONIC, &now);
			left = seconds * 1000 - (now.tv_sec - from.tv_sec) * 1000 - (now.tv_nsec - from.tv_nsec) / 1000000;
			if (left < 0)
				left = 0;
		}
		if (!(ends.revents & POLLIN)) {
			say("%s took longer than %u s", argv[0], seconds);
			kill(pid, SIGKILL);
		}
	}
	if (pidfd >= 0)
		close(pidfd);
	while (waitpid(pid, &status, 0) < 0)
		if (errno != EINTR)
			return -1;
	return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

int make_folder(const char *path, mode_t mode)
{
	char part[512];
	size_t n = strlen(path);

	if (!n || n >= sizeof(part))
		return FAILED;
	memcpy(part, path, n + 1);
	for (char *p = part + 1; *p; p++) {
		if (*p != '/')
			continue;
		*p = 0;
		if (mkdir(part, 0755) && errno != EEXIST)
			return FAILED;
		*p = '/';
	}
	if (mkdir(part, mode) == 0) {
		char *slash = strrchr(part, '/');

		if (slash && slash != part) {
			*slash = 0;
			sync_folder(part);
		}
	} else if (errno != EEXIST) {
		return FAILED;
	}
	return chmod(path, mode) ? FAILED : OK;
}

int sync_folder(const char *path)
{
	int fd = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC), rc;

	if (fd < 0)
		return FAILED;
	rc = fsync(fd) ? FAILED : OK;
	close(fd);
	return rc;
}

int write_whole(int fd, const void *p, size_t n)
{
	const uint8_t *at = p;

	while (n) {
		ssize_t put = write(fd, at, n);

		if (put < 0) {
			if (errno == EINTR)
				continue;
			return FAILED;
		}
		at += put;
		n -= put;
	}
	return OK;
}

/* Until N bytes or the end; how many, or -1 */
ssize_t read_whole(int fd, void *p, size_t n)
{
	size_t have = 0;

	while (have < n) {
		ssize_t got = read(fd, (uint8_t *)p + have, n - have);

		if (got < 0) {
			if (errno == EINTR)
				continue;
			return -1;
		}
		if (got == 0)
			break;
		have += got;
	}
	return have;
}

/* A key file that is no longer in use: its blocks, before they are given back.
 * The flash may still have a copy somewhere that only its controller knows. */
void overwrite(int fd)
{
	uint8_t zero[4096] = { 0 };
	struct stat st;

	if (fstat(fd, &st) || st.st_size <= 0 || st.st_size > (off_t)sizeof(zero) || st.st_nlink > 0)
		return;
	if (pwrite(fd, zero, st.st_size, 0) == st.st_size)
		fsync(fd);
}

/* A moment at which the power may go. In a test build, KITE_CRYPT_STEP is a
 * program that gets the number and name of each (it copies the storage as it
 * is on the disk), and KITE_CRYPT_DIE the number at which this program ends. */
void step(const char *what)
{
#ifdef KITE_TEST
	static int number;
	const char *die = getenv("KITE_CRYPT_DIE"), *program = getenv("KITE_CRYPT_STEP");

	number++;
	if (program) {
		char text[16];
		const char *argv[] = { program, text, what, NULL };

		snprintf(text, sizeof(text), "%d", number);
		run(argv, 0);
	}
	if (die && atoi(die) == number) {
		say("test: ended at step %d (%s)", number, what);
		_exit(99);
	}
#else
	(void)what;
#endif
}
