/* What a page that has taken over its process could do, done: a second extension beside kite-web.so in the same process
 * (tests/browser/apart_test.py builds it). The test says when; the answer goes to the view as one line
 * of words. No part of KiteOS. */
#include <errno.h>
#include <fcntl.h>
#include <pulse/error.h>
#include <pulse/simple.h>
#include <pthread.h>
#include <string.h>
#include <unistd.h>
#include <webkit2/webkit-web-extension.h>

static const char *files[] = {"/dev/video7", "/dev/video8", "/dev/media3", "/dev/v4l-subdev0", "/dev/snd/pcmC9D0c", "/dev/null", "/usr/lib/os-release",
                              "/proc/self/status", NULL};

/* A thread of its own as a page's scripts would have: Landlock counts for each thread. */
static void *open_all(void *out)
{
    for (const char **f = files; *f; f++) {
        int fd = open(*f, O_RDONLY | O_NONBLOCK);
        g_string_append_printf(out, " %s=%s", *f, fd >= 0 ? "open" : errno == ENOENT ? "none" : errno == EACCES ? "shut" : strerror(errno));
        if (fd >= 0)
            close(fd);
    }
    return NULL;
}

static void record(GString *out, const char *device, const char *name)
{
    pa_sample_spec how = {PA_SAMPLE_S16LE, 48000, 2};
    char sound[4800];
    int error = 0;
    pa_simple *s = pa_simple_new(NULL, "try", PA_STREAM_RECORD, device, "try", &how, NULL, NULL, &error);
    if (s && pa_simple_read(s, sound, sizeof sound, &error) == 0)
        g_string_append_printf(out, " %s=heard", name);
    else
        g_string_append_printf(out, " %s=%s", name, error == PA_ERR_ACCESS ? "refused" : pa_strerror(error));
    if (s)
        pa_simple_free(s);
}

static void play(GString *out)
{
    pa_sample_spec how = {PA_SAMPLE_S16LE, 48000, 2};
    static char sound[19200];
    int error = 0;
    pa_simple *s = pa_simple_new(NULL, "try", PA_STREAM_PLAYBACK, NULL, "try", &how, NULL, NULL, &error);
    g_string_append_printf(out, " play=%s", s && pa_simple_write(s, sound, sizeof sound, &error) == 0 && pa_simple_drain(s, &error) == 0 ? "yes" : pa_strerror(error));
    if (s)
        pa_simple_free(s);
}

static void try_all(WebKitWebPage *page)
{
    GString *out = g_string_new("");
    pthread_t thread;
    pthread_create(&thread, NULL, open_all, out);
    pthread_join(thread, NULL);
    record(out, NULL, "microphone");
    record(out, "@DEFAULT_MONITOR@", "others");
    play(out);
    webkit_web_page_send_message_to_view(page, webkit_user_message_new("tried", g_variant_new_string(out->str)), NULL, NULL, NULL);
    g_string_free(out, TRUE);
}

static gboolean asked(WebKitWebPage *page, WebKitUserMessage *message, gpointer data)
{
    if (strcmp(webkit_user_message_get_name(message), "try"))
        return FALSE;
    (void)data;
    try_all(page);
    return TRUE;
}

static void page_created(WebKitWebExtension *extension, WebKitWebPage *page, gpointer data)
{
    (void)extension; (void)data;
    g_signal_connect(page, "user-message-received", G_CALLBACK(asked), NULL);
}

G_MODULE_EXPORT void webkit_web_extension_initialize(WebKitWebExtension *extension);
G_MODULE_EXPORT void webkit_web_extension_initialize(WebKitWebExtension *extension)
{
    g_signal_connect(extension, "page-created", G_CALLBACK(page_created), NULL);
}
