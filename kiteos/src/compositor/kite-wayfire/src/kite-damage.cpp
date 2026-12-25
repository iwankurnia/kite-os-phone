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
// before. The lock screen is no view of Wayfire's and is looked for in its
// layer (2026-12-25); other surfaces of nobody's (cursors, drag icons) are
// left alone.
//
// And what is copied is handed to the driver at once in a while (2026-12-25).
// The driver collects its work until a frame is submitted. While a full-screen
// window or the lock screen goes to the screen by itself (direct scan-out), or
// the screen is off, Wayfire draws none, and every copy, 10 MB for a phone's
// screen, stayed in that collection: 790 MB in eight seconds on Intel's driver,
// all free again with the first flush.
//
// Battery: no timer and nothing of its own; one comparison per commit, and
// less copied for every one of them. A flush with nothing collected does
// nothing.
#include <map>
#include <memory>
#include <vector>

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/unstable/wlr-surface-node.hpp>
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
    unsigned commits = 0;

    wf::signal::connection_t<wf::view_mapped_signal> on_view_mapped = [=] (wf::view_mapped_signal *ev)
    {
        watch(ev->view->get_wlr_surface());
    };

    wf::signal::connection_t<wf::scene::root_node_update_signal> on_scene = [=] (wf::scene::root_node_update_signal *ev)
    {
        if (ev->flags & wf::scene::update_flag::CHILDREN_LIST)
        {
            watch_lock_screen();
        }
    };

  public:
    void init() override
    {
        sweep.set_callback([this] () { gone.clear(); });
        wf::get_core().connect(&on_view_mapped);
        wf::get_core().scene()->connect(&on_scene);
        watch_lock_screen();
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
        on_scene.disconnect();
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
    /** The lock screen's surfaces: one for each screen, in that screen's part of the layer. */
    void watch_lock_screen()
    {
        for (auto& screen : wf::get_core().scene()->layers[(int)wf::scene::layer::LOCK]->get_children())
        {
            for (auto& node : screen->get_children())
            {
                if (auto surface = dynamic_cast<wf::scene::wlr_surface_node_t*>(node.get()))
                {
                    watch(surface->get_surface());
                }
            }
        }
    }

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
        w->on_client_commit.set_callback([this, surface] (void*)
        {
            if (flush_now(++commits))
            {
                OpenGL::render_begin();
                GL_CALL(glFlush());
                OpenGL::render_end();
            }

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
