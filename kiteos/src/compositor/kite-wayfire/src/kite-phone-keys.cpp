// kite-phone-keys: the keys of a KiteOS Phone window (an Android app shown
// by scrcpy, app id "phone.<phone>.<package>"). Every key reaches the app as
// typed (owner, 2026-12-10), except
//
//   Ctrl+Up / Ctrl+Down   one mouse-wheel step
//
// kite-phone-keymap.hpp has the rules.
//
// - The wheel step (Ctrl): one notch over the window, Down a step down. A
//   wheel goes to the window under the pointer: if the pointer is not over
//   the phone window it is put there for the step and back straight after.
// - Only while a phone window has the keyboard: every other window keeps
//   its keys. A key taken is taken press and release (IGNORE).
// - Held: again after 400 ms, then every 120 ms (the key no longer reaches
//   scrcpy, so its own repeat does not run).
// - warp_cursor alone sends no pointer event, so a zero-length movement of
//   this plug-in's virtual pointer makes Wayfire find the surface under it.
//
// The wheel comes from a virtual wlr_pointer of its own,
// announced as kite-touchpad's is (core.cpp's virtual-pointer way): Wayfire's
// cursor handles it as it handles any mouse.
//
// The Back button kite-decor draws on a phone window's title bar
// (kite-phone-back.hpp) ends here too: a right click inside the window, which
// scrcpy turns into Android's Back (its default mouse binding), sent the same
// way as the wheel step. It is sent once the click on the title bar is over
// (an idle call): sent while the release was still being handled, the title
// bar still held the pointer and the right click went to it, not to the app
// (found on the Fujitsu, 2026-12-08).
//
// Two fingers on the touchpad scroll as they do anywhere else (the finger
// they once moved was removed, owner, 2026-12-10: "just use them as normal"),
// tuned as on the Mac over a phone window (owner, 2026-12-11: "Glide like the
// Mac"; kite-phone-glide.hpp has the rules): the page at the fingers' pace,
// one axis a gesture, and a glide after the fingers lift, sent with the
// virtual pointer as touchpad scrolling. Any other scrolling, a pointer
// movement or a click stops a glide. A mouse wheel is left as it is, and so
// is scrolling with a modifier held.
//
// A phone window's frame callbacks are kept coming under its own opaque
// picture (kite-phone-frames.hpp has why).
//
// Battery: a few comparisons per key press and per scroll event; the repeat
// timer runs only while Ctrl+Up / Ctrl+Down is held in a phone window, the
// glide's 16 ms timer only while a glide is on (1.5 s at most).
#include <memory>
#include <optional>
#include <utility>
#include <string>

#include <linux/input-event-codes.h>

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/util.hpp>

extern "C" {
#include <wlr/interfaces/wlr_pointer.h>
}

#include "kite-phone-back.hpp"
#include "kite-phone-frames.hpp"
#include "kite-phone-glide.hpp"
#include "kite-phone-keymap.hpp"

namespace kite
{
class phone_keys_t : public wf::plugin_interface_t
{
    wlr_pointer pointer{};
    wlr_pointer_impl impl{"kite-phone-keys"};
    bool have_pointer = false;
    uint32_t held = 0;             // the key taken and held
    kite::phone_keymap::decision_t what;   // what it does
    wf::wl_timer<false> delay;
    wf::wl_timer<true> repeat;
    wf::wl_idle_call back_later;
    kite::phone_frames::frames_t frames;   // frame callbacks under the phone's picture
    std::weak_ptr<wf::toplevel_view_interface_t> back_view;

    static constexpr double STEP = 15.0;       // one wheel notch, as libinput reports it
    static constexpr int32_t STEP_V120 = 120;  // the same in 120ths of a notch

    std::optional<kite::phone_glide::gesture_t> gesture;   // the two-finger scroll going on
    uint32_t gesture_at = 0;                               // its last event
    std::optional<kite::phone_glide::glide_t> glide;       // the glide after a lift
    uint32_t glide_at = 0;
    wf::wl_timer<true> glide_tick;
    wf::option_wrapper_t<double> scroll_speed{"kite-phone-keys/scroll_speed"};
    wf::option_wrapper_t<double> glide_share{"kite-phone-keys/glide"};
    wf::option_wrapper_t<double> glide_from{"kite-phone-keys/glide_from"};
    wf::option_wrapper_t<double> glide_time{"kite-phone-keys/glide_time"};
    // Wayfire scales every touchpad scroll by this after the plug-ins have
    // seen it (Settings > Mouse and touchpad > Scrolling speed): a phone
    // window's pace is its own, so the plug-in divides it back out (owner,
    // 2026-12-11: 0.6 for Linux apps made phone windows "slow now")
    wf::option_wrapper_t<double> touchpad_scroll_speed{"input/touchpad_scroll_speed"};

    double unscale(double amount) const
    {
        const double k = touchpad_scroll_speed;
        return (k > 0.05) ? amount / k : amount;
    }
    static constexpr uint32_t NEW_GESTURE_MS = 300;        // a pause this long without a stop: a new gesture

  public:
    void init() override
    {
        wlr_pointer_init(&pointer, &impl, "KiteOS phone keys");
        have_pointer = true;
        wl_signal_emit_mutable(&wf::get_core().backend->events.new_input, &pointer.base);
        wf::get_core().connect(&on_key);
        wf::get_core().connect(&on_back);
        wf::get_core().connect(&on_axis);
        wf::get_core().connect(&on_motion);
        wf::get_core().connect(&on_motion_absolute);
        wf::get_core().connect(&on_button);
        frames.init();
    }

    void fini() override
    {
        on_key.disconnect();
        on_back.disconnect();
        on_axis.disconnect();
        on_motion.disconnect();
        on_motion_absolute.disconnect();
        on_button.disconnect();
        frames.fini();
        back_later.disconnect();
        stop_glide();
        stop();
        if (have_pointer)
        {
            wlr_pointer_finish(&pointer);
            have_pointer = false;
        }
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    static wayfire_toplevel_view phone_window()
    {
        auto view = wf::toplevel_cast(wf::get_core().seat->get_active_view());
        if (view && (view->get_app_id().rfind("phone.", 0) == 0))
        {
            return view;
        }

        return nullptr;
    }

    static wlr_keyboard *keyboard_of(wlr_input_device *dev)
    {
        return (dev && (dev->type == WLR_INPUT_DEVICE_KEYBOARD)) ? wlr_keyboard_from_input_device(dev) : nullptr;
    }

    void stop()
    {
        held = 0;
        what = {};
        delay.disconnect();
        repeat.disconnect();
    }

    wf::signal::connection_t<wf::input_event_signal<wlr_keyboard_key_event>> on_key =
        [this] (wf::input_event_signal<wlr_keyboard_key_event> *ev)
    {
        if (!ev->event || (ev->mode == wf::input_event_processing_mode_t::IGNORE))
        {
            return;
        }

        const auto e = ev->event;
        const uint32_t key = e->keycode;
        if (e->state != WL_KEYBOARD_KEY_STATE_PRESSED)
        {
            if (held && (key == held))
            {
                ev->mode = wf::input_event_processing_mode_t::IGNORE; // its press was ours
                stop();
            }

            return;
        }

        if ((key != KEY_UP) && (key != KEY_DOWN))
        {
            return;
        }

        auto view = phone_window();
        if (!view)
        {
            return;
        }

        auto kbd = keyboard_of(ev->device);
        const uint32_t mods = kbd ? wlr_keyboard_get_modifiers(kbd) : 0;
        const auto d = kite::phone_keymap::decide(key, (mods & WLR_MODIFIER_CTRL) != 0,
            (mods & (WLR_MODIFIER_SHIFT | WLR_MODIFIER_ALT | WLR_MODIFIER_LOGO)) != 0);
        if (d.action == kite::phone_keymap::action_t::PASS)
        {
            return;
        }

        ev->mode = wf::input_event_processing_mode_t::IGNORE;
        stop();
        held = key;
        what = d;
        act(view, e->time_msec);
        if (!d.repeats)
        {
            return;
        }

        delay.set_timeout(kite::phone_keymap::FIRST_REPEAT_MS, [this] ()
        {
            if (!again())
            {
                return;
            }

            repeat.set_timeout(kite::phone_keymap::WHEEL_REPEAT_MS, [this] ()
            {
                return again();
            });
        });
    };

    // The held key once more; false (and stopped) once it no longer applies.
    bool again()
    {
        auto v = phone_window();
        if (!held || !v)
        {
            held = 0;
            what = {};
            return false;
        }

        act(v, wf::get_current_time());
        return true;
    }

    void act(wayfire_toplevel_view view, uint32_t time)
    {
        switch (what.action)
        {
          case kite::phone_keymap::action_t::WHEEL:
            wheel(view, held, time);
            break;

          default:
            break;
        }
    }

    wf::signal::connection_t<kite::phone_back_signal> on_back = [this] (kite::phone_back_signal *ev)
    {
        if (!ev->view || !kite::is_phone_view(ev->view))
        {
            return;
        }

        back_view = ev->view->weak_from_this();
        back_later.run_once([this] ()
        {
            if (auto v = back_view.lock())
            {
                send_back(v.get());
            }
        });
    };

    void send_back(wayfire_toplevel_view view)
    {
        click(view, BTN_RIGHT);
    }

    // A click of WHICH in VIEW's middle (right: Back),
    // the pointer put back after it.
    void click(wayfire_toplevel_view view, uint32_t which)
    {
        const uint32_t time = wf::get_current_time();
        auto [back, ok] = over(view, time, true);
        if (!ok)
        {
            return;
        }

        button(which, WL_POINTER_BUTTON_STATE_PRESSED, time);
        button(which, WL_POINTER_BUTTON_STATE_RELEASED, time);
        if (back)
        {
            wf::get_core().warp_cursor(*back);
            nudge(time);
        }
    }

    // The pointer over VIEW's middle (ALWAYS: also when it is over the window
    // already, as on a click on its title bar): (where it was, to go back
    // to, if it moved; whether it is over the window now).
    std::pair<std::optional<wf::pointf_t>, bool> over(wayfire_toplevel_view view, uint32_t time,
        bool always = false)
    {
        auto out = view->get_output();
        if (!out)
        {
            return {std::nullopt, false};
        }

        const auto g  = view->get_geometry();
        const auto og = out->get_layout_geometry();
        const wf::geometry_t box{g.x + og.x, g.y + og.y, g.width, g.height};
        const wf::pointf_t at = wf::get_core().get_cursor_position();
        if (!always && (box & wf::point_t{(int)at.x, (int)at.y}))
        {
            return {std::nullopt, true};
        }

        wf::get_core().warp_cursor({box.x + box.width / 2.0, box.y + box.height / 2.0});
        nudge(time);
        return {at, true};
    }

    // Ctrl+Up / Ctrl+Down: one wheel notch over VIEW (Down a step down).
    void wheel(wayfire_toplevel_view view, uint32_t key, uint32_t time)
    {
        auto [back, ok] = over(view, time);
        if (!ok)
        {
            return;
        }

        wlr_pointer_axis_event a{};
        a.pointer = &pointer;
        a.time_msec = time;
        a.source = WL_POINTER_AXIS_SOURCE_WHEEL;
        a.orientation = WL_POINTER_AXIS_VERTICAL_SCROLL;
        a.relative_direction = WL_POINTER_AXIS_RELATIVE_DIRECTION_IDENTICAL;
        const int dir = (key == KEY_DOWN) ? 1 : -1;
        a.delta = dir * STEP;
        a.delta_discrete = dir * STEP_V120;
        wl_signal_emit_mutable(&pointer.events.axis, &a);
        wl_signal_emit_mutable(&pointer.events.frame, &pointer);

        if (back)
        {
            wf::get_core().warp_cursor(*back);
            nudge(time);
        }
    }

    void button(uint32_t which, wl_pointer_button_state state, uint32_t time)
    {
        wlr_pointer_button_event b{};
        b.pointer = &pointer;
        b.time_msec = time;
        b.button = which;
        b.state = state;
        wl_signal_emit_mutable(&pointer.events.button, &b);
        wl_signal_emit_mutable(&pointer.events.frame, &pointer);
    }

    // ---- two-finger scrolling over a phone window (kite-phone-glide.hpp) ----
    static bool phone_under_pointer()
    {
        return kite::is_phone_view(wf::get_core().get_cursor_focus_view());
    }

    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_axis_event>> on_axis =
        [this] (wf::input_event_signal<wlr_pointer_axis_event> *ev)
    {
        auto e = ev->event;
        if (!e || (e->pointer == &pointer))
        {
            return;                         // the glide's own
        }

        if (e->source != WL_POINTER_AXIS_SOURCE_FINGER)
        {
            stop_glide();
            gesture.reset();                // a mouse wheel: as it is
            return;
        }

        const bool vertical = (e->orientation == WL_POINTER_AXIS_VERTICAL_SCROLL);
        if (e->delta == 0)
        {
            // (not stopping a glide: the other axis' stop comes after the one
            // that started it)
            // the fingers lifted: a stop for each axis that moved
            if (gesture)
            {
                const double speed = gesture->lift(vertical, e->time_msec);
                const auto axis = gesture->axis();
                if (speed != 0.0)
                {
                    start_glide(vertical, speed);
                }

                if ((speed != 0.0) || (axis == kite::phone_glide::axis_t::NONE) ||
                    (vertical == (axis == kite::phone_glide::axis_t::VERTICAL)))
                {
                    gesture.reset();        // its own axis' stop ends it; the other's does not
                }
            }

            return;
        }

        stop_glide();                       // new scrolling: the glide is over
        if (!phone_under_pointer() || (wf::get_core().seat->get_keyboard_modifiers() != 0))
        {
            gesture.reset();
            return;
        }

        if (!gesture || (e->time_msec - gesture_at > NEW_GESTURE_MS))
        {
            gesture.emplace((double)scroll_speed, (double)glide_share, (double)glide_from);   // read afresh: wayfire.ini changes apply at once
        }

        gesture_at = e->time_msec;
        e->delta = unscale(gesture->scroll(vertical, e->delta, e->time_msec));
        e->delta_discrete = 0;
    };

    // Any other movement or click of a pointer stops a glide.
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_motion_event>> on_motion =
        [this] (wf::input_event_signal<wlr_pointer_motion_event> *ev)
    {
        if (glide && ev->event && (ev->event->pointer != &pointer))
        {
            stop_glide();
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_motion_absolute_event>> on_motion_absolute =
        [this] (wf::input_event_signal<wlr_pointer_motion_absolute_event> *ev)
    {
        if (glide && ev->event && (ev->event->pointer != &pointer))
        {
            stop_glide();
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_button_event>> on_button =
        [this] (wf::input_event_signal<wlr_pointer_button_event> *ev)
    {
        if (glide && ev->event && (ev->event->pointer != &pointer))
        {
            stop_glide();
        }
    };

    void start_glide(bool vertical, double speed)
    {
        glide.emplace(vertical, speed, (double)glide_time);
        glide_at = wf::get_current_time();
        glide_tick.set_timeout(kite::phone_glide::TICK_MS, [this] ()
        {
            return glide_step();
        });
    }

    // One step of the glide; false once it is over (a stop is sent then).
    bool glide_step()
    {
        if (!glide)
        {
            return false;
        }

        const uint32_t now = wf::get_current_time();
        const double dt = (now > glide_at) ? (double)(now - glide_at) : 1.0;
        glide_at = now;
        const bool vertical = glide->vertical;
        double out = 0.0;
        if (!phone_under_pointer() || !glide->step(dt, out))
        {
            glide.reset();
            scroll_event(vertical, 0.0, now);   // over: the scroll's stop
            return false;
        }

        scroll_event(vertical, unscale(out), now);
        return true;
    }

    void stop_glide()
    {
        glide.reset();
        glide_tick.disconnect();
    }

    // Touchpad scrolling of AMOUNT from the virtual pointer (0: its stop).
    void scroll_event(bool vertical, double amount, uint32_t time)
    {
        wlr_pointer_axis_event a{};
        a.pointer = &pointer;
        a.time_msec = time;
        a.source = WL_POINTER_AXIS_SOURCE_FINGER;
        a.orientation = vertical ? WL_POINTER_AXIS_VERTICAL_SCROLL : WL_POINTER_AXIS_HORIZONTAL_SCROLL;
        a.relative_direction = WL_POINTER_AXIS_RELATIVE_DIRECTION_IDENTICAL;
        a.delta = amount;
        a.delta_discrete = 0;
        wl_signal_emit_mutable(&pointer.events.axis, &a);
        wl_signal_emit_mutable(&pointer.events.frame, &pointer);
    }

    // A movement of nothing: Wayfire looks again at what is under the pointer.
    void nudge(uint32_t time)
    {
        wlr_pointer_motion_event m{};
        m.pointer   = &pointer;
        m.time_msec = time;
        wl_signal_emit_mutable(&pointer.events.motion, &m);
        wl_signal_emit_mutable(&pointer.events.frame, &pointer);
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::phone_keys_t);
