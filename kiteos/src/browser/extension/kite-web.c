/* The part of KiteOS's browser inside WebKit's web process (one per tab).
 *
 * In C because it is loaded into every tab: about 20 kB, no interpreter. It
 * - tells the browser which addresses the content rules have blocked, read
 *   from WebKit's own messages (there is no other way to count them);
 * - sends "Sec-GPC: 1" (do not sell or share my data) with every request;
 * - takes what follows people from site to site out of the addresses of pages
 *   (utm_..., fbclid) before anything is asked for. Which names: address.py;
 * - shuts the phone's cameras and sound chips away from the process, before the
 *   first page is in it (wall_off);
 * - gives the process a name the browser finds in /proc ("tab-" and a random
 *   number) and tells each page's view that name, to pause it and to
 *   read its memory. Inside its sandbox it does not know its own number.
 *
 * Nothing here can be reached by a page: no function, object or message
 * handler is added to its scripts. The browser does not trust what comes from
 * here either, a taken-over web process could send anything.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/landlock.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <webkit2/webkit-web-extension.h>

#define BLOCKED_START "Content blocker prevented frame displaying "
#define BLOCKED_MIDDLE " from loading a resource from "
#define MOST_AT_ONCE 200
#define WAIT_MS 400

/* From the browser at start: names, and beginnings of names. */
static GHashTable *tracking;
static char **tracking_starts;

typedef struct {
    GPtrArray *blocked;
    guint timer;
    WebKitWebPage *page;
} Page;

static void page_free(gpointer data)
{
    Page *self = data;
    g_clear_handle_id(&self->timer, g_source_remove);
    g_ptr_array_unref(self->blocked);
    g_free(self);
}

/* Together, not one by one: a page can have hundreds in its first second. */
static gboolean tell(gpointer data)
{
    Page *self = data;
    self->timer = 0;
    g_ptr_array_add(self->blocked, NULL);
    webkit_web_page_send_message_to_view(self->page,
        webkit_user_message_new("blocked", g_variant_new_strv((const char *const *)self->blocked->pdata, -1)), NULL, NULL, NULL);
    g_ptr_array_set_size(self->blocked, 0);
    return G_SOURCE_REMOVE;
}

static void console_message(WebKitWebPage *page, WebKitConsoleMessage *message, gpointer data)
{
    Page *self = data;
    WebKitConsoleMessageSource source = webkit_console_message_get_source(message);
    const char *text = webkit_console_message_get_text(message), *middle;
    (void)page;
    /* console.log() of the page itself comes with these two */
    if (source == WEBKIT_CONSOLE_MESSAGE_SOURCE_CONSOLE_API || source == WEBKIT_CONSOLE_MESSAGE_SOURCE_JAVASCRIPT)
        return;
    if (!text || !g_str_has_prefix(text, BLOCKED_START) || !(middle = g_strrstr(text, BLOCKED_MIDDLE)))
        return;
    middle += strlen(BLOCKED_MIDDLE);
    if (self->blocked->len < MOST_AT_ONCE) {
        /* cut first, then made whole: a cut can go through a letter, and GVariant takes no broken ones */
        g_autofree char *cut = g_strndup(middle, 300);
        g_ptr_array_add(self->blocked, g_utf8_make_valid(cut, -1));
    }
    if (!self->timer)
        self->timer = g_timeout_add(WAIT_MS, tell, self);
}

static gboolean is_tracking(const char *piece, gsize length)
{
    g_autofree char *raw = g_strndup(piece, length), *name = NULL;
    char *equals = strchr(raw, '=');
    if (equals)
        *equals = 0;
    name = g_uri_unescape_string(raw, NULL);
    if (!name)
        return FALSE;
    for (char *c = name; *c; c++)
        *c = g_ascii_tolower(*c);
    if (g_hash_table_contains(tracking, name))
        return TRUE;
    for (char **start = tracking_starts; *start; start++)
        if (g_str_has_prefix(name, *start))
            return TRUE;
    return FALSE;
}

/* The address without them, or NULL when there is nothing to take out. The
 * text is only cut, never built anew: what is left is what the site wrote. */
static char *without_tracking(const char *uri)
{
    const char *query = strchr(uri, '?'), *hash = strchr(uri, '#'), *end, *piece;
    GString *out;
    gboolean changed = FALSE, first = TRUE;
    if (!query || (hash && hash < query))
        return NULL;
    end = hash ? hash : uri + strlen(uri);
    out = g_string_new_len(uri, query - uri);
    for (piece = query + 1; piece <= end;) {
        const char *next = memchr(piece, '&', end - piece);
        gsize length = (next ? next : end) - piece;
        if (length && is_tracking(piece, length)) {
            changed = TRUE;
        } else {
            g_string_append_c(out, first ? '?' : '&');
            g_string_append_len(out, piece, length);
            first = FALSE;
        }
        if (!next)
            break;
        piece = next + 1;
    }
    g_string_append(out, end);
    return g_string_free(out, !changed);
}

static gboolean send_request(WebKitWebPage *page, WebKitURIRequest *request, WebKitURIResponse *redirected, gpointer data)
{
    SoupMessageHeaders *headers = webkit_uri_request_get_http_headers(request);
    const char *accept = headers ? soup_message_headers_get_one(headers, "Accept") : NULL;
    const char *method = webkit_uri_request_get_http_method(request);
    (void)page; (void)redirected; (void)data;
    if (headers)
        soup_message_headers_replace(headers, "Sec-GPC", "1");
    /* Only pages and frames: a picture's or a script's address is left as it is. */
    if (tracking && accept && g_str_has_prefix(accept, "text/html") && (!method || !strcmp(method, "GET"))) {
        /* Always within the same site: WebKit has already chosen this process for it. */
        g_autofree char *clean = without_tracking(webkit_uri_request_get_uri(request));
        if (clean)
            webkit_uri_request_set_uri(request, clean);
    }
    return FALSE;   /* go on */
}

static guint64 process_name;

static void say_where(WebKitWebPage *page)
{
    webkit_web_page_send_message_to_view(page, webkit_user_message_new("process", g_variant_new_uint64(process_name)), NULL, NULL, NULL);
}

/* Again with each page: a page that moved here from another process may have
 * had no view yet when it was made. */
static void document_loaded(WebKitWebPage *page, gpointer data)
{
    (void)data;
    say_where(page);
}

/* Somebody has said yes to a camera, and WebKit is about to ask GStreamer's part for PipeWire with the way the portal gives.
 * WebKit's search for microphones and cameras has started that part before, without a way: it found none out of the sandbox,
 * said that all is well (gstpipewiredeviceprovider.c, "failed: return TRUE"), and counts as started since. A part that is
 * started is not started again, so no camera was ever found in a process that had looked for anything before. It is stopped
 * here. (GStreamer is in the process with WebKit; by name, so that this file needs nothing of it when it is built.) */
static void ready_for_camera(void)
{
    gboolean (*is_there)(void) = (gboolean (*)(void)) dlsym(RTLD_DEFAULT, "gst_is_initialized");
    gpointer (*by_name)(const char *) = (gpointer (*)(const char *)) dlsym(RTLD_DEFAULT, "gst_device_provider_factory_get_by_name");
    gboolean (*is_started)(gpointer) = (gboolean (*)(gpointer)) dlsym(RTLD_DEFAULT, "gst_device_provider_is_started");
    void (*stop)(gpointer) = (void (*)(gpointer)) dlsym(RTLD_DEFAULT, "gst_device_provider_stop");
    if (!is_there || !by_name || !is_started || !stop || !is_there())
        return;
    gpointer provider = by_name("pipewiredeviceprovider");
    if (!provider)
        return;
    for (int n = 0; n < 16 && is_started(provider); n++)
        stop(provider);
    g_object_unref(provider);
}

static gboolean told(WebKitWebPage *page, WebKitUserMessage *message, gpointer data)
{
    (void) page;
    (void) data;
    if (!g_str_equal(webkit_user_message_get_name(message), "camera"))
        return FALSE;
    ready_for_camera();
    webkit_user_message_send_reply(message, webkit_user_message_new("camera", NULL));
    return TRUE;
}

static void page_created(WebKitWebExtension *extension, WebKitWebPage *page, gpointer data)
{
    Page *self = g_new0(Page, 1);
    char name[16];
    (void)extension; (void)data;
    self->page = page;
    self->blocked = g_ptr_array_new_with_free_func(g_free);
    g_object_set_data_full(G_OBJECT(page), "kite", self, page_free);
    g_signal_connect(page, "console-message-sent", G_CALLBACK(console_message), self);
    g_signal_connect(page, "send-request", G_CALLBACK(send_request), NULL);
    g_signal_connect(page, "document-loaded", G_CALLBACK(document_loaded), NULL);
    g_signal_connect(page, "user-message-received", G_CALLBACK(told), NULL);
    if (!process_name) {     /* not the page's number: a page keeps that when it moves to another process */
        process_name = 1 + g_random_int();
        g_snprintf(name, sizeof name, "tab-%" G_GUINT64_FORMAT, process_name);
        prctl(PR_SET_NAME, name);
    }
    say_where(page);
}

/* --- cameras and sound chips ---------------------------------------------
 * WebKit puts every /dev/videoN, /dev/mediaN and /dev/snd into the sandbox of
 * every page (BubblewrapLauncher.cpp: "we still need v4l2 for video decoding",
 * "the ultimate fallback to raw ALSA"), and nothing in its interface can stop
 * it. A page that has taken over this process could film and listen without a
 * question. What a page may do goes other ways: a camera comes through the
 * portal, sound through the sound server (kite-browser-sound).
 *
 * Landlock lets a process give up rights for good, itself and all it starts:
 * from here on no file in /dev may be opened but those that are named. ALLOWED:
 * the chip's film decoder, which is a "video device" as well; the browser has
 * asked each one what it is. */
#ifndef LANDLOCK_RESTRICT_SELF_TSYNC
#define LANDLOCK_RESTRICT_SELF_TSYNC (1U << 3)
#endif
#define WALL_SIGNAL (SIGRTMIN + 12)     /* used by nobody here: WebKit stops its threads with SIGUSR1 */
static int wall = -1;
#define MOST_THREADS 512
static atomic_int walled[MOST_THREADS], walls;      /* the threads that have done it; what is negative could not */

static void wall_here(int number)
{
    int before = errno, at;     /* only system calls: this runs in the middle of anything */
    int good = syscall(SYS_landlock_restrict_self, wall, 0) == 0;
    (void)number;
    at = atomic_fetch_add(&walls, 1);
    if (at < MOST_THREADS)
        atomic_store(&walled[at], (int)syscall(SYS_gettid) * (good ? 1 : -1));
    errno = before;
}

static gboolean has_wall(int thread)
{
    for (int n = MIN(atomic_load(&walls), MOST_THREADS) - 1; n >= 0; n--)
        if (atomic_load(&walled[n]) == thread)
            return TRUE;
    return FALSE;
}

/* A kernel older than 7.0 does it for one thread at a time, and WebKit has some
 * already: each is asked by a signal, until all that are there have answered.
 * One that ends meanwhile leaves the list, one that begins starts behind the
 * wall of the thread that made it, or is asked in the next round. */
static gboolean wall_each_thread(void)
{
    struct sigaction ours = { .sa_handler = wall_here, .sa_flags = SA_RESTART }, before;
    gboolean all = FALSE;
    sigfillset(&ours.sa_mask);
    sigaction(WALL_SIGNAL, &ours, &before);
    wall_here(0);
    for (int round = 0; round < 1000 && !all && atomic_load(&walls) < MOST_THREADS; round++) {
        struct dirent *entry;
        DIR *threads = opendir("/proc/self/task");
        if (!threads)
            break;
        all = TRUE;
        while ((entry = readdir(threads))) {
            int thread = atoi(entry->d_name);
            if (thread > 0 && !has_wall(thread)) {
                all = FALSE;
                if (round % 50 == 0)        /* (it may only be slow) */
                    syscall(SYS_tgkill, getpid(), thread, WALL_SIGNAL);
            }
        }
        closedir(threads);
        if (!all)
            g_usleep(2000);
    }
    if (all)
        sigaction(WALL_SIGNAL, &before, NULL);
    return all;
}

static void may_open(const char *folder, const char *name, guint64 what)
{
    g_autofree char *path = g_build_filename(folder, name, NULL);
    struct landlock_path_beneath_attr rule = { .allowed_access = what, .parent_fd = open(path, O_PATH | O_CLOEXEC | O_NOFOLLOW) };
    struct stat is;
    if (rule.parent_fd < 0)
        return;
    if (fstat(rule.parent_fd, &is) == 0 && !S_ISLNK(is.st_mode))       /* (what a link leads to is asked, not the link) */
        syscall(SYS_landlock_add_rule, wall, LANDLOCK_RULE_PATH_BENEATH, &rule, 0);
    close(rule.parent_fd);
}

static void all_but(const char *folder, char **allowed, guint64 what)
{
    struct dirent *entry;
    DIR *files = opendir(folder);
    if (!files)
        return;
    while ((entry = readdir(files))) {
        const char *name = entry->d_name;
        gboolean device = !strcmp(folder, "/dev");
        if (!strcmp(name, ".") || !strcmp(name, "..") || (!device && !strcmp(name, "dev")))
            continue;
        if (device && (g_str_has_prefix(name, "video") || g_str_has_prefix(name, "media") || g_str_has_prefix(name, "v4l") || !strcmp(name, "snd"))
                && !(allowed && g_strv_contains((const char *const *)allowed, name)))
            continue;
        may_open(folder, name, what);
    }
    closedir(files);
}

static gboolean wall_off(char **allowed)
{
    guint64 what = LANDLOCK_ACCESS_FS_READ_FILE | LANDLOCK_ACCESS_FS_WRITE_FILE;
    struct landlock_ruleset_attr rules = { .handled_access_fs = what };
    gboolean done;
    if (syscall(SYS_landlock_create_ruleset, NULL, 0, LANDLOCK_CREATE_RULESET_VERSION) < 1)
        return FALSE;       /* a kernel without it: as before */
    wall = (int)syscall(SYS_landlock_create_ruleset, &rules, sizeof rules.handled_access_fs, 0);
    if (wall < 0)
        return FALSE;
    all_but("/", allowed, what);
    all_but("/dev", allowed, what);
    prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0);
    done = syscall(SYS_landlock_restrict_self, wall, LANDLOCK_RESTRICT_SELF_TSYNC) == 0 || wall_each_thread();
    close(wall);
    return done;
}

static void read_lists(GVariant *lists)
{
    g_autoptr(GVariantIter) names = NULL, starts = NULL;
    g_auto(GStrv) devices = NULL;
    GPtrArray *found = g_ptr_array_new();
    const char *word;
    if (!lists || !g_variant_is_of_type(lists, G_VARIANT_TYPE("(asasas)"))) {
        wall_off(NULL);
        return;
    }
    tracking = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    g_variant_get(lists, "(asas^as)", &names, &starts, &devices);
    if (!wall_off(devices))
        g_message("kite-web: the cameras are not shut away from this page");
    while (g_variant_iter_next(names, "&s", &word))
        g_hash_table_add(tracking, g_strdup(word));
    while (g_variant_iter_next(starts, "&s", &word))
        g_ptr_array_add(found, g_strdup(word));
    g_ptr_array_add(found, NULL);
    tracking_starts = (char **)g_ptr_array_free(found, FALSE);
}

G_MODULE_EXPORT void webkit_web_extension_initialize_with_user_data(WebKitWebExtension *extension, GVariant *lists);
G_MODULE_EXPORT void webkit_web_extension_initialize_with_user_data(WebKitWebExtension *extension, GVariant *lists)
{
    read_lists(lists);
    g_signal_connect(extension, "page-created", G_CALLBACK(page_created), NULL);
}
