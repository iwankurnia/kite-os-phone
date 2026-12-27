/* libwayland's lists, built with the address sanitiser and loaded before libwayland (run.sh, ASAN=1). A listener that is
 * taken off a surface that is gone writes two pointers into memory that somebody else has by then, and the session ends
 * later, anywhere. libwayland itself is not built with the sanitiser, which therefore said nothing about it. */
#include <stddef.h>

struct wl_list { struct wl_list *prev, *next; };

void wl_list_init(struct wl_list *list) { list->prev = list; list->next = list; }

void wl_list_insert(struct wl_list *list, struct wl_list *elm)
{
    elm->prev = list;
    elm->next = list->next;
    list->next = elm;
    elm->next->prev = elm;
}

void wl_list_remove(struct wl_list *elm)
{
    elm->prev->next = elm->next;
    elm->next->prev = elm->prev;
    elm->next = NULL;
    elm->prev = NULL;
}
