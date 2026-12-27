// The first movement after a start is as smooth as the second.
//
// A graphics driver makes the chip's own code for a drawing program when
// something is first drawn with it, once for each way it is used (blended or
// not, onto the screen or into a picture). The first finger along the bottom
// met all of them at once: half a second in a virtual machine, in which the
// compositor heard no finger (2026-12-26). So each is used once, for a few
// pixels, before anybody can see or touch anything: while the sign-in's
// picture (kite-cover) lies over the screen, in its corner under that picture,
// one a frame, so that its ring goes on turning; and into a picture of its own.
// The same for words: the first name over a card in Task view loads the fonts
// and the icon theme (60 ms on a laptop whose disk had not read them yet).
// Without a cover (the plug-in came late, a screen was plugged in) only the latter.
//
// Costs nothing afterwards: node, timer and pictures are gone. What it took is in
// the answer of kite-mobile/frames ("rehearsal").
#pragma once

#include "kite-motion-stage.hpp"

#include <wayfire/core.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/util.hpp>

#include <functional>
#include <memory>

namespace kite
{
namespace motion
{
class rehearsal_t
{
    /** A corner of the screen, over all else but the picture that hides it. */
    class corner_t : public cover_node_t
    {
      public:
        corner_t(wf::output_t *output, std::function<void(const wf::render_target_t&, const wf::geometry_t&)> work) :
            cover_node_t(output), work(std::move(work))
        {}

        void close()
        {
            output = nullptr;
            work   = nullptr;
        }

        wf::geometry_t get_bounding_box() override
        {
            return {0, 0, SIZE, SIZE};
        }

        std::string stringify() const override
        {
            return "kite-mobile-motion rehearsal " + stringify_flags();
        }

        void paint(const wf::render_target_t& target, const wf::region_t&) override
        {
            if (work)
            {
                work(target, get_bounding_box());
            }
        }

      private:
        std::function<void(const wf::render_target_t&, const wf::geometry_t&)> work;
    };

    static constexpr int SIZE = 18;
    static constexpr int WAIT_MS = 5;     // between two, for all else that starts just now
    wf::output_t *output;
    painter_t *painter;
    std::shared_ptr<corner_t> corner;
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    wf::wl_timer<false> next;
    std::function<void()> words; // draws a name and an icon; empty once it has
    int unseen = 0, shown = 0; // the next step: into a picture, and onto the screen under the cover
    double all_ms = 0, most_ms = 0;
    bool done = false, waits = false;

  public:
    rehearsal_t(wf::output_t *output, painter_t *painter, std::function<void()> words) :
        output(output), painter(painter), words(std::move(words))
    {
        // Not before the other plug-ins are there, and the first frame.
        next.set_timeout(1, [this] () { begin(); });
    }

    rehearsal_t(const rehearsal_t&) = delete;
    rehearsal_t& operator =(const rehearsal_t&) = delete;

    ~rehearsal_t()
    {
        stop();
    }

    /** Something moves (an app that opened before all of it was done): not between its frames. */
    void pause()
    {
        next.disconnect();
        if (!done)
        {
            waits = true;
            drop_corner(); // it hides what is under it, and the picture over it may be gone by the end of the movement
        }
    }

    /** Everything stands still again: on with what is left. */
    void go_on()
    {
        if (waits && !done)
        {
            waits = false;
            next.set_timeout(WAIT_MS, [this] () { begin(); });
        }
    }

    void stop()
    {
        next.disconnect();
        drop_corner();
        done = true;
    }

    nlohmann::json report() const
    {
        nlohmann::json j;
        j["done"]    = done;
        j["steps"]   = unseen + shown + (words ? 0 : 1);
        j["of"]      = 2 * painter_t::STEPS + 1;
        j["under_cover"] = shown;
        j["ms"]      = all_ms;
        j["most_ms"] = most_ms;
        return j;
    }

  private:
    void drop_corner()
    {
        if (corner)
        {
            wf::scene::set_node_enabled(corner, false);
            wf::scene::remove_child(corner);
            corner->close();
            corner.reset();
        }
    }

    bool covered()
    {
        auto answer = ipc->call_method("kite-cover/state", nlohmann::json::object());
        return answer.is_object() && answer.contains("covered") && (answer["covered"] == true);
    }

    void begin()
    {
        if (covered() && (shown < painter_t::STEPS))
        {
            corner = std::make_shared<corner_t>(output, [this] (const wf::render_target_t& target, const wf::geometry_t& where)
            {
                on_screen(target, where);
            });
            wf::scene::add_front(output->node_for_layer(wf::scene::layer::OVERLAY), corner);
            wf::scene::set_node_enabled(corner, true);
        }

        step();
    }

    void step()
    {
        if ((shown >= painter_t::STEPS) || !covered())
        {
            drop_corner(); // done, or the picture has gone meanwhile
        }

        if (corner)
        {
            wf::scene::damage_node(corner, corner->get_bounding_box());
            output->render->schedule_redraw();
            next.set_timeout(1000, [this] () { drop_corner(); into_pictures(); }); // a screen that is dark draws nothing
            return;
        }

        into_pictures();
    }

    void into_pictures()
    {
        if (unseen < painter_t::STEPS)
        {
            into_a_picture();
            unseen++;
            next.set_timeout(WAIT_MS, [this] () { into_pictures(); });
            return;
        }

        if (words)
        {
            const double began = clock_ms();
            words();
            took(clock_ms() - began);
            words = nullptr;
        }

        stop();
    }

    /** From inside a frame: nothing of the scene may be changed here. */
    void on_screen(const wf::render_target_t& target, const wf::geometry_t& where)
    {
        if (shown >= painter_t::STEPS)
        {
            return;
        }

        if (covered())
        {
            const double began = clock_ms();
            painter->practise(shown, target, where);
            took(clock_ms() - began);
            shown++;
        } // else it is on its way out, and this would be seen: step() takes the corner away

        if (!waits)
        {
            next.disconnect();
            next.set_timeout(WAIT_MS, [this] () { step(); });
        }
    }

    void into_a_picture()
    {
        const double began = clock_ms();
        wf::render_target_t to;
        OpenGL::render_begin();
        to.allocate(SIZE, SIZE);
        OpenGL::render_end();
        to.geometry = {0, 0, SIZE, SIZE};
        to.scale    = 1;
        to.wl_transform = WL_OUTPUT_TRANSFORM_NORMAL;
        to.transform    = glm::mat4(1.0);
        painter->practise(unseen, to, to.geometry);
        OpenGL::render_begin();
        to.release();
        OpenGL::render_end();
        took(clock_ms() - began);
    }

    void took(double ms)
    {
        all_ms += ms;
        most_ms = std::max(most_ms, ms);
    }
};
}
}
