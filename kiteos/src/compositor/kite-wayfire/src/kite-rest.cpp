// kite-rest: what paused apps need from the compositor. On a phone, apps off the
// screen are paused: stopped by the kernel until they are wanted again (kitelife
// in the package kite-mobile decides when; kite-thaw.hpp lets one go on).
//
// - A window that gets the keyboard goes on before it is told so.
// - The clipboard: what an app copied stays in the app until somebody pastes it.
//   When a paste asks for it, the app that has it goes on first; paused, it
//   would leave the other one waiting for ever.
// - Messages for a client that reads nothing pile up in its socket (about 280,
//   whatever their size) and then in 4 kB of libwayland's; at the next one the
//   client is thrown out. A paused app gets few (the screen turns, a monitor
//   comes), but it may be paused for days: 1 MB, taken only when needed.
// - kitelife is told whether the screen is on, whoever switched it.
//
// IPC: kite-rest/watch {}: this connection then receives, at once and at every
//      change, {"event": "kite-rest/screen", "on": bool}
//
// Cost: two small reads when the focus moves; a look at the outputs when their
// layout changes. Nothing runs in between.
#include "kite-power-key-state.hpp"
#include "kite-thaw.hpp"

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view.hpp>

#include <wayland-server-core.h>
#include <wayland-version.h>
#include <wlr/types/wlr_data_device.h>
#include <wlr/types/wlr_seat.h>
#if WF_HAS_XWAYLAND
    #include <wlr/xwayland.h>
#endif

#include <set>
#include <vector>

namespace kite
{
namespace
{
constexpr size_t MAX_BUFFER = 1 << 20;

pid_t pid_of(wayfire_view view)
{
    pid_t pid = 0;
    if (!view)
    {
        return 0;
    }

#if WF_HAS_XWAYLAND
    auto surface = view->get_wlr_surface();
    if (auto xw = surface ? wlr_xwayland_surface_try_from_wlr_surface(surface) : nullptr)
    {
        return xw->pid;
    }
#endif

    if (auto client = view->get_client())
    {
        wl_client_get_credentials(client, &pid, nullptr, nullptr);
    }

    return pid;
}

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
        ipc->connect(&on_client_gone);
        wf::get_core().connect(&on_focus);
        wf::get_core().output_layout->connect(&on_layout);
        on_selection.set_callback([] (void*) { keep_clipboard(); });
        on_selection.connect(&wf::get_core().get_current_seat()->events.set_selection);
        lit = !dark();
    }

    void fini() override
    {
        on_selection.disconnect();
        on_focus.disconnect();
        on_layout.disconnect();
        const auto kept = clipboard_t::all();
        for (auto c : kept)
        {
            delete c;
        }

        ipc->unregister_method("kite-rest/watch");
        watchers.clear();
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::set<wf::ipc::client_interface_t*> watchers;
    wf::wl_listener_wrapper on_selection;
    bool lit = true;

    static void keep_clipboard()
    {
        auto source = wf::get_core().get_current_seat()->selection_source;
        if (!source || !clipboard_t::from_client(source))
        {
            return;
        }

        // Only the client with the keyboard may set the clipboard.
        auto focused = wf::get_core().get_current_seat()->keyboard_state.focused_client;
        pid_t pid    = 0;
        if (focused)
        {
            wl_client_get_credentials(focused->client, &pid, nullptr, nullptr);
        }

        if (pid > 1)
        {
            new clipboard_t(source, pid);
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
        nlohmann::json event;
        event["event"] = "kite-rest/screen";
        event["on"]    = lit;
        for (auto client : watchers)
        {
            client->send_json(event);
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
        [this] (wf::ipc::client_disconnected_signal *ev) { watchers.erase(ev->client); };

    wf::wl_idle_call first;
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_rest_t);
