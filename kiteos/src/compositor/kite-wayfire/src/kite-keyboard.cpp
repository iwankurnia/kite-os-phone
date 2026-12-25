// kite-keyboard: which keyboard layout is in use, for the taskbar's "ENG".
//
// Wayfire 0.9 tells IPC clients nothing about keyboard layouts, and a panel
// never has the keyboard focus that would bring it the layout (wl_keyboard's
// group). This plug-in reads it from the keyboards themselves and tells the
// shell when it changes, by event, never on a timer.
//
// IPC (wayfire's ipc plug-in):
//   kite-keyboard/state  {}: {"index": n, "layouts": ["English (US)", ...]}
//                        (index of the layout in use; names from the keymap)
//   kite-keyboard/set    {"index": n}: use that layout on every keyboard;
//                        answers like state
//   kite-keyboard/next   {}: the next layout (wrapping round); answers like state
//   kite-keyboard/watch  {}: this connection then receives
//                        {"event": "kite-keyboard/changed", "index", "layouts"}
//                        whenever the layout in use or the keymap changes
//   kite-keyboard/taps   {}: this connection then receives
//                        {"event": "kite-keyboard/tap", "view", "app-id",
//                        "x11": the window is an X11 program's} when
//                        one finger's tap on a window ends (under half a
//                        second, not moved), before the app hears of it. The
//                        phone's keyboard opens for a field that was tapped,
//                        not for one a page put the focus into. On a surface
//                        of the shell (Start's search, a password question)
//                        it says "layer": true; never on the keyboard's own.
//                        A moment later "kite-keyboard/field-tap" follows when
//                        the text cursor stands where the tap was: the field
//                        that was tapped had the focus before, so the input
//                        method hears nothing new, and the keyboard comes again.
//                        An app that is busy when it is tapped gives the field
//                        the focus late: it is asked again for five seconds,
//                        until the next touch. (The keyboard itself forgets a tap
//                        after 0.6 s: a page may focus a field by itself.)
//
//   kite-keyboard/field  {}: {"purpose", "hint"} (text-input-v3's numbers) of the
//                        text field with the focus, 0 and 0 without one. Wayfire's
//                        input-method-v1 passes them on with the field's next
//                        change only: wlroots says "enabled" and nothing else for
//                        the commit that enables it. A PIN's field would get
//                        letters until the first key was pressed.
//
// Cost: one wl_listener per keyboard on its modifiers and keymap events
// (wlroots emits them on modifier keys too; the plug-in only compares two
// numbers then and sends nothing unless the layout changed). Nothing runs
// while no key is pressed. Taps are looked at only while somebody listens: a
// few comparisons per touch event, one message per tap.
#include "kite-touch-mark.hpp"

#include <wayfire/core.hpp>
#include <wayfire/input-device.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/util.hpp>

#include <xkbcommon/xkbcommon.h>

#include <cmath>
#include <iterator>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <vector>

namespace kite
{
class kite_keyboard_t : public wf::plugin_interface_t
{
  public:
    void init() override
    {
        ipc->register_method("kite-keyboard/state", [this] (auto) { return state_json(); });
        ipc->register_method("kite-keyboard/set", on_set);
        ipc->register_method("kite-keyboard/next", on_next);
        ipc->register_method("kite-keyboard/watch", on_watch);
        ipc->register_method("kite-keyboard/taps", on_taps);
        ipc->register_method("kite-keyboard/field", [this] (auto) { return field_json(); });
        ipc->connect(&on_client_gone);
        wf::get_core().connect(&on_device_added);
        for (auto& dev : wf::get_core().get_input_devices())
        {
            add(dev->get_wlr_handle());
        }

        last = current();
    }

    void fini() override
    {
        for (auto m : {"state", "set", "next", "watch", "taps", "field"})
        {
            ipc->unregister_method(std::string("kite-keyboard/") + m);
        }

        keyboards.clear();
        watchers.clear();
        tap_watchers.clear();
        after.disconnect();
        again.disconnect();
        listen_for_taps();
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    struct watched_t
    {
        wf::wl_listener_wrapper modifiers, keymap, destroy;
    };

    struct state_t
    {
        int index = -1;
        std::string names;
        bool operator !=(const state_t& o) const
        {
            return index != o.index || names != o.names;
        }
    };

    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::set<wf::ipc::client_interface_t*> watchers;
    std::map<wlr_keyboard*, std::unique_ptr<watched_t>> keyboards;
    std::vector<std::unique_ptr<watched_t>> gone;
    wf::wl_idle_call idle;
    state_t last;

    void add(wlr_input_device *dev)
    {
        if (!dev || (dev->type != WLR_INPUT_DEVICE_KEYBOARD))
        {
            return;
        }

        auto kbd = wlr_keyboard_from_input_device(dev);
        if (keyboards.count(kbd))
        {
            return;
        }

        auto w = std::make_unique<watched_t>();
        w->modifiers.set_callback([this] (void*) { changed(); });
        w->keymap.set_callback([this] (void*) { changed(); });
        w->modifiers.connect(&kbd->events.modifiers);
        w->keymap.connect(&kbd->events.keymap);
        // Forget the keyboard before wlroots frees it (unplugged, or the
        // virtual keyboard of an on-screen keyboard or a test going away).
        w->destroy.set_callback([this, kbd] (void*) { idle_forget(kbd); });
        w->destroy.connect(&dev->events.destroy);
        keyboards[kbd] = std::move(w);
    }

    // Called inside the keyboard's own destroy signal: stop listening now
    // (wlroots frees the signals next), free the listeners after it returns.
    void idle_forget(wlr_keyboard *kbd)
    {
        auto it = keyboards.find(kbd);
        if (it == keyboards.end())
        {
            return;
        }

        it->second->modifiers.disconnect();
        it->second->keymap.disconnect();
        it->second->destroy.disconnect();
        gone.push_back(std::move(it->second));
        keyboards.erase(it);
        idle.run_once([this] () { gone.clear(); changed(); });
    }

    // The keyboard the seat uses now (the last one typed on), else any.
    wlr_keyboard *active()
    {
        auto seat = wf::get_core().get_current_seat();
        auto kbd  = seat ? wlr_seat_get_keyboard(seat) : nullptr;
        if (kbd && kbd->keymap)
        {
            return kbd;
        }

        for (auto& [k, _] : keyboards)
        {
            if (k->keymap)
            {
                return k;
            }
        }

        return nullptr;
    }

    state_t current()
    {
        state_t s;
        auto kbd = active();
        if (!kbd)
        {
            return s;
        }

        s.index = (int)kbd->modifiers.group;
        auto n = xkb_keymap_num_layouts(kbd->keymap);
        for (xkb_layout_index_t i = 0; i < n; i++)
        {
            const char *name = xkb_keymap_layout_get_name(kbd->keymap, i);
            s.names += std::string(name ? name : "") + "\n";
        }

        return s;
    }

    nlohmann::json to_json(const state_t& s)
    {
        nlohmann::json out = wf::ipc::json_ok();
        out["index"]   = s.index;
        out["layouts"] = nlohmann::json::array();
        size_t start = 0, end;
        while ((end = s.names.find('\n', start)) != std::string::npos)
        {
            out["layouts"].push_back(s.names.substr(start, end - start));
            start = end + 1;
        }

        return out;
    }

    nlohmann::json state_json()
    {
        return to_json(current());
    }

    void changed()
    {
        auto now = current();
        if (!(now != last))
        {
            return;
        }

        last = now;
        auto event = to_json(now);
        event.erase("result");
        event["event"] = "kite-keyboard/changed";
        for (auto c : watchers)
        {
            c->send_json(event);
        }
    }

    nlohmann::json use(int index)
    {
        auto kbd = active();
        if (!kbd)
        {
            return wf::ipc::json_error("no keyboard");
        }

        auto n = (int)xkb_keymap_num_layouts(kbd->keymap);
        if ((index < 0) || (index >= n))
        {
            return wf::ipc::json_error("no such layout");
        }

        // Every keyboard, so the next one typed on writes the same letters.
        for (auto& [k, _] : keyboards)
        {
            if (k->keymap && ((int)xkb_keymap_num_layouts(k->keymap) > index))
            {
                wlr_keyboard_notify_modifiers(k, k->modifiers.depressed,
                    k->modifiers.latched, k->modifiers.locked, index);
            }
        }

        changed();
        return state_json();
    }

    wf::ipc::method_callback on_set = [this] (nlohmann::json data)
    {
        WFJSON_EXPECT_FIELD(data, "index", number_integer);
        return use(data["index"].get<int>());
    };

    wf::ipc::method_callback on_next = [this] (nlohmann::json)
    {
        auto kbd = active();
        if (!kbd)
        {
            return wf::ipc::json_error("no keyboard");
        }

        auto n = (int)xkb_keymap_num_layouts(kbd->keymap);
        return use(n > 0 ? ((int)kbd->modifiers.group + 1) % n : 0);
    };

    wf::ipc::method_callback_full on_watch = [this] (nlohmann::json, wf::ipc::client_interface_t *client)
    {
        watchers.insert(client);
        return wf::ipc::json_ok();
    };

    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev)
    {
        watchers.erase(ev->client);
        if (tap_watchers.erase(ev->client))
        {
            listen_for_taps();
        }
    };

    // ---- taps ----
    static constexpr uint32_t TAP_MS = 500;
    static constexpr double TAP_PX   = 12;
    std::set<wf::ipc::client_interface_t*> tap_watchers;
    // after a tap: the app has moved its text cursor by then, or was busy; each after the one before
    static constexpr int AFTER_MS[] = {90, 160, 250, 250, 250, 500, 500, 1000, 2000};
    static constexpr double CURSOR_PX = 20;
    std::set<int> down;
    wf::wl_timer<false> after;
    wf::wl_idle_call again;
    int finger = -1;            // the one that may be a tap, -1: none
    uint32_t since = 0;
    wf::pointf_t from{0, 0};

    void listen_for_taps()
    {
        on_down.disconnect();
        on_motion.disconnect();
        on_up.disconnect();
        finger = -1;
        down.clear();
        if (!tap_watchers.empty())
        {
            wf::get_core().connect(&on_down);
            wf::get_core().connect(&on_motion);
            wf::get_core().connect(&on_up);
        }
    }

    wf::ipc::method_callback_full on_taps = [this] (nlohmann::json, wf::ipc::client_interface_t *client)
    {
        tap_watchers.insert(client);
        listen_for_taps();
        return wf::ipc::json_ok();
    };

    // From the events themselves: of a finger that the compositor keeps for a gesture (Home, Back, a card in Task
    // view) Wayfire does not follow the way.
    wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_down_event>> on_down =
        [this] (wf::post_input_event_signal<wlr_touch_down_event> *ev)
    {
        down.insert(ev->event->touch_id);
        after.disconnect();
        again.disconnect();
        finger = (down.size() == 1) ? ev->event->touch_id : -1;     // a second finger: no tap
        since  = ev->event->time_msec;
        from   = kite::touch::point(ev->event->touch, ev->event->x, ev->event->y);
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_motion_event>> on_motion =
        [this] (wf::input_event_signal<wlr_touch_motion_event> *ev)
    {
        if ((finger >= 0) && (ev->event->touch_id == finger))
        {
            auto at = kite::touch::point(ev->event->touch, ev->event->x, ev->event->y);
            if ((std::abs(at.x - from.x) > TAP_PX) || (std::abs(at.y - from.y) > TAP_PX))
            {
                finger = -1;
            }
        }
    };

    // Before the app hears the lift: its field may ask for the keyboard at once.
    wf::signal::connection_t<wf::input_event_signal<wlr_touch_up_event>> on_up =
        [this] (wf::input_event_signal<wlr_touch_up_event> *ev)
    {
        down.erase(ev->event->touch_id);
        // Where a PIN or a password is typed (the keyboard; the lock screen, which is no view), nobody hears
        // anything: each program that listens would have the time from key to key.
        // (kite-touch's shield may lie over everything)
        auto hit  = kite::touch::find_node_under(from);
        auto view = hit ? wf::node_to_view(hit->node->shared_from_this()) : nullptr;
        if (!view || (view->get_app_id() == "kite-osk"))
        {
            finger = -1;
            return;
        }

        if ((finger < 0) || (ev->event->touch_id != finger))
        {
            return no_tap("moved, or a second finger");
        }

        finger = -1;
        if (ev->mode == wf::input_event_processing_mode_t::IGNORE)
        {
            return no_tap("the compositor's own");
        }

        if (ev->event->time_msec - since > TAP_MS)
        {
            return no_tap("held for " + std::to_string(ev->event->time_msec - since) + " ms");
        }

        nlohmann::json event;
        event["event"] = "kite-keyboard/tap";
        event["view"]  = view ? (int)view->get_id() : 0;
        event["app-id"] = view ? view->get_app_id() : "";
        auto surface   = view ? view->get_wlr_surface() : nullptr;
        event["time"]  = ev->event->time_msec;
        event["layer"] = !view || (wf::toplevel_cast(view) == nullptr);
        event["x11"]   = surface && (wlr_xwayland_surface_try_from_wlr_surface(surface) != nullptr);
        tell_taps(event);
        look_for_field(from, 0);
    };

    void look_for_field(wf::pointf_t at, size_t time)
    {
        if (time >= std::size(AFTER_MS))
        {
            return;
        }

        after.set_timeout(AFTER_MS[time], [this, at, time] ()
        {
            if (cursor_at(at))
            {
                nlohmann::json event;
                event["event"] = "kite-keyboard/field-tap";
                tell_taps(event);
                return;
            }

            // not from inside its own call
            again.run_once([this, at, time] () { look_for_field(at, time + 1); });
        });
    }

    /** For tests: why the keyboard was not told of a tap. */
    void no_tap(const std::string& why)
    {
        nlohmann::json event;
        event["event"] = "kite-keyboard/no-tap";
        event["why"]   = why;
        tell_taps(event);
    }

    void tell_taps(const nlohmann::json& event)
    {
        for (auto c : tap_watchers)
        {
            c->send_json(event);
        }
    }

    nlohmann::json field_json()
    {
        auto out = wf::ipc::json_ok();
        out["purpose"] = out["hint"] = 0;
        wlr_text_input_v3 *input;
        if (auto manager = wf::get_core().protocols.text_input)
        {
            wl_list_for_each(input, &manager->text_inputs, link)
            {
                if (input->current_enabled && input->focused_surface)
                {
                    out["purpose"] = (int)input->current.content_type.purpose;
                    out["hint"]    = (int)input->current.content_type.hint;
                }
            }
        }

        return out;
    }

    // The text cursor of the field with the focus (text-input-v3) is on the line at AT.
    bool cursor_at(wf::pointf_t at)
    {
        auto manager = wf::get_core().protocols.text_input;
        if (!manager)
        {
            return false;
        }

        wlr_text_input_v3 *input;
        wl_list_for_each(input, &manager->text_inputs, link)
        {
            if (!input->current_enabled || !input->focused_surface ||
                (input->current.cursor_rectangle.height <= 0))
            {
                continue;
            }

            auto view = wf::wl_surface_to_wayfire_view(input->focused_surface->resource);
            if (!view)
            {
                continue;
            }

            auto where = view->get_surface_root_node()->to_global({0, 0});
            const auto& box = input->current.cursor_rectangle;
            const double top = where.y + box.y, foot = top + box.height;
            if ((at.y > top - CURSOR_PX) && (at.y < foot + CURSOR_PX))
            {
                return true;
            }
        }

        return false;
    }

    wf::signal::connection_t<wf::input_device_added_signal> on_device_added =
        [this] (wf::input_device_added_signal *ev)
    {
        add(ev->device->get_wlr_handle());
        changed();
    };
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_keyboard_t);
