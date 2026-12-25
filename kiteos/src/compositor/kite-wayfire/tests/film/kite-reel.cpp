// kite-reel: every frame the screen gets, in its own time, over Wayfire's IPC
// socket: how the real lock screen comes and goes (tests/mobile/together/film_lock.py).
// kite-film makes time stand still; programs with a clock of their own (GTK,
// PAM) cannot be filmed so. Never installed.
//
//   reel/start {"file": "/reel.rgba", "scale": 3}   from now on, a third as wide and as high
//   reel/stop  -> {"times": [ms, ...], "width": 360, "height": 740}   the frames one after the other in the file
#include <wayfire/core.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/util.hpp>

#include <GLES3/gl3.h>
#include <algorithm>
#include <cstdio>
#include <string>
#include <vector>

class reel_t : public wf::plugin_interface_t
{
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    wf::output_t *output = nullptr;
    FILE *file = nullptr;
    int scale  = 3, width = 0, height = 0;
    std::vector<int64_t> times;
    std::vector<unsigned char> pixels;
    GLuint small = 0, picture = 0;

  public:
    void init() override
    {
        ipc->register_method("reel/start", start);
        ipc->register_method("reel/stop", stop);
    }

    void fini() override
    {
        end();
        ipc->unregister_method("reel/start");
        ipc->unregister_method("reel/stop");
    }

  private:
    using json_t = nlohmann::json;

    wf::ipc::method_callback start = [this] (json_t j)
    {
        end();
        times.clear();
        scale  = std::max(1, j.value("scale", 3));
        file   = std::fopen(j.value("file", "").c_str(), "wb");
        output = wf::get_core().output_layout->get_outputs().at(0);
        if (!file)
        {
            return wf::ipc::json_error("no file");
        }

        output->render->add_effect(&aim, wf::OUTPUT_EFFECT_PRE);
        output->render->add_effect(&camera, wf::OUTPUT_EFFECT_OVERLAY);
        output->render->damage_whole();
        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback stop = [this] (json_t)
    {
        end();
        auto r = wf::ipc::json_ok();
        r["times"]  = times;
        r["width"]  = width;
        r["height"] = height;
        return r;
    };

    void end()
    {
        if (output)
        {
            output->render->rem_effect(&aim);
            output->render->rem_effect(&camera);
            output = nullptr;
        }

        if (file)
        {
            std::fclose(file);
            file = nullptr;
        }

        if (small)
        {
            OpenGL::render_begin();
            GL_CALL(glDeleteFramebuffers(1, &small));
            GL_CALL(glDeleteTextures(1, &picture));
            OpenGL::render_end();
            small = picture = 0;
        }
    }

    // The camera comes last in each frame: kite-cover draws over the screen as well.
    wf::effect_hook_t aim = [this] ()
    {
        output->render->rem_effect(&camera);
        output->render->add_effect(&camera, wf::OUTPUT_EFFECT_OVERLAY);
    };

    wf::effect_hook_t camera = [this] ()
    {
        const auto fb = output->render->get_target_framebuffer();
        times.push_back(wf::get_current_time());    // reading it back may take long when the chip draws for others too
        OpenGL::render_begin(fb);
        GL_CALL(glDisable(GL_SCISSOR_TEST));
        if (!small)
        {
            width  = fb.viewport_width / scale;
            height = fb.viewport_height / scale;
            pixels.resize(size_t(width) * height * 4);
            GL_CALL(glGenTextures(1, &picture));
            GL_CALL(glBindTexture(GL_TEXTURE_2D, picture));
            GL_CALL(glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr));
            GL_CALL(glBindTexture(GL_TEXTURE_2D, 0));
            GL_CALL(glGenFramebuffers(1, &small));
            GL_CALL(glBindFramebuffer(GL_DRAW_FRAMEBUFFER, small));
            GL_CALL(glFramebufferTexture2D(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, picture, 0));
        }

        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, fb.fb));
        GL_CALL(glBindFramebuffer(GL_DRAW_FRAMEBUFFER, small));
        GL_CALL(glBlitFramebuffer(0, 0, fb.viewport_width, fb.viewport_height, 0, 0, width, height, GL_COLOR_BUFFER_BIT, GL_LINEAR));
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, small));
        GL_CALL(glPixelStorei(GL_PACK_ALIGNMENT, 1));
        GL_CALL(glReadPixels(0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, pixels.data()));
        OpenGL::render_end();
        std::fwrite(pixels.data(), 1, pixels.size(), file);
    };
};

DECLARE_WAYFIRE_PLUGIN(reel_t);
