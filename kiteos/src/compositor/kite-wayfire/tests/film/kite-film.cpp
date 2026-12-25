// kite-film: a finger, a clock and a camera for the tests of
// kite-mobile-motion, over Wayfire's IPC socket. Never installed.
//
//   film/start {"dir": "/folder"}      from now on time stands still
//   film/touch {"id", "phase": "down"|"move"|"up"|"cancel", "x", "y"}   now
//   film/sandbox {"pid"}               that process is as if in a Flatpak
//   film/step  {"keep": true}          one refresh on, one frame painted;
//                                      kept as DIR/00001.rgba when asked;
//                                      {"force": true}: all of it, also when
//                                      nothing has changed
//   film/unplug                        the screen goes
//     -> {"painted": it was, "frame": its number, "now": ms, "area": repainted}
//
// The screen's frame is asked for and painted inside film/step, so a film is
// the same frame for frame on every machine.
#include "kite-motion-test.hpp"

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

extern "C" {
#include <wlr/backend/headless.h>
#include <wlr/backend/multi.h>
#include <wlr/interfaces/wlr_keyboard.h>
#include <wlr/interfaces/wlr_output.h>
#include <wlr/interfaces/wlr_touch.h>
}

#include <cstdio>
#include <string>
#include <vector>

namespace
{
const wlr_touch_impl touch_impl = {
    .name = "kite-film",
};

// Nobody presses it; without one no window is told that it has the focus.
const wlr_keyboard_impl keyboard_impl = {
    .name = "kite-film",
    .led_update = nullptr,
};
}

class film_t : public wf::plugin_interface_t
{
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    wlr_backend *backend = nullptr;
    wlr_touch touch{};
    wlr_keyboard keyboard{};
    double now = 0;
    std::string dir;
    int number   = 0;
    bool painted = false, keep = false;
    double area  = 0;
    wf::output_t *output = nullptr;

  public:
    void init() override
    {
        ipc->register_method("film/start", on_start);
        ipc->register_method("film/touch", on_touch);
        ipc->register_method("film/step", on_step);
        ipc->register_method("film/unplug", on_unplug);
        ipc->register_method("film/sandbox", on_sandbox);
    }

    bool is_unloadable() override
    {
        return false;
    }

    void fini() override
    {
        ipc->unregister_method("film/start");
        ipc->unregister_method("film/touch");
        ipc->unregister_method("film/step");
        ipc->unregister_method("film/unplug");
        ipc->unregister_method("film/sandbox");
    }

  private:
    using json_t = nlohmann::json;

    void make_finger()
    {
        if (backend)
        {
            return;
        }

        auto& core = wf::get_core();
        backend    = wlr_headless_backend_create(core.ev_loop);
        wlr_multi_backend_add(core.backend, backend);
        wlr_touch_init(&touch, &touch_impl, "kite-film");
        wlr_keyboard_init(&keyboard, &keyboard_impl, "kite-film");
        wl_signal_emit_mutable(&backend->events.new_input, &touch.base);
        wl_signal_emit_mutable(&backend->events.new_input, &keyboard.base);
        wlr_backend_start(backend);
    }

    void tell_time()
    {
        kite::motion::test_clock_signal ev;
        ev.now_ms = now;
        wf::get_core().emit(&ev);
    }

    wf::ipc::method_callback on_start = [this] (json_t j)
    {
        dir    = j.value("dir", "");
        number = 0;
        if (now <= 0)
        {
            now = 1000000;
        }

        make_finger();
        tell_time();
        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback on_touch = [this] (json_t j)
    {
        const std::string phase = j.value("phase", "");
        const int id = j.value("id", 0);
        wlr_box box;
        wlr_output_layout_get_box(wf::get_core().output_layout->get_handle(), nullptr, &box);
        const double x = (j.value("x", 0.0) - box.x) / box.width, y = (j.value("y", 0.0) - box.y) / box.height;
        if (phase == "down")
        {
            wlr_touch_down_event ev{};
            ev.touch     = &touch;
            ev.time_msec = (uint32_t)(int64_t)now;
            ev.touch_id  = id;
            ev.x = x;
            ev.y = y;
            wl_signal_emit_mutable(&touch.events.down, &ev);
        } else if (phase == "move")
        {
            wlr_touch_motion_event ev{};
            ev.touch     = &touch;
            ev.time_msec = (uint32_t)(int64_t)now;
            ev.touch_id  = id;
            ev.x = x;
            ev.y = y;
            wl_signal_emit_mutable(&touch.events.motion, &ev);
        } else if (phase == "cancel")
        {
            wlr_touch_cancel_event ev{};
            ev.touch     = &touch;
            ev.time_msec = (uint32_t)(int64_t)now;
            ev.touch_id  = id;
            wl_signal_emit_mutable(&touch.events.cancel, &ev);
        } else
        {
            wlr_touch_up_event ev{};
            ev.touch     = &touch;
            ev.time_msec = (uint32_t)(int64_t)now;
            ev.touch_id  = id;
            wl_signal_emit_mutable(&touch.events.up, &ev);
        }

        wl_signal_emit_mutable(&touch.events.frame, nullptr);
        return wf::ipc::json_ok();
    };

    wf::effect_hook_t camera = [this] ()
    {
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

        const auto fb = output->render->get_target_framebuffer();
        const int w   = fb.viewport_width, h = fb.viewport_height;
        std::vector<unsigned char> pixels(size_t(w) * h * 4);
        OpenGL::render_begin(fb);
        GL_CALL(glDisable(GL_SCISSOR_TEST));
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, fb.fb));
        GL_CALL(glPixelStorei(GL_PACK_ALIGNMENT, 1));
        GL_CALL(glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, pixels.data()));
        OpenGL::render_end();
        char name[32];
        std::snprintf(name, sizeof(name), "/%05d.rgba", ++number);
        if (FILE *f = std::fopen((dir + name).c_str(), "wb"))
        {
            std::fwrite(pixels.data(), 1, pixels.size(), f);
            std::fclose(f);
        }
    };

    wf::ipc::method_callback on_sandbox = [] (json_t j)
    {
        kite::motion::test_sandbox_signal ev;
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

        output  = outputs.front();
        keep    = j.value("keep", false);
        painted = false;
        now    += 1000 / 60.0;
        tell_time();
        if (j.value("force", false))
        {
            output->render->damage_whole();
        }

        // Without the camera in its way a full-screen window can go to the
        // screen as it is.
        const bool watch = j.value("watch", true);
        if (watch)
        {
            output->render->add_effect(&camera, wf::OUTPUT_EFFECT_OVERLAY);
        }

        wlr_output_send_frame(output->handle);
        output->render->rem_effect(&camera);
        auto r = wf::ipc::json_ok();
        r["painted"] = painted;
        r["frame"]   = number;
        r["now"]     = now;
        r["area"]    = area;
        return r;
    };
};

DECLARE_WAYFIRE_PLUGIN(film_t);
