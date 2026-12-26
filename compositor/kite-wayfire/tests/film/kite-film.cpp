// kite-film: a clock and a camera for the tests of KiteOS's plug-ins, over
// Wayfire's IPC socket (keys and the pointer come from Wayfire's own stipc).
// From the phone project (kite-os-phone). Never installed.
//
//   film/start {"dir": "/folder"}      from now on the plug-ins' time stands still
//   film/step  {"keep": true}          one refresh on, one frame painted;
//                                      kept as DIR/00001.rgba when asked;
//                                      {"force": true}: all of it, also when
//                                      nothing has changed;
//                                      {"still": true}: at the same moment
//     -> {"painted": it was, "frame": its number, "now": ms, "area": repainted,
//         "between": frames painted by themselves since the last step}
//   film/end                           the plug-ins' time goes on by itself again
//   film/sandbox {"pid"}               that process is as if in a Flatpak
//   film/unplug                        the screen goes
//
// The headless screen has a clock of its own as well, on which Wayfire may paint
// between two steps. The camera stays on then: the last such frame is
// DIR/between.rgba, or a film would show what is no longer on the screen.
//
// The screen's frame is asked for and painted inside film/step, so a film is
// the same frame for frame on every machine.
#include "kite-frame-clock.hpp"

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>

extern "C" {
#include <wlr/interfaces/wlr_output.h>
}

#include <cstdio>
#include <string>
#include <vector>

class film_t : public wf::plugin_interface_t
{
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    double now = 0;
    std::string dir;
    int number   = 0, between = 0;
    bool painted = false, keep = false, stepping = false;
    double area  = 0;
    wf::output_t *output = nullptr;

  public:
    void init() override
    {
        ipc->register_method("film/start", on_start);
        ipc->register_method("film/step", on_step);
        ipc->register_method("film/end", on_end);
        ipc->register_method("film/unplug", on_unplug);
        ipc->register_method("film/sandbox", on_sandbox);
        wf::get_core().output_layout->connect(&on_gone);
    }

    bool is_unloadable() override
    {
        return false;
    }

    void fini() override
    {
        on_gone.disconnect();
        point_camera(nullptr);
        for (auto m : {"start", "step", "end", "unplug", "sandbox"})
        {
            ipc->unregister_method(std::string("film/") + m);
        }
    }

  private:
    using json_t = nlohmann::json;

    static void tell_time(double ms)
    {
        kite::test_clock_signal ev;
        ev.now_ms = ms;
        wf::get_core().emit(&ev);
    }

    wf::ipc::method_callback on_start = [this] (json_t j)
    {
        dir    = j.value("dir", "");
        number = between = 0;
        if (now <= 0)
        {
            now = wf::get_current_time();
        }

        tell_time(now);
        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback on_end = [this] (json_t)
    {
        point_camera(nullptr);
        tell_time(0);
        return wf::ipc::json_ok();
    };

    // What others draw over the screen (kite-cover) is to be in the picture: the camera comes last, in each frame.
    wf::effect_hook_t aim = [this] ()
    {
        output->render->rem_effect(&camera);
        output->render->add_effect(&camera, wf::OUTPUT_EFFECT_OVERLAY);
    };

    wf::effect_hook_t camera = [this] ()
    {
        if (!stepping)
        {
            between++;
            if (!dir.empty())
            {
                photograph(dir + "/between.rgba");
            }

            return;
        }

        painted = true;
        const auto damage = output->render->get_swap_damage();
        area = 0;
        for (const auto& b : damage)
        {
            area += double(b.x2 - b.x1) * (b.y2 - b.y1);
        }

        if (!keep || dir.empty())
        {
            return;
        }

        char name[32];
        std::snprintf(name, sizeof(name), "/%05d.rgba", ++number);
        photograph(dir + name);
    };

    void photograph(const std::string& path)
    {
        const auto fb = output->render->get_target_framebuffer();
        const int w   = fb.viewport_width, h = fb.viewport_height;
        std::vector<unsigned char> pixels(size_t(w) * h * 4);
        OpenGL::render_begin(fb);
        GL_CALL(glDisable(GL_SCISSOR_TEST));
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, fb.fb));
        GL_CALL(glPixelStorei(GL_PACK_ALIGNMENT, 1));
        GL_CALL(glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, pixels.data()));
        OpenGL::render_end();
        if (FILE *f = std::fopen(path.c_str(), "wb"))
        {
            std::fwrite(pixels.data(), 1, pixels.size(), f);
            std::fclose(f);
        }
    }

    /** On the screen TO, or on none. */
    void point_camera(wf::output_t *to)
    {
        if (output != to)
        {
            if (output)
            {
                output->render->rem_effect(&aim);
                output->render->rem_effect(&camera);
            }

            output = to;
            if (output)
            {
                output->render->add_effect(&aim, wf::OUTPUT_EFFECT_PRE);
                output->render->add_effect(&camera, wf::OUTPUT_EFFECT_OVERLAY);
            }
        }
    }

    wf::signal::connection_t<wf::output_pre_remove_signal> on_gone = [this] (wf::output_pre_remove_signal *ev)
    {
        if (ev->output == output)
        {
            point_camera(nullptr);
        }
    };

    wf::ipc::method_callback on_sandbox = [] (json_t j)
    {
        kite::test_sandbox_signal ev;
        ev.pid = j.value("pid", 0);
        wf::get_core().emit(&ev);
        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback on_unplug = [] (json_t)
    {
        const auto outputs = wf::get_core().output_layout->get_outputs();
        if (!outputs.empty())
        {
            wlr_output_destroy(outputs.front()->handle);
        }

        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback on_step = [this] (json_t j)
    {
        const auto outputs = wf::get_core().output_layout->get_outputs();
        if (outputs.empty())
        {
            return wf::ipc::json_error("no screen");
        }

        auto screen = outputs.front();
        // Without the camera in its way a full-screen window can go to the
        // screen as it is.
        point_camera(j.value("watch", true) ? screen : nullptr);
        keep    = j.value("keep", false);
        painted = false;
        now    += j.value("still", false) ? 0 : 1000 / 60.0;
        tell_time(now);
        if (j.value("force", false))
        {
            screen->render->damage_whole();
        }

        stepping = true;
        wlr_output_send_frame(screen->handle);
        stepping = false;
        auto r = wf::ipc::json_ok();
        r["between"] = between;
        between = 0;
        r["painted"] = painted;
        r["frame"]   = number;
        r["now"]     = now;
        r["area"]    = area;
        return r;
    };
};

DECLARE_WAYFIRE_PLUGIN(film_t);
