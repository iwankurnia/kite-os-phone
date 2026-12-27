// kite-power-key: the power button for the shell, and the screen switched off
// on request (owner, 2026-12-12).
//
// The shell (kiteshell/power.py) decides what a press, two presses or a hold
// of the power button does. It needs two things Wayfire's own key bindings do
// not give it:
//
// - whether the screen was off when the button was pressed. Wayfire's idle
//   plug-in switches the screen back on with the press's own activity, before
//   a key binding fires; this plug-in sees the key first (input_event_signal
//   comes before the seat's activity) and says so with the press;
// - how long the button was held, from the key events' own times. A button
//   whose driver sends down and up together (ACPI's Power Button and
//   intel-hid, as on the owner's Fujitsu) reads 0 ms: that computer cannot
//   report a hold, and the shell learns so.
//
// It also switches every screen off on request (DPMS, as Wayfire's idle
// plug-in does) and back on with the next input: a key or the pointer (seat
// activity), but not the power key's own release nor anything within 300 ms
// (kite-power-key-state.hpp).
//
// While the screens are dark (asleep, from this plug-in or Wayfire's idle
// timer, and none showing a picture) the touchscreen and pen are switched
// off as well (owner, 2026-12-12): libinput sends nothing from them, so a
// touch neither acts on a dark screen nor wakes it. Only devices this
// plug-in switched off are switched on again, when a screen shows again
// (output_layout_configuration_changed_signal, and after its own
// screen-off and wake).
//
// A press on a dark screen lights it here and now, whoever darkened it and
// whatever else has crashed. (Wayfire's idle plug-in does so with any input,
// but it listens to none while a program keeps the screen awake: a video that
// began in the dark left a screen that no button lit.)
//
// Any other key that lights a dark screen does only that (2026-12-26), but for
// those that are used without looking: volume, play, brightness.
//
// While a watcher is connected the power key goes to the watchers only
// (IGNOREd for Wayfire's bindings and the apps). Without one it is left as it
// was, so the shell's older key binding and logind work as before.
//
// IPC (wayfire's ipc plug-in):
//   kite-power-key/watch       {}: {"result": "ok", "screen_off": bool}; this
//                              connection then receives
//                              {"event": "kite-power-key/press", "screen_was_off": bool}
//                              {"event": "kite-power-key/release", "held_ms": int (-1: no press seen)}
//   kite-power-key/screen-off  {}: every screen off until the next input
//   kite-power-key/screen-on   {}: every screen that is off for that reason or
//                              by the idle timer shows again
//   kite-power-key/state       {}: {"screen_off": bool (any screen in DPMS), "down": bool}
//
// The power key and Volume up, both held for 4 s, run the command in the option both_held (a phone: the
// safety screen; empty, as on a laptop: nothing). By the compositor alone, so that it works while the
// shell does not answer. Volume up does nothing else while the power key is down.
//
// Cost: one comparison per key event; a handler for seat activity only while
// a screen this plug-in switched off is off; a look at the outputs and the
// input devices when the output layout changes (rare). A timer only while both of those keys are held.
#include <wayfire/core.hpp>
#include <wayfire/input-device.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>

#include <linux/input-event-codes.h>

#include <set>

#include "kite-power-key-state.hpp"

namespace kite
{
class kite_power_key_t : public wf::plugin_interface_t
{
  public:
    void init() override
    {
        ipc->register_method("kite-power-key/watch", on_watch);
        ipc->register_method("kite-power-key/screen-off", on_screen_off);
        ipc->register_method("kite-power-key/screen-on", on_screen_on);
        ipc->register_method("kite-power-key/state", on_state);
        ipc->connect(&on_client_gone);
        wf::get_core().connect(&on_key);
        wf::get_core().connect(&on_device_added);
        wf::get_core().output_layout->connect(&on_layout_changed);
        follow_screens();
    }

    void fini() override
    {
        if (state.is_off())
        {
            set_source(wf::OUTPUT_IMAGE_SOURCE_DPMS, wf::OUTPUT_IMAGE_SOURCE_SELF);
            state.woke();
        }

        on_key.disconnect();
        both_timer.disconnect();
        on_activity.disconnect();
        on_device_added.disconnect();
        on_layout_changed.disconnect();
        touch_back_on();
        ipc->unregister_method("kite-power-key/watch");
        ipc->unregister_method("kite-power-key/screen-off");
        ipc->unregister_method("kite-power-key/screen-on");
        ipc->unregister_method("kite-power-key/state");
        watchers.clear();
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::set<wf::ipc::client_interface_t*> watchers;
    power_key_state_t state;
    std::set<uint32_t> swallowed;          // keys that lit the screen and are not let go yet
    std::set<wlr_input_device*> touch_off; // switched off by this plug-in

    static source_t source_of(wf::output_image_source_t s)
    {
        switch (s)
        {
          case wf::OUTPUT_IMAGE_SOURCE_SELF:
            return source_t::self;

          case wf::OUTPUT_IMAGE_SOURCE_NONE:
            return source_t::none;

          case wf::OUTPUT_IMAGE_SOURCE_DPMS:
            return source_t::dpms;

          case wf::OUTPUT_IMAGE_SOURCE_MIRROR:
            return source_t::mirror;

          default:
            return source_t::other;
        }
    }

    static bool dark()
    {
        std::vector<source_t> sources;
        for (auto& entry : wf::get_core().output_layout->get_current_configuration())
        {
            sources.push_back(source_of(entry.second.source));
        }

        return screens_dark(sources);
    }

    // The screen's own input: a touchscreen, a pen and the pen's buttons.
    static bool on_the_screen(wlr_input_device *handle)
    {
        return handle && ((handle->type == WLR_INPUT_DEVICE_TOUCH) ||
                          (handle->type == WLR_INPUT_DEVICE_TABLET) ||
                          (handle->type == WLR_INPUT_DEVICE_TABLET_PAD));
    }

    // Touch and pen off while the screens are dark, on again (only those this
    // plug-in switched off) when one shows.
    void follow_screens()
    {
        if (!dark())
        {
            touch_back_on();
            return;
        }

        for (auto& dev : wf::get_core().get_input_devices())
        {
            auto handle = dev->get_wlr_handle();
            if (on_the_screen(handle) && dev->is_enabled() && dev->set_enabled(false))
            {
                touch_off.insert(handle);
            }
        }
    }

    void touch_back_on()
    {
        if (touch_off.empty())
        {
            return;
        }

        for (auto& dev : wf::get_core().get_input_devices())
        {
            if (touch_off.count(dev->get_wlr_handle()))
            {
                dev->set_enabled(true);
            }
        }

        touch_off.clear(); // devices gone meanwhile come back enabled anyway
    }

    wf::signal::connection_t<wf::output_layout_configuration_changed_signal> on_layout_changed =
        [this] (wf::output_layout_configuration_changed_signal*) { follow_screens(); };

    // A touchscreen or pen plugged in while the screens are dark.
    wf::signal::connection_t<wf::input_device_added_signal> on_device_added =
        [this] (wf::input_device_added_signal*) { follow_screens(); };

    // Is any screen switched off (by this plug-in or Wayfire's idle timer)?
    static bool any_off()
    {
        for (auto& entry : wf::get_core().output_layout->get_current_configuration())
        {
            if (entry.second.source == wf::OUTPUT_IMAGE_SOURCE_DPMS)
            {
                return true;
            }
        }

        return false;
    }

    // Every output whose source is FROM gets TO (Wayfire's idle plug-in does
    // the same for its own timer).
    static void set_source(wf::output_image_source_t from, wf::output_image_source_t to)
    {
        auto config = wf::get_core().output_layout->get_current_configuration();
        bool changed = false;
        for (auto& entry : config)
        {
            if (entry.second.source == from)
            {
                entry.second.source = to;
                changed = true;
            }
        }

        if (changed)
        {
            wf::get_core().output_layout->apply_configuration(config);
        }
    }

    void send(const nlohmann::json& event)
    {
        for (auto c : watchers)
        {
            c->send_json(event);
        }
    }

    // ------------------------------------------------------------ the key --

    wf::signal::connection_t<wf::input_event_signal<wlr_keyboard_key_event>> on_key =
        [this] (wf::input_event_signal<wlr_keyboard_key_event> *ev)
    {
        if (!ev->event)
        {
            return;
        }

        if ((ev->event->keycode == KEY_VOLUMEUP) && !both_held().empty())
        {
            volume_down = ev->event->state == WL_KEYBOARD_KEY_STATE_PRESSED;
            count_both();
            if (volume_down && state.is_down())
            {
                ev->mode = wf::input_event_processing_mode_t::IGNORE;
            }
        }

        if (ev->event->keycode != KEY_POWER)
        {
            only_light(ev);
            return;
        }

        nlohmann::json event;
        if (ev->event->state == WL_KEYBOARD_KEY_STATE_PRESSED)
        {
            event["event"] = "kite-power-key/press";
            event["screen_was_off"] = any_off();
            state.press(ev->event->time_msec);
            light();
        } else
        {
            event["event"]   = "kite-power-key/release";
            event["held_ms"] = state.release(ev->event->time_msec);
        }

        count_both();

        if (!watchers.empty())
        {
            send(event);
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }
    };

    // ----------------------------------------------- the way out of a stuck shell --

    both_keys_t both;
    bool volume_down = false;
    wf::wl_timer<false> both_timer;

    // Looked up when needed: an option_wrapper_t for an option Wayfire never read (a plug-in newer than the
    // session) ends the compositor.
    static std::string both_held()
    {
        auto option = wf::get_core().config.get_option<std::string>("kite-power-key/both_held");
        return option ? option->get_value() : "";
    }

    void count_both()
    {
        switch (both.change(state.is_down(), volume_down))
        {
          case both_keys_t::clock_t::start:
            both_timer.set_timeout(both_keys_t::LONG_MS, [] ()
            {
                auto command = both_held();
                if (!command.empty())
                {
                    wf::get_core().run(command);
                }
            });
            break;

          case both_keys_t::clock_t::stop:
            both_timer.disconnect();
            break;

          default:
            break;
        }
    }

    // ------------------------------------------------ the key that lights --

    // The key that lights a dark screen does nothing else: on the lock page it was typed into the password,
    // in an app into the text. Not the keys that are used without looking (volume, play, brightness).
    void only_light(wf::input_event_signal<wlr_keyboard_key_event> *ev)
    {
        const auto key = ev->event->keycode;
        if (ev->event->state == WL_KEYBOARD_KEY_STATE_PRESSED)
        {
            if (!dark() || works_in_the_dark(key))     // (not while another screen shows something)
            {
                return;
            }

            light();
            wf::get_core().seat->notify_activity(); // somebody is there: the idle times begin again
            swallowed.insert(key);
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        } else if (swallowed.erase(key))
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }
    }

    // ------------------------------------------------------ the screen off --

    void light()
    {
        if (any_off())
        {
            set_source(wf::OUTPUT_IMAGE_SOURCE_DPMS, wf::OUTPUT_IMAGE_SOURCE_SELF);
            state.woke();
            on_activity.disconnect();
            follow_screens();
        }
    }

    wf::signal::connection_t<wf::seat_activity_signal> on_activity = [this] (wf::seat_activity_signal*)
    {
        if (!state.is_off())
        {
            on_activity.disconnect();
            return;
        }

        if (!any_off())
        {
            // Back on already (Wayfire's idle plug-in, a new output).
            state.woke();
            on_activity.disconnect();
            return;
        }

        if (state.wakes(wf::get_current_time()))
        {
            set_source(wf::OUTPUT_IMAGE_SOURCE_DPMS, wf::OUTPUT_IMAGE_SOURCE_SELF);
            on_activity.disconnect();
            follow_screens();
        }
    };

    nlohmann::json state_json()
    {
        nlohmann::json out;
        out["result"]     = "ok";
        out["screen_off"] = any_off();
        out["down"]       = state.is_down();
        return out;
    }

    wf::ipc::method_callback on_screen_off = [this] (nlohmann::json)
    {
        set_source(wf::OUTPUT_IMAGE_SOURCE_SELF, wf::OUTPUT_IMAGE_SOURCE_DPMS);
        state.switched_off(wf::get_current_time());
        if (!on_activity.is_connected())
        {
            wf::get_core().connect(&on_activity);
        }

        follow_screens();

        return state_json();
    };

    wf::ipc::method_callback on_screen_on = [this] (nlohmann::json)
    {
        light();
        return state_json();
    };

    wf::ipc::method_callback on_state = [this] (nlohmann::json)
    {
        return state_json();
    };

    wf::ipc::method_callback_full on_watch = [this] (nlohmann::json, wf::ipc::client_interface_t *client)
    {
        watchers.insert(client);
        return state_json();
    };

    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev) { watchers.erase(ev->client); };
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_power_key_t);
