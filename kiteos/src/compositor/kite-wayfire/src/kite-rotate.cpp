// kite-rotate: the screen turns with an animation (owner, 2026-12-10: "smooth
// animation", turn and fade, like a phone or tablet) instead of jumping.
//
// The shell (kiteshell/tablet.py) asks over IPC, just before it turns a screen:
//
//   kite-rotate/prepare {"output": "eDP-1"}
//
// The next frame of that output is copied (the picture as it is before the
// turn); the shell then sets the output's new transform. When Wayfire
// applies it (output_configuration_changed_signal with the transform
// changed), the plug-in draws the turn over `duration` ms: the old picture
// turns to the new orientation, shrinking to fit and fading out, while the
// new (live) picture turns into place, growing and fading in (kite-turn.hpp).
// A prepare with no turn following within 1.5 s is forgotten.
//
// The turn begins when what is on the screen has drawn itself for the new
// shape, 0.6 s later at most; until then the old picture stands (2026-12-26). It
// began at once, and on a computer that needs a fifth of a second for that one
// saw half a screen of nothing turn into place.
//
// Options (kite-shell-config, live): duration (ms), direction (1 or -1: which
// way the pictures turn) and invert_y (the copied pictures drawn upside down
// by the GL convention of the framebuffer, if a computer needs it).
//
// Battery: nothing at all between turns (no hook, no timer); during a turn,
// a frame on every refresh for `duration` ms, then the hook goes.

#include "kite-turn.hpp"

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/output.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/per-output-plugin.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view.hpp>

#include <glm/gtc/matrix_transform.hpp>

#include <string>

namespace kite
{
static constexpr int FORGET_MS = 1500;   // a prepare with no turn after it
static constexpr int WAIT_MS   = 600;    // for windows to draw themselves in their new size

// The options are read when used, with a default when Wayfire does not know
// them: an option_wrapper_t throws for an unknown option, and Wayfire knows a
// plug-in's options only from metadata read at its start, so a plug-in added
// to a running session (2026-12-10) took the whole session down.
template<class T>
T option(const char *name, T fallback)
{
    auto opt = wf::get_core().config.get_option<T>(name);
    return opt ? opt->get_value() : fallback;
}

class turn_output_t : public wf::per_output_plugin_instance_t
{

    bool hooked = false;
    bool capture = false;         // copy the next frame
    bool have_copy = false;
    bool animating = false;
    bool waiting   = false;       // for the windows
    int old_width  = 0;           // of the screen, logical
    bool redraw_always = false;
    int from = 0;                 // the transform the copy was taken in
    double turn_deg = 0;
    int64_t started = 0;
    wf::framebuffer_t copy;
    wf::wl_timer<false> forget;
    wf::wl_idle_call idle_unhook;

  public:
    void init() override
    {
        output->connect(&on_config);
    }

    void fini() override
    {
        on_config.disconnect();
        forget.disconnect();
        idle_unhook.disconnect();
        stop_redraw();
        unhook();
        drop_copy();
    }

    /** IPC: the screen is about to turn. */
    void prepare()
    {
        if (animating)
        {
            return;
        }

        capture = true;
        from    = output->handle->transform;
        old_width = output->get_relative_geometry().width;
        hook();
        output->render->damage_whole();
        output->render->schedule_redraw();
        forget.set_timeout(FORGET_MS, [this] ()
        {
            if (!animating)
            {
                capture = false;
                drop_copy();
                idle_unhook.run_once([this] () { unhook(); });
            }
        });
    }

  private:
    wf::signal::connection_t<wf::output_configuration_changed_signal> on_config =
        [this] (wf::output_configuration_changed_signal *ev)
    {
        if (!(ev->changed_fields & wf::OUTPUT_TRANSFORM_CHANGE))
        {
            return;
        }

        const double deg = turn::degrees(from, ev->state.transform);
        if (!have_copy || animating || (deg == 0))
        {
            if (!animating)
            {
                capture = false;
                drop_copy();
                idle_unhook.run_once([this] () { unhook(); });
            }

            return;
        }

        forget.disconnect();
        turn_deg  = deg;
        started   = wf::get_current_time();
        animating = waiting = true;
        hook();
        if (!redraw_always)
        {
            redraw_always = true;
            output->render->set_redraw_always(true); // only while it turns
        }

        output->render->damage_whole();
    };

    /** Whether everything in sight that was as wide as the screen has another width by now. */
    bool drawn() const
    {
        if (output->get_relative_geometry().width == old_width)
        {
            return true; // turned upside down
        }

        for (auto& v : wf::get_core().get_all_views())
        {
            auto s = v->is_mapped() && (v->get_output() == output) ? v->get_wlr_surface() : nullptr;
            auto t = wf::toplevel_cast(v);
            bool seen = s && !(t && t->minimized);
            for (wf::scene::node_t *n = seen ? v->get_root_node().get() : nullptr; n; n = n->parent())
            {
                seen = seen && n->is_enabled();
            }

            if (seen && (s->current.width == old_width))
            {
                return false;
            }
        }

        return true;
    }

    void hook()
    {
        if (!hooked)
        {
            hooked = true;
            output->render->add_post(&render_hook);
        }
    }

    void unhook()
    {
        if (hooked)
        {
            hooked = false;
            output->render->rem_post(&render_hook);
            output->render->damage_whole();
        }
    }

    void stop_redraw()
    {
        if (redraw_always)
        {
            redraw_always = false;
            output->render->set_redraw_always(false);
        }
    }

    void drop_copy()
    {
        if (have_copy)
        {
            OpenGL::render_begin();
            copy.release();
            OpenGL::render_end();
            have_copy = false;
        }
    }

    static void blit(const wf::framebuffer_t& from_fb, GLuint to_fb, int w, int h)
    {
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, from_fb.fb));
        GL_CALL(glBindFramebuffer(GL_DRAW_FRAMEBUFFER, to_fb));
        GL_CALL(glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, GL_COLOR_BUFFER_BIT, GL_NEAREST));
    }

    void finish()
    {
        animating = waiting = false;
        stop_redraw();
        drop_copy();
        idle_unhook.run_once([this] () { unhook(); }); // hooks cannot be removed from inside themselves
    }

    wf::post_hook_t render_hook = [this] (const wf::framebuffer_t& source, const wf::framebuffer_t& destination)
    {
        const int w = destination.viewport_width;
        const int h = destination.viewport_height;

        if (capture)
        {
            capture = false;
            OpenGL::render_begin();
            copy.allocate(source.viewport_width, source.viewport_height);
            blit(source, copy.fb, source.viewport_width, source.viewport_height);
            OpenGL::render_end();
            have_copy = true;
        }

        if (waiting)
        {
            const int64_t now = wf::get_current_time();
            if (drawn() || (now - started > WAIT_MS))
            {
                waiting = false;
                started = now;
            }
        }

        const double length = std::max(1, option<int>("kite-rotate/duration", 350));
        const double t = waiting ? 0 : (wf::get_current_time() - started) / length;
        if (!animating || (t >= 1.0) || !have_copy)
        {
            OpenGL::render_begin(source);
            blit(source, destination.fb, w, h);
            OpenGL::render_end();
            if (animating)
            {
                finish();
            }

            return;
        }

        const int dir = (option<int>("kite-rotate/direction", 1) < 0) ? -1 : 1;
        const auto f = turn::at(t, dir * turn_deg, turn::fit(w, h));
        const uint32_t bits = option<bool>("kite-rotate/invert_y", false) ? OpenGL::TEXTURE_TRANSFORM_INVERT_Y : 0;
        // The first row of these framebuffers is the screen's top, GL's is the bottom: y goes down. (It went up: the
        // turn was the mirror picture of itself, and at its end everything jumped upside down into place, 2026-12-26.)
        const glm::mat4 projection = glm::ortho(-w / 2.0f, w / 2.0f, h / 2.0f, -h / 2.0f, -1.0f, 1.0f);
        const wf::geometry_t quad = {-w / 2, -h / 2, w, h};

        auto draw = [&] (GLuint tex, double angle, double scale, double alpha)
        {
            glm::mat4 model = glm::rotate(glm::mat4(1.0f), glm::radians((float)angle), glm::vec3(0, 0, 1));
            model = glm::scale(model, glm::vec3((float)scale, (float)scale, 1.0f));
            const float a = (float)alpha;
            OpenGL::render_transformed_texture(wf::texture_t{tex}, quad, projection * model,
                glm::vec4(a, a, a, a), bits);
        };

        OpenGL::render_begin(destination);
        OpenGL::clear(wf::color_t{0.0, 0.0, 0.0, 1.0});
        draw(source.tex, f.new_angle, f.new_scale, f.new_alpha);
        draw(copy.tex, f.old_angle, f.old_scale, f.old_alpha);
        OpenGL::render_end();
    };
};

class kite_rotate_t : public wf::plugin_interface_t, private wf::per_output_tracker_mixin_t<turn_output_t>
{
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;

  public:
    void init() override
    {
        init_output_tracking();
        ipc->register_method("kite-rotate/prepare", prepare);
    }

    void fini() override
    {
        ipc->unregister_method("kite-rotate/prepare");
        fini_output_tracking();
    }

  private:
    wf::ipc::method_callback prepare = [this] (nlohmann::json data)
    {
        std::string name;
        if (data.is_object() && data.contains("output") && data["output"].is_string())
        {
            name = data["output"].get<std::string>();
        }

        for (auto& [wo, inst] : output_instance)
        {
            if (name.empty() || (wo->to_string() == name))
            {
                inst->prepare();
                return wf::ipc::json_ok();
            }
        }

        return wf::ipc::json_error("no such output: " + name);
    };
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_rotate_t);
