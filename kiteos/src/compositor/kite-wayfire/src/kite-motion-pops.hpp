// Small things of the shell that come and go where they stand (role card:
// volume, the power menu, a notification that pops up): they grow from 92 %
// with a fade, away from the edge they stand at, and go the same way quicker.
//
// They lie over everything else and move by themselves, whatever the stage
// does below: each has Wayfire's own transformer while it comes, and once its
// surface has gone a node with its last picture until that has faded. The
// frame hook is there only while one of them moves.
#pragma once

#include "kite-motion-paint.hpp"
#include "kite-motion-picture.hpp"
#include "kite-motion-spring.hpp"

#include <wayfire/output.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view-transform.hpp>
#include <wayfire/view.hpp>

#include <functional>
#include <memory>
#include <vector>

namespace kite
{
namespace motion
{
/** The last picture of something that has gone. */
class ghost_t : public wf::scene::node_t
{
  public:
    ghost_t(std::shared_ptr<live_t> picture, painter_t *painter) :
        node_t(false), picture(std::move(picture)), painter(painter)
    {}

    double alpha = 1;
    rect_t at;

    void close()
    {
        painter = nullptr;
    }

    wf::geometry_t get_bounding_box() override
    {
        return around(picture->box.grown(1));
    }

    std::string stringify() const override
    {
        return "kite-mobile-motion ghost " + stringify_flags();
    }

    std::optional<wf::scene::input_node_t> find_node_at(const wf::pointf_t&) override
    {
        return {};
    }

    void gen_render_instances(std::vector<wf::scene::render_instance_uptr>& instances,
        wf::scene::damage_callback push_damage, wf::output_t *shown_on) override
    {
        instances.push_back(std::make_unique<instance_t>(this, push_damage, shown_on));
    }

  private:
    std::shared_ptr<live_t> picture;
    painter_t *painter;

    class instance_t : public wf::scene::simple_render_instance_t<ghost_t>
    {
      public:
        using simple_render_instance_t::simple_render_instance_t;

        void render(const wf::render_target_t& target, const wf::region_t& region) override
        {
            if (!self->painter)
            {
                return;
            }

            item_t i;
            i.kind  = item_t::PICTURE;
            i.key   = 1;
            i.dst   = i.clip = self->at;
            i.alpha = self->alpha;
            i.turn  = 1;
            self->painter->paint(target, region, {i}, [this] (const item_t&) { return self->picture->texture(); });
        }

        wf::scene::direct_scanout try_scanout(wf::output_t*) override
        {
            return wf::scene::direct_scanout::OCCLUSION;
        }
    };
};

class pops_t
{
  public:
    pops_t(wf::output_t *output, painter_t *painter, std::function<double()> time, std::function<bool()> calm) :
        output(output), painter(painter), time(std::move(time)), calm(std::move(calm))
    {
        tidy.set_callback([this] () { sweep(); });
    }

    pops_t(const pops_t&) = delete;
    pops_t& operator =(const pops_t&) = delete;

    ~pops_t()
    {
        tidy.disconnect();
        unhook();
        for (auto& p : all)
        {
            end(*p);
        }
    }

    void comes(wayfire_view v)
    {
        auto p  = std::make_unique<pop_t>();
        p->view = v->weak_from_this();
        p->grow = std::make_shared<wf::scene::view_2d_transformer_t>(v);
        p->grow->alpha = 0;
        v->get_transformed_node()->add_transformer(p->grow, wf::TRANSFORMER_HIGHLEVEL, "kite-mobile-motion");
        p->time.start(time(), calm() ? tuning::PAGE_SWAP_MS : tuning::CARD_IN_MS);
        all.push_back(std::move(p));
        hook();
    }

    /** Before it unmaps. */
    void goes(wayfire_view v, double scale)
    {
        double from = 1;
        for (auto& p : all)
        {
            auto w = p->view.lock();
            if (w && (w.get() == v.get()))
            {
                from = p->time.eased(time()); // it had not come all the way
                end(*p);
            }
        }

        auto node    = v->get_surface_root_node();
        auto picture = std::make_shared<live_t>(output, [node] ()
        {
            return std::vector<wf::scene::node_ptr>{node};
        }, nullptr);
        picture->freeze(scale);
        auto parent = std::dynamic_pointer_cast<wf::scene::floating_inner_node_t>(
            output->node_for_layer(wf::scene::layer::OVERLAY));
        if (picture->ready() && parent)
        {
            auto p   = std::make_unique<pop_t>();
            p->box   = picture->box;
            p->from  = from;
            p->ghost = std::make_shared<ghost_t>(picture, painter);
            pose(*p, from);
            wf::scene::add_front(parent, p->ghost);
            p->time.start(time(), tuning::CARD_OUT_MS);
            all.push_back(std::move(p));
            hook();
        }

        tidy.run_once();
    }

  private:
    struct pop_t
    {
        std::weak_ptr<wf::view_interface_t> view;
        std::shared_ptr<wf::scene::view_2d_transformer_t> grow;
        std::shared_ptr<ghost_t> ghost;
        rect_t box;
        double from = 1;
        tween_t time;
        bool over = false;
    };

    wf::output_t *output;
    painter_t *painter;
    std::function<double()> time;
    std::function<bool()> calm;
    std::vector<std::unique_ptr<pop_t>> all;
    wf::wl_idle_call tidy;
    bool hooked = false;

    /** BOX at SIZE, the side nearest to an edge of the screen staying there. */
    rect_t placed(const rect_t& box, double size) const
    {
        const auto g = output->get_relative_geometry();
        auto r = box.scaled(size);
        const double x = box.cx() / g.width, y = box.cy() / g.height;
        r.x = x < 0.34 ? box.x : (x > 0.66 ? box.right() - r.w : r.x);
        r.y = y < 0.34 ? box.y : (y > 0.66 ? box.bottom() - r.h : r.y);
        return r;
    }

    void pose(pop_t& p, double e)
    {
        const double size = calm() ? 1 : mix(tuning::CARD_FROM, 1.0, e);
        if (p.ghost)
        {
            p.ghost->alpha = e;
            p.ghost->at    = placed(p.box, size);
            wf::scene::damage_node(p.ghost, p.ghost->get_bounding_box());
        } else if (auto v = p.view.lock())
        {
            const auto g = v->get_surface_root_node()->get_bounding_box();
            const rect_t box{(double)g.x, (double)g.y, (double)g.width, (double)g.height};
            const auto at = placed(box, size);
            auto node     = v->get_transformed_node();
            node->begin_transform_update();
            p.grow->scale_x = p.grow->scale_y = size;
            p.grow->translation_x = at.cx() - box.cx();
            p.grow->translation_y = at.cy() - box.cy();
            p.grow->alpha = e;
            node->end_transform_update();
        }
    }

    void end(pop_t& p)
    {
        if (p.over)
        {
            return;
        }

        p.over = true;
        auto v = p.view.lock();
        if (v && p.grow)
        {
            v->get_transformed_node()->rem_transformer(p.grow);
        }

        if (p.ghost)
        {
            wf::scene::damage_node(p.ghost, p.ghost->get_bounding_box());
            wf::scene::remove_child(p.ghost);
            p.ghost->close();
        }
    }

    wf::effect_hook_t on_frame = [this] ()
    {
        const double now = time();
        bool done = false;
        for (auto& p : all)
        {
            if (!p->over)
            {
                const double e = p->time.eased(now);
                pose(*p, p->ghost ? p->from * (1 - e) : e);
                done = done || p->time.over(now);
            }
        }

        output->render->schedule_redraw();
        if (done)
        {
            tidy.run_once(); // the scene is not changed in the middle of a frame
        }
    };

    void sweep()
    {
        const double now = time();
        for (auto& p : all)
        {
            if (p->time.over(now))
            {
                end(*p);
            }
        }

        all.erase(std::remove_if(all.begin(), all.end(), [] (const std::unique_ptr<pop_t>& p) { return p->over; }),
            all.end());
        if (all.empty())
        {
            unhook();
        }
    }

    void hook()
    {
        if (!hooked)
        {
            hooked = true;
            output->render->add_effect(&on_frame, wf::OUTPUT_EFFECT_PRE);
        }

        output->render->schedule_redraw();
    }

    void unhook()
    {
        if (hooked)
        {
            hooked = false;
            output->render->rem_effect(&on_frame);
        }
    }
};
}
}
