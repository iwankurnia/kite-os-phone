// kite-mobile-motion: gestures and movement on a phone. docs/PHONE-UX.md says
// what they are, docs/MOTION.md how this is built and how it is tuned,
// docs/MOTION-CONTRACT.md what apps and the shell say to it over the protocol
// kite_motion_v1, and what the shell asks over Wayfire's IPC socket:
//
//   kite-mobile/watch          every change as {"event": "mobile", "what": ...}
//   kite-mobile/launch         an icon was tapped: its app comes out of it
//   kite-mobile/icons          where Home shows which app
//   kite-mobile/keep           an app ended to save memory stays as a card
//   kite-mobile/home, task-view, back, open, close, zoom, chips, state
//   kite-mobile/frames         how evenly the last movements ran
//
// This file is the plug-in: it listens to Wayfire and to the clients and hands
// on to phone_t (kite-motion-phone.hpp), which is there as long as there is a
// screen. Only for a phone: it takes every window for itself, so it is loaded
// from the phone's own wayfire.ini and never beside kite-animate, kite-place,
// kite-edge, kite-overview or grid.

#include "kite-motion-phone.hpp"
#include "kite-touch-log.hpp"
#include "kite-motion-test.hpp"
#include "kite-sandbox.hpp"

#include <wayfire/output-layout.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/unstable/wlr-view-events.hpp>
#include <wayfire/workspace-set.hpp>

#include <map>
#include <memory>
#include <set>

namespace kite
{
namespace motion
{
/** A window that has not drawn yet is told its size with its very first
 *  configure: an app that draws once for nothing takes a tenth of a second
 *  longer to appear. And when it maps with that size it is taken as it is:
 *  Wayfire would make it fit its idea of the screen first, and wait for that. */
class first_size_t
{
  public:
    first_size_t(wlr_xdg_surface *surface, std::function<wf::output_t*()> output, motion_protocol_t *protocol,
        std::function<void()> gone) : surface(surface)
    {
        on_commit.set_callback([this, output, protocol] (void*)
        {
            auto top = toplevel();
            auto wo  = output();
            if (this->surface->initial_commit && top && wo)
            {
                tell(top, wo->get_relative_geometry(), protocol->find(this->surface->surface));
            }
        });
        // Heard before Wayfire's own listener, which comes after the signal
        // this object is made in.
        on_map.set_callback([this, output, protocol] (void*)
        {
            auto top = toplevel();
            auto wo  = output();
            if (top && wo)
            {
                take(top, wo, protocol->find(this->surface->surface));
            }
        });
        on_destroy.set_callback([gone] (void*) { gone(); });
        on_commit.connect(&surface->surface->events.commit);
        on_map.connect(&surface->surface->events.map);
        on_destroy.connect(&surface->events.destroy);
    }

    void stop()
    {
        on_commit.disconnect();
        on_map.disconnect();
        on_destroy.disconnect();
    }

  private:
    wlr_xdg_surface *surface;
    wf::wl_listener_wrapper on_commit, on_map, on_destroy;

    /** Null for a pop-up, which has its own object in the same place. */
    wlr_xdg_toplevel *toplevel() const
    {
        return surface->role == WLR_XDG_SURFACE_ROLE_TOPLEVEL ? surface->toplevel : nullptr;
    }

    static void tell(wlr_xdg_toplevel *top, const wf::geometry_t& g, bool knows_the_bars)
    {
        if (top->parent)
        {
            wlr_xdg_toplevel_set_size(top, g.width, 0); // a sheet: as high as it likes
            return;
        }

        const int h = knows_the_bars ? g.height : g.height - 36 - 24;
        const int w = std::clamp(top->current.min_width, g.width, std::max(g.width, tuning::WIDEST));
        wlr_xdg_toplevel_set_size(top, w, std::max(0, (int)std::round(double(h) * w / std::max(1, g.width))));
        wlr_xdg_toplevel_set_tiled(top, WLR_EDGE_TOP | WLR_EDGE_BOTTOM | WLR_EDGE_LEFT | WLR_EDGE_RIGHT);
        wlr_xdg_toplevel_set_maximized(top, true);
    }

    static void take(wlr_xdg_toplevel *top, wf::output_t *wo, bool knows_the_bars)
    {
        auto v = wf::toplevel_cast(wf::wl_surface_to_wayfire_view(top->base->surface->resource));
        if (!v || v->is_mapped())
        {
            return;
        }

        wlr_box box;
        wlr_xdg_surface_get_geometry(top->base, &box);
        const auto g = wo->get_relative_geometry();
        const int y  = knows_the_bars ? 0 : 36, h = knows_the_bars ? g.height : g.height - 36 - 24;
        auto& to = v->toplevel()->pending().geometry;
        if (top->parent)
        {
            // A dialog stands at the bottom from the start, where it is seen,
            // not where it is put once the app has answered.
            to.x = 0;
            to.y = std::max(0, g.height - box.height);
            return;
        }

        to.x = (g.width - box.width) / 2;
        to.y = y + (h - box.height) / 2;
        if ((box.width > g.width) || (box.height > g.height))
        {
            // Without a screen it is not cut to one; it gets the screen as it maps.
            v->set_output(nullptr);
        }
    }
};

/** Hears that a touch was taken back (the palm of a hand, the screen going
 *  off) before Wayfire does, who makes a lift of it: a gesture that is taken
 *  back is not one that was let go. */
class touch_cancel_t
{
  public:
    explicit touch_cancel_t(std::function<void(int)> lost) : lost(std::move(lost))
    {
        heard.owner = this;
        heard.link.notify = [] (wl_listener *listener, void *data)
        {
            heard_t *h = wl_container_of(listener, h, link);
            h->owner->lost(static_cast<wlr_touch_cancel_event*>(data)->touch_id);
        };
        wl_list_insert(&wf::get_core().get_wlr_cursor()->events.touch_cancel.listener_list, &heard.link.link);
    }

    ~touch_cancel_t()
    {
        wl_list_remove(&heard.link.link);
    }

    touch_cancel_t(const touch_cancel_t&) = delete;
    touch_cancel_t& operator =(const touch_cancel_t&) = delete;

  private:
    struct heard_t
    {
        touch_cancel_t *owner = nullptr;
        wl_listener link{};
    };

    heard_t heard;
    std::function<void(int)> lost;
};

class plugin_t : public wf::plugin_interface_t, public motion_listener_t
{
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::unique_ptr<sandbox_t> sandbox;
    std::unique_ptr<touch_cancel_t> cancels;
    std::unique_ptr<motion_protocol_t> protocol;
    std::unique_ptr<phone_t> phone;
    wf::output_t *output = nullptr;
    std::set<wf::ipc::client_interface_t*> watchers;
    std::map<wlr_xdg_surface*, std::unique_ptr<first_size_t>> windows;
    std::vector<std::unique_ptr<first_size_t>> done;
    wf::wl_idle_call sweep;
    double virtual_now = -1;

  public:
    void init() override
    {
        auto& core = wf::get_core();
        sandbox    = std::make_unique<sandbox_t>(core.display);
        protocol   = std::make_unique<motion_protocol_t>(core.display, this);
        cancels    = std::make_unique<touch_cancel_t>([this] (int id)
        {
            if (phone)
            {
                phone->touch_lost(id);
            }
        });
        sweep.set_callback([this] () { done.clear(); });
        core.connect(&on_new_window);
        core.connect(&on_mapped);
        core.connect(&on_pre_unmap);
        core.connect(&on_geometry);
        core.connect(&on_focus);
        core.connect(&on_title);
        core.connect(&on_moved);
        core.connect(&on_down);
        core.connect(&on_motion);
        core.connect(&on_up);
        core.connect(&on_test_clock);
        core.connect(&on_test_sandbox);
        core.connect(&on_mouse_moved);
        core.connect(&on_mouse_moved_to);
        core.connect(&on_mouse_button);
        core.hide_cursor(); // a phone has no mouse until one does something
        core.output_layout->connect(&on_output);
        core.output_layout->connect(&on_output_goes);
        ipc->connect(&on_client_gone);
        ipc->register_method("kite-mobile/watch", on_watch);
        ipc->register_method("kite-mobile/frames", on_frames);
        ipc->register_method("kite-mobile/touches", on_touches);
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
        ipc->unregister_method("kite-mobile/touches");
        watchers.clear();
        cancels.reset();
        phone.reset();
        protocol.reset();
        sandbox.reset();
        windows.clear();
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
        phone  = std::make_unique<phone_t>(o, *protocol, *sandbox, [this] (const json_t& j)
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
        if (!s || !s->surface || windows.count(s))
        {
            return;
        }

        windows[s] = std::make_unique<first_size_t>(s, [this] () { return phone ? output : nullptr; }, protocol.get(),
            [this, s] ()
        {
            auto it = windows.find(s);
            if (it != windows.end())
            {
                it->second->stop();
                done.push_back(std::move(it->second)); // this very call comes from it
                windows.erase(it);
                sweep.run_once();
            }
        });
    };

    wf::signal::connection_t<wf::view_mapped_signal> on_mapped = [this] (wf::view_mapped_signal *ev)
    {
        if (auto top = wf::toplevel_cast(ev->view))
        {
            top->disconnect(&on_parent);
            top->connect(&on_parent);
        }

        if (phone)
        {
            phone->mapped(ev->view);
        }
    };

    // Heard of each window for itself.
    wf::signal::connection_t<wf::view_parent_changed_signal> on_parent = [this] (wf::view_parent_changed_signal*)
    {
        if (phone)
        {
            phone->look_for_strays();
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

    wf::signal::connection_t<wf::view_moved_to_wset_signal> on_moved = [this] (wf::view_moved_to_wset_signal *ev)
    {
        if (phone && ev->view && ev->new_wset && ev->old_wset)
        {
            phone->moved_here(ev->view);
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

        if (phone && ev->event && ev->event->touch)
        {
            const auto at = kite::touch::point(ev->event->touch, ev->event->x, ev->event->y);
            if (kite::touch_log_t::wanted() && !phone->secret(at))
            {
                touches.down(ev->event->touch_id, ev->event->time_msec, wf::get_current_time(), at.x, at.y,
                    ev->mode == wf::input_event_processing_mode_t::IGNORE, phone->in_front());
            }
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

        if (ev->event)
        {
            touches.motion(ev->event->touch_id, ev->mode == wf::input_event_processing_mode_t::IGNORE);
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_up_event>> on_up =
        [this] (wf::input_event_signal<wlr_touch_up_event> *ev)
    {
        if (phone && ev->event && phone->touch_up(ev->event->touch_id, ev->event->time_msec))
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }

        if (ev->event)
        {
            touches.up(ev->event->touch_id, ev->event->time_msec, wf::get_current_time());
        }
    };

    // Once a touch pad or a mouse is used, its arrow is there as anywhere.
    void mouse_is_there()
    {
        on_mouse_moved.disconnect();
        on_mouse_moved_to.disconnect();
        on_mouse_button.disconnect();
        wf::get_core().unhide_cursor();
        wf::get_core().set_cursor("default");
    }

    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_motion_event>> on_mouse_moved =
        [this] (wf::input_event_signal<wlr_pointer_motion_event>*) { mouse_is_there(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_motion_absolute_event>> on_mouse_moved_to =
        [this] (wf::input_event_signal<wlr_pointer_motion_absolute_event>*) { mouse_is_there(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_button_event>> on_mouse_button =
        [this] (wf::input_event_signal<wlr_pointer_button_event>*) { mouse_is_there(); };

    wf::signal::connection_t<test_clock_signal> on_test_clock = [this] (test_clock_signal *ev)
    {
        virtual_now = ev->now_ms;
        if (phone)
        {
            phone->use_clock(virtual_now);
        }
    };

    wf::signal::connection_t<test_sandbox_signal> on_test_sandbox = [this] (test_sandbox_signal *ev)
    {
        sandbox->pretend(ev->pid);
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

    /** What became of the last touches (kite-touch-log.hpp). */
    kite::touch_log_t touches;
    wf::ipc::method_callback on_touches = [this] (json_t)
    {
        auto j = wf::ipc::json_ok();
        j["now"]     = wf::get_current_time();
        j["touches"] = touches.json();
        return j;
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
