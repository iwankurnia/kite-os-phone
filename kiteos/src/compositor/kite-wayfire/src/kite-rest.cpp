// kite-rest: what paused apps need from the compositor. On a phone, apps off the
// screen are paused: stopped by the kernel until they are wanted again (kitelife
// in the package kite-mobile decides when; kite-thaw.hpp lets one go on).
//
// - A window that gets the keyboard goes on before it is told so.
// - The clipboard: what an app copied stays in the app until somebody pastes it.
//   When a paste asks for it, the app that has it goes on first; paused, it
//   would leave the other one waiting for ever. The same for what is dragged. An
//   X11 program's clipboard goes through Xwayland, where nothing can be put in
//   between: kitelife is told who has it, and does not pause that one.
// - Messages for a client that reads nothing pile up in its socket (about 280,
//   whatever their size) and then in 4 kB of libwayland's; at the next one the
//   client is thrown out. A paused app gets few (the screen turns, a monitor
//   comes), but it may be paused for days: 1 MB, taken only when needed.
// - kitelife is told whether the screen is on, whoever switched it. A touch screen
//   it had switched off with the screen is on again from here, without waiting
//   for it.
// - A program that keeps the screen on (a video) does so while it can be seen: the
//   protocol says so, Wayfire counts them all. An app that went Home with its
//   video would keep the screen on for as long as it lives, paused or not.
//
// IPC: kite-rest/watch {}: this connection then receives, at once and at every
//      change, {"event": "kite-rest/screen", "on": bool} and
//      {"event": "kite-rest/clipboard", "pid": N}, the X11 program that has the
//      clipboard, 0 for none
//      kite-rest/hidden {"pids": [N]}: the windows of these processes cannot be
//      seen. Forgotten when nobody watches any more.
//
// Cost: two small reads when the focus moves; a look at the outputs when their
// layout changes. Nothing runs in between.
#include "kite-power-key-state.hpp"
#include "kite-thaw.hpp"
#include "kite-view-pid.hpp"

#include <wayfire/core.hpp>
#include <wayfire/idle.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>
#include <wayfire/util/log.hpp>
#include <wayfire/view.hpp>

#include <wayland-server-core.h>
#include <wayland-version.h>
#include <wlr/types/wlr_data_device.h>
#include <wlr/types/wlr_idle_inhibit_v1.h>
#include <wlr/types/wlr_seat.h>

#include <algorithm>
#include <fcntl.h>
#include <filesystem>
#include <list>
#include <optional>
#include <set>
#include <vector>

namespace kite
{
namespace
{
constexpr size_t MAX_BUFFER = 1 << 20;

// A client's clipboard offer with its "send" replaced by ours. wlroots 0.18 keeps
// the functions of a client's source in the source itself, right behind the
// public part (types/data_device.h: struct wlr_client_data_source); that place is
// also how such a source is told from Xwayland's and from wl-copy's, which are
// left alone.
struct clipboard_t
{
    wlr_data_source *source;
    const wlr_data_source_impl *original;
    wlr_data_source_impl ours;
    pid_t owner;
    wl_listener destroyed;

    static bool from_client(wlr_data_source *source)
    {
        return (const void*)source->impl == (const void*)(source + 1);
    }

    static std::set<clipboard_t*>& all()
    {
        static std::set<clipboard_t*> kept;
        return kept;
    }

    static void send(wlr_data_source *source, const char *mime, int32_t fd)
    {
        for (auto c : all())
        {
            if (c->source == source)
            {
                thaw(c->owner);
                c->original->send(source, mime, fd);
                return;
            }
        }

        close(fd); // cannot happen: the source would not have our functions
    }

    clipboard_t(wlr_data_source *source, pid_t owner) :
        source(source), original(source->impl), ours(*source->impl), owner(owner)
    {
        ours.send = send;
        source->impl     = &ours;
        destroyed.notify = [] (wl_listener *listener, void*)
        {
            clipboard_t *self = wl_container_of(listener, self, destroyed);
            delete self;
        };
        wl_signal_add(&source->events.destroy, &destroyed);
        all().insert(this);
    }

    ~clipboard_t()
    {
        source->impl = original; // wlroots calls its own "destroy" right after
        wl_list_remove(&destroyed.link);
        all().erase(this);
    }

    clipboard_t(const clipboard_t&) = delete;
    clipboard_t& operator =(const clipboard_t&) = delete;
};

pid_t pid_of(wl_client *client)
{
    pid_t pid = 0;
    if (client)
    {
        wl_client_get_credentials(client, &pid, nullptr, nullptr);
    }

    return pid;
}

// The touch screen that kitelife switched off with the screen.
void touch_on()
{
    std::error_code e;
    for (std::filesystem::directory_iterator at("/sys/class/input", e), end; !e && at != end; at.increment(e))
    {
        const int fd = at->path().filename().string().rfind("input", 0) == 0 ?
            open((at->path() / "inhibited").c_str(), O_RDWR | O_CLOEXEC) : -1;
        if (fd < 0)
        {
            continue;
        }

        char state = '0';
        if ((pread(fd, &state, 1, 0) == 1) && (state == '1') && (pwrite(fd, "0", 1, 0) != 1))
        {
            LOGW("kite-rest: a touch screen stays off");
        }

        close(fd);
    }
}
}

class kite_rest_t : public wf::plugin_interface_t
{
  public:
    void init() override
    {
#if WAYLAND_VERSION_MAJOR > 1 || WAYLAND_VERSION_MINOR >= 23
        wl_display_set_default_max_buffer_size(wf::get_core().display, MAX_BUFFER);
#endif
        ipc->register_method("kite-rest/watch", on_watch);
        ipc->register_method("kite-rest/hidden", on_hidden);
        ipc->connect(&on_client_gone);
        wf::get_core().connect(&on_focus);
        wf::get_core().output_layout->connect(&on_layout);
        on_selection.set_callback([this] (void*) { keep_clipboard(); });
        on_selection.connect(&wf::get_core().get_current_seat()->events.set_selection);
        on_drag.set_callback([] (void *data)
        {
            auto drag = static_cast<wlr_drag*>(data);
            keep(drag->source, drag->seat_client ? kite::pid_of(drag->seat_client->client) : 0);
        });
        on_drag.connect(&wf::get_core().get_current_seat()->events.start_drag);
        lit = !dark();

        auto manager = wf::get_core().protocols.idle_inhibit;
        wlr_idle_inhibitor_v1 *inhibitor;
        wl_list_for_each(inhibitor, &manager->inhibitors, link)
        {
            take_over(inhibitor);
        }

        // Wayfire's own listener was there first and has just counted it.
        on_inhibitor.set_callback([this] (void *data) { take_over(static_cast<wlr_idle_inhibitor_v1*>(data)); });
        on_inhibitor.connect(&manager->events.new_inhibitor);
    }

    void fini() override
    {
        on_selection.disconnect();
        on_drag.disconnect();
        on_inhibitor.disconnect();
        inhibitors.clear();
        on_focus.disconnect();
        on_layout.disconnect();
        const auto kept = clipboard_t::all();
        for (auto c : kept)
        {
            delete c;
        }

        ipc->unregister_method("kite-rest/watch");
        ipc->unregister_method("kite-rest/hidden");
        watchers.clear();
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::set<wf::ipc::client_interface_t*> watchers;
    wf::wl_listener_wrapper on_selection, on_drag, on_inhibitor;
    bool lit = true;
    pid_t x_clipboard = 0;

    // Somebody who keeps the screen on, and whether that counts now.
    struct inhibitor_t
    {
        pid_t pid;
        std::optional<wf::idle_inhibitor_t> counts;
        wf::wl_listener_wrapper gone;
    };

    std::list<inhibitor_t> inhibitors;
    std::set<pid_t> hidden;

    void take_over(wlr_idle_inhibitor_v1 *inhibitor)
    {
        auto& mine = inhibitors.emplace_back();
        mine.pid = kite::pid_of(wl_resource_get_client(inhibitor->resource));
        if (!hidden.count(mine.pid))
        {
            mine.counts.emplace();
        }

        // Wayfire's own entry for it goes as if the program had given it up.
        wl_signal_emit_mutable(&inhibitor->events.destroy, inhibitor);
        mine.gone.set_callback([this, &mine] (void*)
        {
            auto i = std::find_if(inhibitors.begin(), inhibitors.end(), [&] (auto& other) { return &other == &mine; });
            std::list<inhibitor_t> last;            // this very function goes with it, at the end
            last.splice(last.begin(), inhibitors, i);
        });
        mine.gone.connect(&inhibitor->events.destroy);
    }

    void hide(std::set<pid_t> pids)
    {
        hidden = std::move(pids);
        for (auto& i : inhibitors)
        {
            const bool wanted = !hidden.count(i.pid);
            if (wanted && !i.counts)
            {
                i.counts.emplace();
            } else if (!wanted)
            {
                i.counts.reset();
            }
        }
    }

    static bool keep(wlr_data_source *source, pid_t owner)
    {
        if (!source || !clipboard_t::from_client(source))
        {
            return false;
        }

        if (owner > 1)
        {
            new clipboard_t(source, owner);
        }

        return true;
    }

    void keep_clipboard()
    {
        // Only the client with the keyboard may set the clipboard.
        auto seat    = wf::get_core().get_current_seat();
        auto focused = seat->keyboard_state.focused_client;
        pid_t x11    = 0;
        if (!keep(seat->selection_source, focused ? kite::pid_of(focused->client) : 0) && seat->selection_source)
        {
#if WF_HAS_XWAYLAND
            auto surface = seat->keyboard_state.focused_surface;
            auto window  = surface ? wlr_xwayland_surface_try_from_wlr_surface(surface) : nullptr;
            x11 = window ? window->pid : 0;
#endif
        }

        if (x11 != x_clipboard)
        {
            x_clipboard = x11;
            tell();
        }
    }

    static bool dark()
    {
        std::vector<source_t> sources;
        for (auto& [_, state] : wf::get_core().output_layout->get_current_configuration())
        {
            sources.push_back(state.source == wf::OUTPUT_IMAGE_SOURCE_SELF ? source_t::self :
                state.source == wf::OUTPUT_IMAGE_SOURCE_DPMS ? source_t::dpms :
                state.source == wf::OUTPUT_IMAGE_SOURCE_NONE ? source_t::none :
                state.source == wf::OUTPUT_IMAGE_SOURCE_MIRROR ? source_t::mirror : source_t::other);
        }

        return screens_dark(sources);
    }

    void tell()
    {
        nlohmann::json screen, clipboard;
        screen["event"]    = "kite-rest/screen";
        screen["on"]       = lit;
        clipboard["event"] = "kite-rest/clipboard";
        clipboard["pid"]   = x_clipboard;
        for (auto client : watchers)
        {
            client->send_json(screen);
            client->send_json(clipboard);
        }
    }

    wf::signal::connection_t<wf::keyboard_focus_changed_signal> on_focus =
        [] (wf::keyboard_focus_changed_signal *ev)
    {
        thaw(pid_of(wf::node_to_view(ev->new_focus)));
    };

    wf::signal::connection_t<wf::output_layout_configuration_changed_signal> on_layout =
        [this] (wf::output_layout_configuration_changed_signal*)
    {
        if (lit == dark())
        {
            lit = !lit;
            if (lit)
            {
                touch_on();
            }

            tell();
        }
    };

    wf::ipc::method_callback_full on_watch = [this] (nlohmann::json, wf::ipc::client_interface_t *client)
    {
        watchers.insert(client);
        // After the answer to this call; the others hear it once more, no harm.
        first.run_once([this] () { tell(); });
        return wf::ipc::json_ok();
    };

    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev)
    {
        if (watchers.erase(ev->client) && watchers.empty())
        {
            hide({});
        }
    };

    wf::ipc::method_callback on_hidden = [this] (nlohmann::json data)
    {
        if (!data.contains("pids") || !data["pids"].is_array())
        {
            return wf::ipc::json_error("kite-rest/hidden wants \"pids\", a list of numbers");
        }

        std::set<pid_t> pids;
        for (auto& pid : data["pids"])
        {
            if (pid.is_number_integer())
            {
                pids.insert(pid.get<pid_t>());
            }
        }

        hide(std::move(pids));
        return wf::ipc::json_ok();
    };

    wf::wl_idle_call first;
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_rest_t);
