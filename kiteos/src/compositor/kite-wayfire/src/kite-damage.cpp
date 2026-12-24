// kite-damage: only the part of a window that changed goes to the graphics
// chip, not the whole window (owner, 2026-12-17: parts of DBeaver vanished
// under the pointer).
//
// An app that draws into shared memory (GTK 3, SWT, foot, most small Wayland
// apps) says with each picture which part of it changed. wlroots then copies
// just that part into the window's texture, but only while nobody else holds
// the texture. Wayfire 0.9 holds it for as long as it is on the screen
// (surface_state_t::merge_state) without saying so in n_ignore_locks, as
// wlroots' own scene graph does, so every blinking caret copied the whole
// window (22 MB for a maximised one at 1920 x 1080, scale 1.25).
//
// It showed, too: SWT (DBeaver, Eclipse) paints outside the part it reports.
// A compositor that copies only that part never shows it; the whole copy put
// the stray paint on the screen, and rows, tabs and buttons were gone until
// the next full redraw.
//
// Here: before wlroots applies a commit, a texture held by the surface itself
// and one other, which is Wayfire's node, may be changed in place. Held by
// anyone more, or of another size or format, wlroots makes a new one as
// before. Surfaces that are no view's (cursors, drag icons) are left alone.
//
// Battery: no timer and nothing of its own; one comparison per commit, and
// less copied for every one of them.
#include <map>
#include <memory>
#include <vector>

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view.hpp>

#include "kite-damage-rule.hpp"

namespace kite
{
class damage_t : public wf::plugin_interface_t
{
    // One surface of a view, or a subsurface of one.
    struct watch_t
    {
        wf::wl_listener_wrapper on_client_commit, on_new_subsurface, on_destroy;
    };

    std::map<wlr_surface*, std::unique_ptr<watch_t>> watched;
    std::vector<std::unique_ptr<watch_t>> gone;
    wf::wl_idle_call sweep;

    wf::signal::connection_t<wf::view_mapped_signal> on_view_mapped = [=] (wf::view_mapped_signal *ev)
    {
        watch(ev->view->get_wlr_surface());
    };

  public:
    void init() override
    {
        sweep.set_callback([this] () { gone.clear(); });
        wf::get_core().connect(&on_view_mapped);
        for (auto& view : wf::get_core().get_all_views())
        {
            if (view->is_mapped())
            {
                watch(view->get_wlr_surface());
            }
        }
    }

    void fini() override
    {
        on_view_mapped.disconnect();
        for (auto& [surface, _] : watched)
        {
            if (surface->buffer)
            {
                surface->buffer->n_ignore_locks = 0;
            }
        }

        watched.clear();
        sweep.disconnect();
        gone.clear();
    }

  private:
    void watch(wlr_surface *surface)
    {
        if (!surface || watched.count(surface))
        {
            return;
        }

        auto& w = watched[surface];
        w = std::make_unique<watch_t>();
        // Sent before the commit is applied. Not undone afterwards: the count
        // is read only there, and is set again before the next time.
        w->on_client_commit.set_callback([surface] (void*)
        {
            if (surface->buffer)
            {
                surface->buffer->n_ignore_locks = ignored_locks(surface->buffer->base.n_locks);
            }
        });
        w->on_new_subsurface.set_callback([this] (void *data)
        {
            watch(static_cast<wlr_subsurface*>(data)->surface);
        });
        w->on_destroy.set_callback([this, surface] (void*)
        {
            // Out of the map now (the address may be used again), freed later:
            // this very listener is part of it.
            auto it = watched.find(surface);
            it->second->on_client_commit.disconnect();
            it->second->on_new_subsurface.disconnect();
            it->second->on_destroy.disconnect();
            gone.push_back(std::move(it->second));
            watched.erase(it);
            sweep.run_once();
        });
        w->on_client_commit.connect(&surface->events.client_commit);
        w->on_new_subsurface.connect(&surface->events.new_subsurface);
        w->on_destroy.connect(&surface->events.destroy);

        wlr_subsurface *sub;
        wl_list_for_each(sub, &surface->current.subsurfaces_below, current.link)
        {
            watch(sub->surface);
        }

        wl_list_for_each(sub, &surface->current.subsurfaces_above, current.link)
        {
            watch(sub->surface);
        }
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::damage_t);
