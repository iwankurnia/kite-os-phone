/* A crowd of badly behaved Wayland programs: windows, dialogs, menus, panels, drags, tokens, in no order
 * at all, ended in every phase of their lives. Each program is a process of its own; the first one starts
 * them again and kills them at random.
 *   crowd SEED SECONDS PROGRAMS      (POLITE=1: only what a toolkit does; CROWD_SAY=1: for what each was cut off)
 * With the address sanitiser it found eight ways to end a session on 27 December 2026 (docs/lessons/all-compositor.md);
 * each that was mended has a scene of its own in ends.py. Beside it: xcrowd.py for X11, drive.py for input and requests. */
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include "xdg-shell.h"
#include "layer-shell.h"
#include "server-decoration.h"
#include "xdg-decoration.h"
#include "gtk-shell.h"
#include "foreign-toplevel.h"
#include "xdg-activation.h"
#include "text-input.h"
#include "idle-inhibit.h"
#include "screencopy.h"
#include "viewporter.h"
#include "input-method.h"

#define MW 1400
#define MH 900
#define N 28
enum { NONE, TOP, POP, LAYER, SUB };
struct thing {
    int kind, over;
    struct wl_surface *s;
    struct xdg_surface *xs;
    struct xdg_toplevel *top;
    struct xdg_popup *pop;
    struct zwlr_layer_surface_v1 *ls;
    struct wl_subsurface *sub;
    struct org_kde_kwin_server_decoration *kde;
    struct zxdg_toplevel_decoration_v1 *deco;
    struct gtk_surface1 *gtk;
    struct zwp_idle_inhibitor_v1 *idle;
    struct wp_viewport *view;
    uint32_t serial;
    int w, h, aw, ah;
    bool drawn, configured, asked, done;
};
static struct thing T[N];
static struct wl_display *d;
static struct wl_compositor *comp;
static struct wl_subcompositor *subs;
static struct wl_shm *shm;
static struct wl_shm_pool *pool;
static struct wl_seat *seat;
static struct wl_output *outs[8];
static int nouts;
static struct wl_data_device_manager *ddm;
static struct wl_data_device *dd;
static struct wl_data_source *source;
static struct xdg_wm_base *wm;
static struct zwlr_layer_shell_v1 *shell;
static struct org_kde_kwin_server_decoration_manager *kdem;
static struct zxdg_decoration_manager_v1 *decom;
static struct gtk_shell1 *gtkm;
static struct zwlr_foreign_toplevel_manager_v1 *ftm;
static struct xdg_activation_v1 *act;
static struct zwp_text_input_manager_v3 *tim;
static struct zwp_text_input_v3 *ti;
static struct zwp_idle_inhibit_manager_v1 *idm;
static struct zwlr_screencopy_manager_v1 *scm;
static struct wp_viewporter *vpm;
static struct zwp_input_method_v1 *im;
static struct zwp_input_method_context_v1 *imc;
static struct wl_pointer *pointer;
static struct wl_keyboard *keyboard;
static struct wl_touch *touch;
static struct zwlr_foreign_toplevel_handle_v1 *FT[64];
static int nft;
static uint32_t last_serial;
static struct wl_surface *cursor;
static char token[128];
static int polite;              /* like a real toolkit: nothing the protocols do not provide for */

static unsigned rs;
static int R(int n) { return n > 0 ? rand_r(&rs) % n : 0; }
static void nop() {}

static void draw(struct thing *t, int w, int h)
{
    if (w < 1) w = 1;
    if (h < 1) h = 1;
    if (w > MW) w = MW;
    if (h > MH) h = MH;
    struct wl_buffer *b = wl_shm_pool_create_buffer(pool, 0, w, h, MW * 4, R(4) ? WL_SHM_FORMAT_XRGB8888 : WL_SHM_FORMAT_ARGB8888);
    wl_surface_attach(t->s, b, 0, 0);
    if (R(5)) wl_surface_damage_buffer(t->s, 0, 0, w, h);
    else wl_surface_damage(t->s, R(w), R(h), R(100), R(100));
    if (!R(3)) {
        struct wl_region *r = wl_compositor_create_region(comp);
        wl_region_add(r, R(20), R(20), R(w + 50), R(h + 50));
        if (R(3)) wl_surface_set_opaque_region(t->s, r);
        else wl_surface_set_input_region(t->s, r);
        wl_region_destroy(r);
    }
    if (!R(4)) wl_callback_destroy(wl_surface_frame(t->s));
    if (t->xs && !R(6)) xdg_surface_set_window_geometry(t->xs, R(30), R(30), 1 + R(w), 1 + R(h));
    if (!R(40)) wl_surface_set_buffer_scale(t->s, 1);
    if (!polite && !R(60)) wl_surface_set_buffer_transform(t->s, R(8));
    wl_surface_commit(t->s);
    wl_buffer_destroy(b);
    t->w = w; t->h = h;
    t->drawn = true;
}

static void ack(struct thing *t)
{
    if (t->serial && t->xs) { xdg_surface_ack_configure(t->xs, t->serial); t->configured = true; }
    if (t->serial && t->ls) { zwlr_layer_surface_v1_ack_configure(t->ls, t->serial); t->configured = true; }
    t->serial = 0;
}

static void xs_configure(void *data, struct xdg_surface *xs, uint32_t serial)
{
    struct thing *t = data;
    t->serial = serial;
    if (polite || R(8)) {
        ack(t);
        if (polite || R(10)) draw(t, t->aw ? t->aw : 40 + R(800), t->ah ? t->ah : 40 + R(600));
        else wl_surface_commit(t->s);
    }
}
static const struct xdg_surface_listener xs_listener = {xs_configure};
static void top_configure(void *data, struct xdg_toplevel *x, int w, int h, struct wl_array *a)
{ struct thing *t = data; t->aw = w; t->ah = h; }
static void die(struct thing *t);
static void top_close(void *data, struct xdg_toplevel *x) { ((struct thing*)data)->done = true; }
static const struct xdg_toplevel_listener top_listener = {top_configure, top_close, nop, nop};
static void pop_configure(void *data, struct xdg_popup *x, int px, int py, int w, int h)
{ struct thing *t = data; t->aw = w; t->ah = h; }
static void pop_done(void *data, struct xdg_popup *x) { struct thing *t = data; if (polite || R(3)) t->done = true; }
static const struct xdg_popup_listener pop_listener = {pop_configure, pop_done, nop};
static void ls_configure(void *data, struct zwlr_layer_surface_v1 *x, uint32_t serial, uint32_t w, uint32_t h)
{
    struct thing *t = data;
    t->serial = serial; t->aw = w; t->ah = h;
    if (polite || R(8)) { ack(t); draw(t, w ? w : 100, h ? h : 100); }
}
static void ls_closed(void *data, struct zwlr_layer_surface_v1 *x) { struct thing *t = data; if (R(3)) t->done = true; }
static const struct zwlr_layer_surface_v1_listener ls_listener = {ls_configure, ls_closed};

static struct thing *some(int kinds)      /* bit per kind */
{
    int first = R(N);
    for (int i = 0; i < N; i++) {
        struct thing *t = &T[(first + i) % N];
        if (t->kind && (kinds & (1 << t->kind))) return t;
    }
    return NULL;
}
static struct thing *empty(void)
{
    for (int i = 0; i < N; i++) if (!T[i].kind) { memset(&T[i], 0, sizeof T[i]); T[i].over = -1; return &T[i]; }
    return NULL;
}

static void die(struct thing *t)
{
    if (!t->kind) return;
    for (int i = 0; i < N; i++)        /* what lies over it goes first, as a toolkit does; most of the time */
        if (T[i].kind && T[i].over == t - T && (polite || T[i].kind == POP || R(4))) die(&T[i]);
    if (t->idle) zwp_idle_inhibitor_v1_destroy(t->idle);
    if (t->view) wp_viewport_destroy(t->view);
    int late = polite || R(3);
    if (t->kde && late) org_kde_kwin_server_decoration_release(t->kde);
    if (t->deco) zxdg_toplevel_decoration_v1_destroy(t->deco);
    if (t->gtk && late) gtk_surface1_destroy(t->gtk);
    if (!polite && t->drawn && !R(4)) { wl_surface_attach(t->s, NULL, 0, 0); wl_surface_commit(t->s); }
    if (t->sub) wl_subsurface_destroy(t->sub);
    if (t->pop) xdg_popup_destroy(t->pop);
    if (t->top) xdg_toplevel_destroy(t->top);
    if (!R(polite ? 40 : 6)) wl_display_flush(d);
    if (t->ls) zwlr_layer_surface_v1_destroy(t->ls);
    if (t->xs && (polite || R(6))) xdg_surface_destroy(t->xs);
    else if (t->xs) { wl_display_roundtrip(d); xdg_surface_destroy(t->xs); }
    if (t->gtk && !late) {
        if (gtk_surface1_get_version(t->gtk) >= 3 && !R(3)) gtk_surface1_request_focus(t->gtk, "x");
        gtk_surface1_destroy(t->gtk);
    }
    wl_surface_destroy(t->s);
    if (t->kde && !late) org_kde_kwin_server_decoration_release(t->kde);
    t->kind = NONE;
}

static const char *ids[] = {"org.kiteos.Files", "org.kiteos.Phone1", "brave-browser", "foot", "", "../../etc/passwd", "kite-phone.com.app",
    "a very long name of an application that goes on and on and on and on and on and on and on", "brave-abcdefghijklmnop-Default", "\xc3\xa9\xe2\x82\xac"};

static void new_top(void)
{
    struct thing *t = empty();
    if (!t) return;
    t->kind = TOP;
    t->s = wl_compositor_create_surface(comp);
    t->xs = xdg_wm_base_get_xdg_surface(wm, t->s);
    xdg_surface_add_listener(t->xs, &xs_listener, t);
    t->top = xdg_surface_get_toplevel(t->xs);
    xdg_toplevel_add_listener(t->top, &top_listener, t);
    if (R(5)) xdg_toplevel_set_app_id(t->top, ids[R(10)]);
    if (R(5)) xdg_toplevel_set_title(t->top, ids[R(10)]);
    struct thing *p = R(3) ? NULL : some(1 << TOP);
    if (p && p != t) xdg_toplevel_set_parent(t->top, p->top);
    if (gtkm && R(3)) {
        t->gtk = gtk_shell1_get_gtk_surface(gtkm, t->s);
        static const struct gtk_surface1_listener gl = {nop, nop};
        gtk_surface1_add_listener(t->gtk, &gl, t);
        gtk_surface1_set_dbus_properties(t->gtk, ids[R(10)], NULL, NULL, NULL, NULL, NULL);
        if (!R(3)) gtk_surface1_set_modal(t->gtk);
    }
    if (kdem && !R(2)) {
        t->kde = org_kde_kwin_server_decoration_manager_create(kdem, t->s);
        org_kde_kwin_server_decoration_request_mode(t->kde, R(3));
    } else if (decom && !R(2)) {
        t->deco = zxdg_decoration_manager_v1_get_toplevel_decoration(decom, t->top);
        if (R(3)) zxdg_toplevel_decoration_v1_set_mode(t->deco, 1 + R(2));
    }
    if (!R(6)) xdg_toplevel_set_maximized(t->top);
    if (!R(12)) xdg_toplevel_set_fullscreen(t->top, nouts ? outs[R(nouts)] : NULL);
    if (!R(12)) xdg_toplevel_set_minimized(t->top);
    if (!R(4)) { int a = R(500), b = R(400); xdg_toplevel_set_min_size(t->top, a, b); if (R(2)) xdg_toplevel_set_max_size(t->top, a + R(2) * R(300), b + R(2) * R(300)); }
    wl_surface_commit(t->s);
}

static struct xdg_positioner *spot(struct thing *p)
{
    struct xdg_positioner *o = xdg_wm_base_create_positioner(wm);
    xdg_positioner_set_size(o, 1 + R(400), 1 + R(400));
    xdg_positioner_set_anchor_rect(o, R(p->w + 1), R(p->h + 1), 1 + R(60), 1 + R(60));
    xdg_positioner_set_anchor(o, R(9));
    xdg_positioner_set_gravity(o, R(9));
    xdg_positioner_set_constraint_adjustment(o, R(64));
    if (!R(3)) xdg_positioner_set_offset(o, R(200) - 100, R(200) - 100);
    if (!R(3)) xdg_positioner_set_reactive(o);
    return o;
}

static void new_pop(void)
{
    struct thing *p = some(1 << TOP | 1 << POP | 1 << LAYER), *t = empty();
    if (!p || !t || (!p->drawn && (polite || R(10)))) return;
    for (int i = 0; i < 5 && R(3); i++)       /* most on the menu that is open already */
        for (int j = 0; j < N; j++) if (T[j].kind == POP && T[j].over == p - T) p = &T[j];
    t->kind = POP;
    t->over = p - T;
    t->s = wl_compositor_create_surface(comp);
    t->xs = xdg_wm_base_get_xdg_surface(wm, t->s);
    xdg_surface_add_listener(t->xs, &xs_listener, t);
    struct xdg_positioner *o = spot(p);
    t->pop = xdg_surface_get_popup(t->xs, p->ls ? NULL : p->xs, o);
    if (p->ls) zwlr_layer_surface_v1_get_popup(p->ls, t->pop);
    xdg_positioner_destroy(o);
    xdg_popup_add_listener(t->pop, &pop_listener, t);
    if (R(2) && seat) xdg_popup_grab(t->pop, seat, last_serial);
    wl_surface_commit(t->s);
}

static void set_layer(struct thing *t)
{
    uint32_t a = R(16);
    int w = a % 16 >= 12 && R(2) ? 0 : 1 + R(600), h = (a & 3) == 3 && R(2) ? 0 : 1 + R(500);
    if (!w && (a & 12) != 12) w = 50;
    if (!h && (a & 3) != 3) h = 50;
    zwlr_layer_surface_v1_set_anchor(t->ls, a);
    zwlr_layer_surface_v1_set_size(t->ls, w, h);
    zwlr_layer_surface_v1_set_exclusive_zone(t->ls, R(3) ? 0 : R(2) ? -1 : R(polite ? 50 : 300));
    if (!polite && !R(3)) zwlr_layer_surface_v1_set_margin(t->ls, R(60), polite ? 0 : R(60), polite ? 0 : R(60), R(60));
    if (!polite && !R(12)) zwlr_layer_surface_v1_set_margin(t->ls, R(1500), R(1500), R(1500), R(1500));
    if (!R(3)) zwlr_layer_surface_v1_set_keyboard_interactivity(t->ls, R(3));
}

static void new_layer(void)
{
    struct thing *t = empty();
    static int many;
    if (!t || !shell || many > 200) return;
    t->kind = LAYER;
    t->s = wl_compositor_create_surface(comp);
    t->ls = zwlr_layer_shell_v1_get_layer_surface(shell, t->s, R(3) && nouts ? outs[R(nouts)] : NULL, R(4),
        (const char*[]){"kite-panel", "kite-start", "kite-popup", "kite-notify", "keyboard", "x"}[R(6)]);
    zwlr_layer_surface_v1_add_listener(t->ls, &ls_listener, t);
    set_layer(t);
    wl_surface_commit(t->s);
}

static void new_sub(void)
{
    struct thing *p = some(1 << TOP | 1 << POP | 1 << LAYER | 1 << SUB), *t = empty();
    if (!p || !t) return;
    t->kind = SUB;
    t->over = p - T;
    t->s = wl_compositor_create_surface(comp);
    t->sub = wl_subcompositor_get_subsurface(subs, t->s, p->s);
    wl_subsurface_set_position(t->sub, R(200) - 60, R(200) - 60);
    if (R(2)) wl_subsurface_set_desync(t->sub);
    if (R(5)) draw(t, 1 + R(300), 1 + R(300));
    if (R(2) && p->drawn) wl_surface_commit(p->s);
}

/* -- what the compositor says */
static void h_closed(void *data, struct zwlr_foreign_toplevel_handle_v1 *h)
{
    for (int i = 0; i < nft; i++) if (FT[i] == h) { FT[i] = FT[--nft]; zwlr_foreign_toplevel_handle_v1_destroy(h); return; }
}
static const struct zwlr_foreign_toplevel_handle_v1_listener h_listener = {nop, nop, nop, nop, nop, nop, h_closed, nop};
static void ft_new(void *data, struct zwlr_foreign_toplevel_manager_v1 *m, struct zwlr_foreign_toplevel_handle_v1 *h)
{
    zwlr_foreign_toplevel_handle_v1_add_listener(h, &h_listener, NULL);
    if (nft < 64) FT[nft++] = h;
    else zwlr_foreign_toplevel_handle_v1_destroy(h);
}
static const struct zwlr_foreign_toplevel_manager_v1_listener ft_listener = {ft_new, nop};
static void p_enter(void *x, struct wl_pointer *p, uint32_t serial, struct wl_surface *s, wl_fixed_t a, wl_fixed_t b)
{
    if (cursor && !R(4)) wl_pointer_set_cursor(p, serial, R(3) ? cursor : NULL, R(10), R(10));
}
static void p_button(void *x, struct wl_pointer *p, uint32_t serial, uint32_t t, uint32_t b, uint32_t state)
{
    last_serial = serial;
    struct thing *w = some(1 << TOP);
    if (state && w && !R(5)) xdg_toplevel_move(w->top, seat, serial);
    else if (state && w && !R(5)) xdg_toplevel_resize(w->top, seat, serial, (int[]){1, 2, 4, 5, 6, 8, 9, 10}[R(8)]);
    else if (state && w && !R(6)) xdg_toplevel_show_window_menu(w->top, seat, serial, R(100), R(100));
    else if (state && !R(2)) new_pop();
    else if (state && dd && !R(3)) {
        struct thing *o = some(1 << TOP | 1 << POP);
        if (!o) return;
        struct wl_data_source *src = R(4) ? wl_data_device_manager_create_data_source(ddm) : NULL;
        static const struct wl_data_source_listener sl = {nop, nop, nop, nop, nop, nop};
        if (src) {
            wl_data_source_add_listener(src, &sl, NULL);
            wl_data_source_offer(src, "text/plain");
            wl_data_source_set_actions(src, 1);
        }
        struct wl_surface *icon = R(2) ? wl_compositor_create_surface(comp) : NULL;
        wl_data_device_start_drag(dd, src, o->s, icon, serial);
        if (icon) {
            struct thing tmp = {.s = icon};
            draw(&tmp, 60, 60);
            if (R(2)) wl_surface_destroy(icon);
        }
        if (src && !R(3)) wl_data_source_destroy(src);
    }
}
static const struct wl_pointer_listener p_listener = {p_enter, nop, nop, p_button, nop, nop, nop, nop, nop, nop, nop};
static void k_map(void *x, struct wl_keyboard *k, uint32_t f, int32_t fd, uint32_t s) { close(fd); }
static void k_key(void *x, struct wl_keyboard *k, uint32_t serial, uint32_t t, uint32_t key, uint32_t st) { last_serial = serial; }
static const struct wl_keyboard_listener k_listener = {k_map, nop, nop, k_key, nop, nop};
static void t_down(void *x, struct wl_touch *k, uint32_t serial, uint32_t t, struct wl_surface *s, int32_t id, wl_fixed_t a, wl_fixed_t b)
{ last_serial = serial; if (!R(3)) new_pop(); }
static const struct wl_touch_listener t_listener = {t_down, nop, nop, nop, nop, nop, nop};
static void ping(void *x, struct xdg_wm_base *w, uint32_t serial) { if (polite || R(6)) xdg_wm_base_pong(w, serial); }
static const struct xdg_wm_base_listener wm_listener = {ping};
static void tok(void *x, struct xdg_activation_token_v1 *t, const char *s) { snprintf(token, sizeof token, "%s", s); xdg_activation_token_v1_destroy(t); }
static const struct xdg_activation_token_v1_listener tok_listener = {tok};
static void dd_offer(void *x, struct wl_data_device *a, struct wl_data_offer *o)
{ static const struct wl_data_offer_listener ol = {nop, nop, nop}; wl_data_offer_add_listener(o, &ol, NULL); if (R(2)) wl_data_offer_destroy(o); }
static const struct wl_data_device_listener dd_listener = {dd_offer, nop, nop, nop, nop, nop};
static struct { struct zwlr_screencopy_frame_v1 *f; } shot;
static void sc_buffer(void *x, struct zwlr_screencopy_frame_v1 *f, uint32_t fmt, uint32_t w, uint32_t h, uint32_t stride)
{
    if (w <= MW && h <= MH && stride == w * 4) {
        struct wl_buffer *b = wl_shm_pool_create_buffer(pool, 0, w, h, stride, fmt);
        if (R(3)) zwlr_screencopy_frame_v1_copy(f, b);
        else zwlr_screencopy_frame_v1_copy_with_damage(f, b);
        if (R(3)) wl_buffer_destroy(b);
    }
}
static void sc_end(void *x, struct zwlr_screencopy_frame_v1 *f) { if (shot.f == f) { shot.f = NULL; zwlr_screencopy_frame_v1_destroy(f); } }
static void sc_ready(void *x, struct zwlr_screencopy_frame_v1 *f, uint32_t a, uint32_t b, uint32_t c) { sc_end(x, f); }
static const struct zwlr_screencopy_frame_v1_listener sc_listener = {sc_buffer, nop, sc_ready, sc_end, nop, nop, nop};

static void im_on(void *x, struct zwp_input_method_v1 *m, struct zwp_input_method_context_v1 *c)
{
    static const struct zwp_input_method_context_v1_listener cl = {nop, nop, nop, nop, nop, nop};
    if (imc) zwp_input_method_context_v1_destroy(imc);
    imc = c;
    zwp_input_method_context_v1_add_listener(c, &cl, NULL);
    if (!R(3)) wl_keyboard_add_listener(zwp_input_method_context_v1_grab_keyboard(c), &k_listener, NULL);
}
static void im_off(void *x, struct zwp_input_method_v1 *m, struct zwp_input_method_context_v1 *c)
{
    if (c && c == imc) { zwp_input_method_context_v1_destroy(c); imc = NULL; }
}
static const struct zwp_input_method_v1_listener im_listener = {im_on, im_off};
static int method;               /* this program is the input method (there can be one) */

static void global(void *x, struct wl_registry *r, uint32_t name, const char *i, uint32_t v)
{
#define B(var, iface, most) else if (!strcmp(i, iface.name)) var = wl_registry_bind(r, name, &iface, v < most ? v : most)
    if (0) ;
    B(comp, wl_compositor_interface, 5);
    B(subs, wl_subcompositor_interface, 1);
    B(shm, wl_shm_interface, 1);
    B(seat, wl_seat_interface, 7);
    B(ddm, wl_data_device_manager_interface, 3);
    B(wm, xdg_wm_base_interface, 5);
    B(shell, zwlr_layer_shell_v1_interface, 4);
    B(kdem, org_kde_kwin_server_decoration_manager_interface, 1);
    B(decom, zxdg_decoration_manager_v1_interface, 1);
    B(gtkm, gtk_shell1_interface, 3);
    B(ftm, zwlr_foreign_toplevel_manager_v1_interface, 3);
    B(act, xdg_activation_v1_interface, 1);
    B(tim, zwp_text_input_manager_v3_interface, 1);
    B(idm, zwp_idle_inhibit_manager_v1_interface, 1);
    B(scm, zwlr_screencopy_manager_v1_interface, 3);
    B(vpm, wp_viewporter_interface, 1);
    else if (method && !strcmp(i, "zwp_input_method_v1")) { im = wl_registry_bind(r, name, &zwp_input_method_v1_interface, 1); zwp_input_method_v1_add_listener(im, &im_listener, NULL); }
    else if (!strcmp(i, "wl_output") && nouts < 8) outs[nouts++] = wl_registry_bind(r, name, &wl_output_interface, 3);
}
static const struct wl_registry_listener r_listener = {global, nop};

static void step(void)
{
    struct thing *t;
    int tops = 0;
    for (int i = 0; i < N; i++) tops += T[i].kind == TOP;
    for (int i = 0; i < N; i++) if (T[i].kind && T[i].done && (polite || R(2))) { die(&T[i]); return; }
    int what = R(35);
    if (polite && (what == 15 || what == 33 || what == 21 || (what == 19 && R(8)))) return;
    switch (what) {
    case 0: case 1: case 2: if (tops < 5) new_top(); break;
    case 3: case 4: new_pop(); break;
    case 5: if (!R(3)) new_layer(); break;
    case 6: case 7: new_sub(); break;
    case 8: if ((t = some(1 << TOP | 1 << LAYER)) && !R(2)) die(t); break;
    case 9: case 10: if ((t = some(1 << POP | 1 << SUB))) die(t); break;
    case 11: case 12: case 13: if ((t = some(1 << TOP | 1 << POP | 1 << LAYER)) && t->configured) draw(t, 1 + R(1000), 1 + R(700)); break;
    case 14: if ((t = some(1 << SUB))) draw(t, 1 + R(400), 1 + R(400)); break;
    case 15:                                 /* hidden, and perhaps shown again */
        if ((t = some(1 << TOP | 1 << POP | 1 << LAYER | 1 << SUB)) && t->drawn) {
            wl_surface_attach(t->s, NULL, 0, 0);
            wl_surface_commit(t->s);
            t->drawn = t->configured = false;
            t->serial = 0;
            if (t->kind != SUB && t->kind != POP && R(3)) wl_surface_commit(t->s);
        }
        break;
    case 16: if ((t = some(1 << TOP))) R(2) ? xdg_toplevel_set_maximized(t->top) : xdg_toplevel_unset_maximized(t->top); break;
    case 17: if ((t = some(1 << TOP))) R(3) ? xdg_toplevel_unset_fullscreen(t->top) : xdg_toplevel_set_fullscreen(t->top, nouts ? outs[R(nouts)] : NULL); break;
    case 18: if ((t = some(1 << TOP))) xdg_toplevel_set_minimized(t->top); break;
    case 19: if ((t = some(1 << TOP))) { struct thing *p = some(1 << TOP); xdg_toplevel_set_parent(t->top, p && p != t && p->over != t - T && R(3) ? p->top : NULL); } break;
    case 20: if ((t = some(1 << TOP))) { xdg_toplevel_set_title(t->top, ids[R(10)]); if (R(2)) xdg_toplevel_set_app_id(t->top, ids[R(10)]); } break;
    case 21: if ((t = some(1 << LAYER))) { if (R(2)) set_layer(t); else zwlr_layer_surface_v1_set_layer(t->ls, R(4)); wl_surface_commit(t->s); } break;
    case 22: if ((t = some(1 << POP)) && xdg_popup_get_version(t->pop) >= 3) { struct xdg_positioner *o = spot(t); xdg_popup_reposition(t->pop, o, R(99)); xdg_positioner_destroy(o); } break;
    case 23: if ((t = some(1 << SUB)) && t->over >= 0 && T[t->over].kind) {
        if (R(2)) wl_subsurface_place_below(t->sub, T[t->over].s); else wl_subsurface_place_above(t->sub, T[t->over].s);
        if (T[t->over].configured) wl_surface_commit(T[t->over].s); } break;
    case 24: if ((t = some(1 << SUB))) R(2) ? wl_subsurface_set_sync(t->sub) : wl_subsurface_set_desync(t->sub); break;
    case 25: if (nft) {
        struct zwlr_foreign_toplevel_handle_v1 *h = FT[R(nft)];
        switch (R(8)) {
        case 0: zwlr_foreign_toplevel_handle_v1_set_maximized(h); break;
        case 1: zwlr_foreign_toplevel_handle_v1_unset_maximized(h); break;
        case 2: zwlr_foreign_toplevel_handle_v1_set_minimized(h); break;
        case 3: zwlr_foreign_toplevel_handle_v1_unset_minimized(h); break;
        case 4: zwlr_foreign_toplevel_handle_v1_activate(h, seat); break;
        case 5: if (!R(3)) zwlr_foreign_toplevel_handle_v1_close(h); break;
        case 6: if ((t = some(~0))) zwlr_foreign_toplevel_handle_v1_set_rectangle(h, t->s, R(100), R(100), R(100), R(100)); break;
        case 7: if (!R(3)) zwlr_foreign_toplevel_handle_v1_set_fullscreen(h, NULL); else zwlr_foreign_toplevel_handle_v1_unset_fullscreen(h); break;
        } } break;
    case 26: if (act && (t = some(1 << TOP | 1 << POP))) {
        if (token[0] && R(2)) xdg_activation_v1_activate(act, token, t->s);
        else { struct xdg_activation_token_v1 *k = xdg_activation_v1_get_activation_token(act);
            xdg_activation_token_v1_add_listener(k, &tok_listener, NULL);
            if (R(3)) xdg_activation_token_v1_set_serial(k, last_serial, seat);
            if (R(2)) xdg_activation_token_v1_set_surface(k, t->s);
            xdg_activation_token_v1_commit(k); } } break;
    case 27: if (ti) { if (R(2)) { zwp_text_input_v3_enable(ti); zwp_text_input_v3_set_cursor_rectangle(ti, R(100), R(100), 1, 10); } else zwp_text_input_v3_disable(ti); zwp_text_input_v3_commit(ti); } break;
    case 28: if ((t = some(polite ? 1 << TOP : 1 << TOP | 1 << POP | 1 << LAYER)) && idm && !t->idle) t->idle = zwp_idle_inhibit_manager_v1_create_inhibitor(idm, t->s);
        else if (t && t->idle) { zwp_idle_inhibitor_v1_destroy(t->idle); t->idle = NULL; } break;
    case 29: if (scm && nouts) {
        if (shot.f) { zwlr_screencopy_frame_v1_destroy(shot.f); shot.f = NULL; }
        else { shot.f = zwlr_screencopy_manager_v1_capture_output(scm, R(2), outs[R(nouts)]); zwlr_screencopy_frame_v1_add_listener(shot.f, &sc_listener, NULL); } } break;
    case 30: if ((t = some(~0)) && vpm) {
        if (!t->view) t->view = wp_viewporter_get_viewport(vpm, t->s);
        if (R(2)) wp_viewport_set_destination(t->view, 1 + R(700), 1 + R(500)); else wp_viewport_set_destination(t->view, -1, -1); } break;
    case 31: if ((t = some(1 << TOP)) && t->gtk) { R(2) ? gtk_surface1_request_focus(t->gtk, "x") : gtk_surface1_present(t->gtk, 0); } break;
    case 32: if (ddm && dd && !R(2)) { static const struct wl_data_source_listener sl = {nop, nop, nop, nop, nop, nop};
        if (source) wl_data_source_destroy(source);
        source = wl_data_device_manager_create_data_source(ddm); wl_data_source_add_listener(source, &sl, NULL); wl_data_source_offer(source, "text/plain"); wl_data_device_set_selection(dd, source, last_serial); } break;
    case 34: if (imc) {
        switch (R(5)) {
        case 0: zwp_input_method_context_v1_destroy(imc); imc = NULL; break;
        case 1: zwp_input_method_context_v1_commit_string(imc, 1, "a"); break;
        case 2: zwp_input_method_context_v1_preedit_string(imc, 1, "ab", "c"); break;
        case 3: zwp_input_method_context_v1_delete_surrounding_text(imc, -1, 1); break;
        case 4: zwp_input_method_context_v1_key(imc, 1, 1, 30, R(2)); break;
        } } break;
    case 33: if ((t = some(1 << TOP | 1 << POP | 1 << LAYER)) && t->serial) { ack(t); if (R(4)) draw(t, 1 + R(1300), 1 + R(800)); } break;
    }
}

static int program(unsigned seed, double seconds)
{
    rs = seed;
    polite = getenv("POLITE") != NULL;
    method = seed % 1000 % 4 == 1;
    if (!(d = wl_display_connect(NULL))) return 3;
    struct wl_registry *reg = wl_display_get_registry(d);
    wl_registry_add_listener(reg, &r_listener, NULL);
    wl_display_roundtrip(d);
    int fd = memfd_create("crowd", 0);
    if (ftruncate(fd, MW * MH * 4)) return 3;
    unsigned char *m = mmap(NULL, MW * MH * 4, PROT_WRITE, MAP_SHARED, fd, 0);
    memset(m, 60 + R(180), MW * MH * 4);
    munmap(m, MW * MH * 4);
    pool = wl_shm_create_pool(shm, fd, MW * MH * 4);
    xdg_wm_base_add_listener(wm, &wm_listener, NULL);
    pointer = wl_seat_get_pointer(seat);
    wl_pointer_add_listener(pointer, &p_listener, NULL);
    keyboard = wl_seat_get_keyboard(seat);
    wl_keyboard_add_listener(keyboard, &k_listener, NULL);
    if (R(2)) { touch = wl_seat_get_touch(seat); wl_touch_add_listener(touch, &t_listener, NULL); }
    if (ftm && !R(3)) zwlr_foreign_toplevel_manager_v1_add_listener(ftm, &ft_listener, NULL);
    else if (ftm) { zwlr_foreign_toplevel_manager_v1_destroy(ftm); ftm = NULL; }
    if (ddm) { dd = wl_data_device_manager_get_data_device(ddm, seat); wl_data_device_add_listener(dd, &dd_listener, NULL); }
    if (tim) { ti = zwp_text_input_manager_v3_get_text_input(tim, seat); static const struct zwp_text_input_v3_listener tl = {nop, nop, nop, nop, nop, nop}; zwp_text_input_v3_add_listener(ti, &tl, NULL); }
    cursor = wl_compositor_create_surface(comp);
    struct thing tmp = {.s = cursor};
    draw(&tmp, 24, 24);
    struct timespec a, b;
    clock_gettime(CLOCK_MONOTONIC, &a);
    double life = R(3) ? seconds : R(1000) / 500.;
    int pace = R(4) ? 2 + R(12) : 0;
    while (1) {
        for (int i = 0, n = 1 + R(4); i < n; i++) step();
        if (wl_display_flush(d) < 0 && errno != EAGAIN) return 2;
        struct pollfd p = {wl_display_get_fd(d), POLLIN, 0};
        while (wl_display_prepare_read(d)) if (wl_display_dispatch_pending(d) < 0) return 2;
        if (poll(&p, 1, pace) > 0) { if (wl_display_read_events(d) < 0) return 2; }
        else wl_display_cancel_read(d);
        if (wl_display_dispatch_pending(d) < 0) {
            uint32_t id; const struct wl_interface *i = NULL;
            uint32_t code = wl_display_get_protocol_error(d, &i, &id);
            if (getenv("CROWD_SAY")) fprintf(stderr, "error %s %u\n", i ? i->name : "?", code);
            return 2;
        }
        clock_gettime(CLOCK_MONOTONIC, &b);
        if (b.tv_sec - a.tv_sec + (b.tv_nsec - a.tv_nsec) / 1e9 > life) return 0;
    }
}

int main(int c, char **v)
{
    unsigned seed = atoi(v[1]), next = seed * 1000, say = 0;
    double seconds = atof(v[2]);
    int many = atoi(v[3]), ends[8] = {0};
    pid_t pids[16] = {0};
    srand(seed);
    time_t end = time(NULL) + (int)seconds;
    while (time(NULL) < end) {
        for (int i = 0; i < many; i++) {
            int st;
            if (pids[i] && waitpid(pids[i], &st, WNOHANG) == pids[i]) { pids[i] = 0; if (WIFEXITED(st)) { ends[WEXITSTATUS(st) & 7]++; if (WEXITSTATUS(st) == 3) say++; } }
            if (!pids[i]) { unsigned s = ++next; if (!(pids[i] = fork())) { alarm(60); _exit(program(s, 1 + s % 9)); } }
            else if (rand() % 400 == 0) kill(pids[i], SIGKILL);
        }
        if (say > 20) { printf("no compositor\n"); return 1; }
        usleep(10000);
    }
    for (int i = 0; i < many; i++) if (pids[i]) kill(pids[i], SIGKILL);
    printf("programs: %u, ended well %d, cut off for a mistake %d\n", next - seed * 1000, ends[0], ends[2]);
    return 0;
}
