// kite-mobile-motion: gestures and movement on a phone. docs/PHONE-UX.md says
// what they are, docs/MOTION.md how this is built and how it is tuned,
// docs/MOTION-CONTRACT.md what apps and the shell say to it over the protocol
// kite_motion_v1, and what the shell asks over Wayfire's IPC socket:
//
//   kite-mobile/watch          every change as {"event": "mobile", "what": ...}
//   kite-mobile/launch         an icon was tapped: its app comes out of it
//   kite-mobile/icons          where Home shows which app
//   kite-mobile/home, task-view, back, open, close, zoom, chips, state
//   kite-mobile/frames         how evenly the last movements ran
//
// This file is the plug-in: it listens to Wayfire and to the clients and hands
// on to phone_t (kite-motion-phone.hpp), which is there as long as there is a
// screen. Only for a phone: it takes every window for itself, so it is loaded
// from the phone's own wayfire.ini and never beside kite-animate, kite-place,
// kite-edge, kite-overview or grid.

#include "kite-motion-phone.hpp"
#include "kite-motion-test.hpp"

#include <wayfire/output-layout.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/unstable/wlr-view-events.hpp>

#include <map>
#include <memory>
#include <set>

namespace kite
{
namespace motion
{
/** A window that has not drawn yet is told its size with its very first
 *  configure: an app that draws once for nothing takes a tenth of a second
 *  longer to appear. */
class first_size_t
{
  public:
    first_size_t(wlr_xdg_surface *surface, std::function<wf::output_t*()> output, motion_protocol_t *protocol) :
        surface(surface)
    {
        on_commit.set_callback([this, output, protocol] (void*)
        {
            auto top = this->surface->toplevel;
            auto wo  = output();
            if (!this->surface->initial_commit || !top || !wo)
            {
                return;
            }

            const auto g = wo->get_relative_geometry();
            if (top->parent)
            {
                wlr_xdg_toplevel_set_size(top, g.width, 0);
                return;
            }

            const int h = protocol->find(this->surface->surface) ? g.height : g.height - 36 - 24;
            const int w = std::max(g.width, top->current.min_width);
            wlr_xdg_toplevel_set_size(top, w, (int)std::round(double(h) * w / g.width));
            wlr_xdg_toplevel_set_tiled(top, WLR_EDGE_TOP | WLR_EDGE_BOTTOM | WLR_EDGE_LEFT | WLR_EDGE_RIGHT);
            wlr_xdg_toplevel_set_maximized(top, true);
        });
        on_commit.connect(&surface->surface->events.commit);
    }

  private:
    wlr_xdg_surface *surface;
    wf::wl_listener_wrapper on_commit;
};

class plugin_t : public wf::plugin_interface_t, public motion_listener_t
{
    struct waiting_t
    {
        std::unique_ptr<first_size_t> size;
        wf::wl_listener_wrapper on_map, on_destroy;
    };

    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::unique_ptr<motion_protocol_t> protocol;
    std::unique_ptr<phone_t> phone;
    wf::output_t *output = nullptr;
    std::set<wf::ipc::client_interface_t*> watchers;
    std::map<wlr_xdg_surface*, std::unique_ptr<waiting_t>> waiting;
    std::vector<std::unique_ptr<waiting_t>> done;
    wf::wl_idle_call sweep;
    double virtual_now = -1;

  public:
    void init() override
    {
        auto& core = wf::get_core();
        protocol   = std::make_unique<motion_protocol_t>(core.display, this);
        sweep.set_callback([this] () { done.clear(); });
        core.connect(&on_new_window);
        core.connect(&on_mapped);
        core.connect(&on_pre_unmap);
        core.connect(&on_geometry);
        core.connect(&on_focus);
        core.connect(&on_title);
        core.connect(&on_down);
        core.connect(&on_motion);
        core.connect(&on_up);
        core.connect(&on_test_clock);
        core.output_layout->connect(&on_output);
        core.output_layout->connect(&on_output_goes);
        ipc->connect(&on_client_gone);
        ipc->register_method("kite-mobile/watch", on_watch);
        ipc->register_method("kite-mobile/frames", on_frames);
        for (const auto& name : phone_t::methods())
        {
            wf::ipc::method_callback one = [this, name] (json_t j)
            {
                return phone ? phone->ask(name, j) : wf::ipc::json_error("no screen");
            };
            ipc->register_method("kite-mobile/" + name, one);
        }

        const auto outputs = core.output_layout->get_outputs();
        if (!outputs.empty())
        {
            use(outputs.front());
        }
    }

    /** Clients hold objects of ours, whose requests come into this code. */
    bool is_unloadable() override
    {
        return false;
    }

    void fini() override
    {
        for (const auto& name : phone_t::methods())
        {
            ipc->unregister_method("kite-mobile/" + name);
        }

        ipc->unregister_method("kite-mobile/watch");
        ipc->unregister_method("kite-mobile/frames");
        watchers.clear();
        phone.reset();
        protocol.reset();
        waiting.clear();
        sweep.disconnect();
        done.clear();
    }

    // What surfaces say (motion_listener_t).
    void on_role(motion_surface_t*) override
    {} // looked at when the surface is mapped

    void on_page(motion_surface_t *s) override
    {
        if (phone)
        {
            phone->page_said(s);
        }
    }

    void on_new_frame(motion_surface_t *s) override
    {
        if (phone)
        {
            phone->new_frame(s);
        } else if (s->page_waits)
        {
            s->page_waits = false;
            s->send_page_done(s->page_serial);
        }
    }

    void on_back_kind(motion_surface_t*) override
    {} // looked at when Back begins

    void on_forget_pages(motion_surface_t *s) override
    {
        if (phone)
        {
            phone->forget_pages(s);
        }
    }

    void on_follow_finger(motion_surface_t *s) override
    {
        if (phone)
        {
            phone->follow_finger(s);
        }
    }

    void on_show(motion_surface_t *s, bool in) override
    {
        if (phone)
        {
            phone->show(s, in);
        }
    }

    void on_gone(motion_surface_t *s) override
    {
        if (phone)
        {
            phone->motion_gone(s);
        }
    }

    void first_insets(motion_surface_t *s) override
    {
        s->send_insets({36, 0, 24, 0});
    }

  private:
    void use(wf::output_t *o)
    {
        output = o;
        phone  = std::make_unique<phone_t>(o, *protocol, [this] (const json_t& j)
        {
            for (auto c : watchers)
            {
                c->send_json(j);
            }
        });
        phone->use_clock(virtual_now);
    }

    wf::signal::connection_t<wf::output_added_signal> on_output = [this] (wf::output_added_signal *ev)
    {
        if (!phone)
        {
            use(ev->output);
        }
    };

    wf::signal::connection_t<wf::output_pre_remove_signal> on_output_goes = [this] (wf::output_pre_remove_signal *ev)
    {
        if (ev->output != output)
        {
            return;
        }

        phone.reset();
        output = nullptr;
        for (auto o : wf::get_core().output_layout->get_outputs())
        {
            if (o != ev->output)
            {
                use(o);
                break;
            }
        }
    };

    wf::signal::connection_t<wf::new_xdg_surface_signal> on_new_window = [this] (wf::new_xdg_surface_signal *ev)
    {
        auto s = ev->surface;
        if (!s || !s->surface || waiting.count(s))
        {
            return;
        }

        auto w  = std::make_unique<waiting_t>();
        w->size = std::make_unique<first_size_t>(s, [this] () { return phone ? output : nullptr; }, protocol.get());
        auto gone = [this, s] (void*)
        {
            auto it = waiting.find(s);
            if (it != waiting.end())
            {
                it->second->on_map.disconnect();
                it->second->on_destroy.disconnect();
                it->second->size.reset();
                done.push_back(std::move(it->second)); // this very listener is part of it
                waiting.erase(it);
                sweep.run_once();
            }
        };
        w->on_map.set_callback(gone);
        w->on_destroy.set_callback(gone);
        w->on_map.connect(&s->surface->events.map);
        w->on_destroy.connect(&s->events.destroy);
        waiting[s] = std::move(w);
    };

    wf::signal::connection_t<wf::view_mapped_signal> on_mapped = [this] (wf::view_mapped_signal *ev)
    {
        if (phone)
        {
            phone->mapped(ev->view);
        }
    };

    wf::signal::connection_t<wf::view_pre_unmap_signal> on_pre_unmap = [this] (wf::view_pre_unmap_signal *ev)
    {
        if (phone)
        {
            phone->pre_unmap(ev->view);
        }
    };

    wf::signal::connection_t<wf::view_geometry_changed_signal> on_geometry =
        [this] (wf::view_geometry_changed_signal *ev)
    {
        if (phone)
        {
            phone->geometry_changed(ev->view, ev->old_geometry);
        }
    };

    wf::signal::connection_t<wf::view_focus_request_signal> on_focus = [this] (wf::view_focus_request_signal *ev)
    {
        if (phone)
        {
            phone->focus_request(ev);
        }
    };

    wf::signal::connection_t<wf::view_title_changed_signal> on_title = [this] (wf::view_title_changed_signal *ev)
    {
        if (phone)
        {
            phone->title_changed(ev->view);
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_down_event>> on_down =
        [this] (wf::input_event_signal<wlr_touch_down_event> *ev)
    {
        if (phone && ev->event && ev->event->touch && (ev->mode != wf::input_event_processing_mode_t::IGNORE) &&
            phone->touch_down(ev->event->touch_id, ev->event->time_msec,
                kite::touch::point(ev->event->touch, ev->event->x, ev->event->y)))
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_motion_event>> on_motion =
        [this] (wf::input_event_signal<wlr_touch_motion_event> *ev)
    {
        if (phone && ev->event && ev->event->touch &&
            phone->touch_motion(ev->event->touch_id, ev->event->time_msec,
                kite::touch::point(ev->event->touch, ev->event->x, ev->event->y)))
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_up_event>> on_up =
        [this] (wf::input_event_signal<wlr_touch_up_event> *ev)
    {
        if (phone && ev->event && phone->touch_up(ev->event->touch_id, ev->event->time_msec))
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }
    };

    wf::signal::connection_t<test_clock_signal> on_test_clock = [this] (test_clock_signal *ev)
    {
        virtual_now = ev->now_ms;
        if (phone)
        {
            phone->use_clock(virtual_now);
        }
    };

    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev)
    {
        watchers.erase(ev->client);
    };

    wf::ipc::method_callback_full on_watch = [this] (json_t, wf::ipc::client_interface_t *client)
    {
        if (client)
        {
            watchers.insert(client);
        }

        return phone ? phone->state() : wf::ipc::json_ok();
    };

    wf::ipc::method_callback on_frames = [this] (json_t j)
    {
        return phone ? phone->report(j.is_object() && j.contains("clear") && (j["clear"] == true)) :
               wf::ipc::json_error("no screen");
    };
};
}
}

DECLARE_WAYFIRE_PLUGIN(kite::motion::plugin_t);
