// kite-hang: apps that stop responding, as in Windows.
//
// Wayland asks every app a question now and then ("ping") that it answers as
// soon as it reads its messages; an app that does not answer in time is not
// reading anything, so clicks and keys only pile up. This plug-in pings an
// app's program only when the person does something with one of its windows
// (a click or a key press, at most once per program every 2 s; the keyboard
// going to one of its windows; an attempt to close one), never on a timer.
// The rules are in kite-hang-state.hpp (checked by tests/hang-state.cpp).
//
// When a ping is not answered (`timeout_ms`, 5 s, for Wayland apps; wlroots'
// fixed 10 s for X11 apps that take part in _NET_WM_PING), every window of
// that program is marked "not responding":
//
// - a dim veil over the window (white at 50 % in light mode, black at 40 % in
//   dark and mixed mode, the scheme read from [kite-overview] pill_color,
//   which the shell's theme engine writes) with a "Not responding" pill near
//   the top, in Task view's pill colours; it fades in over 150 ms (at once
//   with [kite-animate] reduce_motion);
// - kite-decor adds " (Not responding)" to the title it draws
//   (kite-hang-mark.hpp);
// - clicks and keys meant for it are dropped (`swallow_input`), so they do
//   not all happen at once when it wakes up; title-bar drags, the shell's
//   keys and Super+drag still work;
// - a click into it, its title bar's close button, or Alt+F4 (whatever
//   [core] close_top_view is) ask the shell for "Close the program?"
//   instead of sending a close request (event `close-asked`).
//
// It responds again at its first commit (it drew something) or, failing
// that, when a recheck every 5 s (running only while some window is marked)
// finds the last ping answered. kite-apphost's apps share one program, so a
// hang marks all of their windows; the shell's dialog names the others.
//
// IPC (wayfire's ipc plug-in):
//   kite-hang/watch  {}: this connection then receives
//                    {"event": "kite-hang", "state": "hung"|"responding"|
//                     "close-asked"|"gone", "reason": "click"|"close" (for
//                     close-asked), "view": {"id", "pid", "app-id", "title"}}
//                    ("gone": a marked window went away, e.g. it was ended)
//   kite-hang/state  {}: {"hung": [view ids], "views": [view, ...]}
//   kite-hang/ping   {"id": N, "close": bool}: ping that window's program
//                    (the shell's taskbar does this, with close, before its
//                    Close window); answers {"hung": bool}; a hung one with
//                    close true also gets a close-asked event
//
// Battery: nothing runs while nothing happens. A click or key press costs a
// set lookup and, at most every 2 s per program, one ping message; a
// timeout is one wlroots timer per waiting ping. While a window is marked:
// one listener on its surface's commits, one 5 s timer for all of them, and
// 150 ms of frames for the fade; the veil is drawn only where the window is
// drawn anyway.
#include "kite-hang-mark.hpp"
#include "kite-hang-state.hpp"
#include "kite-thaw.hpp"
#include "kite-touch-mark.hpp"
#include "kite-preview.hpp"

#include <wayfire/config/config-manager.hpp>
#include <wayfire/config/types.hpp>
#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/output.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-helpers.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/unstable/wlr-surface-node.hpp>
#include <wayfire/util.hpp>

// The xdg-shell protocol header is made by meson (wayland-scanner): wayfire-dev
// does not ship it, and wlr_xdg_shell.h needs it.
#include <wlr/types/wlr_output_layout.h>
#include <wlr/types/wlr_touch.h>
#include <wlr/types/wlr_xdg_shell.h>

#include <algorithm>
#include <cmath>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <vector>
#include <sys/types.h>

namespace kite
{
namespace
{
using client_t  = hang_state_t::client_t;
using trigger_t = hang_state_t::trigger_t;

constexpr int PILL_HEIGHT  = 28;
constexpr int PILL_PADDING = 14;
constexpr int PILL_TOP     = 48;    // below a 36 px header bar, with room to spare
constexpr int PILL_ROOM    = 12;    // its soft shadow
constexpr int FADE_MS      = 150;
constexpr double LIGHT_VEIL = 0.50; // white over the window in light mode
constexpr double DARK_VEIL  = 0.40; // black in dark and mixed mode
const char *const PILL_TEXT = "Not responding";
const std::string WATCH_DATA = "kite-hang/ping-watch";

constexpr int DEFAULT_TIMEOUT_MS = 5000;  // the XML's default
constexpr client_t X11_CLIENT    = 1ull << 63;
constexpr client_t X11_WINDOW    = 1ull << 62;

// An option of ours or of another KiteOS plug-in, looked up when needed: an
// option_wrapper_t for an option Wayfire never read (the plug-in installed
// into a running session, whose metadata Wayfire reads only at its start)
// aborts the compositor. Missing, the fallback (the XML's default) is used.
template<class T>
T option_or(const std::string& name, T fallback)
{
    auto option = wf::get_core().config.get_option<T>(name);
    return option ? option->get_value() : fallback;
}

int timeout_ms()
{
    return std::clamp(option_or<int>("kite-hang/timeout_ms", DEFAULT_TIMEOUT_MS), 1000, 60000);
}

bool swallow_input()
{
    return option_or<bool>("kite-hang/swallow_input", true);
}

int64_t now_ms()
{
    return wf::get_current_time();
}

#if WF_HAS_XWAYLAND
// wlroots keeps the _NET_WM_PING atom only in its private struct wlr_xwm, and
// pinging an X11 window that does not list it in WM_PROTOCOLS would always
// time out. The private struct begins, in wlroots 0.18.x
// (include/xwayland/xwm.h, checked against Debian's 0.18.2), with these
// members; kite-wayfire-plugins is built for exactly that wlroots (Wayfire
// 0.9). The layout is read only, never written, and only after two checks
// against public fields agree with it (the first member is the
// wlr_xwayland whose xwm is this one; the connection after the atoms is the
// one wlroots hands out). If either fails, X11 windows are simply not pinged.
constexpr size_t XWM_NET_WM_PING = 29; // enum atom_name
constexpr size_t XWM_ATOM_LAST   = 72;

struct xwm_head_t
{
    wlr_xwayland *xwayland;
    wl_event_source *event_source;
    wlr_seat *seat;
    uint32_t ping_timeout;
    xcb_atom_t atoms[XWM_ATOM_LAST];
    xcb_connection_t *xcb_conn;
};

std::optional<xcb_atom_t> net_wm_ping_atom(wlr_xwayland_surface *xw)
{
    if (!xw || !xw->xwm)
    {
        return {};
    }

    auto head = reinterpret_cast<const xwm_head_t*>(xw->xwm);
    if (!head->xwayland || (head->xwayland->xwm != xw->xwm))
    {
        return {};
    }

    if (wlr_xwayland_get_xwm_connection(head->xwayland) != head->xcb_conn)
    {
        return {};
    }

    const xcb_atom_t atom = head->atoms[XWM_NET_WM_PING];
    if (atom == 0)
    {
        return {};
    }

    return atom;
}

bool takes_x11_ping(wlr_xwayland_surface *xw)
{
    auto atom = net_wm_ping_atom(xw);
    if (!atom)
    {
        return false;
    }

    for (size_t i = 0; i < xw->protocols_len; i++)
    {
        if (xw->protocols[i] == *atom)
        {
            return true;
        }
    }

    return false;
}
#endif

// The program behind a window, as far as pings go.
struct client_ref_t
{
    client_t key = 0;
    pid_t pid    = 0;
    wlr_xdg_surface *xdg = nullptr;
#if WF_HAS_XWAYLAND
    wlr_xwayland_surface *xw = nullptr;
#endif
};

client_ref_t client_of(wayfire_view view)
{
    client_ref_t ref;
    auto surface = view ? view->get_wlr_surface() : nullptr;
    if (!surface)
    {
        return ref;
    }

#if WF_HAS_XWAYLAND
    if (auto xw = wlr_xwayland_surface_try_from_wlr_surface(surface))
    {
        // An X11 program by its pid (every X11 window shares Xwayland's
        // Wayland connection), else the window on its own.
        ref.xw  = xw;
        ref.pid = xw->pid;
        ref.key = (xw->pid > 0) ? (X11_CLIENT | (client_t)xw->pid) :
            (X11_CLIENT | X11_WINDOW | (client_t)xw->window_id);
        return ref;
    }
#endif

    if (auto xdg = wlr_xdg_surface_try_from_wlr_surface(surface))
    {
        if (xdg->client && xdg->client->client)
        {
            ref.xdg = xdg;
            ref.key = (client_t)(uintptr_t)xdg->client->client;
            wl_client_get_credentials(xdg->client->client, &ref.pid, nullptr, nullptr);
        }
    }

    return ref;
}

bool can_ping(const client_ref_t& ref)
{
    if (ref.xdg)
    {
        return true;
    }

#if WF_HAS_XWAYLAND
    if (ref.xw)
    {
        return takes_x11_ping(ref.xw);
    }
#endif

    return false;
}

// Whether wlroots still waits for the answer to a ping (it keeps no record
// of answers, only of the wait).
bool in_flight(const client_ref_t& ref)
{
    if (ref.xdg)
    {
        return ref.xdg->client->ping_serial != 0;
    }

#if WF_HAS_XWAYLAND
    if (ref.xw)
    {
        return ref.xw->pinging;
    }
#endif

    return false;
}

// Is NODE one of the app's own surfaces (not kite-decor's title bar)?
bool is_client_surface(wf::scene::node_t *node)
{
    return dynamic_cast<wf::scene::wlr_surface_node_t*>(node) != nullptr;
}

// Kept on every app window: its ping-timeout listener (Wayfire emits that
// signal on the view only) and the program it belongs to (still known after
// its surface has gone).
struct ping_watch_t : public wf::custom_data_t
{
    wf::signal::connection_t<wf::view_ping_timeout_signal> on_timeout;
    client_t client = 0;
    pid_t pid = 0;
};

// The mark kite-decor looks for (kite-hang-mark.hpp): no data of its own.
struct mark_t : public wf::custom_data_t
{};

// The veil and pill over one marked window: a node in front of the window's
// own surfaces (input passes through it), and the listener that notices the
// window drawing again.
class veil_t
{
  public:
    veil_t(wayfire_toplevel_view view, client_t client, std::function<void()> drawn, bool fade_in) :
        client(client)
    {
        this->view = view->weak_from_this();
        node = std::make_shared<preview::card_node_t>();
        node->bbox  = [this] () { return bounding_box(); };
        node->paint = [this] (const wf::render_target_t& target, const wf::region_t& damage)
        {
            paint(target, damage);
        };
        wf::scene::add_front(view->get_surface_root_node(), node);

        if (auto surface = view->get_wlr_surface())
        {
            on_commit.set_callback([drawn] (void*) { drawn(); });
            on_commit.connect(&surface->events.commit);
            on_surface_gone.set_callback([this] (void*)
            {
                on_commit.disconnect();
                on_surface_gone.disconnect();
            });
            on_surface_gone.connect(&surface->events.destroy);
        }

        on_geometry = [this] (wf::view_geometry_changed_signal*) { damage(); };
        view->connect(&on_geometry);
        measure(pill_font_now());

        fade.set(fade_in ? 0.0 : 1.0, 0);
        fade.set(1.0, fade_in ? FADE_MS : 0);
        if (fade_in)
        {
            start_hook(view->get_output());
        }

        damage();
    }

    ~veil_t()
    {
        stop_hook();
        idle_damage.disconnect();
        on_commit.disconnect();
        on_surface_gone.disconnect();
        on_geometry.disconnect();
        damage();
        wf::scene::remove_child(node);
        pill.release();
    }

    veil_t(const veil_t&) = delete;
    veil_t& operator =(const veil_t&) = delete;

    std::shared_ptr<wf::view_interface_t> get_view() const
    {
        return view.lock();
    }

    const client_t client;

  private:
    std::weak_ptr<wf::view_interface_t> view;
    std::shared_ptr<preview::card_node_t> node;
    wf::wl_listener_wrapper on_commit, on_surface_gone;
    wf::signal::connection_t<wf::view_geometry_changed_signal> on_geometry;
    wf::geometry_t last_box{0, 0, 0, 0};

    preview::fade_t fade;
    wf::effect_hook_t hook = [this] ()
    {
        damage();
        if (!fade.running())
        {
            stop_hook();
        }
    };
    wf::output_t *hook_output = nullptr;

    wf::wl_idle_call idle_damage;
    wf::simple_texture_t pill;
    wf::dimensions_t pill_size{0, 0};
    std::string measured_font;
    float pill_scale = 0;
    wf::color_t pill_bg{0, 0, 0, 0}, pill_fg{0, 0, 0, 0};
    std::string pill_font;

    // The whole window (its title bar too), in the coordinates of its
    // surfaces' root node, where the node lives.
    wf::geometry_t window_box() const
    {
        auto v = view.lock();
        if (!v)
        {
            return {0, 0, 0, 0};
        }

        auto tv = wf::toplevel_cast(v->self());
        if (!tv)
        {
            return {0, 0, 0, 0};
        }

        const auto g = tv->get_geometry();
        const auto at = v->get_surface_root_node()->to_local(wf::pointf_t{(double)g.x, (double)g.y});
        return {(int)std::floor(at.x), (int)std::floor(at.y), g.width, g.height};
    }

    // The pill near the top of BOX, centred, with room for its shadow.
    wf::geometry_t pill_box(const wf::geometry_t& box) const
    {
        const int w = pill_size.width, h = pill_size.height;
        // A short window: the pill in its middle.
        const int top = (box.height >= PILL_TOP + PILL_HEIGHT + 24) ?
            (box.y + PILL_TOP - PILL_ROOM) : (box.y + (box.height - h) / 2);
        return {box.x + (box.width - w) / 2, top, w, h};
    }

    wf::geometry_t bounding_box()
    {
        const auto box = window_box();
        if ((box.width <= 0) || (box.height <= 0))
        {
            return {0, 0, 0, 0};
        }

        const wf::geometry_t p = pill_box(box);
        const int x1 = std::min(box.x, p.x), y1 = std::min(box.y, p.y);
        const int x2 = std::max(box.x + box.width, p.x + p.width);
        const int y2 = std::max(box.y + box.height, p.y + p.height);
        return {x1, y1, x2 - x1, y2 - y1};
    }

    void damage()
    {
        const auto box = bounding_box();
        wf::region_t r{box};
        r |= last_box;
        last_box = box;
        wf::scene::damage_node(node, r);
    }

    void start_hook(wf::output_t *output)
    {
        if (!output || hook_output)
        {
            return;
        }

        hook_output = output;
        output->render->add_effect(&hook, wf::OUTPUT_EFFECT_PRE);
        output->render->schedule_redraw();
    }

    void stop_hook()
    {
        if (!hook_output)
        {
            return;
        }

        // The output may have gone during the 150 ms (its hooks with it).
        const auto outputs = wf::get_core().output_layout->get_outputs();
        if (std::find(outputs.begin(), outputs.end(), hook_output) != outputs.end())
        {
            hook_output->render->rem_effect(&hook);
        }

        hook_output = nullptr;
    }

    void ensure_pill(float scale, const wf::color_t& bg, const wf::color_t& fg, const std::string& font)
    {
        const bool same_look = (pill_bg == bg) && (pill_fg == fg) && (pill_font == font);
        if ((pill.tex != (GLuint)-1) && (pill_scale == scale) && same_look)
        {
            return;
        }

        if (font != measured_font)
        {
            // Another text size: the pill's box changes, damaged once the
            // frame being drawn is done.
            measure(font);
            idle_damage.run_once([this] () { damage(); });
        }

        const int w  = pill_size.width - 2 * PILL_ROOM;
        const int tw = w - 2 * PILL_PADDING;
        const bool dark = preview::is_dark(bg);
        preview::canvas_t cv(pill_size.width, pill_size.height, scale);
        const double r = PILL_HEIGHT / 2.0;
        preview::box_shadow(cv.cr, PILL_ROOM, PILL_ROOM, w, PILL_HEIGHT, r, 2, 6,
            0.12 * preview::shadow_strength(dark), scale);
        preview::rounded_rect(cv.cr, PILL_ROOM + 0.5, PILL_ROOM + 0.5, w - 1, PILL_HEIGHT - 1, r - 0.5);
        preview::set_source(cv.cr, bg);
        cairo_fill_preserve(cv.cr);
        preview::set_ink(cv.cr, bg, 0.10, 0.08);
        cairo_set_line_width(cv.cr, 1.0);
        cairo_stroke(cv.cr);
        preview::draw_text(cv.cr, font, PILL_TEXT, PILL_ROOM + PILL_PADDING, PILL_ROOM + PILL_HEIGHT / 2.0,
            tw + 8, fg, PANGO_ELLIPSIZE_NONE);
        cv.upload(pill);
        pill_scale = scale;
        pill_bg    = bg;
        pill_fg    = fg;
        pill_font  = font;
    }

    static std::string pill_font_now()
    {
        return option_or<std::string>("kite-overview/font", "Inter 10");
    }

    // The pill's size for FONT (cairo only, no GL: also before the first frame).
    void measure(const std::string& font)
    {
        int tw = 0, th = 0;
        preview::canvas_t probe(1, 1, 1.0f);
        auto layout = preview::text_layout(probe.cr, font, PILL_TEXT, 1000, PANGO_ELLIPSIZE_NONE);
        pango_layout_get_pixel_size(layout, &tw, &th);
        g_object_unref(layout);
        pill_size = {tw + 2 * PILL_PADDING + 2 * PILL_ROOM, PILL_HEIGHT + 2 * PILL_ROOM};
        measured_font = font;
    }

    void paint(const wf::render_target_t& target, const wf::region_t& region)
    {
        const double a = fade.value();
        const auto box = window_box();
        if ((a <= 0.0) || (box.width <= 0) || (box.height <= 0))
        {
            return;
        }

        // Task view's pill colours, which the shell's theme engine writes
        // for light, dark and mixed mode: they also say which veil to use.
        const auto bg   = option_or<wf::color_t>("kite-overview/pill_color", wf::color_t{1, 1, 1, 1});
        const auto fg   = option_or<wf::color_t>("kite-overview/text_color",
            wf::color_t{0x1b / 255.0, 0x1b / 255.0, 0x1b / 255.0, 1});
        const auto font = pill_font_now();
        const bool dark = preview::is_dark(bg);
        ensure_pill(target.scale, bg, fg, font);

        const wf::color_t ink = dark ? wf::color_t{0, 0, 0, 1} : wf::color_t{1, 1, 1, 1};
        preview::veil(target, box, region, ink, (float)((dark ? DARK_VEIL : LIGHT_VEIL) * a));
        preview::draw_texture(pill, target, pill_box(box), region, (float)a);
    }
};
}

class kite_hang_t : public wf::plugin_interface_t
{
  public:
    void init() override
    {
        ipc->register_method("kite-hang/watch", on_watch);
        ipc->register_method("kite-hang/state", [this] (auto) { return state_json(); });
        ipc->register_method("kite-hang/ping", on_ping_method);
        ipc->connect(&on_client_gone);

        auto& core = wf::get_core();
        core.connect(&on_mapped);
        core.connect(&on_unmapped);
        core.connect(&on_focus);
        core.connect(&on_button);
        core.connect(&on_touch_down);
        core.connect(&on_touch_motion);
        core.connect(&on_touch_up);
        core.connect(&on_key);
        core.connect(&on_client_key);
        core.connect(&on_close_request);
        for (auto& view : core.get_all_views())
        {
            watch(view);
        }
    }

    void fini() override
    {
        recheck.disconnect();
        idle_drawn.disconnect();
        std::vector<uint32_t> ids;
        for (auto& [id, _] : veils)
        {
            ids.push_back(id);
        }

        for (auto id : ids)
        {
            unmark(id, nullptr);
        }

        for (auto& view : wf::get_core().get_all_views())
        {
            view->erase_data(WATCH_DATA);
        }

        if (tuned_shell)
        {
            tuned_shell->ping_timeout = shell_timeout;
            tuned_shell = nullptr;
        }

        for (auto m : {"watch", "state", "ping"})
        {
            ipc->unregister_method(std::string("kite-hang/") + m);
        }

        watchers.clear();
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::set<wf::ipc::client_interface_t*> watchers;
    hang_state_t state;
    std::map<uint32_t, std::unique_ptr<veil_t>> veils; // view id -> its veil
    std::set<uint32_t> swallowed_buttons, swallowed_keys;
    std::set<int32_t> swallowed_touches;
    wf::wl_timer<true> recheck;
    bool in_recheck = false;
    wf::wl_idle_call idle_drawn;
    std::set<client_t> drawn_clients;
    wlr_xdg_shell *tuned_shell = nullptr;
    uint32_t shell_timeout     = 10000;
    std::shared_ptr<wf::config::option_t<wf::activatorbinding_t>> close_binding;

    // ---------------------------------------------------------- windows --

    void watch(wayfire_view view)
    {
        if (!wf::toplevel_cast(view) || view->has_data(WATCH_DATA))
        {
            return;
        }

        auto w = std::make_unique<ping_watch_t>();
        const auto ref = client_of(view);
        w->client = ref.key;
        w->pid    = ref.pid;
        w->on_timeout = [this] (wf::view_ping_timeout_signal *ev) { timed_out(ev->view); };
        view->connect(&w->on_timeout);
        view->store_data(std::move(w), WATCH_DATA);
    }

    pid_t pid_of(wayfire_view view)
    {
        if (!view)
        {
            return 0;
        }

        auto w = view->get_data<ping_watch_t>(WATCH_DATA);
        if (w && (w->pid > 0))
        {
            return w->pid;
        }

        return client_of(view).pid;
    }

    client_t cached_client(wayfire_view view)
    {
        if (!view)
        {
            return 0;
        }

        auto w = view->get_data<ping_watch_t>(WATCH_DATA);
        return w ? w->client : 0;
    }

    // The 5 s timeout for Wayland apps: wlroots reads it when a ping goes out.
    void tune_timeout(const client_ref_t& ref)
    {
        if (!ref.xdg || !ref.xdg->client || !ref.xdg->client->shell)
        {
            return;
        }

        auto shell = ref.xdg->client->shell;
        if (tuned_shell != shell)
        {
            tuned_shell   = shell;
            shell_timeout = shell->ping_timeout;
        }

        shell->ping_timeout = (uint32_t)timeout_ms();
    }

    bool try_ping(wayfire_toplevel_view view, const client_ref_t& ref, trigger_t trigger)
    {
        if (!view || !ref.key || !can_ping(ref))
        {
            return false;
        }

        const int64_t now = now_ms();
        if (!state.should_ping(ref.key, trigger, now, in_flight(ref)))
        {
            return false;
        }

        tune_timeout(ref);
        thaw(ref.pid); // a paused app would not answer
        view->ping();
        state.pinged(ref.key, view->get_id(), now);
        return true;
    }

    // A close attempt on a window not known to be hung: ping its program;
    // should that ping time out, the dialog is asked for.
    void close_attempt(wayfire_toplevel_view view, const client_ref_t& ref)
    {
        if (!ref.key || !can_ping(ref))
        {
            return;
        }

        try_ping(view, ref, trigger_t::close);
        state.close_attempt(ref.key, view->get_id(), now_ms());
    }

    void timed_out(wayfire_view view)
    {
        const auto ref = client_of(view);
        if (!ref.key || !wf::toplevel_cast(view))
        {
            return;
        }

        const auto out = state.timed_out(ref.key, now_ms());
        if (out.newly_hung)
        {
            mark_client(ref.key);
        }

        if (out.ask_close)
        {
            auto asked = wf::ipc::find_view_by_id(out.ask_close);
            if (asked && veils.count(asked->get_id()))
            {
                send("close-asked", asked, "close");
            }
        }
    }

    void mark_client(client_t client)
    {
        const bool fade_in = !option_or<bool>("kite-animate/reduce_motion", false);
        for (auto& view : wf::get_core().get_all_views())
        {
            auto tv = wf::toplevel_cast(view);
            if (!tv || !view->is_mapped() || veils.count(view->get_id()) ||
                (client_of(view).key != client))
            {
                continue;
            }

            veils[view->get_id()] = std::make_unique<veil_t>(tv, client,
                [this, client] () { drawn(client); }, fade_in);
            view->store_data(std::make_unique<mark_t>(), hang::MARK);
            title_changed(view);
            send("hung", view);
        }

        if (!state.any_hung())
        {
            return;
        }

        if (!in_recheck && !recheck.is_connected())
        {
            recheck.set_timeout(hang_state_t::RECHECK_MS, [this] () { return on_recheck(); });
        }
    }

    // WHAT: the event to send (nullptr: none).
    void unmark(uint32_t id, const char *what)
    {
        auto it = veils.find(id);
        if (it == veils.end())
        {
            return;
        }

        auto veil = std::move(it->second);
        veils.erase(it);
        auto view = veil->get_view();
        veil.reset();
        if (view)
        {
            view->erase_data(hang::MARK);
            title_changed(view->self());
            if (what)
            {
                send(what, view->self());
            }
        }
    }

    void recover(client_t client)
    {
        std::vector<uint32_t> ids;
        for (auto& [id, veil] : veils)
        {
            if (veil->client == client)
            {
                ids.push_back(id);
            }
        }

        for (auto id : ids)
        {
            unmark(id, "responding");
        }

        if (!in_recheck && !state.any_hung())
        {
            recheck.disconnect();
        }
    }

    // A marked window drew something; dealt with after the commit signal,
    // which may not see its own listener go.
    void drawn(client_t client)
    {
        drawn_clients.insert(client);
        idle_drawn.run_once([this] ()
        {
            auto clients = std::move(drawn_clients);
            drawn_clients.clear();
            for (auto c : clients)
            {
                if (state.committed(c))
                {
                    recover(c);
                }
            }
        });
    }

    bool on_recheck()
    {
        in_recheck = true;
        for (auto client : state.hung_clients())
        {
            wayfire_view view = nullptr;
            for (auto& [id, veil] : veils)
            {
                if (veil->client == client)
                {
                    view = wf::ipc::find_view_by_id(id);
                    break;
                }
            }

            auto tv = wf::toplevel_cast(view);
            if (!tv)
            {
                state.forget(client); // no window left to ask through
                continue;
            }

            const auto ref = client_of(view);
            switch (state.recheck(client, in_flight(ref)))
            {
              case hang_state_t::recheck_t::ping:
                tune_timeout(ref);
                thaw(ref.pid);
                view->ping();
                state.pinged(client, view->get_id(), now_ms());
                break;

              case hang_state_t::recheck_t::responding:
                recover(client);
                break;

              case hang_state_t::recheck_t::wait:
              case hang_state_t::recheck_t::none:
                break;
            }
        }

        in_recheck = false;
        return state.any_hung();
    }

    static void title_changed(wayfire_view view)
    {
        // kite-decor draws the title again (with or without the words).
        wf::view_title_changed_signal ev;
        ev.view = view;
        view->emit(&ev);
    }

    bool is_hung(wayfire_view view)
    {
        return view && veils.count(view->get_id());
    }

    // -------------------------------------------------------------- IPC --

    nlohmann::json view_json(wayfire_view view)
    {
        nlohmann::json v;
        v["id"]     = view->get_id();
        v["pid"]    = pid_of(view);
        v["app-id"] = view->get_app_id();
        v["title"]  = view->get_title();
        return v;
    }

    void send(const std::string& what, wayfire_view view, const std::string& reason = "")
    {
        nlohmann::json ev;
        ev["event"] = "kite-hang";
        ev["state"] = what;
        ev["view"]  = view_json(view);
        if (!reason.empty())
        {
            ev["reason"] = reason;
        }

        for (auto c : watchers)
        {
            c->send_json(ev);
        }
    }

    nlohmann::json state_json()
    {
        auto out = wf::ipc::json_ok();
        out["hung"]  = nlohmann::json::array();
        out["views"] = nlohmann::json::array();
        for (auto& [id, veil] : veils)
        {
            auto view = veil->get_view();
            if (view)
            {
                out["hung"].push_back(id);
                out["views"].push_back(view_json(view->self()));
            }
        }

        return out;
    }

    wf::ipc::method_callback_full on_watch = [this] (nlohmann::json, wf::ipc::client_interface_t *client)
    {
        watchers.insert(client);
        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback on_ping_method = [this] (nlohmann::json data)
    {
        WFJSON_EXPECT_FIELD(data, "id", number_integer);
        auto view = wf::toplevel_cast(wf::ipc::find_view_by_id(data["id"].get<uint32_t>()));
        if (!view)
        {
            return wf::ipc::json_error("no such window");
        }

        const bool close = data.contains("close") && data["close"].is_boolean() && data["close"].get<bool>();
        auto out = wf::ipc::json_ok();
        out["hung"] = is_hung(view);
        if (is_hung(view))
        {
            if (close)
            {
                send("close-asked", view, "close");
            }

            return out;
        }

        const auto ref = client_of(view);
        if (close)
        {
            close_attempt(view, ref);
        } else
        {
            try_ping(view, ref, trigger_t::focus);
        }

        return out;
    };

    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev) { watchers.erase(ev->client); };

    // ------------------------------------------------------ view events --

    wf::signal::connection_t<wf::view_mapped_signal> on_mapped = [this] (wf::view_mapped_signal *ev)
    {
        watch(ev->view);
    };

    wf::signal::connection_t<wf::view_unmapped_signal> on_unmapped = [this] (wf::view_unmapped_signal *ev)
    {
        auto view = ev->view;
        if (!view)
        {
            return;
        }

        const client_t client = cached_client(view);
        unmark(view->get_id(), "gone");
        if (!client)
        {
            return;
        }

        // Its program has no window left: forget it (and its hang).
        for (auto& other : wf::get_core().get_all_views())
        {
            if ((other != view) && other->is_mapped() && (cached_client(other) == client))
            {
                return;
            }
        }

        state.forget(client);
        if (!in_recheck && !state.any_hung())
        {
            recheck.disconnect();
        }
    };

    wf::signal::connection_t<wf::keyboard_focus_changed_signal> on_focus =
        [this] (wf::keyboard_focus_changed_signal *ev)
    {
        auto view = wf::toplevel_cast(wf::node_to_view(ev->new_focus));
        if (view && !is_hung(view))
        {
            try_ping(view, client_of(view), trigger_t::focus);
        }
    };

    wf::signal::connection_t<hang::close_request_signal> on_close_request =
        [this] (hang::close_request_signal *ev)
    {
        auto view = wf::toplevel_cast(ev->view);
        if (!view)
        {
            return;
        }

        if (is_hung(view))
        {
            send("close-asked", view, "close");
        } else
        {
            view->close(); // it has just responded again
        }
    };

    // ------------------------------------------------------------ input --

    // A press on a hung window's own surface (not its title bar, and not with
    // Super or another modifier held, so Super+drag still moves it).
    bool should_swallow_press(wayfire_toplevel_view view, wf::scene::node_t *node)
    {
        return is_hung(view) && is_client_surface(node) && !wf::get_core().seat->get_keyboard_modifiers();
    }

    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_button_event>> on_button =
        [this] (wf::input_event_signal<wlr_pointer_button_event> *ev)
    {
        if (!ev->event || (ev->mode == wf::input_event_processing_mode_t::IGNORE))
        {
            return;
        }

        const uint32_t button = ev->event->button;
        if (ev->event->state != WL_POINTER_BUTTON_STATE_PRESSED)
        {
            if (swallowed_buttons.erase(button))
            {
                ev->mode = wf::input_event_processing_mode_t::IGNORE;
            }

            return;
        }

        // kite-touch's shield holds the pointer after a finger and comes down
        // for this very click (its listener normally runs before this one);
        // the click goes to what lies under it.
        auto focus = wf::get_core().get_cursor_focus();
        wf::scene::node_t *target = focus.get();
        wayfire_view under = wf::get_core().get_cursor_focus_view();
        std::optional<wf::scene::input_node_t> beneath;
        if (touch::shield_up())
        {
            beneath = touch::find_node_under(wf::get_core().get_cursor_position());
            target = nullptr;
            under  = nullptr;
            if (beneath && beneath->node)
            {
                target = beneath->node.get();
                under  = wf::node_to_view(target);
            }
        }

        auto view = wf::toplevel_cast(under);
        if (!view)
        {
            return;
        }

        if (is_hung(view))
        {
            if (!should_swallow_press(view, target))
            {
                return;
            }

            if (swallow_input())
            {
                ev->mode = wf::input_event_processing_mode_t::IGNORE;
                swallowed_buttons.insert(button);
            }

            send("close-asked", view, "click");
            return;
        }

        try_ping(view, client_of(view), trigger_t::click);
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_down_event>> on_touch_down =
        [this] (wf::input_event_signal<wlr_touch_down_event> *ev)
    {
        if (!ev->event || (ev->mode == wf::input_event_processing_mode_t::IGNORE))
        {
            return;
        }

        if (!ev->event->touch)
        {
            return;
        }

        const auto at = touch::point(ev->event->touch, ev->event->x, ev->event->y);

        // With kite-touch's shield standing aside, as Wayfire's touch code
        // will find it, whatever the plug-in order.
        auto hit = touch::find_node_under(at);
        if (!hit || !hit->node)
        {
            return;
        }

        auto view = wf::toplevel_cast(wf::node_to_view(hit->node.get()));
        if (!view)
        {
            return;
        }

        if (is_hung(view))
        {
            if (!should_swallow_press(view, hit->node.get()))
            {
                return;
            }

            if (swallow_input())
            {
                ev->mode = wf::input_event_processing_mode_t::IGNORE;
                swallowed_touches.insert(ev->event->touch_id);
            }

            send("close-asked", view, "click");
            return;
        }

        try_ping(view, client_of(view), trigger_t::click);
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_motion_event>> on_touch_motion =
        [this] (wf::input_event_signal<wlr_touch_motion_event> *ev)
    {
        if (ev->event && swallowed_touches.count(ev->event->touch_id))
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_up_event>> on_touch_up =
        [this] (wf::input_event_signal<wlr_touch_up_event> *ev)
    {
        if (ev->event && swallowed_touches.erase(ev->event->touch_id))
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }
    };

    // Before Wayfire's key bindings: the close binding (Alt+F4) on a hung
    // window asks for the dialog instead of sending a close request.
    wf::signal::connection_t<wf::input_event_signal<wlr_keyboard_key_event>> on_key =
        [this] (wf::input_event_signal<wlr_keyboard_key_event> *ev)
    {
        if (!ev->event || (ev->mode == wf::input_event_processing_mode_t::IGNORE) ||
            (ev->event->state != WL_KEYBOARD_KEY_STATE_PRESSED))
        {
            return;
        }

        if (!close_binding)
        {
            close_binding = wf::get_core().config.get_option<wf::activatorbinding_t>("core/close_top_view");
        }

        auto& binding = close_binding;
        const wf::keybinding_t pressed{wf::get_core().seat->get_keyboard_modifiers(), ev->event->keycode};
        if (!binding || !binding->get_value().has_match(pressed))
        {
            return;
        }

        auto view = wf::toplevel_cast(wf::get_core().seat->get_active_view());
        if (!view)
        {
            return;
        }

        if (is_hung(view))
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
            send("close-asked", view, "close");
            return;
        }

        close_attempt(view, client_of(view));
    };

    // After Wayfire's key bindings, before the window gets the key: keys for
    // a hung window are dropped (with their releases); others may ping.
    wf::signal::connection_t<wf::pre_client_input_event_signal<wlr_keyboard_key_event>> on_client_key =
        [this] (wf::pre_client_input_event_signal<wlr_keyboard_key_event> *ev)
    {
        if (!ev->event)
        {
            return;
        }

        const uint32_t key = ev->event->keycode;
        if (ev->event->state != WL_KEYBOARD_KEY_STATE_PRESSED)
        {
            if (swallowed_keys.erase(key))
            {
                ev->carried_out = true;
            }

            return;
        }

        if (ev->carried_out)
        {
            return;
        }

        auto view = wf::toplevel_cast(wf::node_to_view(ev->focus_node));
        if (!view)
        {
            return;
        }

        if (is_hung(view))
        {
            if (swallow_input())
            {
                ev->carried_out = true;
                swallowed_keys.insert(key);
            }

            return;
        }

        try_ping(view, client_of(view), trigger_t::key);
    };
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_hang_t);
