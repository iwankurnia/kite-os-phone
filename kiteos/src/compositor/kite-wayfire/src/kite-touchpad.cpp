// kite-touchpad: the touch screen acts like a laptop touchpad (Touch mode
// "Touchpad" in quick settings). One finger slides the pointer relative to
// where it is, a tap clicks, two fingers tap = right click, two fingers slide
// = scroll, tap and slide = drag (the gestures are in kite-touchpad-gesture.hpp,
// which tests/touchpad-gesture.cpp checks).
//
// How, in Wayfire 0.9 (src/core/seat/touch.cpp, cursor.cpp, pointer.cpp):
//
// - Every touch down, motion and up is first emitted on the core as
//   wf::input_event_signal<wlr_touch_*_event>; setting `mode` to IGNORE makes
//   Wayfire drop it: no client sees a touch, and none of Wayfire's own touch
//   gestures or hot spots run. Pens are not touch events (they come through
//   wlr_tablet and are left alone), so a pen keeps working directly.
// - The pointer is moved the way a mouse's would be: this plug-in makes one
//   virtual wlr_pointer (wlr_pointer_init, announced on the backend's
//   new_input as the virtual-pointer protocol does in core.cpp) and emits
//   the pointer's own motion / button / axis / frame signals. Wayfire's
//   cursor handles them as it handles any mouse: wlr_cursor_move, pointer
//   focus with enter / leave and hover, bindings, implicit grabs, and the
//   cursor comes back on screen (set_touchscreen_mode(false)). The virtual
//   pointer also gives the seat a pointer capability on a computer that has
//   only a touch screen, which clients need to receive any pointer event.
//
// Switching: kite-shell-config puts this plug-in in Wayfire's plug-in list on
// a computer with a touch screen (and only there), and writes the mode to
// [kite-touchpad] mode (from shell.ini [kite-shell] touch_mode). The mode is
// read when the first finger goes down, so a change applies at the next touch.
//
// Touchscreen mode (the default): touches reach the apps as they always did
// (not IGNOREd) and only a LONG PRESS is watched, by the touch rule (owner,
// 2026-12-07; the timing and distances are longpress_t's):
//
// - one finger held still (14 px) for 500 ms is HELD (grabbed): nothing is
//   sent, the app keeps the touch;
// - held, then moved past the drag threshold (4 mm, at least 16 px: the one
//   KiteOS's apps use, ui/kitetouch.py drag_px()): the app drags (it saw
//   every movement); no menu;
// - held, then lifted without passing it: the RIGHT CLICK, as in Windows.
//   Before Wayfire handles that lift the app's touch is cancelled
//   (kite-touch-cancel.hpp: wl_touch.cancel, also through a menu's grab,
//   then its touch points are dropped, so the lift reaches it as nothing),
//   the pointer is warped to the finger and a right click goes out through
//   the virtual pointer (the cursor goes back where it was once Wayfire has
//   handled the lift). Wayfire still gets the lift, so its own finger state
//   and focus stay consistent.
// - moving past the slop before 500 ms, a second finger or lifting early: no
//   long press at all (a scroll, a swipe, a tap), with no side effect; a drag
//   on a title bar (kite-decor) moves past the slop, so it is not touched.
// - a touch another KiteOS plug-in has taken (kite-touch-mark.hpp taken():
//   Task view, where a hold grabs the window) is left alone.
//
// No hint is drawn (Windows' growing circle): it would need a surface or a
// render hook kept alive for every touch.
//
// Battery: touchscreen mode costs a few comparisons per touch event and one
// 500 ms one-shot timer per touch (cancelled by the second finger, movement or
// lift; nothing else runs while a finger is held); touchpad mode a few multiplications per event and one 220 ms
// one-shot timer after a tap. Nothing while the screen is not touched.
//
// Not done: touch positions are scaled by the size of the output the pointer
// is on (a touch screen on another output moves the pointer with that scale);
// Wayfire's edge swipes and the 3-finger touch gestures are off in this mode.
#include <algorithm>
#include <cmath>
#include <optional>

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/config/config-manager.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>

extern "C" {
#include <wlr/interfaces/wlr_pointer.h>
}

#include "kite-touch-cancel.hpp"
#include "kite-touch-mark.hpp"
#include "kite-touchpad-gesture.hpp"

namespace kite
{
class touchpad_plugin_t : public wf::plugin_interface_t
{
    wlr_pointer pointer{};
    wlr_pointer_impl impl{"kite-touchpad"};
    bool have_pointer = false;
    touchpad_t gestures;
    wf::wl_timer<false> timer, lp_timer;
    longpress_t lp;
    bool pad_mode = false; // the mode of the touch in progress
    int active = 0;        // fingers down
    int lp_id = -1;
    double lp_x = 0, lp_y = 0; // where the watched finger is, in the layout
    double lp_sx = 1366, lp_sy = 768; // scale() of the screen the long press is on
    std::optional<wf::pointf_t> lp_back; // where the cursor was before a long press

  public:
    void init() override
    {
        wlr_pointer_init(&pointer, &impl, "KiteOS touchpad");
        have_pointer = true;
        // As core.cpp does for a virtual pointer: Wayfire attaches it to the
        // cursor and adds the pointer capability to the seat.
        wl_signal_emit_mutable(&wf::get_core().backend->events.new_input, &pointer.base);

        wf::get_core().connect(&on_down);
        wf::get_core().connect(&on_motion);
        wf::get_core().connect(&on_up);
    }

    void fini() override
    {
        on_down.disconnect();
        on_motion.disconnect();
        on_up.disconnect();
        on_up_done.disconnect();
        timer.disconnect();
        lp_timer.disconnect();
        release_all(wf::get_current_time());
        if (have_pointer)
        {
            // Wayfire drops its side of the device on `destroy`.
            wlr_pointer_finish(&pointer);
            have_pointer = false;
        }
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    /** Options are looked up, not option_wrapper_t: see kite-drag-raise.cpp. */
    template<class T>
    static T option(const char *name, T fallback)
    {
        auto o = wf::get_core().config.get_option<T>(name);
        return o ? o->get_value() : fallback;
    }

    void load_options()
    {
        auto& c = gestures.config;
        c.speed = std::max(0.1, std::min(5.0, option<double>("kite-touchpad/speed", 1.0)));
        c.scroll_speed = std::max(0.1, std::min(5.0, option<double>("kite-touchpad/scroll_speed", 1.0)));
        // The touchpad choices of Settings (Mouse and touchpad) also apply.
        c.natural_scroll = option<bool>("input/natural_scroll", true);
        c.tap_to_click   = option<bool>("input/tap_to_click", true);
    }

    /** The output at AT, or any. */
    static wf::output_t *output_at(wf::pointf_t at)
    {
        auto &layout = wf::get_core().output_layout;
        auto output  = layout ? layout->get_output_at(at.x, at.y) : nullptr;
        return output || !layout ? output : layout->get_next_output(nullptr);
    }

    /** Pixels per unit of the 0..1 touch position, on OUTPUT. */
    static void scale(wf::output_t *output, double& sx, double& sy)
    {
        sx = 1366;
        sy = 768;
        if (output)
        {
            auto size = output->get_screen_size();
            sx = std::max(1, size.width);
            sy = std::max(1, size.height);
        }
    }

    template<class E>
    void feed(E *e, bool is_down, bool is_motion)
    {
        double sx, sy;
        scale(output_at(wf::get_core().get_cursor_position()), sx, sy);
        if (is_down)
        {
            load_options();
            gestures.down(e->touch_id, e->time_msec, e->x * sx, e->y * sy);
        } else if (is_motion)
        {
            gestures.motion(e->touch_id, e->time_msec, e->x * sx, e->y * sy);
        }
    }

    /** Layout pixels per millimetre of OUTPUT, or kitetouch's fallback. */
    static double ppmm(wf::output_t *output)
    {
        // Turned by a quarter, what is its width now is its height as built.
        const bool turned = output && output->handle && (output->handle->transform & WL_OUTPUT_TRANSFORM_90);
        const int phys    = !output || !output->handle ? 0 :
            turned ? output->handle->phys_height : output->handle->phys_width;
        if (phys >= 40)
        {
            const double v = output->get_screen_size().width / (double)phys;
            if ((v >= 1.0) && (v <= 40.0))
            {
                return v;
            }
        }

        return 5.0;
    }

    /** Touchscreen mode: the long press (see the top). */
    void watch_down(wlr_touch_down_event *e, bool taken)
    {
        // measured on the screen under the finger, not the pointer's
        auto *output = output_at(kite::touch::point(e->touch, e->x, e->y));
        scale(output, lp_sx, lp_sy);
        lp.px_per_mm = ppmm(output);
        lp.down(e->touch_id, e->time_msec, e->x * lp_sx, e->y * lp_sy);
        lp_timer.disconnect();
        if (lp.deadline() && !taken)
        {
            lp_id = e->touch_id;
            wlr_cursor_absolute_to_layout_coords(wf::get_core().get_wlr_cursor(), &e->touch->base,
                e->x, e->y, &lp_x, &lp_y);
            lp_timer.set_timeout(lp.delay_ms, [=] () { long_press(); });
        } else if (taken)
        {
            lp.disarm(); // another plug-in's gesture: no long press for this touch
        }
    }

    /** 500 ms held still: the touch is held. Nothing goes out yet; the lift
     *  (right_click) or a drag decides. */
    void long_press()
    {
        lp.fire(lp.deadline());
    }

    /** The held finger lifted without a drag: the app's touch is cancelled
     *  (it never sees this lift) and the right button clicks at the finger. */
    void right_click()
    {
        kite::touch::cancel_client_touch(lp_id);

        // The pointer goes there (a zero move makes Wayfire work out the
        // pointer focus), presses and lets go.
        const uint32_t now = wf::get_current_time();
        const wf::pointf_t was = wf::get_core().get_cursor_position();
        if (!std::isnan(was.x) && !std::isnan(was.y))
        {
            lp_back = was;
        }

        wf::get_core().warp_cursor({lp_x, lp_y});
        touchpad_action_t m{touchpad_action_t::MOVE};
        m.time = now;
        send(m);
        for (bool pressed : {true, false})
        {
            touchpad_action_t b{touchpad_action_t::BUTTON};
            b.button  = TP_BTN_RIGHT;
            b.pressed = pressed;
            b.time    = now;
            send(b);
        }

        wl_signal_emit_mutable(&pointer.events.frame, &pointer);
    }

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_down_event>> on_down =
        [this] (wf::input_event_signal<wlr_touch_down_event> *ev)
    {
        if (!ev->event)
        {
            return;
        }

        if (active == 0)
        {
            pad_mode = (option<std::string>("kite-touchpad/mode", "touchscreen") == "touchpad");
        }

        active++;
        if (!pad_mode)
        {
            // Taken already (IGNOREd by kite-overview in Task view, which
            // runs first) or flagged as taken: no long press for it.
            watch_down(ev->event, (ev->mode == wf::input_event_processing_mode_t::IGNORE) ||
                kite::touch::taken());
            return; // the touch goes on to the apps
        }

        ev->mode = wf::input_event_processing_mode_t::IGNORE;
        feed(ev->event, true, false);
        flush();
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_motion_event>> on_motion =
        [this] (wf::input_event_signal<wlr_touch_motion_event> *ev)
    {
        if (!ev->event)
        {
            return;
        }

        if (!pad_mode)
        {
            // The touch stays the app's (a held finger that moves on is the
            // app's drag); only the long press's distances are followed.
            const int id = ev->event->touch_id;
            if (lp.deadline() || lp.held(id))
            {
                lp.motion(id, ev->event->x * lp_sx, ev->event->y * lp_sy);
                if (!lp.deadline())
                {
                    lp_timer.disconnect();
                }

                if (lp.held(id) && (id == lp_id))
                {
                    // where the right click goes if the finger lifts here
                    wlr_cursor_absolute_to_layout_coords(wf::get_core().get_wlr_cursor(),
                        &ev->event->touch->base, ev->event->x, ev->event->y, &lp_x, &lp_y);
                }
            }

            return;
        }

        ev->mode = wf::input_event_processing_mode_t::IGNORE;
        feed(ev->event, false, true);
        flush();
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_up_event>> on_up =
        [this] (wf::input_event_signal<wlr_touch_up_event> *ev)
    {
        if (!ev->event)
        {
            return;
        }

        active = std::max(0, active - 1);
        if (!pad_mode)
        {
            const bool menu = lp.up(ev->event->touch_id, ev->event->time_msec);
            lp_timer.disconnect();
            if (menu && !kite::touch::taken() && (ev->mode != wf::input_event_processing_mode_t::IGNORE))
            {
                right_click(); // before Wayfire hands the lift on: the app sees none
            }

            if (lp_back && (active == 0) && !restore_connected)
            {
                // The menu is open; once Wayfire has handled the lift the
                // hidden cursor goes back where the mouse left it, so nothing
                // hovers under the finger and the pointer comes back there.
                // Connected now, so it runs after kite-touch's post-event
                // listener: the shield holds the pointer before the cursor
                // moves, and nothing at the mouse's spot gets an enter.
                restore_connected = true;
                wf::get_core().connect(&on_up_done);
            }

            return; // Wayfire and the app see the lift as they always did
        }

        ev->mode = wf::input_event_processing_mode_t::IGNORE;
        gestures.up(ev->event->touch_id, ev->event->time_msec);
        flush();
    };

    bool restore_connected = false; // on_up_done is waiting for the post-event signal

    wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_up_event>> on_up_done =
        [this] (wf::post_input_event_signal<wlr_touch_up_event>*)
    {
        on_up_done.disconnect();
        restore_connected = false;
        if (lp_back && (active == 0))
        {
            const wf::pointf_t back = *lp_back;
            lp_back.reset();
            wf::get_core().warp_cursor(back);
        }
    };

    /** Send what the gestures decided, and arm the wait for a drag. */
    void flush()
    {
        bool any = false;
        for (auto& a : gestures.take())
        {
            any = true;
            send(a);
        }

        if (any)
        {
            wl_signal_emit_mutable(&pointer.events.frame, &pointer);
        }

        timer.disconnect();
        uint32_t due = gestures.deadline();
        if (due)
        {
            uint32_t now = wf::get_current_time();
            // wf::get_current_time is in ms on the same clock as the touch
            // event times; a tiny wait is fine if they differ.
            timer.set_timeout(std::max<int>(1, std::min<int>(500, (int)(due - now))), [=] ()
            {
                gestures.tick(due);
                flush();
            });
        }
    }

    void release_all(uint32_t t)
    {
        gestures.reset(t);
        for (auto& a : gestures.take())
        {
            send(a);
        }

        if (have_pointer)
        {
            wl_signal_emit_mutable(&pointer.events.frame, &pointer);
        }
    }

    void send(const touchpad_action_t& a)
    {
        switch (a.kind)
        {
          case touchpad_action_t::MOVE:
            {
                wlr_pointer_motion_event e{};
                e.pointer    = &pointer;
                e.time_msec  = a.time;
                e.delta_x    = a.dx;
                e.delta_y    = a.dy;
                e.unaccel_dx = a.dx;
                e.unaccel_dy = a.dy;
                wl_signal_emit_mutable(&pointer.events.motion, &e);
                break;
            }

          case touchpad_action_t::BUTTON:
            {
                wlr_pointer_button_event e{};
                e.pointer   = &pointer;
                e.time_msec = a.time;
                e.button    = a.button;
                e.state     = a.pressed ? WL_POINTER_BUTTON_STATE_PRESSED : WL_POINTER_BUTTON_STATE_RELEASED;
                wl_signal_emit_mutable(&pointer.events.button, &e);
                break;
            }

          case touchpad_action_t::SCROLL:
            axis(a, WL_POINTER_AXIS_VERTICAL_SCROLL, a.dy);
            axis(a, WL_POINTER_AXIS_HORIZONTAL_SCROLL, a.dx);
            break;
        }
    }

    void axis(const touchpad_action_t& a, wl_pointer_axis orientation, double delta)
    {
        // A stop is a zero delta (wlr_seat sends axis_stop for it); a
        // direction with no movement sends nothing.
        if (!a.stop && delta == 0)
        {
            return;
        }

        wlr_pointer_axis_event e{};
        e.pointer = &pointer;
        e.time_msec    = a.time;
        e.source       = WL_POINTER_AXIS_SOURCE_FINGER;
        e.orientation  = orientation;
        e.relative_direction = WL_POINTER_AXIS_RELATIVE_DIRECTION_IDENTICAL;
        e.delta = a.stop ? 0 : delta;
        e.delta_discrete = 0;
        wl_signal_emit_mutable(&pointer.events.axis, &e);
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::touchpad_plugin_t);
