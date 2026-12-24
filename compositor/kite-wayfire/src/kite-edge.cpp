// kite-edge: one-finger swipes in from the edges of the touch screen (owner,
// 2026-12-07), as in Windows 11:
//
//   up from the BOTTOM edge     Task view
//   left from the RIGHT edge    notifications and the calendar, sliding in
//                               from the right and following the finger
//   right from the LEFT edge    Back in the app in front: one XF86Back key
//                               press when the finger lifts far enough in
//                               (see "Back" below)
//   down from the TOP edge      the tablet layout's status bar over a
//                               full-screen app (owner, 2026-12-13, as an
//                               Android tablet; see "Top edge" below)
//
// The rules (strip, travel, angle, time) are in kite-edge-swipe.hpp, checked
// by tests/edge-swipe.cpp. Until a swipe is recognised the touch is the app's
// as always, so taps and short moves near an edge keep working. Once it is,
// the app's touch is cancelled (kite-touch-cancel.hpp, as kite-touchpad's
// long press does) and the finger's further motion is IGNOREd; Wayfire still
// gets the lift, so its own finger state and focus stay consistent.
// (Wayfire's own `edge-swipe` activators only fire for three fingers in this
// build, hence a plug-in.)
//
// The shell is told over IPC: a client that calls kite-edge/watch (the
// shell's kiteshell/gestures.py) receives
//   {"event": "edge-swipe", "edge": "bottom"|"right"|"left"|"top",
//    "phase": "begin"|"move"|"end"|"cancel", "distance": px, "speed": px/ms,
//    "x": px, "y": px}
// "begin" when it is recognised, "move" for each movement after that (the
// right, left and top edges: the shell slides the card, the Back indicator
// or the status bar with the finger), "end" when the finger lifts (the shell
// then opens or closes the card by how far and how fast it went), "cancel"
// when a second finger came. X and Y are the finger's layout position. Left-edge events
// add "armed": the finger is past the commit line, "threshold": that line
// (px in from where it went down), and on "end" "commit": Back was sent.
// With nobody watching, the bottom and right edges run
// `kite-shell-action task-view` and `kite-shell-action calendar` once
// recognised; the left edge needs no shell; the top edge is off.
//
// Top edge (owner, 2026-12-13): in the tablet layout a status bar runs along
// the top of the screen and a full-screen app covers it; a swipe down from
// the top edge brings it over the app, as on an Android tablet. The top edge
// was left alone because of title bars, so a touch in the top strip is
// watched only when BOTH hold at its touch-down:
//   1. a client switched the top edge on with the IPC method kite-edge/top,
//      {"on": true} (reply {"result": "ok", "top": true}; {"on": false}
//      switches it off), and somebody watches kite-edge/watch. It goes off
//      by itself when the last watcher disconnects, so a shell that restarts
//      or stops never leaves it on;
//   2. the topmost window on that output's current workspace (mapped, not
//      minimised) is full screen: it has no title bar to keep safe.
// Otherwise the touch is the app's, as before. Its rules are the bottom
// edge's, downwards; its events are the right edge's ("move" while it
// follows the finger, speed positive downwards), and with nobody watching it
// does nothing (no fallback command). Focus holding and the app's touch
// cancel are as for the other edges.
//
// Back (owner, 2026-12-07, as Android's back gesture): while the finger
// swipes in from the left edge the shell shows a floating Back indicator
// that follows it (kiteshell/backbubble.py). Back is decided here, once, on
// the lift: only when the finger is still past the commit line
// (edge_swipe_t::commits(), 12 mm); moved back towards the edge first, or
// cancelled by a second finger, nothing is sent. So Back works without the
// shell too (there is then no indicator). The app never sees the touch from
// recognition on, whichever way it ends.
//
// The key goes to "the app in front" (owner, 2026-12-07): the window that
// had the keyboard on that output when the finger went down, or, when none
// had (the desktop had it), the topmost window on the current workspace
// (choose_back_target() in kite-edge-swipe.hpp). It is recorded here before
// Wayfire handles the touch-down, because the 3 mm strip usually lies over
// the desktop (a layer-shell surface that takes the keyboard when touched)
// or the wallpaper, not over a window that is not maximised: the touch-down
// itself moves the keyboard to the desktop, and a key sent to whatever has
// it then went to the desktop. So once the swipe is recognised, the app
// gets its keyboard back if the touch-down took it (the window manager's
// focus_raise_view, as a focus request does: activation and keyboard enter
// stay consistent), and on a committed lift the key goes through the seat
// (wlr_seat_keyboard_notify_key, KEY_BACK = 158, XF86Back in every evdev
// keymap) only when that app (or a dialog of it) has the keyboard: never to
// the desktop. Whichever way the swipe ends (Back, pulled back below the
// line, a second finger) the keyboard is left with the app that had it, and
// the desktop never keeps it (back_end() in kite-edge-swipe.hpp). The
// desktop's own touch is cancelled at recognition, before any lift, so it
// selects nothing either.
// Focus (owner, 2026-12-07: "the front app lost focus for a moment" on a
// swipe with a maximised window behind it): Wayfire focuses and raises what a
// finger lands on at the very touch-down (wm.cpp, wayfire_focus's tap
// gesture), so the window or desktop under the strip came forward until the
// swipe was recognised. A touch-down in a strip that would move the keyboard
// to something else now holds that back: this plug-in is activated on the
// output for the length of Wayfire's handling of the down
// (CAPABILITY_MANAGE_DESKTOP, the capability wayfire_focus asks for, so its
// check_focus_surface does nothing) and deactivated in the post-event signal.
// The touch itself still goes to the app or desktop under the finger. If it
// turns out not to be a swipe (the finger lifts, goes too slowly, along the
// edge or outwards, or a second finger comes) what it landed on is focused
// then, as Wayfire would have done; a recognised swipe leaves the keyboard
// where it is (hold_focus() and held_focus_after_*() in kite-edge-swipe.hpp).
// A title bar or border under the strip is not held: a move or resize starts
// at the down and needs that capability itself.
// Brave/Chromium, Firefox and GNOME apps go back on it; KiteOS's own apps
// with a Back button answer it too (Gdk.KEY_Back). A pointer button 8 is not
// sent as well, or apps that know both would go back twice.
//
// The bottom edge's swipe goes on after "begin": every movement and the lift are
// told to Task view inside the compositor (kite-overview-mark.hpp), which
// opens under the finger once the shell has said that it should.
//
// Not watched: Touchpad mode (kite-touchpad turns the screen into a
// touchpad), Task view (its own touch rules are
// kite-overview's), the lock screen (a touch on the LOCK layer) and any
// touch another plug-in has taken (IGNOREd before this one sees it).
//
// Battery: no timer, no polling, nothing drawn. Per touch-down a few
// comparisons (and, in a strip, one scene lookup for the lock screen; in the
// left strip one look at the active view, and only when no window has the
// keyboard one list of the workspace's windows; in the top strip, and only
// while the top edge is on, one list of the workspace's windows for the
// full-screen check); per
// motion of a watched finger a few more; one small IPC message per motion
// only while a right-, left- or top-edge swipe follows the finger. Nothing at all on a
// computer without a touch screen.
#include <memory>
#include <set>
#include <string>
#include <vector>

#include <linux/input-event-codes.h>

#include <wayfire/config/config-manager.hpp>
#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-helpers.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/unstable/wlr-surface-node.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view-helpers.hpp>
#include <wayfire/view.hpp>
#include <wayfire/window-manager.hpp>
#include <wayfire/workspace-set.hpp>

#include "kite-edge-swipe.hpp"
#include "kite-overview-mark.hpp"
#include "kite-touch-cancel.hpp"
#include "kite-touch-mark.hpp"

namespace kite
{
class edge_plugin_t : public wf::plugin_interface_t
{
    edge_swipe_t swipe;
    bool watching = false;  // the touch in progress started in a strip
    // Back's app: the app in front when the finger went down in the left
    // strip (weak: it may close during the swipe), and whether it had the
    // keyboard then (rather than being the topmost window).
    std::weak_ptr<wf::toplevel_view_interface_t> back_target;
    bool back_target_was_active = false;
    std::set<wf::ipc::client_interface_t*> watchers;
    // The top edge is wanted (kite-edge/top): switched off again when the
    // last watcher goes. A touch there also needs a full-screen window.
    bool top_wanted = false;
    // Wayfire's tap-to-focus held back at a touch-down in a strip (see
    // "Focus" above): active on HOLD_OUTPUT only while Wayfire handles that
    // down; what the finger landed on waits in HELD_VIEW until the touch is
    // known to be a tap or a swipe.
    wf::plugin_activation_data_t focus_hold = {
        .name = "kite-edge",
        .capabilities = wf::CAPABILITY_MANAGE_DESKTOP,
    };
    wf::output_t *hold_output = nullptr;
    std::weak_ptr<wf::view_interface_t> held_view;
    int held_id = -1;
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;

  public:
    void init() override
    {
        auto& core = wf::get_core();
        core.connect(&on_down);
        core.connect(&on_down_done);
        core.connect(&on_motion);
        core.connect(&on_up);
        ipc->register_method("kite-edge/watch", on_watch);
        ipc->register_method("kite-edge/top", on_top);
        ipc->connect(&on_client_gone);
    }

    void fini() override
    {
        on_down.disconnect();
        on_down_done.disconnect();
        on_motion.disconnect();
        on_up.disconnect();
        on_client_gone.disconnect();
        if (swipe.active())
        {
            tell("cancel"); // unloaded mid-swipe: the shell puts its part away
        }

        ipc->unregister_method("kite-edge/watch");
        ipc->unregister_method("kite-edge/top");
        watchers.clear();
        top_wanted = false;
        swipe.reset();
        watching = false;
        back_target.reset();
        release_hold();
        held_view.reset();
        held_id = -1;
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    wf::ipc::method_callback_full on_watch = [this] (nlohmann::json, wf::ipc::client_interface_t *client)
    {
        if (client)
        {
            watchers.insert(client);
        }

        return wf::ipc::json_ok();
    };

    /** kite-edge/top {"on": bool}: the top edge wanted or not. */
    wf::ipc::method_callback on_top = [this] (nlohmann::json data)
    {
        if (!data.contains("on") || !data["on"].is_boolean())
        {
            return wf::ipc::json_error("kite-edge/top needs \"on\": true or false");
        }

        top_wanted = data["on"].get<bool>();
        auto reply = wf::ipc::json_ok();
        reply["top"] = top_wanted;
        return reply;
    };

    // Only a watcher's going counts (a short-lived client that called
    // kite-edge/top is not one): the last one switches the top edge off.
    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev)
    {
        if (watchers.erase(ev->client) && watchers.empty())
        {
            top_wanted = false;
        }
    };

    static bool touchpad_mode()
    {
        auto mode = wf::get_core().config.get_option<std::string>("kite-touchpad/mode");
        return mode && (mode->get_value() == "touchpad");
    }

    /** What lies under P is the lock screen. */
    static bool on_lock_screen(wf::pointf_t p)
    {
        auto& core = wf::get_core();
        auto hit   = kite::touch::find_node_under(p);
        if (!hit || !hit->node)
        {
            return false;
        }

        auto lock = core.scene()->layers[(int)wf::scene::layer::LOCK].get();
        for (wf::scene::node_t *n = hit->node.get(); n; n = n->parent())
        {
            if (n == lock)
            {
                return true;
            }
        }

        return false;
    }

    /** The output the finger at P is on, its box in the layout and its pixels
     *  per millimetre. Returns that output. */
    wf::output_t *set_area(wf::pointf_t p)
    {
        auto *out = wf::get_core().output_layout->get_output_at(p.x, p.y);
        if (!out)
        {
            swipe.set_area(0, 0, 0, 0, 4.0);
            return nullptr;
        }

        const auto g = out->get_layout_geometry();
        // Turned by a quarter, what is its width now is its height as built.
        const bool turned = out->handle && (out->handle->transform & WL_OUTPUT_TRANSFORM_90);
        const double phys = !out->handle ? 0 : turned ? out->handle->phys_height : out->handle->phys_width;
        swipe.set_area(g.x, g.y, g.width, g.height, kite::px_per_mm(g.width, phys));
        return out;
    }

    static back_candidate_t candidate(wayfire_toplevel_view v)
    {
        back_candidate_t c;
        c.app       = (bool)v;
        c.mapped    = v && v->is_mapped();
        c.focusable = v && v->get_keyboard_focus_surface();
        return c;
    }

    /** Records the app in front on OUT for Back. Called before Wayfire
     *  handles the touch-down, which may give the keyboard to the desktop. */
    void record_back_target(wf::output_t *out)
    {
        back_target.reset();
        back_target_was_active = false;
        if (!out)
        {
            return;
        }

        // What had the keyboard on OUT: an app's window counts; the desktop,
        // the panel, a menu or the lock screen (layer-shell) do not.
        auto active = wf::toplevel_cast(wf::get_active_view_for_output(out));
        if (active && (active->get_output() != out))
        {
            active = nullptr;
        }

        auto choice = choose_back_target(candidate(active), {});
        if (choice.found)
        {
            back_target = active->weak_from_this();
            back_target_was_active = true;
            return;
        }

        // None had: the topmost window on the output's current workspace.
        auto views = out->wset()->get_views(wf::WSET_MAPPED_ONLY | wf::WSET_EXCLUDE_MINIMIZED |
            wf::WSET_CURRENT_WORKSPACE | wf::WSET_SORT_STACKING);
        std::vector<back_candidate_t> stack;
        stack.reserve(views.size());
        for (auto& v : views)
        {
            stack.push_back(candidate(v));
        }

        choice = choose_back_target(candidate(active), stack);
        if (choice.found)
        {
            back_target = views[choice.index]->weak_from_this();
        }
    }

    /** The topmost window on OUT's current workspace (mapped, not
     *  minimised) is full screen. Asked only at a touch-down in the top
     *  strip while the top edge is wanted. */
    static bool fullscreen_in_front(wf::output_t *out)
    {
        if (!out || !out->wset())
        {
            return false;
        }

        auto views = out->wset()->get_views(wf::WSET_MAPPED_ONLY | wf::WSET_EXCLUDE_MINIMIZED |
            wf::WSET_CURRENT_WORKSPACE | wf::WSET_SORT_STACKING);
        return !views.empty() && views.front() && views.front()->pending_fullscreen();
    }

    static bool scale_on_at(wf::pointf_t p)
    {
        auto out = wf::get_core().output_layout->get_output_at(p.x, p.y);
        return out && (out->is_plugin_active("kite-overview") || out->is_plugin_active("scale"));
    }

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_down_event>> on_down =
        [this] (wf::input_event_signal<wlr_touch_down_event> *ev)
    {
        if (!ev->event || !ev->event->touch)
        {
            return;
        }

        if ((ev->mode == wf::input_event_processing_mode_t::IGNORE) || touchpad_mode())
        {
            const bool under_way = (swipe.edge() != edge_t::NONE) && !swipe.cancelled();
            swipe.down(ev->event->touch_id, ev->event->time_msec, -1e9, -1e9); // counts the finger
            if (under_way && swipe.cancelled())
            {
                tell("cancel");
                tell_overview(kite::overview::edge_swipe_signal::CANCEL);
            }

            watching = false;
            return;
        }

        const auto p   = kite::touch::point(ev->event->touch, ev->event->x, ev->event->y);
        wf::output_t *out = set_area(p);
        const bool recognised_before = (swipe.edge() != edge_t::NONE) && !swipe.cancelled();
        if (held_id >= 0)
        {
            // A second finger: the first is no edge swipe (unless it was
            // recognised already), so it gets the focus Wayfire held for it.
            settle(held_focus_after_second_finger(recognised_before));
        }

        // The top strip only while it is wanted, watched, and the window in
        // front is full screen (no title bar there); the window list is read
        // only for a finger in that strip.
        const bool top_allowed = top_wanted && !watchers.empty() && swipe.in_top_strip(p.x, p.y) &&
            fullscreen_in_front(out);
        watching = swipe.down(ev->event->touch_id, ev->event->time_msec, p.x, p.y, top_allowed);
        if (recognised_before && swipe.cancelled())
        {
            tell("cancel"); // a second finger on a recognised swipe
            tell_overview(kite::overview::edge_swipe_signal::CANCEL);
        }

        if (watching && (scale_on_at(p) || on_lock_screen(p)))
        {
            watching = false;
            swipe.forget(); // not this touch (the finger still counts)
        }

        if (watching && swipe.may_be(edge_t::LEFT))
        {
            // Now, before Wayfire hands the touch-down on and the keyboard
            // perhaps goes to the desktop under the strip.
            record_back_target(out);
        }

        if (watching)
        {
            maybe_hold_focus(ev->event->touch_id, p);
        }
    };

    // After Wayfire handled a touch-down: its tap-to-focus has run (or not,
    // while held), so the hold on the output goes.
    wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_down_event>> on_down_done =
        [this] (wf::post_input_event_signal<wlr_touch_down_event>*)
    {
        release_hold();
    };

    /** At a watched touch-down: holds Wayfire's focus back when it would move
     *  the keyboard from what has it to what lies under P (hold_focus()). */
    void maybe_hold_focus(int id, wf::pointf_t p)
    {
        auto hit = kite::touch::find_node_under(p);
        if (!hit || !hit->node)
        {
            return;
        }

        auto view = wf::node_to_view(hit->node.get());
        const bool on_surface = dynamic_cast<wf::scene::wlr_surface_node_t*>(hit->node.get()) != nullptr;
        const bool takes_keyboard = view && view->is_mapped() && view->get_keyboard_focus_surface();
        const bool is_active = view && (view == wf::get_core().seat->get_active_view());
        if (!hold_focus(true, on_surface, takes_keyboard, is_active))
        {
            return;
        }

        // Wayfire focuses the output under the first finger before its tap
        // gesture asks that output, so the hold goes on that one.
        auto out = wf::get_core().output_layout->get_output_at(p.x, p.y);
        if (!out || !out->activate_plugin(&focus_hold))
        {
            return; // something else holds the desktop: Wayfire will not focus either
        }

        hold_output = out;
        held_view   = view->weak_from_this();
        held_id     = id;
    }

    void release_hold()
    {
        if (hold_output)
        {
            hold_output->deactivate_plugin(&focus_hold);
            hold_output = nullptr;
        }
    }

    /** Settles a held focus: FOCUS gives it now, as Wayfire's tap-to-focus
     *  would have at the touch-down (check_focus_surface: raised and focused,
     *  if no plug-in holds the desktop meanwhile); DROP forgets it. */
    void settle(held_focus_t what)
    {
        if ((what == held_focus_t::WAIT) || (held_id < 0))
        {
            return;
        }

        auto locked = held_view.lock();
        wayfire_view view{locked};
        held_view.reset();
        held_id = -1;
        if ((what != held_focus_t::FOCUS) || !view || !view->is_mapped() || !view->get_keyboard_focus_surface())
        {
            return;
        }

        auto out = wf::get_core().seat->get_active_output();
        if (!out || !out->can_activate_plugin(wf::CAPABILITY_MANAGE_DESKTOP))
        {
            return;
        }

        wf::get_core().default_wm->focus_raise_view(view);
    }

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_motion_event>> on_motion =
        [this] (wf::input_event_signal<wlr_touch_motion_event> *ev)
    {
        if (!ev->event || !ev->event->touch)
        {
            return;
        }

        const int id = ev->event->touch_id;
        if (!watching && !swipe.owns(id))
        {
            return;
        }

        const auto p = kite::touch::point(ev->event->touch, ev->event->x, ev->event->y);
        const auto result = swipe.motion(id, ev->event->time_msec, p.x, p.y);
        if (id == held_id)
        {
            settle(held_focus_after_motion(result));
        }

        switch (result)
        {
          case edge_swipe_t::RECOGNISED:
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
            kite::touch::cancel_client_touch(id);
            recognised();
            break;

          case edge_swipe_t::SWIPING:
            // (also after a second finger cancelled it: the app's touch is gone)
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
            if ((swipe.edge() != edge_t::BOTTOM) && !swipe.cancelled())
            {
                tell("move");
            } else if (!swipe.cancelled())
            {
                tell_overview(kite::overview::edge_swipe_signal::MOVE);
            }

            break;

          case edge_swipe_t::IDLE:
            watching = false; // not an edge swipe after all: the app's
            break;

          case edge_swipe_t::WATCHING:
            break;
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_up_event>> on_up =
        [this] (wf::input_event_signal<wlr_touch_up_event> *ev)
    {
        if (!ev->event)
        {
            return;
        }

        // The lift goes on to Wayfire either way (its finger state and focus);
        // the app's touch points are gone already after a recognised swipe.
        const int id = ev->event->touch_id;
        const bool left_cancelled = swipe.owns(id) && (swipe.edge() == edge_t::LEFT) && swipe.cancelled();
        const bool ended_swipe = swipe.up(id);
        if (id == held_id)
        {
            settle(held_focus_after_lift(ended_swipe)); // a tap in the strip: focused now
        }

        if (ended_swipe)
        {
            if (swipe.edge() == edge_t::LEFT)
            {
                // Back only when it commits (before telling: the shell only
                // draws); the keyboard stays with the app either way.
                back_to_app(swipe.commits());
                back_target.reset();
                tell("end");
            } else if ((swipe.edge() == edge_t::RIGHT) || (swipe.edge() == edge_t::TOP))
            {
                tell("end");
            } else if (swipe.edge() == edge_t::BOTTOM)
            {
                tell_overview(kite::overview::edge_swipe_signal::END);
            }
        } else if (left_cancelled)
        {
            // A second finger cancelled it: no Back, and the keyboard goes
            // back to the app if a touch-down gave it to the desktop.
            back_to_app(false);
            back_target.reset();
        }

        watching = false;
    };

    void recognised()
    {
        const edge_t e = swipe.edge();
        if (e == edge_t::LEFT)
        {
            // The desktop under the strip (or a window whose edge is there)
            // took the keyboard at the touch-down: the app in front gets it
            // back now (the desktop's touch is cancelled already, so it
            // selects nothing). Back itself waits for the lift (on_up).
            refocus_app();
            tell("begin");
            return;
        }

        if (e == edge_t::TOP)
        {
            tell("begin"); // nobody watching: nothing (no fallback command)
            return;
        }

        if (e == edge_t::BOTTOM)
        {
            tell_overview(kite::overview::edge_swipe_signal::MOVE);
        }

        if (!tell("begin"))
        {
            // Nobody watching (the shell is not running its gestures part).
            wf::get_core().run(e == edge_t::BOTTOM ? "kite-shell-action task-view" :
                "kite-shell-action calendar");
        }
    }

    /** Where the bottom edge's finger is, for Task view opening under it. */
    void tell_overview(kite::overview::edge_swipe_signal::phase_t phase)
    {
        if (swipe.edge() != edge_t::BOTTOM)
        {
            return;
        }

        kite::overview::edge_swipe_signal ev;
        ev.phase    = phase;
        ev.distance = swipe.distance();
        wf::get_core().emit(&ev);
    }

    /** Sends PHASE of the swipe to the watchers; false when there are none. */
    bool tell(const char *phase)
    {
        if (watchers.empty())
        {
            return false;
        }

        nlohmann::json event;
        event["event"]    = "edge-swipe";
        event["edge"]     = edge_name(swipe.edge());
        event["phase"]    = phase;
        event["distance"] = swipe.distance();
        event["speed"]    = swipe.speed_px_ms();
        event["x"] = swipe.x();
        event["y"] = swipe.y();
        if (swipe.edge() == edge_t::LEFT)
        {
            event["armed"]     = swipe.armed();
            event["threshold"] = swipe.commit_px();
            if (std::string(phase) == "end")
            {
                event["commit"] = swipe.commits();
            }
        }

        for (auto c : watchers)
        {
            c->send_json(event);
        }

        return true;
    }

    /** What has the keyboard, against the app in front TARGET. */
    static focus_now_t focus_now(wayfire_toplevel_view target)
    {
        auto active = wf::toplevel_cast(wf::get_core().seat->get_active_view());
        if (!active)
        {
            return focus_now_t::NOT_APP; // the desktop, a shell surface, nothing
        }

        return (wf::find_topmost_parent(active) == wf::find_topmost_parent(target)) ?
               focus_now_t::TARGET : focus_now_t::OTHER_APP;
    }

    /** The app in front recorded at the touch-down, if it still exists, is
     *  mapped and can take the keyboard; else null. */
    wayfire_toplevel_view live_target() const
    {
        auto locked = back_target.lock();
        wayfire_toplevel_view target{locked};
        const bool lives = target && target->is_mapped() && target->get_output() &&
            target->get_keyboard_focus_surface();
        if (!lives)
        {
            return nullptr;
        }

        return target;
    }

    /** At recognition: the app in front gets back the keyboard that this
     *  swipe's touch-down took from it. */
    void refocus_app()
    {
        auto target = live_target();
        if (refocus_on_recognition((bool)target, back_target_was_active,
            target ? focus_now(target) : focus_now_t::NOT_APP))
        {
            // As Wayfire does for a focus request: raised, activated, and the
            // keyboard's enter sent to it (no workspace switch).
            wf::get_core().default_wm->focus_raise_view(target);
        }
    }

    /** As the swipe ends: gives the app in front its keyboard back if the
     *  desktop has it (or, when COMMITS, whatever has it), and when COMMITS
     *  sends it Back. */
    void back_to_app(bool commits)
    {
        auto target = live_target();
        const bool lives  = (bool)target;
        const auto action = back_end(commits, lives, back_target_was_active,
            lives ? focus_now(target) : focus_now_t::NOT_APP);
        if ((action == back_end_t::REFOCUS) || (action == back_end_t::REFOCUS_AND_BACK))
        {
            wf::get_core().default_wm->focus_raise_view(target); // as above
        }

        if ((action == back_end_t::BACK) || (action == back_end_t::REFOCUS_AND_BACK))
        {
            back(target);
        }
    }

    /** One XF86Back key press and release for TARGET, the app in front, only
     *  when it (or a dialog of it) really has the keyboard: never the desktop. */
    static void back(wayfire_toplevel_view target)
    {
        auto seat = wf::get_core().get_current_seat();
        if (!target || !seat || !seat->keyboard_state.focused_surface)
        {
            return;
        }

        auto root = wlr_surface_get_root_surface(seat->keyboard_state.focused_surface);
        auto has  = wf::toplevel_cast(wf::wl_surface_to_wayfire_view(root ? root->resource : nullptr));
        if (!has || (wf::find_topmost_parent(has) != wf::find_topmost_parent(target)))
        {
            return; // a grab or the shell kept the keyboard: no stray Back
        }

        const uint32_t now = wf::get_current_time();
        wlr_seat_keyboard_notify_key(seat, now, KEY_BACK, WL_KEYBOARD_KEY_STATE_PRESSED);
        wlr_seat_keyboard_notify_key(seat, now, KEY_BACK, WL_KEYBOARD_KEY_STATE_RELEASED);
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::edge_plugin_t);
