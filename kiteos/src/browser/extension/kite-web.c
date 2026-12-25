/* The part of KiteOS's browser inside WebKit's web process (one per tab).
 *
 * In C because it is loaded into every tab: about 20 kB, no interpreter. It
 * - tells the browser which addresses the content rules have blocked, read
 *   from WebKit's own messages (there is no other way to count them);
 * - sends "Sec-GPC: 1" (do not sell or share my data) with every request;
 * - takes what follows people from site to site out of the addresses of pages
 *   (utm_..., fbclid) before anything is asked for. Which names: address.py;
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
#include <string.h>
#include <sys/prctl.h>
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
    if (!process_name) {     /* not the page's number: a page keeps that when it moves to another process */
        process_name = 1 + g_random_int();
        g_snprintf(name, sizeof name, "tab-%" G_GUINT64_FORMAT, process_name);
        prctl(PR_SET_NAME, name);
    }
    say_where(page);
}

static void read_lists(GVariant *lists)
{
    g_autoptr(GVariantIter) names = NULL, starts = NULL;
    GPtrArray *found = g_ptr_array_new();
    const char *word;
    if (!lists || !g_variant_is_of_type(lists, G_VARIANT_TYPE("(asas)")))
        return;
    tracking = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    g_variant_get(lists, "(asas)", &names, &starts);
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
