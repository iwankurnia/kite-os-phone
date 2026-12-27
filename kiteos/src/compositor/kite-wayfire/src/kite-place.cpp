// kite-place: keeps every window's title bar on screen (Wayland's version of
// the X11 desktop's kite-window-guard).
//
//   1. A window that opens taller or wider than the work area (the screen
//      minus the taskbar's exclusive zone) is resized to fit it, never below
//      its minimum size, and centred; if even its minimum size does not fit,
//      its top-left corner goes to the work area's top-left, so the title bar
//      shows.
//   2. For every floating window, client-side or server-side decorated: the
//      top edge is never above the work area, the top 32 px never below it,
//      and at least keep_visible (100) px of its width stays inside it (the
//      work area of the desktop the window is on, not of the one on screen).
//      This is checked when it opens, when its geometry changes (the app resizes
//      itself or asks to move), when it changes output, and when the work
//      area changes.
//   3. While the user drags a window (the move plug-in), it may leave the
//      sides and the bottom; only its title bar may not go above the top.
//   4. Maximised, tiled, full screen and minimised windows are left alone.
//   5. A new window that would open exactly on top of another one (same
//      top-left corner, as `[place] mode = center` does with windows of one
//      size) is moved 24 px down and right, as many times as needed.
//   6. At a scale such as 125 % a floating window is put where its picture
//      starts on a whole screen pixel (kite-pixel-grid.hpp).
//
// Whole pixels (owner, 2026-12-17: "why Cloud Tunnel Manager seems blurry?").
// Wayfire 0.9 draws a window exactly where its logical place says, so at
// 125 % three places out of four in each direction fall between two screen
// pixels and an app that drew its text sharply is shown softly. What must
// fall on a whole pixel is the app's own surface, not the window's edge:
// KiteOS's frame puts it 1 px right and 32 px down, an app with a frame of its
// own has its shadow around it. So a window moves by at most half a step (2 px
// at 125 %), when it opens, at the drop of a drag, after a resize and when it
// moves itself; nothing moves during the drag. An app that insists on its own
// place gets it.
// Its size counts too (a picture that ends between two pixels is squeezed
// onto them): after it opens, after the user resizes it and after the scale
// changes, a window is made up to half a step larger or smaller, once, and
// only when the app really draws at the screen's scale (an X11 app or a GTK 3
// one is scaled by the compositor anyway, and gains nothing). That can only be
// seen once the app has drawn at the new scale, so its surface is listened to
// until then, three seconds at most. Maximised and tiled windows have no frame
// at the screen's edges and are on whole pixels already. On a screen that the
// scale does not divide evenly (1366 x 768 at 125 %, 1920 x 1080 at 175 %)
// nothing is moved: Wayfire 0.9 stretches the whole picture there, and no place
// is sharp.
//
// Desktops: a window belongs to the desktop under its centre, and is kept in
// that desktop's work area. Nothing is corrected while a plug-in that moves
// or shows all the windows of a screen is busy (Task view's scale, the desktop
// slide, expo), nor when a window was moved by exactly a whole number of
// screens (a desktop switch, "Move to"): those moves are the compositor's own
// and a correction in the middle of them would drag windows onto the wrong
// desktop. When such a plug-in ends, every window of that screen is checked
// once. A window found on a desktop that does not exist (any more) is moved,
// whole, onto the nearest one that does, never squeezed against its edge.
//
// Pop-ups too (owner, 2026-12-15: "fix the menus that slide over the
// taskbar"). Wayfire keeps a window's pop-ups (right-click menus, combo box
// lists, submenus) inside the whole screen, so a menu opened low in a window
// ran down over the taskbar. Each new pop-up is fitted again into the work
// area, with the app's own flip/slide/resize rules (xdg_positioner): a menu
// with no room under the pointer opens upwards, as on Windows. It is done
// on the idle after the pop-up is made, before its first configure is sent,
// so it opens in the right place at once. Left alone: a full-screen window's
// pop-ups (it covers the taskbar), and the shell's own (layer-shell) ones,
// which the shell places itself.
//
// Wayfire's place plug-in still does the first centring; this corrects after
// it, on the next idle. No per-frame work: only map, geometry, output, work
// area and plug-in (de)activation signals, and a window's commits for the
// moment after it opens or is resized (rule 6).
//
// Where a dragged window is (owner, 2026-12-12: KiteOS Phone's frosted
// wallpaper must slide with its window). Wayfire's move plug-in does not move
// a window while it is dragged: the shared drag helper (core_drag_t) draws it
// at the pointer through a transformer and moves it only at the drop, so the
// window's geometry, and every window event, stays put until then. Over IPC
// (built with nlohmann-json3-dev):
//
//   kite-place/drag-watch  {}: this connection then receives
//     {"event": "view-drag", "view-id", "output", "x", "y", "width", "height"}
//         at each motion: the window proper (no shadow) as it is drawn,
//         output-local logical pixels
//     {"event": "view-drag-done", "view-id"} at the drop (the window's own
//         geometry event follows)
//
// Battery: nothing unless a client watches; then one small message per
// pointer motion during a drag, and nothing between drags.
#include <wayfire/core.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/per-output-plugin.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/move-drag-interface.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/toplevel.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/unstable/wlr-view-events.hpp>
#include <wayfire/util.hpp>
#include <wayfire/workarea.hpp>
#include <wayfire/workspace-set.hpp>

#ifdef KITE_HAVE_IPC
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <set>
#endif

#include "kite-pixel-grid.hpp"
#include "kite-popup-box.hpp"

#include <algorithm>
#include <chrono>
#include <map>
#include <cmath>
#include <string>
#include <memory>
#include <vector>

namespace kite
{
namespace
{
constexpr int KEEP_TOP = 32; // the title bar's height that must stay above the bottom

// Plug-ins that move every window of a screen, or show them all at once: no
// corrections while one of them is active.
bool is_busy_plugin(const std::string& name)
{
    return (name == "scale") || (name == "vswitch") || (name == "expo") || (name == "vswipe") ||
           (name == "wsets");
}

// Set on a window that was resized to fit when it opened: the next geometry
// change (the app's answer) centres it again.
struct fitting_t : public wf::custom_data_t
{
    wf::dimensions_t before;  // the size it had before the fit
    int fits = 1;             // how many times it was fitted (at most two)
    std::chrono::steady_clock::time_point asked = std::chrono::steady_clock::now();

    // Still waiting for the app's answer (it has 2 s to give one).
    bool waiting(wf::dimensions_t now) const
    {
        return (now.width == before.width) && (now.height == before.height) &&
               (std::chrono::steady_clock::now() - asked < std::chrono::seconds(2));
    }
};

// Where a window wanted to be when rule 6 last moved it: an app that asks for
// the same place again and again gets it.
struct aligned_t : public wf::custom_data_t
{
    wf::point_t wanted{0, 0};
    int times = 0;
    std::chrono::steady_clock::time_point last{};
};

// Set on a window whose size is to be rounded (rule 6) once its app has drawn
// at the screen's scale; gone when that is done or three seconds have passed.
// Every surface of the window is listened to: an app may draw its content in a
// subsurface, which changes without the window's own surface doing so.
struct rounding_t : public wf::custom_data_t
{
    struct watch_t
    {
        wf::wl_listener_wrapper on_commit, on_destroy;
    };
    std::map<wlr_surface*, std::unique_ptr<watch_t>> surfaces;
    std::chrono::steady_clock::time_point asked = std::chrono::steady_clock::now();
};
}

class kite_place_t : public wf::plugin_interface_t, private wf::per_output_tracker_mixin_t<>
{
    wf::option_wrapper_t<int> keep_visible{"kite-place/keep_visible"};
    wf::option_wrapper_t<bool> whole_pixels{"kite-place/whole_pixels"};

    std::vector<std::weak_ptr<wf::view_interface_t>> just_mapped;
    wf::wl_idle_call after_place, after_busy;
    std::vector<wf::output_t*> recheck; // outputs whose busy plug-in just ended
    std::vector<std::weak_ptr<wf::view_interface_t>> to_round; // drawn at the screen's scale now
    wf::wl_idle_call after_draw;
    bool correcting = false;

    // Every xdg surface's new pop-ups are watched (they may be a window, a
    // pop-up or not yet either); new pop-ups wait for the idle in fresh_popups.
    struct xdg_watch_t
    {
        wf::wl_listener_wrapper on_new_popup, on_destroy;
    };
    struct fresh_popup_t
    {
        wlr_xdg_popup *popup;
        wf::wl_listener_wrapper on_commit, on_destroy;
    };
    std::map<wlr_xdg_surface*, std::unique_ptr<xdg_watch_t>> xdg_watches;
    std::vector<std::unique_ptr<fresh_popup_t>> fresh_popups;
    wf::wl_idle_call after_popup;

  public:
    void init() override
    {
        after_place.set_callback([this] () { fit_new_windows(); });
        after_busy.set_callback([this] () { recheck_outputs(); });
        after_popup.set_callback([this] () { fit_new_popups(); });
        after_draw.set_callback([this] () { round_sizes(); });
        init_output_tracking();
        wf::get_core().connect(&on_plugin_activation);
        wf::get_core().connect(&on_new_xdg_surface);
        drag_helper->connect(&on_drag_hang);
        drag_helper->connect(&on_drag_let_go);
#ifdef KITE_HAVE_IPC
        ipc->register_method("kite-place/drag-watch", on_drag_watch);
        ipc->connect(&on_client_gone);
        drag_helper->connect(&on_drag_motion);
        drag_helper->connect(&on_drag_done);
#endif
    }

    void fini() override
    {
        fini_output_tracking();
        on_drag_hang.disconnect();
        on_drag_let_go.disconnect();
        on_plugin_activation.disconnect();
        on_new_xdg_surface.disconnect();
        after_popup.disconnect();
        fresh_popups.clear();
        xdg_watches.clear();
#ifdef KITE_HAVE_IPC
        ipc->unregister_method("kite-place/drag-watch");
        on_client_gone.disconnect();
        on_drag_motion.disconnect();
        on_drag_done.disconnect();
        drag_watchers.clear();
#endif
        after_place.disconnect();
        after_busy.disconnect();
        after_draw.disconnect();
        to_round.clear();
        just_mapped.clear();
        recheck.clear();
        for (auto& view : wf::get_core().get_all_views())
        {
            view->erase_data<fitting_t>();
            view->erase_data<aligned_t>();
            view->erase_data<rounding_t>();
        }
    }

    void handle_new_output(wf::output_t *output) override
    {
        output->connect(&on_mapped);
        output->connect(&on_geometry);
        output->connect(&on_workarea);
        output->connect(&on_set_output);
        output->connect(&on_output_changed);
    }

    void handle_output_removed(wf::output_t *output) override
    {
        recheck.erase(std::remove(recheck.begin(), recheck.end(), output), recheck.end());
    }

  private:
    wf::shared_data::ref_ptr_t<wf::move_drag::core_drag_t> drag_helper;

    // ---- how a window hangs under the pointer when it is pulled off ----
    //
    // Wayfire holds a dragged window by a share of its box, shadow and all. A
    // maximised window has no shadow; restored in the middle of the pull it is
    // smaller and has one, so the same share was a place above its title bar:
    // the window hung up to 48 px too low (2026-12-24). Here the pointer keeps
    // its distance from the window's top, and its share of the width.
    // Everybody who draws or drops the window reads the share from this one
    // place, the drag's transformer.
    struct hang_t
    {
        const void *view = nullptr; // the drag this is about (compared only)
        bool pulled_off  = false;   // it began on a maximised or snapped window
        double from_top = 0, across = 0;
        wf::dimensions_t window{0, 0}, box{0, 0};
    } hang;

    void keep_hanging()
    {
        auto view = drag_helper->view;
        auto tr   = view ? view->get_transformed_node()->get_transformer<wf::move_drag::scale_around_grab_t>() : nullptr;
        if (!tr)
        {
            hang = {};
            return;
        }

        const wf::geometry_t window = view->get_geometry();
        const wf::geometry_t box    = tr->get_children_bounding_box();
        if ((window.width <= 0) || (window.height <= 0) || (box.width <= 0) || (box.height <= 0))
        {
            return;
        }

        const auto& now = view->toplevel()->current();
        if (hang.view != view.get())
        {
            hang.view = view.get();
            hang.pulled_off = now.tiled_edges || now.fullscreen;
            hang.from_top   = box.y + tr->relative_grab.y * box.height - window.y;
            hang.across     = (box.x + tr->relative_grab.x * box.width - window.x) / window.width;
        } else if (hang.pulled_off && !now.tiled_edges && !now.fullscreen &&
                   ((hang.window != wf::dimensions(window)) || (hang.box != wf::dimensions(box))))
        {
            const double from_top = std::clamp(hang.from_top, 0.0, (double)window.height);
            view->get_transformed_node()->begin_transform_update();
            tr->relative_grab = {(window.x + hang.across * window.width - box.x) / box.width,
                (window.y + from_top - box.y) / box.height};
            view->get_transformed_node()->end_transform_update();
        }

        hang.window = wf::dimensions(window);
        hang.box    = wf::dimensions(box);
    }

    wf::signal::connection_t<wf::move_drag::drag_motion_signal> on_drag_hang =
        [this] (wf::move_drag::drag_motion_signal*) { keep_hanging(); };
    wf::signal::connection_t<wf::move_drag::drag_done_signal> on_drag_let_go =
        [this] (wf::move_drag::drag_done_signal*) { hang = {}; };

#ifdef KITE_HAVE_IPC
    // ---- where a dragged window is, for whoever watches ----
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::set<wf::ipc::client_interface_t*> drag_watchers;

    wf::ipc::method_callback_full on_drag_watch =
        [this] (nlohmann::json, wf::ipc::client_interface_t *client)
    {
        if (client)
        {
            drag_watchers.insert(client);
        }

        return wf::ipc::json_ok();
    };

    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev) { drag_watchers.erase(ev->client); };

    void tell_watchers(const nlohmann::json& event)
    {
        for (auto c : drag_watchers)
        {
            c->send_json(event);
        }
    }

    // The window proper as the drag draws it: the transformer's box (global
    // coordinates) shifted by the window's own offset in its surface (the
    // shadow), made local to the output the pointer is on.
    wf::signal::connection_t<wf::move_drag::drag_motion_signal> on_drag_motion =
        [this] (wf::move_drag::drag_motion_signal*)
    {
        auto view = drag_helper->view;
        auto out  = drag_helper->current_output;
        if (drag_watchers.empty() || !view || !out)
        {
            return;
        }

        auto tr = view->get_transformed_node()->get_transformer<wf::move_drag::scale_around_grab_t>();
        if (!tr)
        {
            return;
        }

        const wf::geometry_t drawn = tr->get_bounding_box();
        const wf::geometry_t inner = tr->get_children_bounding_box();
        const wf::geometry_t geo   = view->get_geometry();
        const wf::geometry_t layout = out->get_layout_geometry();
        nlohmann::json event;
        event["event"]   = "view-drag";
        event["view-id"] = view->get_id();
        event["output"]  = out->handle ? std::string(out->handle->name) : std::string();
        event["x"]      = drawn.x + (geo.x - inner.x) - layout.x;
        event["y"]      = drawn.y + (geo.y - inner.y) - layout.y;
        event["width"]  = geo.width;
        event["height"] = geo.height;
        tell_watchers(event);
    };

    wf::signal::connection_t<wf::move_drag::drag_done_signal> on_drag_done =
        [this] (wf::move_drag::drag_done_signal *ev)
    {
        if (drag_watchers.empty())
        {
            return;
        }

        for (auto& v : ev->all_views)
        {
            if (v.view)
            {
                nlohmann::json event;
                event["event"]   = "view-drag-done";
                event["view-id"] = v.view->get_id();
                tell_watchers(event);
            }
        }
    };
#endif

    static bool floating(wayfire_toplevel_view view)
    {
        return view && view->is_mapped() && view->get_output() && !view->minimized &&
               !view->pending_fullscreen() && !view->pending_tiled_edges() &&
               (view->role == wf::VIEW_ROLE_TOPLEVEL);
    }

    wf::signal::connection_t<wf::view_mapped_signal> on_mapped = [this] (wf::view_mapped_signal *ev)
    {
        if (wf::toplevel_cast(ev->view))
        {
            just_mapped.push_back(ev->view->weak_from_this());
            after_place.run_once();
        }
    };

    wf::signal::connection_t<wf::view_geometry_changed_signal> on_geometry =
        [this] (wf::view_geometry_changed_signal *ev)
    {
        auto view = wf::toplevel_cast(ev->view);
        if (view && (view == drag_helper->view))
        {
            keep_hanging(); // it may be let go of before it moves again
        }

        if (view && view->get_output() && moved_by_screens(view, ev->old_geometry))
        {
            return; // a desktop switch or "Move to": the compositor's own move
        }

        guard(view);
    };

    // A busy plug-in ended: check that screen's windows once, on the next idle
    // (after the plug-in has put everything back).
    wf::signal::connection_t<wf::output_plugin_activated_changed_signal> on_plugin_activation =
        [this] (wf::output_plugin_activated_changed_signal *ev)
    {
        if (ev->activated || !ev->output)
        {
            return;
        }

        // The end of a drag or a resize too: the window is put on whole pixels
        // (rule 6) when the user has let go of it, not under the pointer.
        if (ev->plugin_name == "resize")
        {
            want_round(wf::toplevel_cast(wf::get_core().seat->get_active_view()));
        }

        if (is_busy_plugin(ev->plugin_name) || (ev->plugin_name == "move") || (ev->plugin_name == "resize"))
        {
            check_soon(ev->output);
        }
    };

    // Another scale: other places are whole pixels.
    wf::signal::connection_t<wf::output_configuration_changed_signal> on_output_changed =
        [this] (wf::output_configuration_changed_signal *ev)
    {
        if (!(ev->changed_fields & wf::OUTPUT_SCALE_CHANGE) || !ev->output || !ev->output->wset())
        {
            return;
        }

        for (auto& view : ev->output->wset()->get_views(wf::WSET_MAPPED_ONLY))
        {
            want_round(view);
        }

        check_soon(ev->output);
    };

    void check_soon(wf::output_t *output)
    {
        if (std::find(recheck.begin(), recheck.end(), output) == recheck.end())
        {
            recheck.push_back(output);
        }

        after_busy.run_once();
    }

    // ---- rule 6: whole screen pixels ----
    int step_of(wf::output_t *output) const
    {
        if (!whole_pixels || !output || !output->handle)
        {
            return 1;
        }

        int width = 0, height = 0;
        wlr_output_transformed_resolution(output->handle, &width, &height);
        const auto screen  = output->get_screen_size();
        const double scale = output->handle->scale;
        // Both or neither: a picture that is soft in one direction is soft.
        return (pixel_step(scale, width, screen.width) > 1) ? pixel_step(scale, height, screen.height) : 1;
    }

    // Where the app's surface starts in its window: the frame KiteOS draws
    // around it, or minus the shadow the app draws around itself.
    static wf::point_t picture_offset(wayfire_toplevel_view view)
    {
        const auto origin = view->get_surface_root_node()->to_global({0, 0});
        const auto g = view->get_geometry();
        return {(int)std::lround(origin.x) - g.x, (int)std::lround(origin.y) - g.y};
    }

    // The place nearest to AT on whole pixels. WA is the work area of the
    // window's desktop, whose corner is DESKTOP.
    wf::point_t on_whole_pixels(wayfire_toplevel_view view, wf::point_t at, wf::point_t desktop,
        const wf::geometry_t& wa)
    {
        const int step = step_of(view->get_output());
        if (step <= 1)
        {
            return at;
        }

        const auto offset = picture_offset(view);
        const wf::point_t place{
            desktop.x + pixel_place(at.x - desktop.x, offset.x, step),
            desktop.y + pixel_place(at.y - desktop.y, offset.y, step, wa.y - desktop.y)};
        if (place == at)
        {
            return at;
        }

        using namespace std::chrono;
        auto last = view->get_data_safe<aligned_t>();
        const auto now = steady_clock::now();
        last->times  = ((last->wanted == at) && (now - last->last < seconds(1))) ? last->times + 1 : 1;
        last->wanted = at;
        last->last   = now;
        return (last->times > 3) ? at : place;
    }

    // One of the window's surfaces is drawn at SCALE (not smaller or larger and
    // then scaled by the compositor).
    static bool drawn_at(wlr_surface *surface, double scale)
    {
        struct look_t
        {
            double scale;
            bool found;
        } look{scale, false};
        wlr_surface_for_each_surface(surface, [] (wlr_surface *s, int, int, void *data)
        {
            auto look = static_cast<look_t*>(data);
            // The part of its buffer that it shows: a browser's is larger.
            const auto& now = s->current;
            const double w  = now.viewport.has_src ? now.viewport.src.width : now.buffer_width;
            const double h  = now.viewport.has_src ? now.viewport.src.height : now.buffer_height;
            look->found |= (now.width >= 32) && (now.height >= 32) &&
                (std::abs(w - now.width * look->scale) <= 1) && (std::abs(h - now.height * look->scale) <= 1);
        }, &look);
        return look.found;
    }

    void want_round(wayfire_toplevel_view view)
    {
        if (!floating(view) || !view->get_wlr_surface() || (step_of(view->get_output()) <= 1))
        {
            return;
        }

        view->store_data(std::make_unique<rounding_t>());
        round_soon(view->weak_from_this());
    }

    // Listens to the surfaces of VIEW that are not listened to yet.
    void watch_surfaces(wayfire_toplevel_view view, rounding_t *data)
    {
        std::vector<wlr_surface*> all;
        wlr_surface_for_each_surface(view->get_wlr_surface(), [] (wlr_surface *s, int, int, void *list)
        {
            static_cast<std::vector<wlr_surface*>*>(list)->push_back(s);
        }, &all);
        auto weak = view->weak_from_this();
        for (auto surface : all)
        {
            if (data->surfaces.count(surface))
            {
                continue;
            }

            auto watch = std::make_unique<rounding_t::watch_t>();
            watch->on_commit.set_callback([this, weak] (void*) { round_soon(weak); });
            watch->on_commit.connect(&surface->events.commit);
            watch->on_destroy.set_callback([data, surface] (void*) { data->surfaces.erase(surface); });
            watch->on_destroy.connect(&surface->events.destroy);
            data->surfaces[surface] = std::move(watch);
        }
    }

    void round_soon(std::weak_ptr<wf::view_interface_t> view)
    {
        to_round.push_back(view);
        after_draw.run_once();
    }

    void round_sizes()
    {
        auto list = std::move(to_round);
        to_round.clear();
        for (auto& weak : list)
        {
            auto view = wf::toplevel_cast(weak.lock().get());
            auto data = view ? view->get_data<rounding_t>() : nullptr;
            if (!data)
            {
                continue;
            }

            if (!floating(view) || !view->get_wlr_surface() || round_size(view) ||
                (std::chrono::steady_clock::now() - data->asked > std::chrono::seconds(3)))
            {
                view->erase_data<rounding_t>();
            } else
            {
                watch_surfaces(view, data.get());
            }
        }
    }

    // False while it is too early to tell.
    bool round_size(wayfire_toplevel_view view)
    {
        auto output = view->get_output();
        auto surface = view->get_wlr_surface();
        const auto g = view->get_geometry();
        const int step = step_of(output);
        if (step <= 1)
        {
            return true;
        }

        if (output->is_plugin_active("resize") || busy(output) || view->get_data<fitting_t>() ||
            (wf::dimensions(view->get_pending_geometry()) != wf::dimensions(g)) ||
            !drawn_at(surface, output->handle->scale))
        {
            return false;
        }

        const auto& margins = view->toplevel()->pending().margins;
        const int frame_w = margins.left + margins.right, frame_h = margins.top + margins.bottom;
        const auto min = view->toplevel()->get_min_size(), max = view->toplevel()->get_max_size();
        const auto wa  = output->workarea->get_workarea();
        auto most = [] (int max, int frame, int room, int now)
        {
            const int fits = std::max(room, now);
            return (max > 0) ? std::min(max + frame, fits) : fits;
        };
        const int w = pixel_grow(surface->current.width, g.width, step, std::max(1, min.width) + frame_w,
            most(max.width, frame_w, wa.width, g.width));
        const int h = pixel_grow(surface->current.height, g.height, step, std::max(1, min.height) + frame_h,
            most(max.height, frame_h, wa.height, g.height));
        if (w || h)
        {
            auto to = view->get_pending_geometry();
            to.width  += w;
            to.height += h;
            view->set_geometry(to);
        }

        return true;
    }

    void recheck_outputs()
    {
        auto list = std::move(recheck);
        recheck.clear();
        // A screen that went during a desktop's slide: Wayfire ends its plug-ins after
        // handle_output_removed(), which puts it on the list again, and then it is freed.
        const auto there = wf::get_core().output_layout->get_outputs();
        for (auto output : list)
        {
            if (std::find(there.begin(), there.end(), output) == there.end())
            {
                continue;
            }

            if (output->wset())
            {
                for (auto& view : output->wset()->get_views(wf::WSET_MAPPED_ONLY))
                {
                    guard(view);
                }
            }
        }
    }

    static bool busy(wf::output_t *output)
    {
        for (auto name : {"scale", "vswitch", "expo", "vswipe", "wsets"})
        {
            if (output->is_plugin_active(name))
            {
                return true;
            }
        }

        return false;
    }

    // The window kept its size and moved by a whole number of screens onto a
    // desktop that exists.
    static bool moved_by_screens(wayfire_toplevel_view view, const wf::geometry_t& old)
    {
        const auto g = view->get_geometry();
        const auto screen = view->get_output()->get_screen_size();
        const int dx = g.x - old.x, dy = g.y - old.y;
        if ((g.width != old.width) || (g.height != old.height) || ((dx == 0) && (dy == 0)) ||
            (screen.width <= 0) || (screen.height <= 0) || (dx % screen.width) || (dy % screen.height))
        {
            return false;
        }

        auto wset = view->get_output()->wset();
        return wset && wset->is_workspace_valid(cell_of(view, g));
    }

    // The desktop (workspace) under the centre of G, which may not exist.
    static wf::point_t cell_of(wayfire_toplevel_view view, const wf::geometry_t& g)
    {
        auto output = view->get_output();
        const auto screen = output->get_screen_size();
        const auto here   = output->wset()->get_current_workspace();
        return {here.x + (int)std::floor((g.x + g.width / 2.0) / std::max(1, screen.width)),
            here.y + (int)std::floor((g.y + g.height / 2.0) / std::max(1, screen.height))};
    }

    wf::signal::connection_t<wf::view_set_output_signal> on_set_output =
        [this] (wf::view_set_output_signal *ev)
    {
        guard(wf::toplevel_cast(ev->view));
    };

    wf::signal::connection_t<wf::workarea_changed_signal> on_workarea =
        [this] (wf::workarea_changed_signal *ev)
    {
        for (auto& view : ev->output->wset()->get_views(wf::WSET_MAPPED_ONLY))
        {
            guard(view);
        }
    };

    // Rule 1, after the place plug-in has put the new windows somewhere.
    void fit_new_windows()
    {
        auto list = std::move(just_mapped);
        just_mapped.clear();
        for (auto& weak : list)
        {
            auto view = wf::toplevel_cast(weak.lock().get());
            if (!floating(view))
            {
                continue;
            }

            const auto wa = view->get_output()->workarea->get_workarea();
            const auto g  = view->get_pending_geometry();
            want_round(view);
            if ((g.width <= wa.width) && (g.height <= wa.height))
            {
                cascade(view, wa);
                guard(view);
                continue;
            }

            // The smallest the app accepts, with the frame around it.
            const auto& margins = view->toplevel()->pending().margins;
            const auto min = view->toplevel()->get_min_size();
            const int min_w = std::max(1, min.width) + margins.left + margins.right;
            const int min_h = std::max(1, min.height) + margins.top + margins.bottom;

            wf::geometry_t fit;
            fit.width  = std::max(std::min(g.width, wa.width), min_w);
            fit.height = std::max(std::min(g.height, wa.height), min_h);
            fit.x = place_axis(wa.x, wa.width, fit.width);
            fit.y = place_axis(wa.y, wa.height, fit.height);
            auto data = std::make_unique<fitting_t>();
            data->before = wf::dimensions(view->get_geometry());
            view->store_data(std::move(data));
            correcting = true;
            view->set_geometry(fit);
            correcting = false;
        }
    }

    // Rule 5: a new window is not put exactly over another one.
    void cascade(wayfire_toplevel_view view, const wf::geometry_t& wa)
    {
        constexpr int STEP = 24;
        auto output = view->get_output();
        auto g = view->get_pending_geometry();
        const auto ws = output->wset()->get_current_workspace();
        auto others = output->wset()->get_views(wf::WSET_MAPPED_ONLY | wf::WSET_EXCLUDE_MINIMIZED, ws);
        // The other one has been put on whole pixels (rule 6), this one not yet.
        const int near = step_of(output) - 1;
        auto taken = [&] (int x, int y)
        {
            for (auto& o : others)
            {
                if ((o != view) && floating(o) && (std::abs(o->get_pending_geometry().x - x) <= near) &&
                    (std::abs(o->get_pending_geometry().y - y) <= near))
                {
                    return true;
                }
            }

            return false;
        };
        int x = g.x, y = g.y, restarts = 0;
        for (int i = 0; i < 64 && taken(x, y); i++)
        {
            x += STEP;
            y += STEP;
            if ((x + g.width > wa.x + wa.width) || (y + g.height > wa.y + wa.height))
            {
                // Out of room: a new diagonal from the top of the work area,
                // a step further right each time (as Windows does).
                if ((++restarts > 8) || (wa.x + restarts * STEP + g.width > wa.x + wa.width))
                {
                    x = g.x;
                    y = g.y;
                    break; // no free place: leave it where place put it
                }

                x = wa.x + restarts * STEP;
                y = wa.y;
            }
        }

        if ((x != g.x) || (y != g.y))
        {
            correcting = true;
            view->move(x, y);
            correcting = false;
        }
    }

    // Centred when it fits, else from the start of the work area.
    static int place_axis(int start, int room, int size)
    {
        return (size <= room) ? start + (room - size) / 2 : start;
    }

    // Rules 2 and 3.
    void guard(wayfire_toplevel_view view)
    {
        if (correcting || !floating(view))
        {
            return;
        }

        auto output = view->get_output();
        if (output->is_plugin_active("resize"))
        {
            return; // the user is resizing it; checked again on the next change
        }

        if (busy(output) || !output->wset())
        {
            return; // checked when that plug-in ends (on_plugin_activation)
        }

        const bool dragging = output->is_plugin_active("move");
        // Where it is going, not where it was: a move asked for by someone
        // else and not applied yet must not be undone.
        auto g = view->get_pending_geometry();
        auto wset = output->wset();
        const auto screen = output->get_screen_size();
        const auto here   = wset->get_current_workspace();

        // The desktop under its centre; one that does not exist (a desktop
        // that was closed, a window pushed past the last one) is replaced by
        // the nearest that does, and the window goes there whole. Up and down
        // only when nothing of it is left there: a tall window let go low has
        // its centre under the edge (carried up to a screen above, say) and
        // stays where it was let go; the limits below keep its title bar.
        auto mine = cell_of(view, g);
        if (!wset->is_workspace_valid(mine))
        {
            const auto grid = wset->get_workspace_grid_size();
            wf::point_t valid{std::clamp(mine.x, 0, std::max(0, grid.width - 1)),
                std::clamp(mine.y, 0, std::max(0, grid.height - 1))};
            g.x += (valid.x - mine.x) * screen.width;
            const int top = (valid.y - here.y) * screen.height;
            if ((g.y >= top + screen.height) || (g.y + g.height <= top))
            {
                g.y += (valid.y - mine.y) * screen.height;
            }

            mine = valid;
        }

        // That desktop's work area: coordinates are relative to the desktop on
        // screen, so a window on another desktop is kept inside its own, never
        // pulled onto this one.
        auto wa = output->workarea->get_workarea();
        wa.x += (mine.x - here.x) * screen.width;
        wa.y += (mine.y - here.y) * screen.height;

        int x = g.x, y = g.y;

        // The size the app has really taken (committed), for its answer.
        const auto size = wf::dimensions(view->get_geometry());
        if (auto fit = view->get_data<fitting_t>(); fit && !dragging && !fit->waiting(size))
        {
            // The app has answered the fit (or never will).
            const bool answered = (size.width != fit->before.width) || (size.height != fit->before.height);
            const int fits = fit->fits;
            view->erase_data<fitting_t>();
            if (answered && ((size.width > wa.width) || (size.height > wa.height)) && (fits < 2))
            {
                // Its answer is still larger than the work area (it ignored
                // the first fit, or chose a bigger size): fit it once more.
                refit(view, {g.x, g.y, size.width, size.height}, wa, fits + 1);
                return;
            }

            if (answered)
            {
                // Centre what it chose.
                x = place_axis(wa.x, wa.width, g.width);
                y = place_axis(wa.y, wa.height, g.height);
            }
        }

        // Never above the top.
        y = std::max(y, wa.y);
        if (!dragging)
        {
            // The title bar stays above the bottom, and some of the width
            // stays inside on the left and the right.
            y = std::min(y, std::max(wa.y, wa.y + wa.height - KEEP_TOP));
            const int keep = std::min(std::max(1, (int)keep_visible), g.width);
            x = std::max(x, wa.x + keep - g.width);
            x = std::min(x, wa.x + wa.width - keep);

            const wf::point_t desktop{(mine.x - here.x) * screen.width, (mine.y - here.y) * screen.height};
            const auto place = on_whole_pixels(view, {x, y}, desktop, wa);
            x = place.x;
            y = place.y;
        }

        const auto now = view->get_pending_geometry();
        if ((x != now.x) || (y != now.y))
        {
            correcting = true;
            view->move(x, y);
            correcting = false;
        }
    }

    // ---- pop-ups: inside the work area, not only the screen ----
    // Debian's Wayfire (wlroots 0.18 port) sends this for each new window,
    // just before it makes the window's view, so the new-popup listener here
    // comes before Wayfire's own; a pop-up's own surface (for its submenus) is
    // watched from its parent's new-popup, again before Wayfire's view for it
    // listens. So the idle added here, once a pop-up has made its first commit,
    // runs after Wayfire's unconstrain and before the configure idle that
    // unconstrain asked for.
    wf::signal::connection_t<wf::new_xdg_surface_signal> on_new_xdg_surface =
        [this] (wf::new_xdg_surface_signal *ev)
    {
        watch_xdg(ev->surface);
    };

    void watch_xdg(wlr_xdg_surface *surface)
    {
        if (!surface || xdg_watches.count(surface))
        {
            return;
        }

        auto watch = std::make_unique<xdg_watch_t>();
        watch->on_new_popup.set_callback([this] (void *data)
        {
            auto popup = static_cast<wlr_xdg_popup*>(data);
            watch_xdg(popup->base);
            auto fresh = std::make_unique<fresh_popup_t>();
            fresh->popup = popup;
            fresh_popup_t *raw = fresh.get();
            fresh->on_destroy.set_callback([this, raw] (void*) { drop_popup(raw); });
            fresh->on_destroy.connect(&popup->events.destroy);
            fresh->on_commit.set_callback([this] (void*) { after_popup.run_once(); });
            fresh->on_commit.connect(&popup->base->surface->events.commit);
            fresh_popups.push_back(std::move(fresh));
        });
        watch->on_new_popup.connect(&surface->events.new_popup);
        watch->on_destroy.set_callback([this, surface] (void*)
        {
            xdg_watches.erase(surface);
        });
        watch->on_destroy.connect(&surface->events.destroy);
        xdg_watches[surface] = std::move(watch);
    }

    // GONE's own listener calls this: what it holds is not touched again once it is freed. (As one remove_if it was freed in the
    // middle, when another pop-up waited behind it, and the rest of the search read it: the session could end.)
    void drop_popup(fresh_popup_t *gone)
    {
        auto it = std::find_if(fresh_popups.begin(), fresh_popups.end(), [gone] (const auto& f) { return f.get() == gone; });
        if (it != fresh_popups.end())
        {
            auto last = std::move(*it);
            fresh_popups.erase(it);
        }
    }

    void fit_new_popups()
    {
        for (auto& fresh : fresh_popups)
        {
            if (fresh->popup->base->initialized)
            {
                fit_popup(fresh->popup);
                fresh->popup = nullptr;
            }
        }

        fresh_popups.erase(std::remove_if(fresh_popups.begin(), fresh_popups.end(),
            [] (const auto& f) { return !f->popup; }), fresh_popups.end());
    }

    void fit_popup(wlr_xdg_popup *popup)
    {
        if (!popup || !popup->base || !popup->base->surface || popup->base->surface->mapped)
        {
            return;     // already on screen (made before this plug-in): leave it
        }

        // The window it belongs to: up through the pop-ups to an xdg toplevel
        // (a layer-shell parent, the shell's own menus, stops here).
        wlr_surface *parent = popup->parent;
        wlr_xdg_surface *xdg;
        while (parent && (xdg = wlr_xdg_surface_try_from_wlr_surface(parent)) &&
               (xdg->role == WLR_XDG_SURFACE_ROLE_POPUP) && xdg->popup)
        {
            parent = xdg->popup->parent;
        }

        if (!parent || !(xdg = wlr_xdg_surface_try_from_wlr_surface(parent)) ||
            (xdg->role != WLR_XDG_SURFACE_ROLE_TOPLEVEL))
        {
            return;
        }

        auto window = wf::toplevel_cast(wf::wl_surface_to_wayfire_view(parent->resource));
        auto output = window ? window->get_output() : nullptr;
        if (!output)
        {
            return;
        }

        // Where the window's surface starts, output-local: as Wayfire's own
        // unconstrain (xdg-shell.cpp) measures it.
        const auto origin = window->get_surface_root_node()->to_global({0, 0});
        const auto wa     = output->workarea->get_workarea();
        const auto screen = output->get_relative_geometry();
        kite::popup_rect_t box;
        if (!kite::popup_box({wa.x, wa.y, wa.width, wa.height}, {screen.x, screen.y, screen.width, screen.height},
            (int)std::floor(origin.x), (int)std::floor(origin.y), window->pending_fullscreen(), &box))
        {
            return;
        }

        wlr_box constraint{box.x, box.y, box.width, box.height};
        wlr_xdg_popup_unconstrain_from_box(popup, &constraint);
    }

    // Resizes VIEW (geometry G) to fit the work area WA again.
    void refit(wayfire_toplevel_view view, const wf::geometry_t& g, const wf::geometry_t& wa, int fits)
    {
        const auto& margins = view->toplevel()->pending().margins;
        const auto min = view->toplevel()->get_min_size();
        const int min_w = std::max(1, min.width) + margins.left + margins.right;
        const int min_h = std::max(1, min.height) + margins.top + margins.bottom;
        wf::geometry_t fit;
        fit.width  = std::max(std::min(g.width, wa.width), min_w);
        fit.height = std::max(std::min(g.height, wa.height), min_h);
        fit.x = place_axis(wa.x, wa.width, fit.width);
        fit.y = place_axis(wa.y, wa.height, fit.height);
        auto data = std::make_unique<fitting_t>();
        data->before = wf::dimensions(g);
        data->fits   = fits;
        view->store_data(std::move(data));
        correcting = true;
        view->set_geometry(fit);
        correcting = false;
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_place_t);
