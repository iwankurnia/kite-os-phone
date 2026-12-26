// Small things of the shell that come and go where they stand (role card:
// volume, the power menu, a notification that pops up): they grow from 92 %
// with a fade, away from the edge they stand at, and go the same way quicker.
//
// A card as large as the screen only fades: made smaller, its own edges and what
// lies beside them would be seen.
//
// And the shell's sheets (role sheet on one of its surfaces: a folder, an app's
// menu). No window can be the parent of a dialog there, so they are no sheets of
// an app (kite-motion-phone.hpp), but they move like one: up from the foot, the
// screen behind dimmed, 1:1 with a finger, on the keyboard while that is up.
//
// They lie over everything else and move by themselves, whatever the stage
// does below: each has Wayfire's own transformer while it moves, and once its
// surface has gone a node with its last picture until that is out of sight. The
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

    void move(const rect_t& to, double opacity)
    {
        wf::scene::damage_node(this, get_bounding_box());
        at    = to;
        alpha = opacity;
        wf::scene::damage_node(this, get_bounding_box());
    }

    wf::geometry_t get_bounding_box() override
    {
        return around(at.grown(1));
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

/** The dark over what lies behind a sheet of the shell's. No touch is caught
 *  here: phone_t knows that one beside the sheet puts it away. */
class veil_t : public wf::scene::node_t
{
  public:
    explicit veil_t(wf::geometry_t area) : node_t(false), area(area)
    {}

    double alpha = 0;

    void darken(double to)
    {
        if (std::abs(to - alpha) > 0.001)
        {
            alpha = to;
            wf::scene::damage_node(this, area);
        }
    }

    wf::geometry_t get_bounding_box() override
    {
        return area;
    }

    std::string stringify() const override
    {
        return "kite-mobile-motion veil " + stringify_flags();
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
    wf::geometry_t area;

    class instance_t : public wf::scene::simple_render_instance_t<veil_t>
    {
      public:
        using simple_render_instance_t::simple_render_instance_t;

        void render(const wf::render_target_t& target, const wf::region_t& region) override
        {
            OpenGL::render_begin(target);
            for (const auto& b : region)
            {
                target.logic_scissor(wlr_box_from_pixman_box(b));
                OpenGL::render_rectangle(self->area, wf::color_t{0, 0, 0, self->alpha}, target.get_orthographic_projection());
            }

            OpenGL::render_end();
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

    /** V has been mapped, and lies on top. SHEET: from the foot. */
    void comes(wayfire_view v, bool sheet = false)
    {
        auto p   = std::make_unique<pop_t>();
        p->view  = v->weak_from_this();
        p->sheet = sheet;
        p->grow  = std::make_shared<wf::scene::view_2d_transformer_t>(v);
        p->time.start(time(), calm() ? tuning::PAGE_SWAP_MS : tuning::CARD_IN_MS);
        if (sheet)
        {
            auto surface = v->get_wlr_surface();
            p->height    = surface->current.height;
            p->in.to(p->height, tuning::SHEET);
            if (calm())
            {
                p->in.finish();
                p->grow->alpha = 0;
            }

            // It may become higher or lower while it is there.
            p->on_commit.set_callback([this, surface, one = p.get()] (void*)
            {
                if (surface->current.height != one->height)
                {
                    one->height = surface->current.height;
                    one->in.to(one->leaving ? 0 : one->height, tuning::SHEET);
                    pose(*one);
                    hook();
                }
            });
            p->on_commit.connect(&surface->events.commit);
            if (!veil)
            {
                veil = std::make_shared<veil_t>(output->get_relative_geometry());
                wf::scene::add_front(layer(), veil);
                wf::scene::readd_front(layer(), v->get_root_node());
            }
        } else
        {
            p->grow->alpha = 0;
        }

        pose(*p);
        all.push_back(std::move(p));
        hook();
    }

    /** Before it unmaps. */
    void goes(wayfire_view v, double scale)
    {
        auto node    = v->get_surface_root_node();
        auto picture = std::make_shared<live_t>(output, [node] ()
        {
            return std::vector<wf::scene::node_ptr>{node};
        }, nullptr);
        picture->freeze(scale);
        auto p = std::make_unique<pop_t>();
        if (auto old = find(v))
        {
            // From where it is: it had not come all the way, or a finger has thrown it.
            p->from   = old->sheet ? 1 : old->shown(time());
            p->sheet  = old->sheet;
            p->height = old->height;
            p->in = old->in;
            p->dx = old->dx;
            p->dy = old->dy;
            end(*old);
        }

        if (picture->ready())
        {
            p->box   = picture->box;
            p->ghost = std::make_shared<ghost_t>(picture, painter);
            p->ghost->at = p->box;
            p->time.start(time(), p->sheet && !calm() ? 600 : tuning::CARD_OUT_MS);
            if (p->sheet && !calm())
            {
                p->in.to(0, tuning::SHEET);
            }

            wf::scene::add_front(layer(), p->ghost);
            pose(*p);
            all.push_back(std::move(p));
            hook();
        }

        tidy.run_once();
    }

    /** With its next frame V shows something else: what it shows now fades out over that. */
    void changes(wayfire_view v, double scale)
    {
        auto old = find(v);
        if (!old || old->moves(time()))
        {
            return;
        }

        auto node    = v->get_surface_root_node();
        auto picture = std::make_shared<live_t>(output, [node] ()
        {
            return std::vector<wf::scene::node_ptr>{node};
        }, nullptr);
        picture->freeze(scale);
        if (picture->ready())
        {
            auto p   = std::make_unique<pop_t>();
            p->stays = true;
            p->box   = picture->box;
            p->ghost = std::make_shared<ghost_t>(picture, painter);
            p->ghost->at = p->box;
            p->time.start(time(), tuning::CARD_IN_MS);
            wf::scene::add_front(layer(), p->ghost);
            all.push_back(std::move(p));
            hook();
        }
    }

    bool holds(wayfire_view v)
    {
        return find(v);
    }

    bool is_sheet(wayfire_view v)
    {
        auto p = find(v);
        return p && p->sheet;
    }

    /** A sheet's upper edge on the screen, of what has not been put away. */
    double top(wayfire_view v)
    {
        auto p = find(v);
        return p ? output->get_relative_geometry().height - p->in.value - under : 0;
    }

    double height(wayfire_view v)
    {
        auto p = find(v);
        return p ? p->height : 0;
    }

    /** Under a finger: so far to the right and down from its place. */
    void pull(wayfire_view v, double dx, double dy)
    {
        if (auto p = find(v))
        {
            p->time.stop();
            if (p->sheet)
            {
                p->in.hold(p->height - dy);
            } else
            {
                p->dx.hold(dx);
                p->dy.hold(dy);
            }

            hook();
        }
    }

    /** The finger has let go of it. AWAY: its surface goes in a moment, and it is on its way already. */
    void let_go(wayfire_view v, point_t speed, bool away)
    {
        auto p = find(v);
        if (!p)
        {
            return;
        }

        const auto g = output->get_relative_geometry();
        if (p->sheet)
        {
            p->leaving = away;
            p->in.to(away ? 0 : p->height, tuning::SHEET, -speed.y);
        } else if (!away)
        {
            p->dx.to(0, tuning::MOVE, speed.x);
            p->dy.to(0, tuning::MOVE, speed.y);
        } else if (std::abs(p->dx.value) > std::abs(p->dy.value))
        {
            p->dx.to(std::copysign(g.width, p->dx.value), tuning::MOVE, speed.x);
        } else
        {
            p->dy.to(-g.height * 0.4, tuning::MOVE, speed.y);
        }

        hook();
    }

    /** So much of the screen's foot is the keyboard's: a sheet stands on it. */
    void stand_on(double keyboard)
    {
        if (keyboard != under)
        {
            under = keyboard;
            for (auto& p : all)
            {
                if (p->sheet && !p->over)
                {
                    pose(*p);
                }
            }
        }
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
        bool sheet = false, leaving = false;
        bool stays = false;               // a ghost over what is still there: it only fades
        bool worn  = false, plain = true; // it has its transformer; it stands as it is
        double height = 0;
        spring_t in;     // of a sheet: how much of it is up
        spring_t dx, dy; // of a card: where a finger has it
        wf::wl_listener_wrapper on_commit;

        /** 0 to 1: how much of it is there. */
        double shown(double now) const
        {
            return ghost ? from * (1 - time.eased(now)) : time.eased(now);
        }

        bool moves(double now) const
        {
            return (time.running() && !time.over(now)) || !in.resting() || !dx.resting() || !dy.resting();
        }
    };

    pop_t *find(wayfire_view v)
    {
        for (auto& p : all)
        {
            auto w = p->view.lock();
            if (w && v && !p->over && (w.get() == v.get()))
            {
                return p.get();
            }
        }

        return nullptr;
    }

    std::shared_ptr<wf::scene::floating_inner_node_t> layer() const
    {
        return std::dynamic_pointer_cast<wf::scene::floating_inner_node_t>(output->node_for_layer(wf::scene::layer::OVERLAY));
    }

    double under = 0;
    std::shared_ptr<veil_t> veil;
    double before = 0;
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

    void pose(pop_t& p)
    {
        const auto g   = output->get_relative_geometry();
        const double e = p.shown(time());
        rect_t box = p.box;
        auto v     = p.view.lock();
        if (!p.ghost)
        {
            if (!v)
            {
                return;
            }

            const auto b = v->get_surface_root_node()->get_bounding_box();
            box = {(double)b.x, (double)b.y, (double)b.width, (double)b.height};
        }

        const bool whole  = (box.w >= g.width) && (box.h >= g.height);
        const double size = p.sheet || p.stays || whole || calm() ? 1 : mix(tuning::CARD_FROM, 1.0, e);
        rect_t at    = placed(box, size);
        double alpha = p.sheet && !calm() ? 1 : e;
        if (p.sheet)
        {
            at.y = g.height - p.in.value - under;
            if (veil)
            {
                veil->darken(tuning::SHEET_DIM * (calm() ? e : std::clamp(p.in.value / std::max(1.0, p.height), 0.0, 1.0)));
            }
        } else
        {
            at     = at.moved(p.dx.value, p.dy.value);
            alpha *= 1 - 0.7 * ramp(std::hypot(p.dx.value, p.dy.value), 0, g.width);
        }

        if (p.ghost)
        {
            p.ghost->move(at, alpha);
            return;
        }

        auto node = v->get_transformed_node();
        p.plain   = (size == 1) && (alpha >= 1) && (at.x == box.x) && (at.y == box.y);
        if (!p.worn && !p.plain)
        {
            p.worn = true;
            node->add_transformer(p.grow, wf::TRANSFORMER_HIGHLEVEL, "kite-mobile-motion");
        }

        node->begin_transform_update();
        p.grow->scale_x = p.grow->scale_y = size;
        p.grow->translation_x = at.cx() - box.cx();
        p.grow->translation_y = at.cy() - box.cy();
        p.grow->alpha = alpha;
        node->end_transform_update();
    }

    /** What stands still is Wayfire's alone, without a copy of it in between. */
    void take_off(pop_t& p)
    {
        auto v = p.view.lock();
        if (v && p.worn)
        {
            v->get_transformed_node()->rem_transformer(p.grow);
        }

        p.worn = false;
    }

    void end(pop_t& p)
    {
        if (p.over)
        {
            return;
        }

        p.over = true;
        p.on_commit.disconnect();
        take_off(p);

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
        const double dt  = std::clamp(now - before, 0.0, 50.0) / 1000.0;
        before = now;
        bool moves = false;
        for (auto& p : all)
        {
            if (!p->over)
            {
                for (auto s : {&p->in, &p->dx, &p->dy})
                {
                    s->step(dt);
                }

                pose(*p);
                moves = moves || p->moves(now);
            }
        }

        if (moves)
        {
            output->render->schedule_redraw();
        } else
        {
            tidy.run_once(); // the scene is not changed in the middle of a frame
        }
    };

    void sweep()
    {
        const double now = time();
        bool sheets = false, moves = false;
        for (auto& p : all)
        {
            if (p->ghost && (p->sheet && !calm() ? p->in.resting() : p->time.over(now)))
            {
                end(*p);
            }

            auto v = p->view.lock();
            if (!p->ghost && (!v || !v->is_mapped()))
            {
                p->over = true;
            }

            if (!p->ghost && p->plain && !p->over && !p->moves(now))
            {
                take_off(*p);
            }

            sheets = sheets || (p->sheet && !p->over);
            moves  = moves || (!p->over && p->moves(now));
        }

        // (What stands is kept in mind: a finger may take it, and a sheet stands on the keyboard.)
        all.erase(std::remove_if(all.begin(), all.end(), [] (const std::unique_ptr<pop_t>& p) { return p->over; }),
            all.end());
        if (!sheets && veil)
        {
            wf::scene::damage_node(veil, veil->get_bounding_box());
            wf::scene::remove_child(veil);
            veil.reset();
        }

        if (!moves)
        {
            unhook();
        }
    }

    void hook()
    {
        if (!hooked)
        {
            hooked = true;
            before = time() - 1000 / 60.0; // the first frame has moved by one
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
