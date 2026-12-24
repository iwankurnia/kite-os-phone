// The stage of kite-mobile-motion: one node of the scene, over the whole
// screen and under the status bar, that paints everything while something
// moves. It hides what lies below it (nothing is painted twice, no covered
// window gets turns to draw) and takes no input: a touch goes to where things
// will be. While nothing moves it is off, and an app's window is shown by
// Wayfire itself, straight from its own memory where the screen can do that.
#pragma once

#include "kite-motion-paint.hpp"

#include <wayfire/core.hpp>
#include <wayfire/output.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/scene.hpp>

#include <chrono>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace kite
{
namespace motion
{
inline double clock_ms()
{
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

/** What a frame shows, and where its textures come from. */
struct frame_t
{
    std::vector<item_t> items; // from the bottom up
    // Each holds what it draws, so nothing goes away between putting the
    // frame together and painting it.
    std::map<uint64_t, std::function<wf::texture_t()>> sources;

    wf::texture_t texture(const item_t& i) const
    {
        auto it = sources.find(i.key);
        return it == sources.end() ? wf::texture_t{(GLuint)-1} : it->second();
    }
};

/** A node as large as the screen that hides all below it and has no input. */
class cover_node_t : public wf::scene::node_t
{
  public:
    explicit cover_node_t(wf::output_t *output) : node_t(false), output(output)
    {
        set_enabled(false);
    }

    virtual void paint(const wf::render_target_t& target, const wf::region_t& region) = 0;

    wf::geometry_t get_bounding_box() override
    {
        return output ? output->get_relative_geometry() : wf::geometry_t{0, 0, 0, 0};
    }

    std::optional<wf::scene::input_node_t> find_node_at(const wf::pointf_t&) override
    {
        return {};
    }

    void gen_render_instances(std::vector<wf::scene::render_instance_uptr>& instances,
        wf::scene::damage_callback push_damage, wf::output_t *shown_on) override
    {
        if (output && (!shown_on || (shown_on == output)))
        {
            instances.push_back(std::make_unique<instance_t>(this, push_damage, shown_on));
        }
    }

  protected:
    wf::output_t *output; // null: the plug-in or the output has gone

  private:
    class instance_t : public wf::scene::simple_render_instance_t<cover_node_t>
    {
      public:
        using simple_render_instance_t::simple_render_instance_t;

        void schedule_instructions(std::vector<wf::scene::render_instruction_t>& instructions,
            const wf::render_target_t& target, wf::region_t& damage) override
        {
            const auto all = self->get_bounding_box();
            wf::region_t ours = damage & all;
            if (!ours.empty())
            {
                wf::scene::render_instruction_t i;
                i.instance = this;
                i.target   = target;
                i.damage   = std::move(ours);
                instructions.push_back(std::move(i));
                damage ^= all;
            }
        }

        void render(const wf::render_target_t& target, const wf::region_t& region) override
        {
            self->paint(target, region);
        }

        void compute_visibility(wf::output_t*, wf::region_t& visible) override
        {
            visible ^= self->get_bounding_box();
        }
    };
};

class stage_t : public cover_node_t
{
  public:
    stage_t(wf::output_t *output, painter_t *painter) : cover_node_t(output), painter(painter)
    {}

    frame_t frame;
    double paint_ms   = 0; // the last frame's
    double paint_area = 0; // logical pixels it painted, for the overdraw check

    void close()
    {
        painter = nullptr;
        output  = nullptr;
        frame   = {};
    }

    std::string stringify() const override
    {
        return "kite-mobile-motion stage " + stringify_flags();
    }

    void damage(const std::vector<rect_t>& parts)
    {
        wf::region_t region;
        const auto all = get_bounding_box();
        for (const auto& r : parts)
        {
            region |= wf::geometry_intersection(around(r.grown(0.34)), all);
        }

        if (!region.empty())
        {
            wf::scene::damage_node(this, region);
        }
    }

    void paint(const wf::render_target_t& target, const wf::region_t& region) override
    {
        if (painter)
        {
            const double began = clock_ms();
            paint_area = painter->paint(target, region, frame.items, [this] (const item_t& i) { return frame.texture(i); });
            paint_ms   = clock_ms() - began;
        }
    }

  private:
    painter_t *painter;
};

/** A plain page behind an app that keeps clear of the bars: its colour goes on
 *  under them, and Home below is not painted. */
class page_node_t : public cover_node_t
{
  public:
    using cover_node_t::cover_node_t;

    void close()
    {
        output = nullptr;
    }

    void colour(uint32_t to)
    {
        if (rgb != to)
        {
            rgb = to;
            wf::scene::damage_node(this, get_bounding_box());
        }
    }

    std::string stringify() const override
    {
        return "kite-mobile-motion page " + stringify_flags();
    }

    void paint(const wf::render_target_t& target, const wf::region_t& region) override
    {
        OpenGL::render_begin(target);
        for (const auto& b : region)
        {
            target.logic_scissor(wlr_box_from_pixman_box(b));
            OpenGL::clear({((rgb >> 16) & 255) / 255.0, ((rgb >> 8) & 255) / 255.0, (rgb & 255) / 255.0, 1.0},
                GL_COLOR_BUFFER_BIT);
        }

        OpenGL::render_end();
    }

  private:
    uint32_t rgb = 0xf3f3f3;
};
}
}
