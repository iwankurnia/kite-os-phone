// kite-reel: every frame the screen gets, in its own time, over Wayfire's IPC
// socket: how the real lock screen comes and goes (tests/mobile/together/film_lock.py).
// kite-film makes time stand still; programs with a clock of their own (GTK,
// PAM) cannot be filmed so. Never installed.
//
//   reel/start {"file": "/reel.rgba", "scale": 3}   from now on, a third as wide and as high; without a file only counted
//   reel/stop  -> {"times": [ms, ...], "width": 360, "height": 740}   the frames one after the other in the file
//              and for each frame, since the one before (tests/mobile/fluid):
//              "work": ms of processor time of the compositor's own thread, the camera's left out;
//              "camera": ms the camera itself held the frame up;
//              "area": repainted, in screens; "sent": copied to the graphics chip from apps' memory, in screens
#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view.hpp>

#include <GLES3/gl3.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <ctime>
#include <map>
#include <memory>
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

    // What each frame cost.
    std::vector<double> work, area, sent, camera_ms;
    double worked = 0, copied = 0;
    struct watch_t
    {
        wf::wl_listener_wrapper commit, destroy;
        wlr_client_buffer *last = nullptr;
    };

    std::map<wlr_surface*, std::unique_ptr<watch_t>> watched;
    std::vector<std::unique_ptr<watch_t>> gone;
    wf::wl_listener_wrapper new_surface;

    static double thread_ms()
    {
        timespec t;
        clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t);
        return t.tv_sec * 1000.0 + t.tv_nsec / 1e6;
    }

    /** Counts what SURFACE has copied to the chip: what changed, or all of it when its texture is a new one
     *  (what kite-damage is there to avoid). A picture that lies on the chip already costs nothing. */
    void watch(wlr_surface *surface)
    {
        if (!surface || watched.count(surface))
        {
            return;
        }

        auto& w = watched[surface];
        w = std::make_unique<watch_t>();
        w->last = surface->buffer;
        w->commit.set_callback([this, surface] (void*)
        {
            auto& w = *watched[surface];
            auto b  = surface->buffer;
            wlr_shm_attributes shm;
            if (!b || !(surface->current.committed & WLR_SURFACE_STATE_BUFFER) || !b->source || !wlr_buffer_get_shm(b->source, &shm))
            {
                w.last = b;
                return;
            }

            if (w.last != b)
            {
                copied += double(b->base.width) * b->base.height;
            } else
            {
                int n = 0;
                const auto r = pixman_region32_rectangles(&surface->buffer_damage, &n);
                for (int i = 0; i < n; i++)
                {
                    copied += double(r[i].x2 - r[i].x1) * (r[i].y2 - r[i].y1);
                }
            }

            w.last = b;
        });
        w->destroy.set_callback([this, surface] (void*)
        {
            auto it = watched.find(surface);
            it->second->commit.disconnect();
            it->second->destroy.disconnect();
            gone.push_back(std::move(it->second)); // this very listener is part of it
            watched.erase(it);
        });
        w->commit.connect(&surface->events.commit);
        w->destroy.connect(&surface->events.destroy);
    }

    void watch_all()
    {
        wlr_compositor *compositor = nullptr;
        for (auto& view : wf::get_core().get_all_views())
        {
            if (auto surface = view->get_wlr_surface())
            {
                compositor = surface->compositor;
                wlr_surface_for_each_surface(surface, [] (wlr_surface *s, int, int, void *me)
                {
                    static_cast<reel_t*>(me)->watch(s);
                }, this);
            }
        }

        if (compositor)
        {
            new_surface.set_callback([this] (void *data) { watch(static_cast<wlr_surface*>(data)); });
            new_surface.connect(&compositor->events.new_surface);
        }
    }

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
        const std::string name = j.value("file", "");
        file = name.empty() ? nullptr : std::fopen(name.c_str(), "wb");
        if (!file && !name.empty())
        {
            return wf::ipc::json_error("no file");
        }

        output = wf::get_core().output_layout->get_outputs().at(0);
        work.clear();
        area.clear();
        sent.clear();
        camera_ms.clear();
        copied = 0;
        watch_all();
        worked = thread_ms();

        output->render->add_effect(&aim, wf::OUTPUT_EFFECT_PRE);
        last = j.value("last", false);
        if (last)
        {
            output->render->add_post(&after_all);
        } else
        {
            output->render->add_effect(&camera, wf::OUTPUT_EFFECT_OVERLAY);
        }

        output->render->damage_whole();
        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback stop = [this] (json_t)
    {
        end();
        auto r = wf::ipc::json_ok();
        r["times"]  = times;
        r["work"]   = work;
        r["area"]   = area;
        r["camera"] = camera_ms;
        r["sent"]   = sent;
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
            output->render->rem_post(&after_all);
            output = nullptr;
        }

        new_surface.disconnect();
        watched.clear();
        gone.clear();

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
        if (last)
        {
            output->render->rem_post(&after_all);
            output->render->add_post(&after_all);
            return;
        }

        output->render->rem_effect(&camera);
        output->render->add_effect(&camera, wf::OUTPUT_EFFECT_OVERLAY);
    };

    // Behind what is done with the whole picture (kite-rotate): "last": true of reel/start.
    bool last = false;
    wf::post_hook_t after_all = [this] (const wf::framebuffer_t& source, const wf::framebuffer_t& destination)
    {
        OpenGL::render_begin(source);
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, source.fb));
        GL_CALL(glBindFramebuffer(GL_DRAW_FRAMEBUFFER, destination.fb));
        GL_CALL(glBlitFramebuffer(0, 0, source.viewport_width, source.viewport_height, 0, 0, source.viewport_width,
            source.viewport_height, GL_COLOR_BUFFER_BIT, GL_NEAREST));
        OpenGL::render_end();
        photograph(source);
    };

    wf::effect_hook_t camera = [this] () { photograph(output->render->get_target_framebuffer()); };

    void photograph(const wf::framebuffer_t& fb)
    {
        const double whole = double(fb.viewport_width) * fb.viewport_height;
        double painted     = 0;
        for (const auto& b : output->render->get_swap_damage())
        {
            painted += double(b.x2 - b.x1) * (b.y2 - b.y1);
        }

        times.push_back(wf::get_current_time());    // reading it back may take long when the chip draws for others too
        work.push_back(thread_ms() - worked);
        area.push_back(painted / whole);
        sent.push_back(copied / whole);
        copied = 0;
        if (!file)
        {
            camera_ms.push_back(0);
            worked = thread_ms();
            return;
        }

        const auto began = std::chrono::steady_clock::now();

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
        camera_ms.push_back(std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - began).count());
        worked = thread_ms();
    }
};

DECLARE_WAYFIRE_PLUGIN(reel_t);
