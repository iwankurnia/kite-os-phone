// The pictures Task view (kite-overview) is made of: what a window or the
// wallpaper shows, drawn once into a texture of its own and then only where
// it changed. While the picture exists its window counts as visible (it keeps
// drawing, although the real one is covered), as in kite-preview.hpp.
//
// A window's picture holds its shadow and title bar too, so a picture at the
// window's own size and place looks exactly like the window: Task view begins
// and ends with that.
#pragma once

#include "kite-overview-layout.hpp"
#include "kite-pixel-grid.hpp"

#include <wayfire/core.hpp>
#include <wayfire/geometry.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/output.hpp>
#include <wayfire/region.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/toplevel-view.hpp>

#include <algorithm>
#include <cmath>
#include <functional>
#include <memory>
#include <vector>

namespace kite
{
namespace overview
{
class capture_t
{
  public:
    virtual ~capture_t()
    {
        children.clear();
        drop();
    }

    capture_t(const capture_t&) = delete;
    capture_t& operator =(const capture_t&) = delete;

    /** The area shown, from the corner origin() on: the texture covers it. */
    rect_t box;

    GLuint tex() const
    {
        return fb.tex;
    }

    int width() const
    {
        return size.width;
    }

    int height() const
    {
        return size.height;
    }

    bool ready() const
    {
        return have;
    }

    bool dirty() const
    {
        return whole || !changes.empty();
    }

    /** Pixels per logical pixel it was drawn at (0: not yet). */
    double resolution() const
    {
        return res;
    }

    /** Draws what has changed (all of it when WANT, the resolution, or the
     *  size has). Needs no GL context; call it outside a painter's pass. */
    void refresh(double want)
    {
        const auto area = this->area();
        auto nodes = this->nodes();
        if (nodes.empty() || (area.width <= 0) || (area.height <= 0) || !shown_on())
        {
            return;
        }

        const int w = std::max(1, (int)std::ceil(area.width * want - 0.01));
        const int h = std::max(1, (int)std::ceil(area.height * want - 0.01));
        if (!whole && changes.empty() && (size == wf::dimensions_t{w, h}))
        {
            place(area);
            return;
        }

        busy    = true;
        resting = false;
        OpenGL::render_begin();
        if (fb.allocate(w, h) || (size != wf::dimensions_t{w, h}))
        {
            whole = true;
        }

        OpenGL::render_end();
        size = {w, h};
        res  = want;
        fb.geometry = area;
        fb.scale    = (float)w / area.width;
        fb.subbuffer.reset();
        fb.wl_transform = WL_OUTPUT_TRANSFORM_NORMAL;
        fb.transform    = glm::mat4(1.0);
        place(area);

        // Made afresh each time: a new subsurface is in it without listening
        // to the scene.
        children.clear();
        auto damaged = [this] (const wf::region_t& region)
        {
            if (busy)
            {
                return;
            }

            if (resting)
            {
                whole = true; // seen when it wakes
                return;
            }

            const auto o = origin();
            wf::region_t local{region};
            local += wf::point_t{-o.x, -o.y};
            const bool first = !dirty();
            changes |= local;
            if (first && changed)
            {
                changed();
            }
        };
        for (auto& n : nodes)
        {
            n->gen_render_instances(children, damaged, shown_on());
        }

        see(true);
        const auto o = origin();
        wf::region_t todo{area};
        if (!whole)
        {
            todo  = changes;
            todo += o;
            todo.expand_edges(1);
            todo &= area;
        }

        whole = false;
        changes.clear();
        wf::scene::render_pass_params_t params;
        params.instances = &children;
        params.target    = fb;
        params.damage    = todo;
        params.background_color = {0.0f, 0.0f, 0.0f, 0.0f};
        wf::scene::run_render_pass(params, wf::scene::RPASS_CLEAR_BACKGROUND);
        have = true;
        busy = false;
    }

    /** What it shows gets no more turns to draw, until wake(). */
    void rest()
    {
        resting = true;
        see(false);
    }

    /** True when it was resting: a frame of the screen then gives its window
     *  the next turn. */
    bool wake()
    {
        if (!resting)
        {
            return false;
        }

        resting = false;
        see(true);
        if (whole && changed)
        {
            changed();
        }

        return true;
    }

    void spoil()
    {
        whole = true;
    }

    /** What it shows has gone: the last picture stays. */
    void freeze()
    {
        children.clear();
        changes.clear();
        whole = false;
    }

    /** Hands the texture over and starts a new one (a wallpaper's old
     *  picture, faded out over the new one). */
    wf::framebuffer_t take()
    {
        wf::framebuffer_t old = fb;
        fb.reset();
        size  = {0, 0};
        have  = false;
        whole = true;
        return old;
    }

  protected:
    explicit capture_t(std::function<void()> changed) : changed(std::move(changed))
    {}

    /** Front first. */
    virtual std::vector<wf::scene::node_ptr> nodes() = 0;
    virtual wf::geometry_t area() = 0; // in the nodes' own coordinates
    virtual wf::point_t origin() = 0;  // what box and the changes are measured from
    virtual wf::output_t *shown_on() = 0;

  private:
    std::function<void()> changed;
    std::vector<wf::scene::render_instance_uptr> children;
    wf::render_target_t fb;
    wf::dimensions_t size{0, 0};
    double res = 0;
    wf::region_t changes;
    bool whole = true, busy = false, have = false, resting = false;

    /** All of it counts as visible (kite-preview.hpp says why), or nothing. */
    void see(bool on)
    {
        for (auto& c : children)
        {
            wf::region_t all;
            if (on)
            {
                all |= area();
            }

            if (shown_on())
            {
                c->compute_visibility(shown_on(), all);
            }
        }
    }

    void place(const wf::geometry_t& area)
    {
        const auto o = origin();
        box = {(double)area.x - o.x, (double)area.y - o.y, (double)area.width, (double)area.height};
    }

    void drop()
    {
        if (fb.fb != (uint32_t)-1)
        {
            OpenGL::render_begin();
            fb.release();
            OpenGL::render_end();
        }
    }
};

/** One window (without its dialogs), measured from its geometry's corner. */
class window_picture_t : public capture_t
{
  public:
    window_picture_t(wayfire_toplevel_view view, std::function<void()> changed) :
        capture_t(std::move(changed)), view(view), ref(view->shared_from_this())
    {}

    const wayfire_toplevel_view view;

  protected:
    std::vector<wf::scene::node_ptr> nodes() override
    {
        return {view->get_surface_root_node()};
    }

    wf::geometry_t area() override
    {
        // The window and its shadow; nothing a window hangs out further than
        // that is part of the picture (a stray subsurface would make it huge).
        const auto g = view->get_geometry();
        const auto b = view->get_surface_root_node()->get_bounding_box();
        const wf::geometry_t most{g.x - 80, g.y - 80, g.width + 160, g.height + 160};
        const auto cut = wf::geometry_intersection(b, most);
        if ((cut.width <= 0) || (cut.height <= 0) || !view->get_output())
        {
            return cut;
        }

        // Cut where the screen's own pixels begin (at 125 % every fourth
        // place): the picture's pixels are then the window's on the screen, and
        // Task view's first and last frame are as sharp as the desktop.
        const int step = pixel_step(view->get_output()->handle->scale);
        auto down = [step] (int v) { return (int)std::floor((double)v / step) * step; };
        auto up   = [step] (int v) { return (int)std::ceil((double)v / step) * step; };
        const int x = down(cut.x), y = down(cut.y);
        return {x, y, up(cut.x + cut.width) - x, up(cut.y + cut.height) - y};
    }

    wf::point_t origin() override
    {
        return wf::origin(view->get_geometry());
    }

    wf::output_t *shown_on() override
    {
        return view->get_output();
    }

  private:
    std::shared_ptr<wf::view_interface_t> ref; // the window's object outlives the picture
};

/** The wallpaper with the desktop's icons, measured from the screen's corner. */
class wallpaper_picture_t : public capture_t
{
  public:
    wallpaper_picture_t(wf::output_t *output, std::function<void()> changed) :
        capture_t(std::move(changed)), output(output)
    {}

  protected:
    std::vector<wf::scene::node_ptr> nodes() override
    {
        return {output->node_for_layer(wf::scene::layer::BOTTOM), output->node_for_layer(wf::scene::layer::BACKGROUND)};
    }

    wf::geometry_t area() override
    {
        return output->get_layout_geometry();
    }

    wf::point_t origin() override
    {
        return wf::origin(output->get_layout_geometry());
    }

    wf::output_t *shown_on() override
    {
        return output;
    }

  private:
    wf::output_t *output;
};
}
}
