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
//
// Cost: one wl_listener per keyboard on its modifiers and keymap events
// (wlroots emits them on modifier keys too; the plug-in only compares two
// numbers then and sends nothing unless the layout changed). Nothing runs
// while no key is pressed.
#include <wayfire/core.hpp>
#include <wayfire/input-device.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>

#include <xkbcommon/xkbcommon.h>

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
        for (auto m : {"state", "set", "next", "watch"})
        {
            ipc->unregister_method(std::string("kite-keyboard/") + m);
        }

        keyboards.clear();
        watchers.clear();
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
        [this] (wf::ipc::client_disconnected_signal *ev) { watchers.erase(ev->client); };

    wf::signal::connection_t<wf::input_device_added_signal> on_device_added =
        [this] (wf::input_device_added_signal *ev)
    {
        add(ev->device->get_wlr_handle());
        changed();
    };
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_keyboard_t);
