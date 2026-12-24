// kite-a11y-keys: Sticky Keys and Slow Keys, as in Windows.
//
// Sticky Keys (`sticky`): Shift, Ctrl, Alt or Super pressed and let go on its
// own stays on for the next key (or the next click): Shift then a gives "A",
// Ctrl then C copies. Pressed twice in a row it locks until it is pressed a
// third time. Several can be latched together (Ctrl, then Shift, then Esc).
// A latched (not locked) modifier is also let go when the keyboard goes to
// another window (Super on its own opens Start: the next letter is a search,
// not Super+letter).
//
// The modifiers are the keyboard's own xkb state: a latched one is put in the
// keyboard's latched mods, a locked one in its locked mods, so the window with
// the keyboard and Wayfire's own key bindings both see it (`wl_keyboard`
// modifiers carry latched and locked mods; Wayfire's bindings use all three).
// A virtual keyboard (an on-screen keyboard, a test tool) sends its whole
// modifier state with every key; the plug-in puts its bits back each time.
//
// Shortcut (`shortcut_sticky`, on by default): Shift pressed five times in a
// row (each within 2 s of the last, nothing else in between), as in Windows.
// With Sticky Keys off it asks first: a `kite-a11y-keys/shortcut` event goes
// to the watchers and the shell shows "Turn on sticky keys?" (its Yes sets the
// option). Nobody watching: it is turned on at once, as before. With Sticky
// Keys on it is turned off at once (Windows does not ask either). The plug-in
// keeps its own changes (`kite-shell-config set kite-a11y-keys sticky ...`).
//
// Two keys together (`off_on_two_keys`, on by default): a key pressed while
// Shift, Ctrl, Alt or Super is held down on the same keyboard means the user
// can hold keys together after all, and Sticky Keys turns off, as Windows'
// "Turn off Sticky Keys when two keys are pressed at the same time".
//
// Sounds (`sound`, on by default): the watchers get a `kite-a11y-keys/sound`
// event when a modifier latches ("latch"), locks ("lock") or is let go by its
// third press ("unlock"), and when the plug-in itself turns Sticky Keys on or
// off ("on", "off"); the shell plays them. A latched modifier used up by the
// next key makes no sound.
//
// Slow Keys (`slow`): a key counts only after it has been held `slow_delay` ms
// (300); a shorter tap is dropped, press and release both. While a key is held
// one timer waits for it; a second key pressed meanwhile takes its place (the
// first is dropped). Accepted keys are handed to Wayfire as if they had just
// been pressed (its own handler, so bindings, input methods and the window get
// them as usual); their release goes through untouched.
//
// What could not be done cleanly in Wayfire 0.9: the plug-in sees a key
// before Wayfire does (`input_event_signal`, which can drop it), but wlroots
// has already counted it as held and, for a real keyboard, updates its xkb
// state after the signal whatever the plug-in says. So with Slow Keys a
// modifier still counts as held from the moment it is pressed (it changes
// nothing until a key that is accepted comes with it), and a dropped key is
// still in wlroots' list of held keys until it is let go.
//
// IPC (wayfire's ipc plug-in):
//   kite-a11y-keys/state  {}: {"sticky", "slow", "slow_delay",
//                         "latched": ["shift", "ctrl", "alt", "super"...],
//                         "locked": [...], "shortcut_sticky",
//                         "off_on_two_keys", "sound",
//                         "waiting": bool (a slow key is held; method only)}
//   kite-a11y-keys/watch  {}: this connection then receives
//                         {"event": "kite-a11y-keys/state", ...as above...,
//                          "reason": "keys"|"options"|"shortcut"|"two_keys"}
//                         whenever any of it changes,
//                         {"event": "kite-a11y-keys/sound",
//                          "sound": "latch"|"lock"|"unlock"|"on"|"off"}
//                         while `sound` is on, and
//                         {"event": "kite-a11y-keys/shortcut", "ask": "sticky"}
//                         when Shift five times should turn Sticky Keys on
//
// Cost: with sticky, slow and shortcut_sticky off, nothing is connected.
// Otherwise one signal handler per key event and per modifier change (a
// comparison or two; with Sticky Keys on, a look at the few keys held); a
// click handler and a focus handler only while a modifier is latched; one
// timer only while a key is held under Slow Keys. Nothing runs while no key is
// pressed. A sound is one small message to the shell.
#include <wayfire/core.hpp>
#include <wayfire/input-device.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>

#include <xkbcommon/xkbcommon.h>
#include <unistd.h>

#include <set>
#include <string>
#include <utility>

namespace kite
{
namespace
{
enum modifier_t
{
    SHIFT = 0,
    CTRL  = 1,
    ALT   = 2,
    SUPER = 3,
    COUNT = 4,
};

constexpr const char *NAMES[COUNT]    = {"shift", "ctrl", "alt", "super"};
constexpr const char *XKB_NAMES[COUNT] = {XKB_MOD_NAME_SHIFT, XKB_MOD_NAME_CTRL, XKB_MOD_NAME_ALT,
    XKB_MOD_NAME_LOGO};
constexpr uint32_t SHIFT_TAP_GAP_MS = 2000;  // five Shift presses, each within this of the last
constexpr int SHIFT_TAPS = 5;
constexpr const char *CONFIG_TOOL = "/usr/bin/kite-shell-config";

// Which of the four modifiers KEYCODE (evdev) is on KBD's keymap, or -1.
int modifier_of(wlr_keyboard *kbd, uint32_t keycode)
{
    if (!kbd || !kbd->keymap)
    {
        return -1;
    }

    const xkb_keysym_t *syms = nullptr;
    const int n = xkb_keymap_key_get_syms_by_level(kbd->keymap, keycode + 8, 0, 0, &syms);
    for (int i = 0; i < n; i++)
    {
        switch (syms[i])
        {
          case XKB_KEY_Shift_L:
          case XKB_KEY_Shift_R:
            return SHIFT;

          case XKB_KEY_Control_L:
          case XKB_KEY_Control_R:
            return CTRL;

          case XKB_KEY_Alt_L:
          case XKB_KEY_Alt_R:
          case XKB_KEY_Meta_L:
          case XKB_KEY_Meta_R:
            return ALT;

          case XKB_KEY_Super_L:
          case XKB_KEY_Super_R:
            return SUPER;

          default:
            break;
        }
    }

    return -1;
}

// The xkb mask of the modifiers in BITS (1 << modifier_t) on KBD's keymap.
xkb_mod_mask_t mask_of(wlr_keyboard *kbd, unsigned bits)
{
    xkb_mod_mask_t mask = 0;
    if (!kbd || !kbd->keymap)
    {
        return 0;
    }

    for (int i = 0; i < COUNT; i++)
    {
        if (bits & (1u << i))
        {
            const auto idx = xkb_keymap_mod_get_index(kbd->keymap, XKB_NAMES[i]);
            if (idx != XKB_MOD_INVALID)
            {
                mask |= (xkb_mod_mask_t)1 << idx;
            }
        }
    }

    return mask;
}

nlohmann::json names_of(unsigned bits)
{
    auto out = nlohmann::json::array();
    for (int i = 0; i < COUNT; i++)
    {
        if (bits & (1u << i))
        {
            out.push_back(NAMES[i]);
        }
    }

    return out;
}

wlr_keyboard *keyboard_of(wlr_input_device *dev)
{
    return (dev && (dev->type == WLR_INPUT_DEVICE_KEYBOARD)) ? wlr_keyboard_from_input_device(dev) : nullptr;
}

// True when one of the four modifiers other than KEYCODE is held down on KBD
// (wlroots has counted KEYCODE's press already).
bool other_modifier_held(wlr_keyboard *kbd, uint32_t keycode)
{
    for (size_t i = 0; i < kbd->num_keycodes; i++)
    {
        if ((kbd->keycodes[i] != keycode) && (modifier_of(kbd, kbd->keycodes[i]) >= 0))
        {
            return true;
        }
    }

    return false;
}
}

class kite_a11y_keys_t : public wf::plugin_interface_t
{
  public:
    void init() override
    {
        sticky.set_callback([this] () { options_changed("options"); });
        slow.set_callback([this] () { options_changed("options"); });
        shortcut.set_callback([this] () { options_changed("options"); });
        slow_delay.set_callback([this] () { send_state("options"); });
        two_keys.set_callback([this] () { send_state("options"); });
        sound.set_callback([this] () { send_state("options"); });
        ipc->register_method("kite-a11y-keys/state", [this] (auto) { return state_json(); });
        ipc->register_method("kite-a11y-keys/watch", on_watch);
        ipc->connect(&on_client_gone);
        options_changed("options");
    }

    void fini() override
    {
        // Let go of everything this plug-in holds on the keyboards.
        latched = locked = 0;
        for (auto& dev : wf::get_core().get_input_devices())
        {
            if (auto kbd = keyboard_of(dev->get_wlr_handle()))
            {
                apply(kbd);
            }
        }

        stop_waiting();
        disconnect_all();
        ipc->unregister_method("kite-a11y-keys/state");
        ipc->unregister_method("kite-a11y-keys/watch");
        watchers.clear();
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    wf::option_wrapper_t<bool> sticky{"kite-a11y-keys/sticky"};
    wf::option_wrapper_t<bool> slow{"kite-a11y-keys/slow"};
    wf::option_wrapper_t<int> slow_delay{"kite-a11y-keys/slow_delay"};
    wf::option_wrapper_t<bool> shortcut{"kite-a11y-keys/shortcut_sticky"};
    wf::option_wrapper_t<bool> two_keys{"kite-a11y-keys/off_on_two_keys"};
    wf::option_wrapper_t<bool> sound{"kite-a11y-keys/sound"};

    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::set<wf::ipc::client_interface_t*> watchers;

    // Sticky Keys: bits are 1 << modifier_t.
    unsigned latched = 0;
    unsigned locked  = 0;
    int alone = -1;              // the modifier held on its own (its release latches it)
    bool clear_after_key = false; // a key was pressed with modifiers latched
    bool applying = false;       // inside our own wlr_keyboard_notify_modifiers

    // The shortcut: Shift presses in a row.
    int shift_taps = 0;
    uint32_t last_shift = 0;

    // Slow Keys: the key being held, the presses dropped (their releases are
    // dropped too), and whether a press is ours (handed to Wayfire again).
    wlr_keyboard *held_kbd = nullptr;
    uint32_t held_key = 0;
    std::set<std::pair<wlr_keyboard*, uint32_t>> dropped;
    wf::wl_timer<false> slow_timer;
    bool injecting = false;

    // What the watchers were last told.
    std::string last_sent;
    std::string toggle_reason; // while the shortcut sets the option

    // ---------------------------------------------------------- options --

    void options_changed(std::string reason)
    {
        if (!toggle_reason.empty())
        {
            reason = toggle_reason;
        }

        if (!sticky)
        {
            alone = -1;
            clear_after_key = false;
            if (latched || locked)
            {
                latched = locked = 0;
                apply_all();
            }
        }

        if (!slow)
        {
            stop_waiting();
            dropped.clear();
        }

        const bool keys = sticky || slow || shortcut;
        if (keys && !on_key.is_connected())
        {
            wf::get_core().connect(&on_key);
            wf::get_core().connect(&on_post_key);
            wf::get_core().connect(&on_device_removed);
        } else if (!keys)
        {
            disconnect_all();
        }

        if (sticky && !on_modifiers.is_connected())
        {
            wf::get_core().connect(&on_modifiers);
        } else if (!sticky)
        {
            on_modifiers.disconnect();
        }

        update_latch_watch();
        send_state(reason);
    }

    void disconnect_all()
    {
        on_key.disconnect();
        on_post_key.disconnect();
        on_modifiers.disconnect();
        on_device_removed.disconnect();
        on_button.disconnect();
        on_focus.disconnect();
    }

    // A click or a change of window lets go of latched modifiers: listened
    // to only while one is latched.
    void update_latch_watch()
    {
        if (latched && !on_button.is_connected())
        {
            wf::get_core().connect(&on_button);
            wf::get_core().connect(&on_focus);
        } else if (!latched)
        {
            on_button.disconnect();
            on_focus.disconnect();
        }
    }

    // ------------------------------------------------------------- keys --

    wf::signal::connection_t<wf::input_event_signal<wlr_keyboard_key_event>> on_key =
        [this] (wf::input_event_signal<wlr_keyboard_key_event> *ev)
    {
        auto kbd = keyboard_of(ev->device);
        if (!kbd || !ev->event || (ev->mode == wf::input_event_processing_mode_t::IGNORE))
        {
            return;
        }

        const auto e = ev->event;
        const bool press = (e->state == WL_KEYBOARD_KEY_STATE_PRESSED);
        if (!injecting && slow)
        {
            if (press)
            {
                // A new press takes the place of one still waiting.
                if (held_kbd)
                {
                    dropped.insert({held_kbd, held_key});
                }

                held_kbd = kbd;
                held_key = e->keycode;
                slow_timer.set_timeout(std::max(1, (int)slow_delay), [this] () { accept_held(); });
                ev->mode = wf::input_event_processing_mode_t::IGNORE;
                return;
            }

            if ((held_kbd == kbd) && (held_key == e->keycode))
            {
                stop_waiting(); // let go too soon: dropped
                ev->mode = wf::input_event_processing_mode_t::IGNORE;
                return;
            }

            if (dropped.erase({kbd, e->keycode}))
            {
                ev->mode = wf::input_event_processing_mode_t::IGNORE;
                return;
            }
        }

        accepted(kbd, e);
    };

    // After the key went to the window: a key typed with latched modifiers
    // lets go of them now.
    wf::signal::connection_t<wf::post_input_event_signal<wlr_keyboard_key_event>> on_post_key =
        [this] (wf::post_input_event_signal<wlr_keyboard_key_event>*)
    {
        if (!clear_after_key)
        {
            return;
        }

        clear_after_key = false;
        if (latched)
        {
            latched = 0;
            apply_all();
            update_latch_watch();
            send_state("keys");
        }
    };

    void accepted(wlr_keyboard *kbd, wlr_keyboard_key_event *e)
    {
        const int mod    = modifier_of(kbd, e->keycode);
        const bool press = (e->state == WL_KEYBOARD_KEY_STATE_PRESSED);

        if (press && shortcut)
        {
            if (mod == SHIFT)
            {
                if ((shift_taps > 0) && (e->time_msec - last_shift > SHIFT_TAP_GAP_MS))
                {
                    shift_taps = 0;
                }

                shift_taps++;
                last_shift = e->time_msec;
                if (shift_taps >= SHIFT_TAPS)
                {
                    shift_taps = 0;
                    alone = -1; // this Shift's release latches nothing
                    shortcut_pressed();
                    return;
                }
            } else
            {
                shift_taps = 0;
            }
        }

        if (!sticky)
        {
            return;
        }

        if (press)
        {
            // A modifier held down while another key is pressed: the user
            // can hold keys together, so Sticky Keys goes off (and with it
            // whatever is latched or locked) before Wayfire sees the key.
            if (two_keys && other_modifier_held(kbd, e->keycode))
            {
                alone = -1;
                clear_after_key = false;
                set_sticky(false, "two_keys");
                return;
            }

            // This keyboard must carry the latched modifiers before Wayfire
            // hands it the key (another keyboard may have latched them).
            if (latched || locked)
            {
                ensure(kbd);
            }

            if (mod >= 0)
            {
                // On its own (nothing else held), its release latches it.
                alone = (kbd->num_keycodes <= 1) ? mod : -1;
            } else
            {
                alone = -1;
                clear_after_key = (latched != 0);
            }

            return;
        }

        if ((mod >= 0) && (mod == alone))
        {
            alone = -1;
            const unsigned bit = 1u << mod;
            const char *what;
            if (locked & bit)
            {
                locked &= ~bit;        // third press: off
                what = "unlock";
            } else if (latched & bit)
            {
                latched &= ~bit;       // second press: locked
                locked  |= bit;
                what = "lock";
            } else
            {
                latched |= bit;        // first press: latched
                what = "latch";
            }

            apply_all();
            update_latch_watch();
            send_state("keys");
            play(what);
        } else if (mod >= 0)
        {
            alone = -1;
        }
    }

    // Slow Keys: held long enough; Wayfire gets the press now.
    void accept_held()
    {
        auto kbd = held_kbd;
        const uint32_t key = held_key;
        held_kbd = nullptr;
        if (!kbd)
        {
            return;
        }

        wlr_keyboard_key_event e{};
        e.time_msec    = wf::get_current_time();
        e.keycode      = key;
        e.update_state = false; // wlroots counted the real press already
        e.state = WL_KEYBOARD_KEY_STATE_PRESSED;
        injecting = true;
        wl_signal_emit_mutable(&kbd->events.key, &e);
        injecting = false;
    }

    void stop_waiting()
    {
        slow_timer.disconnect();
        held_kbd = nullptr;
    }

    wf::signal::connection_t<wf::input_device_removed_signal> on_device_removed =
        [this] (wf::input_device_removed_signal *ev)
    {
        auto kbd = ev->device ? keyboard_of(ev->device->get_wlr_handle()) : nullptr;
        if (!kbd)
        {
            return;
        }

        if (held_kbd == kbd)
        {
            stop_waiting();
        }

        for (auto it = dropped.begin(); it != dropped.end();)
        {
            it = (it->first == kbd) ? dropped.erase(it) : std::next(it);
        }
    };

    // ------------------------------------------------- sticky modifiers --

    // Puts our latched and locked bits into KBD's state (and takes out those
    // no longer ours), keeping everything else (Caps Lock, Num Lock, layout).
    void apply(wlr_keyboard *kbd)
    {
        if (!kbd || !kbd->xkb_state)
        {
            return;
        }

        const auto all = mask_of(kbd, (1u << COUNT) - 1);
        const auto m   = kbd->modifiers;
        const xkb_mod_mask_t want_latched = (m.latched & ~all) | mask_of(kbd, latched);
        const xkb_mod_mask_t want_locked  = (m.locked & ~all) | mask_of(kbd, locked);
        if ((want_latched == m.latched) && (want_locked == m.locked))
        {
            return;
        }

        applying = true;
        wlr_keyboard_notify_modifiers(kbd, m.depressed, want_latched, want_locked, m.group);
        applying = false;
    }

    // Only adds what is missing (a virtual keyboard sent its own state).
    void ensure(wlr_keyboard *kbd)
    {
        if (!kbd || !kbd->xkb_state)
        {
            return;
        }

        const auto m = kbd->modifiers;
        const auto l = mask_of(kbd, latched), k = mask_of(kbd, locked);
        if (((m.latched & l) != l) || ((m.locked & k) != k))
        {
            apply(kbd);
        }
    }

    void apply_all()
    {
        for (auto& dev : wf::get_core().get_input_devices())
        {
            if (auto kbd = keyboard_of(dev->get_wlr_handle()))
            {
                apply(kbd);
            }
        }
    }

    // Emitted by Wayfire before it passes a keyboard's modifiers on to the
    // window: a virtual keyboard's own state would drop ours.
    wf::signal::connection_t<wf::input_event_signal<mwlr_keyboard_modifiers_event>> on_modifiers =
        [this] (wf::input_event_signal<mwlr_keyboard_modifiers_event> *ev)
    {
        if (applying || !(latched || locked))
        {
            return;
        }

        ensure(keyboard_of(ev->device));
    };

    wf::signal::connection_t<wf::post_input_event_signal<wlr_pointer_button_event>> on_button =
        [this] (wf::post_input_event_signal<wlr_pointer_button_event> *ev)
    {
        if (ev->event && (ev->event->state == WL_POINTER_BUTTON_STATE_RELEASED) && latched)
        {
            latched = 0;
            apply_all();
            update_latch_watch();
            send_state("keys");
        }
    };

    wf::signal::connection_t<wf::keyboard_focus_changed_signal> on_focus =
        [this] (wf::keyboard_focus_changed_signal*)
    {
        if (latched)
        {
            latched = 0;
            clear_after_key = false;
            apply_all();
            update_latch_watch();
            send_state("keys");
        }
    };

    // Shift five times: off at once; on only once the user said yes (the
    // shell asks and sets the option), or at once when nobody is there to ask.
    void shortcut_pressed()
    {
        if (sticky)
        {
            set_sticky(false, "shortcut");
        } else if (watchers.empty())
        {
            set_sticky(true, "shortcut");
        } else
        {
            nlohmann::json event;
            event["event"] = "kite-a11y-keys/shortcut";
            event["ask"]   = "sticky";
            broadcast(event);
        }
    }

    void set_sticky(bool on, const std::string& reason)
    {
        auto opt = wf::get_core().config.get_option<bool>("kite-a11y-keys/sticky");
        if (!opt || (opt->get_value() == on))
        {
            return;
        }

        toggle_reason = reason;
        opt->set_value(on); // calls options_changed
        toggle_reason.clear();
        play(on ? "on" : "off");
        // Keep the choice: Settings and the next start read it from there.
        if (access(CONFIG_TOOL, X_OK) == 0)
        {
            wf::get_core().run(std::string(CONFIG_TOOL) + " set kite-a11y-keys sticky " +
                (on ? "true" : "false") + " >/dev/null 2>&1");
        }
    }

    // The shell plays it (`sound` on, someone watching).
    void play(const char *what)
    {
        if (!sound || watchers.empty())
        {
            return;
        }

        nlohmann::json event;
        event["event"] = "kite-a11y-keys/sound";
        event["sound"] = what;
        broadcast(event);
    }

    // -------------------------------------------------------------- IPC --

    nlohmann::json state_json()
    {
        auto out = wf::ipc::json_ok();
        out["sticky"]     = (bool)sticky;
        out["slow"]       = (bool)slow;
        out["slow_delay"] = (int)slow_delay;
        out["shortcut_sticky"] = (bool)shortcut;
        out["off_on_two_keys"] = (bool)two_keys;
        out["sound"]      = (bool)sound;
        out["latched"]    = names_of(latched);
        out["locked"]     = names_of(locked);
        out["waiting"]    = (held_kbd != nullptr);
        return out;
    }

    void send_state(const std::string& reason)
    {
        auto event = state_json();
        event.erase("result");
        event.erase("waiting"); // not worth an event on every key
        const auto key = event.dump();
        if (key == last_sent)
        {
            return;
        }

        last_sent = key;
        event["event"]  = "kite-a11y-keys/state";
        event["reason"] = reason;
        broadcast(event);
    }

    void broadcast(const nlohmann::json& event)
    {
        for (auto c : watchers)
        {
            c->send_json(event);
        }
    }

    wf::ipc::method_callback_full on_watch = [this] (nlohmann::json, wf::ipc::client_interface_t *client)
    {
        watchers.insert(client);
        return state_json();
    };

    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev) { watchers.erase(ev->client); };
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_a11y_keys_t);
