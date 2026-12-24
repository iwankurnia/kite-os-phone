// kite-magnifier: the screen magnifier with Windows keys, in place of
// Wayfire's `zoom` (which only zooms with Super+scroll and cannot be driven
// from the keyboard).
//
//   Super+Plus (or Super+=, keypad +)   zoom in by `step` (100 % by default)
//   Super+Minus (keypad -)              zoom out by `step`
//   Super+Esc                           back to 100 %
//   Super+scroll                        zoom smoothly, as zoom does
//
// The magnified part follows the pointer, as with zoom: the whole frame is
// drawn and the part round the pointer is blown up to fill the screen.
//
// Battery: nothing at all at 100 % (no hook, only the key bindings). While
// magnified, zoom redraws the screen on every frame for as long as it is
// zoomed; this plug-in redraws only during its 200 ms change of level, when
// the pointer moves, and when something on the screen changes anyway.
#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/output.hpp>
#include <wayfire/per-output-plugin.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util/duration.hpp>

#include <algorithm>
#include <cmath>

namespace kite
{
class magnifier_output_t : public wf::per_output_plugin_instance_t
{
    wf::option_wrapper_t<wf::activatorbinding_t> zoom_in{"kite-magnifier/zoom_in"};
    wf::option_wrapper_t<wf::activatorbinding_t> zoom_out{"kite-magnifier/zoom_out"};
    wf::option_wrapper_t<wf::activatorbinding_t> reset{"kite-magnifier/reset"};
    wf::option_wrapper_t<wf::keybinding_t> modifier{"kite-magnifier/scroll_modifier"};
    wf::option_wrapper_t<double> step{"kite-magnifier/step"};
    wf::option_wrapper_t<double> max_level{"kite-magnifier/max_level"};
    wf::option_wrapper_t<double> speed{"kite-magnifier/scroll_speed"};
    wf::option_wrapper_t<wf::animation_description_t> duration{"kite-magnifier/duration"};
    wf::animation::simple_animation_t level{duration};
    bool hooked = false;

    wf::plugin_activation_data_t grab_interface = {
        .name = "kite-magnifier",
        .capabilities = 0,
    };

  public:
    void init() override
    {
        level.set(1, 1);
        output->add_activator(zoom_in, &on_zoom_in);
        output->add_activator(zoom_out, &on_zoom_out);
        output->add_activator(reset, &on_reset);
        output->add_axis(modifier, &on_axis);
    }

    void fini() override
    {
        unhook();
        output->rem_binding(&on_zoom_in);
        output->rem_binding(&on_zoom_out);
        output->rem_binding(&on_reset);
        output->rem_binding(&on_axis);
    }

  private:
    wf::activator_callback on_zoom_in = [=] (auto)
    {
        return go_to(std::floor(level.end / step + 1e-6) * step + step);
    };

    wf::activator_callback on_zoom_out = [=] (auto)
    {
        return go_to(std::ceil(level.end / step - 1e-6) * step - step);
    };

    wf::activator_callback on_reset = [=] (auto)
    {
        if (level.end <= 1.0)
        {
            return false; // leave Super+Esc to others at 100 %
        }

        return go_to(1.0);
    };

    wf::axis_callback on_axis = [=] (wlr_pointer_axis_event *ev)
    {
        if (!output->can_activate_plugin(&grab_interface) ||
            (ev->orientation != WL_POINTER_AXIS_VERTICAL_SCROLL))
        {
            return false;
        }

        go_to(level.end - level.end * ev->delta * speed);
        return true;
    };

    bool go_to(double target)
    {
        if (!output->can_activate_plugin(&grab_interface))
        {
            return false;
        }

        target = std::clamp(target, 1.0, std::max(1.0, (double)max_level));
        if (std::abs(target - level.end) < 1e-6)
        {
            return true;
        }

        level.animate(target);
        hook();
        output->render->set_redraw_always(true); // only while the level changes
        output->render->schedule_redraw();
        return true;
    }

    void hook()
    {
        if (!hooked)
        {
            hooked = true;
            output->render->add_post(&render_hook);
            wf::get_core().connect(&on_motion);
            wf::get_core().connect(&on_motion_absolute);
        }
    }

    void unhook()
    {
        if (hooked)
        {
            hooked = false;
            output->render->set_redraw_always(false);
            output->render->rem_post(&render_hook);
            on_motion.disconnect();
            on_motion_absolute.disconnect();
            output->render->damage_whole();
        }
    }

    // The magnified part follows the pointer: a frame on each motion.
    void follow_pointer()
    {
        output->render->damage_whole();
    }

    wf::signal::connection_t<wf::post_input_event_signal<wlr_pointer_motion_event>> on_motion =
        [=] (auto) { follow_pointer(); };
    wf::signal::connection_t<wf::post_input_event_signal<wlr_pointer_motion_absolute_event>> on_motion_absolute =
        [=] (auto) { follow_pointer(); };

    wf::post_hook_t render_hook = [=] (const wf::framebuffer_t& source, const wf::framebuffer_t& destination)
    {
        const double z = std::max(1.0, (double)level);
        const auto w = destination.viewport_width;
        const auto h = destination.viewport_height;
        auto oc = output->get_cursor_position();
        double x, y;
        wlr_box b = output->get_relative_geometry();
        wlr_box_closest_point(&b, oc.x, oc.y, &x, &y);
        wlr_box box = {int(x), int(y), 1, 1};
        box = output->render->get_target_framebuffer().framebuffer_box_from_geometry_box(box);
        x = box.x;
        y = h - box.y;

        // The pointer's point stays where it is on the screen.
        const double keep = (z - 1) / z;
        const GLint tw = w / z, th = h / z;
        const float x1 = x * keep, y1 = y * keep;
        OpenGL::render_begin(source);
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, source.fb));
        GL_CALL(glBindFramebuffer(GL_DRAW_FRAMEBUFFER, destination.fb));
        GL_CALL(glBlitFramebuffer(x1, y1, x1 + tw, y1 + th, 0, 0, w, h, GL_COLOR_BUFFER_BIT, GL_LINEAR));
        OpenGL::render_end();

        if (!level.running())
        {
            output->render->set_redraw_always(false);
            if (level.end <= 1.0 + 1e-6)
            {
                // render hooks cannot be removed from inside themselves
                idle_unhook.run_once([=] () { unhook(); });
            }
        }
    };

    wf::wl_idle_call idle_unhook;
};
}

DECLARE_WAYFIRE_PLUGIN(wf::per_output_plugin_t<kite::magnifier_output_t>);
