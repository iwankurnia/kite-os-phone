/* Whose file is it? For a compositor's test, before any library: gcc -shared -fPIC -O1 -g -o watch.so watch.c, then
 * LD_PRELOAD=watch.so KITE_WATCH_LOG=/some/file wayfire. No library has to be built for it; works on any computer.
 *
 * It writes down, with the way there, and with the way the file was opened and last closed:
 *   - a close() of a number that is not open (EBADF): one closed twice, and between the two it may be somebody else's
 *   - a file that libwayland opened for itself (its copy of what an event source waits for, a client's socket) closed, shut down
 *     or written over by anybody else
 *   - an epoll_ctl() DEL or MOD that fails: the source is freed next and epoll goes on giving it
 *   - wl_event_loop_dispatch() from within itself, and wl_event_source_remove() of a source that is gone (an idle one that has run)
 * KITE_WATCH_ABORT=1 ends the program there. Found so: Xwayland's window manager's file, closed twice (handover/sanitise.md). */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <execinfo.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/timerfd.h>
#include <unistd.h>

#define FILES 4096
#define DEEP 14
struct way { void *at[DEEP]; int n; };
static struct file { int wayland; ino_t inode; struct way opened, closed; } files[FILES];
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static int out = -1, stop, found;
static pid_t mine;

static int on(void) { return out >= 0 && getpid() == mine; }

static int wayland(void *at)                    /* is this place in libwayland-server? */
{
	static void *base;
	Dl_info i;
	if (!base) {
		void *some = dlsym(RTLD_DEFAULT, "wl_display_create");
		if (!some || !dladdr(some, &i)) return 0;
		base = i.dli_fbase;
	}
	return dladdr(at, &i) && i.dli_fbase == base;
}

static void way(struct way *w) { w->n = backtrace(w->at, DEEP); }

static void tell(const char *what, int fd, int error)
{
	char line[200];
	struct way here;
	way(&here);
	int n = snprintf(line, sizeof line, "\nWATCH %d: %s (%d%s%s)\n", ++found, what, fd, error ? ", " : "", error ? strerror(error) : "");
	if (write(out, line, n) < 0) return;
	backtrace_symbols_fd(here.at + 2, here.n > 2 ? here.n - 2 : 0, out);
	if (fd >= 0 && fd < FILES) {
		if (files[fd].opened.n) { dprintf(out, "  opened:\n"); backtrace_symbols_fd(files[fd].opened.at, files[fd].opened.n, out); }
		if (files[fd].closed.n) { dprintf(out, "  last closed:\n"); backtrace_symbols_fd(files[fd].closed.at, files[fd].closed.n, out); }
	}
	if (stop) abort();
}

static int opened(int fd, void *by)
{
	int kept = errno;
	struct stat s;
	if (on() && fd >= 0 && fd < FILES) {
		pthread_mutex_lock(&lock);
		files[fd].wayland = wayland(by);
		files[fd].inode = syscall(SYS_fstat, fd, &s) ? 0 : s.st_ino;
		way(&files[fd].opened);
		pthread_mutex_unlock(&lock);
	}
	errno = kept;
	return fd;
}

/* (what glibc opens and closes for itself is not seen: the inode says whether it is still the one that was written down) */
static void taken(const char *what, int fd, void *by)
{
	struct stat s;
	if (fd < 0 || fd >= FILES || !files[fd].wayland || wayland(by)) return;
	if (!syscall(SYS_fstat, fd, &s) && s.st_ino == files[fd].inode) tell(what, fd, 0);
}

#define BY __builtin_return_address(0)
int close(int fd)
{
	if (!on() || fd == out) return fd == out && on() ? 0 : syscall(SYS_close, fd);
	pthread_mutex_lock(&lock);
	taken("libwayland's file closed by another", fd, BY);
	int r = syscall(SYS_close, fd), e = errno;
	if (r && e == EBADF && fd >= 0) tell("close() of what is not open", fd, e);
	if (!r && fd < FILES) { files[fd].wayland = 0; way(&files[fd].closed); }
	pthread_mutex_unlock(&lock);
	errno = e;
	return r;
}
int shutdown(int fd, int how)
{
	if (on()) { pthread_mutex_lock(&lock); taken("libwayland's socket shut down by another", fd, BY); pthread_mutex_unlock(&lock); }
	return syscall(SYS_shutdown, fd, how);
}
int dup(int fd) { return opened(syscall(SYS_dup, fd), BY); }
int dup3(int fd, int to, int flags)
{
	if (on()) { pthread_mutex_lock(&lock); taken("libwayland's file written over", to, BY); pthread_mutex_unlock(&lock); }
	return opened(syscall(SYS_dup3, fd, to, flags), BY);
}
int dup2(int fd, int to) { return fd == to ? (fcntl(fd, F_GETFD) < 0 ? -1 : to) : dup3(fd, to, 0); }
static int control(int fd, int what, void *arg, void *by)
{
	int r = syscall(SYS_fcntl, fd, what, arg);
	return what == F_DUPFD || what == F_DUPFD_CLOEXEC ? opened(r, by) : r;
}
int fcntl(int fd, int what, ...) { va_list a; va_start(a, what); void *arg = va_arg(a, void *); va_end(a); return control(fd, what, arg, BY); }
int fcntl64(int fd, int what, ...) { va_list a; va_start(a, what); void *arg = va_arg(a, void *); va_end(a); return control(fd, what, arg, BY); }
int accept4(int fd, struct sockaddr *a, socklen_t *l, int flags) { return opened(syscall(SYS_accept4, fd, a, l, flags), BY); }
int epoll_create1(int flags) { return opened(syscall(SYS_epoll_create1, flags), BY); }
int timerfd_create(int clock, int flags) { return opened(syscall(SYS_timerfd_create, clock, flags), BY); }
int socket(int d, int t, int p) { return opened(syscall(SYS_socket, d, t, p), BY); }
int socketpair(int d, int t, int p, int two[2])
{
	int r = syscall(SYS_socketpair, d, t, p, two);
	if (!r) { opened(two[0], BY); opened(two[1], BY); }
	return r;
}
int epoll_ctl(int ep, int what, int fd, struct epoll_event *e)
{
	int r = syscall(SYS_epoll_ctl, ep, what, fd, e), kept = errno;
	/* libwayland alone: others take a file out that has gone by itself, and know it */
	if (r && on() && what != EPOLL_CTL_ADD && wayland(BY)) {
		pthread_mutex_lock(&lock);
		tell(what == EPOLL_CTL_DEL ? "epoll_ctl DEL fails" : "epoll_ctl MOD fails", fd, kept);
		pthread_mutex_unlock(&lock);
	}
	errno = kept;
	return r;
}

/* libwayland's event sources: which there are */
#define SOURCES 16384
static void *sources[SOURCES];
static void **place(void *s)                    /* its place, or the first free one on the way there */
{
	void **gap = NULL;
	for (unsigned i = ((uintptr_t)s >> 4) % SOURCES, n = 0; n < SOURCES; i = (i + 1) % SOURCES, n++) {
		if (sources[i] == s) return &sources[i];
		if (!gap && (!sources[i] || sources[i] == (void *)1)) gap = &sources[i];
		if (!sources[i]) break;
	}
	return gap;
}
static void *known(void *s)
{
	if (s && on()) { pthread_mutex_lock(&lock); void **p = place(s); if (p) *p = s; pthread_mutex_unlock(&lock); }
	return s;
}
static int forget(void *s)
{
	pthread_mutex_lock(&lock);
	void **p = place(s);
	int there = p && *p == s;
	if (there) *p = (void *)1;
	pthread_mutex_unlock(&lock);
	return there;
}
#define NEXT(name) static __typeof__(&name) next; if (!next) next = (__typeof__(&name))dlsym(RTLD_NEXT, #name)
void *wl_event_loop_add_fd(void *l, int fd, uint32_t mask, void *f, void *d) { NEXT(wl_event_loop_add_fd); return known(next(l, fd, mask, f, d)); }
void *wl_event_loop_add_timer(void *l, void *f, void *d) { NEXT(wl_event_loop_add_timer); return known(next(l, f, d)); }
void *wl_event_loop_add_signal(void *l, int n, void *f, void *d) { NEXT(wl_event_loop_add_signal); return known(next(l, n, f, d)); }
struct idle { void (*f)(void *); void *d, *source; };
static void idle_runs(void *data)
{
	struct idle i = *(struct idle *)data;
	free(data);
	forget(i.source);                           /* libwayland frees it as soon as this has run */
	i.f(i.d);
}
void *wl_event_loop_add_idle(void *l, void (*f)(void *), void *d)
{
	NEXT(wl_event_loop_add_idle);
	struct idle *i = malloc(sizeof *i);         /* (left behind if it is taken back before it ran) */
	*i = (struct idle){f, d, NULL};
	return i->source = known(next(l, idle_runs, i));
}
int wl_event_source_remove(void *s)
{
	NEXT(wl_event_source_remove);
	if (on() && !forget(s) && !wayland(BY)) {
		pthread_mutex_lock(&lock); tell("wl_event_source_remove() of a source that is gone", -1, 0); pthread_mutex_unlock(&lock);
	}
	return next(s);
}
int wl_event_loop_dispatch(void *l, int timeout)
{
	NEXT(wl_event_loop_dispatch);
	static __thread void *in[8];
	static __thread int deep;
	for (int i = 0; on() && i < deep && i < 8; i++)
		if (in[i] == l) { pthread_mutex_lock(&lock); tell("wl_event_loop_dispatch() from within itself", -1, 0); pthread_mutex_unlock(&lock); }
	if (deep < 8) in[deep] = l;
	deep++;
	int r = next(l, timeout);
	deep--;
	return r;
}

__attribute__((constructor)) static void begin(void)
{
	const char *log = getenv("KITE_WATCH_LOG");
	if (!log || strcmp(program_invocation_short_name, "wayfire")) return;
	struct way w;
	way(&w);                                    /* loads what backtrace() needs, now and not under the lock */
	stop = getenv("KITE_WATCH_ABORT") != NULL;
	mine = getpid();
	int fd = syscall(SYS_openat, AT_FDCWD, log, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
	out = syscall(SYS_fcntl, fd, F_DUPFD_CLOEXEC, 900);      /* out of the way: the low numbers stay as they are without it */
	syscall(SYS_close, fd);
	dprintf(out, "WATCH: on\n");
	unsetenv("LD_PRELOAD");                     /* not the programs it starts */
}
