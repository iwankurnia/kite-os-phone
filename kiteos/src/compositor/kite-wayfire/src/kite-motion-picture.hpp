// The pictures kite-mobile-motion moves: what a window, a shell surface or
// Home shows.
//
// live_t is a surface as it is now. A window that is one surface (every GTK
// app) is not copied at all: its own texture is drawn. One made of several
// (a browser's video) is drawn once into a texture of its own and then only
// where it changed. While it is awake its surface counts as visible and goes
// on drawing; at rest it gets no turns to draw, and costs nothing.
//
// still_t is a copy that stays when its surface goes on or goes away.
//
// Lifetimes: a picture holds the scene's nodes (shared), never a view. When a
// window is about to unmap the plug-in calls freeze(), which copies the last
// picture while the surface still has it; from then on nothing of the window
// is touched any more. Textures of the app are asked for from the node at
// each painting and never kept.
#pragma once

#include "kite-motion-paint.hpp"

#include <wayfire/unstable/wlr-surface-node.hpp>
#include <wayfire/core.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/output.hpp>
#include <wayfire/region.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/view-transform.hpp>
#include <wayfire/view.hpp>

#include <functional>
#include <memory>
#include <optional>
#include <vector>

namespace kite
{
namespace motion
{
inline uint64_t next_id()
{
    static uint64_t last = 0;
    return ++last;
}

/** A texture of our own; frees itself. */
class buffer_t
{
  public:
    wf::render_target_t fb;

    buffer_t() = default;
    buffer_t(const buffer_t&) = delete;
    buffer_t& operator =(const buffer_t&) = delete;

    ~buffer_t()
    {
        release();
    }

    /** True when what was in it is gone. */
    bool allocate(int w, int h)
    {
        OpenGL::render_begin();
        const bool fresh = fb.allocate(std::max(1, w), std::max(1, h));
        OpenGL::render_end();
        return fresh;
    }

    void release()
    {
        if (fb.fb != (uint32_t)-1)
        {
            OpenGL::render_begin();
            fb.release();
            OpenGL::render_end();
        }
    }

    bool empty() const
    {
        return fb.tex == (GLuint)-1;
    }
};

/** Draws INSTANCES (coordinates of AREA) into FB, SCALE pixels a unit. */
inline void render_into(buffer_t& to, std::vector<wf::scene::render_instance_uptr>& instances,
    const wf::geometry_t& area, double scale, wf::region_t damage)
{
    const int w = std::ceil(area.width * scale - 0.01), h = std::ceil(area.height * scale - 0.01);
    if (to.allocate(w, h))
    {
        damage = area;
    }

    to.fb.geometry = area;
    to.fb.scale    = double(w) / area.width;
    to.fb.subbuffer.reset();
    to.fb.wl_transform = WL_OUTPUT_TRANSFORM_NORMAL;
    to.fb.transform    = glm::mat4(1.0);
    wf::scene::render_pass_params_t params;
    params.instances = &instances;
    params.target    = to.fb;
    params.damage    = damage & area;
    params.background_color = {0.0f, 0.0f, 0.0f, 0.0f};
    wf::scene::run_render_pass(params, wf::scene::RPASS_CLEAR_BACKGROUND);
}

/** A copy that stays. */
struct still_t
{
    const uint64_t id = next_id();
    buffer_t buffer;
    rect_t box;          // where it was on the screen
    bool opaque = false;
    double pixels = 1;   // of it, to one logical pixel
};

class live_t
{
  public:
    using nodes_t = std::function<std::vector<wf::scene::node_ptr>()>; // front first
    const uint64_t id = next_id();

    /** CHANGED: something new to see (asked from inside the scene: only note it). */
    live_t(wf::output_t *output, nodes_t nodes, std::function<void()> changed) :
        output(output), nodes(std::move(nodes)), changed(std::move(changed))
    {}

    live_t(const live_t&) = delete;
    live_t& operator =(const live_t&) = delete;

    ~live_t()
    {
        instances.clear();
    }

    /** The place of it all on the screen, the shadow a client draws included. */
    rect_t box;
    uint64_t version = 0;
    /** Since the last take_changes(), on the screen's own coordinates. */
    std::vector<rect_t> changes;

    bool ready() const
    {
        return have;
    }

    bool opaque() const
    {
        return solid;
    }

    double pixels() const
    {
        return density;
    }

    bool frozen() const
    {
        return gone;
    }

    /** It is on the screen: give it turns to draw, and follow what it draws. */
    void wake()
    {
        if (gone || awake)
        {
            return;
        }

        awake = true;
        watch();
    }

    /** Off the screen: no turns. It stays entered on its output, or GTK would
     *  think the scale had changed and draw everything again, twice. */
    void rest()
    {
        if (gone || !awake)
        {
            return;
        }

        awake = false;
        see(false);
        copy.release();
    }

    bool is_awake() const
    {
        return awake;
    }

    /** Brings it up to date; call before painting, outside of a pass. SCALE:
     *  the screen's. */
    void update(double scale)
    {
        if (gone)
        {
            return;
        }

        const auto list = nodes();
        wf::geometry_t area{0, 0, 0, 0};
        bool first = true;
        for (auto& n : list)
        {
            const auto b = n->get_bounding_box();
            if ((b.width <= 0) || (b.height <= 0))
            {
                continue;
            }

            if (first)
            {
                area = b;
            } else
            {
                const int x = std::min(area.x, b.x), y = std::min(area.y, b.y);
                area = {x, y, std::max(area.x + area.width, b.x + b.width) - x,
                    std::max(area.y + area.height, b.y + b.height) - y};
            }

            first = false;
        }

        if (first)
        {
            have = false;
            box  = {};
            return;
        }

        const rect_t now{(double)area.x, (double)area.y, (double)area.width, (double)area.height};
        if (now != box)
        {
            box = now;
            version++;
            changes.clear();
            whole = true;
        }

        if (!instances.empty() && ((list != watched) || (shape_of(list) != shape)))
        {
            // Another surface in it: Home's wallpaper was changed, or a page has begun to glide and its strips lie
            // under it now (kitemobile/strips.py). Nobody tells of a new one, and it would not be painted.
            whole = true;
            watch();
        }

        const double fine = pixels_for(area, scale);
        solid = covered(list, area);
        if (auto t = direct(list))
        {
            density = scale; // an app draws at the screen's scale
            have    = true;
            whole   = false;
            dirty.clear();
            copy.release();
            return;
        }

        if (whole || !dirty.empty() || copy.empty())
        {
            wf::region_t todo = whole || copy.empty() ? wf::region_t{area} : dirty;
            todo.expand_edges(1);
            whole = false;
            dirty.clear();
            busy  = true;
            // Afresh: a new subsurface is in it without listening to the scene.
            if (instances.empty() || !awake)
            {
                watch();
            }

            render_into(copy, instances, area, fine, todo);
            busy = false;
        }

        density = fine;
        have    = true;
    }

    wf::texture_t texture() const
    {
        if (!copy.empty())
        {
            return wf::texture_t{copy.fb.tex};
        }

        if (!gone)
        {
            if (auto t = direct(nodes()))
            {
                return *t;
            }
        }

        return wf::texture_t{(GLuint)-1};
    }

    /** What it shows is about to go: keep the last of it. */
    void freeze(double scale)
    {
        if (gone)
        {
            return;
        }

        const auto list = nodes();
        update(scale);
        if (have && copy.empty() && !box.empty())
        {
            const wf::geometry_t area = around(box);
            if (instances.empty())
            {
                watch();
            }

            busy = true;
            density = pixels_for(area, scale);
            render_into(copy, instances, area, density, area);
            busy = false;
        }

        have = have && !copy.empty();
        gone = true;
        instances.clear();
        watched.clear();
        changed = nullptr;
        nodes   = [] () { return std::vector<wf::scene::node_ptr>{}; };
    }

    /** A copy of it as it is now, 1 / SMALLER of its size. */
    std::unique_ptr<still_t> still(double scale, double smaller = 1)
    {
        update(scale);
        if (!have || box.empty() || gone)
        {
            return nullptr;
        }

        auto s = std::make_unique<still_t>();
        if (instances.empty())
        {
            watch();
        }

        busy = true;
        s->pixels = std::min(scale / smaller, pixels_for(around(box), scale));
        render_into(s->buffer, instances, around(box), s->pixels, around(box));
        busy = false;
        s->box    = box;
        s->opaque = solid;
        return s;
    }

  private:
    wf::output_t *output;
    nodes_t nodes;
    std::function<void()> changed;
    std::vector<wf::scene::render_instance_uptr> instances;
    std::vector<wf::scene::node_ptr> watched; // what the instances are of
    buffer_t copy;
    wf::region_t dirty;
    bool whole = true, busy = false, have = false, solid = false, awake = false, gone = false;
    double density = 1;
    size_t shape   = 0; // which surfaces the instances are of

    static size_t shape_of(const std::vector<wf::scene::node_ptr>& list)
    {
        size_t h = list.size();
        for (auto& n : list)
        {
            h = (h ^ (reinterpret_cast<uintptr_t>(n.get()) >> 4)) * 1099511628211u + shape_of(n->get_children());
        }

        return h;
    }

    /** How fine a copy of AREA is: as the screen, but less for something much
     *  larger than it. A window that cannot be as narrow as the phone is drawn
     *  smaller anyway, and one with parts far outside must not fill the
     *  memory or go past what the graphics chip can hold. */
    double pixels_for(const wf::geometry_t& area, double scale) const
    {
        const auto g = output->get_relative_geometry();
        const double most = tuning::MOST_SCREENS * std::max(1, g.width) * std::max(1, g.height);
        const double all  = std::max(1.0, double(area.width) * area.height);
        const double side = std::max({1, area.width, area.height});
        return std::min(scale * std::min(1.0, std::sqrt(most / all)), tuning::LONGEST / side);
    }

    static std::optional<wf::texture_t> direct(const std::vector<wf::scene::node_ptr>& list)
    {
        if (list.size() != 1)
        {
            return {};
        }

        if (auto node = dynamic_cast<wf::scene::zero_copy_texturable_node_t*>(list.front().get()))
        {
            if (auto t = node->to_texture())
            {
                return t;
            }
        }

        // A window with others under it that cannot be seen: a page at rest keeps its strips there for the next
        // glide (kitemobile/strips.py). Copying all of them for a card would cost a frame, just as a finger takes it.
        std::vector<wf::scene::wlr_surface_node_t*> surfaces;
        gather(list.front(), surfaces);
        auto first = surfaces.empty() ? nullptr : surfaces.front();
        auto top   = first ? first->get_surface() : nullptr;
        if (!top)
        {
            return {};
        }

        const pixman_box32_t all{0, 0, top->current.width, top->current.height};
        const auto box = list.front()->get_bounding_box();
        const bool hides = (pixman_region32_contains_rectangle(&top->opaque_region, &all) == PIXMAN_REGION_IN) &&
            (box.width == top->current.width) && (box.height == top->current.height);
        return hides ? first->to_texture() : std::nullopt;
    }

    /** The surfaces in NODE that are there, the front one first. */
    static void gather(const wf::scene::node_ptr& node, std::vector<wf::scene::wlr_surface_node_t*>& out)
    {
        if (!node->is_enabled())
        {
            return;
        }

        if (auto surface = dynamic_cast<wf::scene::wlr_surface_node_t*>(node.get()))
        {
            out.push_back(surface);
        }

        for (auto& child : node->get_children())
        {
            gather(child, out);
        }
    }

    static bool covered(const std::vector<wf::scene::node_ptr>& list, const wf::geometry_t& area)
    {
        wf::region_t open{area};
        for (auto& n : list)
        {
            if (auto node = dynamic_cast<wf::scene::opaque_region_node_t*>(n.get()))
            {
                open ^= node->get_opaque_region();
            }
        }

        return open.empty();
    }

    void watch()
    {
        instances.clear();
        auto damaged = [this] (const wf::region_t& region)
        {
            if (busy || gone)
            {
                return;
            }

            dirty |= region;
            version++;
            for (const auto& b : region)
            {
                changes.push_back({(double)b.x1, (double)b.y1, double(b.x2 - b.x1), double(b.y2 - b.y1)});
            }

            if (changes.size() > 24)
            {
                changes = {box};
            }

            if (awake && changed)
            {
                changed();
            }
        };
        watched = nodes();
        shape   = shape_of(watched);
        for (auto& n : watched)
        {
            n->gen_render_instances(instances, damaged, output);
        }

        see(awake);
    }

    void see(bool on)
    {
        for (auto& i : instances)
        {
            wf::region_t all;
            if (on)
            {
                all |= wf::geometry_t{-100000, -100000, 200000, 200000};
            }

            i->compute_visibility(output, all);
        }
    }
};
}
}
