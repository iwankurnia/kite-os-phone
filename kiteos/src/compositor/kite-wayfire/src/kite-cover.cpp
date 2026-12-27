// kite-cover: a picture over the whole screen while something behind it is not fit to be seen yet (owner,
// 2026-12-22: "make sure desktop is render correctly before login page dismiss, put some loading while waiting,
// do the same for login/logout, lock/unlock").
//
// - Signing in: from the very first frame the login screen's last picture (the person, "Welcome", a spinner) is
//   shown over everything. The shell fades it away once the wallpaper, the taskbar and the desktop are drawn.
// - Signing out: the same kind of picture fades in before the session ends, and is the last thing on the screen.
// - Locking and unlocking: the screen as it is now is held while the lock screen, or the desktop, is made ready
//   under it, then fades into it.
//
// Over IPC (who asks: kiteshell/cover.py, for the shell and kite-lock):
//
//   kite-cover/show    {"file": "/dir/name-%ux%u.cover", "fade": 200, "limit": 8000}
//                      "black": true: a screen without a picture of its size goes black (the shutdown's way out)
//   kite-cover/hold    {"limit": 700}               keep the next frame as it is
//   kite-cover/release {"delay": 0, "fade": 250}
//   kite-cover/state   -> {"covered": every screen is covered, "active": any is}
//
// A screen for whose size there is no file keeps showing what it shows (at the start: one plain colour).
//
// Nothing can stay covered: each cover has a limit after which it goes by itself, also when the program that
// asked for it is gone. While the session is locked a held picture of the desktop is over the lock screen for at
// most that long, and no input reaches anything because of it: it is only drawn.
//
// The start's picture comes from the environment variable KITE_COVER (kite-session): a pattern as above, or
// "plain". It is used once and then taken out of the environment.
//
// What it did goes to the journal, with the other programs that have the screen in turn: journalctl -t kite-login.
//
// Battery: nothing at all while there is no cover (no hook, no timer). While there is one, a frame for each step of
// the spinner, or every refresh while it fades.

#include "kite-cover-file.h"
#include "kite-cover-state.hpp"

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
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>
#include <wayfire/util/log.hpp>

#include <fcntl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include <algorithm>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <string>
#include <vector>

namespace kite
{
static constexpr int64_t START_LIMIT = 12000;                     // ms: a desktop that is not ready by then is shown
static constexpr int64_t LONGEST     = 20000;                     // ms: what anyone may ask for
static constexpr int64_t START_MOST  = 60000;                     // ms: KITE_COVER_LIMIT, a phone's start is longer
static const wf::color_t PLAIN = {0.106, 0.165, 0.227, 1.0};      // the compositor's background colour
static const wf::color_t BLACK = {0, 0, 0, 1};                     // the start screen's own

__attribute__((format(printf, 1, 2))) static void note(const char *format, ...)
{
    char text[256];
    va_list list;
    va_start(list, format);
    vsnprintf(text, sizeof(text), format, list);
    va_end(list);
    // What syslog() does; that one would say "wayfire", and openlog() is for the whole program.
    const std::string line = std::string("<14>kite-login: ") + text;
    sockaddr_un to{};
    to.sun_family = AF_UNIX;
    snprintf(to.sun_path, sizeof(to.sun_path), "/dev/log");
    const int fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd >= 0)
    {
        (void)!sendto(fd, line.data(), line.size(), MSG_NOSIGNAL, (const sockaddr*)&to, sizeof(to));
        close(fd);
    }
}

// kite-splash keeps the text console from drawing until a compositor has the screen, and ends that itself. Should it
// have been killed with its keeper: nobody else would, and Ctrl+Alt+F2 showed nothing.
static void wake_console()
{
    const int fd = open("/sys/class/graphics/fb0/state", O_RDWR | O_CLOEXEC);
    char is = 0;
    if ((fd >= 0) && (pread(fd, &is, 1, 0) == 1) && (is == '1'))
    {
        (void)!pwrite(fd, "0", 1, 0);
    }

    if (fd >= 0)
    {
        close(fd);
    }
}

class cover_output_t : public wf::per_output_plugin_instance_t
{
    enum class what_t { NOTHING, PICTURE, SCREEN };

    what_t what = what_t::NOTHING;
    cover_state_t state;
    bool hooked  = false;
    bool capture = false;             // SCREEN: the next frame is still to be copied
    bool redraw_always = false;
    bool asked = false;               // to go; not: its limit
    bool first = true;                // no frame yet
    int64_t frame_time = 0;           // of the frame being drawn: its two hooks must agree on what it shows

    std::string path;
    kite_cover file{};                // PICTURE: open while its spinner turns; no file: the plain colour
    wf::color_t plain = PLAIN;
    GLuint picture = 0;
    uint32_t spin_shown = 0;
    std::vector<uint8_t> pixels;
    wf::framebuffer_t copy;

    wf::wl_timer<true> spinner;
    wf::wl_idle_call idle_end;

  public:
    static std::function<void()> on_gone;      // a cover went by itself: faded away, or its limit

    void init() override
    {}

    void fini() override
    {
        end();
    }

    // No file for this size: PLAIN_TOO is the colour shown instead; without one nothing happens.
    void show(const std::string& pattern, int64_t fade, int64_t limit, const wf::color_t *plain_too)
    {
        int width = 0, height = 0;
        wlr_output_transformed_resolution(output->handle, &width, &height);
        const auto wanted = cover_path(pattern, width, height);
        kite_cover found{};
        const bool have = !wanted.empty() && kite_cover_open(&found, wanted.c_str());
        if (have && ((found.head->width != (uint32_t)width) || (found.head->height != (uint32_t)height)))
        {
            kite_cover_close(&found);
        }

        if (!found.head && !plain_too)
        {
            return;
        }

        // One cover after another (signing out before the desktop was there): at once, not through what is behind.
        const bool under_another = covered();
        end();
        file = found;
        plain = plain_too ? *plain_too : PLAIN;
        begin(what_t::PICTURE, under_another ? 0 : fade, limit);
        spinner.set_timeout(file.head ? std::max(16u, file.head->spin_ms) : 200, [this] ()
        {
            if (!over())
            {
                turn();
            }

            return true;
        });
    }

    void hold(int64_t limit)
    {
        end();
        capture = true;
        begin(what_t::SCREEN, 0, limit);
        spinner.set_timeout(100, [this] ()        // only for the limit
        {
            over();
            return true;
        });
    }

    void release(int64_t delay, int64_t fade)
    {
        if (what == what_t::NOTHING)
        {
            return;
        }

        if (capture)
        {
            end();        // never got a frame to keep (a screen that is off): nothing to fade
            return;
        }

        asked = true;
        state.release(wf::get_current_time(), delay, fade);
        always(true);     // the delay too: what is behind must have been drawn by the time it shows
        redraw();
    }

    bool active() const
    {
        return what != what_t::NOTHING;
    }

    bool covered() const
    {
        return active() && !capture && state.opaque(wf::get_current_time());
    }

  private:
    void begin(what_t kind, int64_t fade, int64_t limit)
    {
        const auto now = wf::get_current_time();
        what  = kind;
        asked = false;
        first = true;
        state = {};
        state.begun   = now;
        state.fade_in = std::clamp<int64_t>(fade, 0, 2000);
        state.limit   = now + std::clamp<int64_t>(limit, 100, START_MOST);
        if (!hooked)
        {
            hooked = true;
            output->render->add_effect(&damage_hook, wf::OUTPUT_EFFECT_PRE);
            output->render->add_effect(&draw_hook, wf::OUTPUT_EFFECT_OVERLAY);
        }

        always(state.fade_in > 0);
        redraw();
    }

    // Whether it is on its way out. A screen that is off draws no frame in which it could go, so it goes from here.
    bool over()
    {
        const auto now = wf::get_current_time();
        state.tick(now);
        if (state.gone(now))
        {
            go();
            return true;
        }

        if (state.leave >= 0)
        {
            redraw();
        }

        return state.leave >= 0;
    }

    void go()
    {
        idle_end.run_once([this] ()       // hooks and timers cannot be removed from inside themselves
        {
            if (what == what_t::PICTURE)
            {
                note("desktop: %s is seen after %d ms, %d steps, longest wait %d ms%s%s", output->handle->name,
                    (int)(wf::get_current_time() - state.begun), state.steps, (int)state.worst,
                    state.fade_out ? "" : ", cut short", asked ? "" : ", by its limit");
            }

            end();
            if (on_gone)
            {
                on_gone();
            }
        });
    }

    void redraw()
    {
        output->render->damage_whole();
        output->render->schedule_redraw();
    }

    // The spinner's next step: only its own square is drawn again.
    void turn()
    {
        if (file.head && file.head->spin_frames && (kite_cover_frame(&file, wf::get_current_time()) != spin_shown))
        {
            const auto& head  = *file.head;
            const auto screen = output->get_relative_geometry();
            const double x = 1.0 * screen.width / head.width, y = 1.0 * screen.height / head.height;
            const int left = head.spin_x * x, top = head.spin_y * y;
            output->render->damage(wf::geometry_t{left - 1, top - 1, (int)(head.spin_w * x) + 3,
                (int)(head.spin_h * y) + 3});
            output->render->schedule_redraw();
        }
    }

    void always(bool on)
    {
        if (redraw_always != on)
        {
            redraw_always = on;
            output->render->set_redraw_always(on);
        }
    }

    void end()
    {
        idle_end.disconnect();
        spinner.disconnect();
        always(false);
        if (hooked)
        {
            hooked = false;
            output->render->rem_effect(&damage_hook);
            output->render->rem_effect(&draw_hook);
            output->render->damage_whole();
        }

        if (picture || (copy.fb != (uint32_t)-1) || (copy.tex != (uint32_t)-1))
        {
            OpenGL::render_begin();
            if (picture)
            {
                GL_CALL(glDeleteTextures(1, &picture));
                picture = 0;
            }

            copy.release();
            OpenGL::render_end();
        }

        kite_cover_close(&file);
        pixels.clear();
        pixels.shrink_to_fit();
        capture = false;
        what    = what_t::NOTHING;
    }

    // SRC's pixels (B, G, R, unused) as GL takes them: R, G, B, opaque.
    const uint8_t *opaque(const uint8_t *src, size_t count)
    {
        pixels.resize(count * 4);
        for (size_t i = 0; i < pixels.size(); i += 4)
        {
            pixels[i]     = src[i + 2];
            pixels[i + 1] = src[i + 1];
            pixels[i + 2] = src[i];
            pixels[i + 3] = 255;
        }

        return pixels.data();
    }

    // In a render_begin() / render_end() pair.
    void load(uint32_t frame)
    {
        const auto& head = *file.head;
        GL_CALL(glPixelStorei(GL_UNPACK_ALIGNMENT, 4));
        if (!picture)
        {
            GL_CALL(glGenTextures(1, &picture));
            GL_CALL(glBindTexture(GL_TEXTURE_2D, picture));
            for (auto what : {GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER})
            {
                GL_CALL(glTexParameteri(GL_TEXTURE_2D, what, GL_LINEAR));
            }

            for (auto what : {GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T})
            {
                GL_CALL(glTexParameteri(GL_TEXTURE_2D, what, GL_CLAMP_TO_EDGE));
            }

            GL_CALL(glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, head.width, head.height, 0, GL_RGBA,
                GL_UNSIGNED_BYTE, opaque(file.still, (size_t)head.width * head.height)));
            spin_shown = ~0u;
        }

        if (head.spin_frames && head.spin_w && head.spin_h && (frame != spin_shown))
        {
            const size_t count = (size_t)head.spin_w * head.spin_h;
            GL_CALL(glBindTexture(GL_TEXTURE_2D, picture));
            GL_CALL(glTexSubImage2D(GL_TEXTURE_2D, 0, head.spin_x, head.spin_y, head.spin_w, head.spin_h,
                GL_RGBA, GL_UNSIGNED_BYTE, opaque(file.spin + count * 4 * frame, count)));
            spin_shown = frame;
        }

        GL_CALL(glBindTexture(GL_TEXTURE_2D, 0));
    }

    // Where a frame leaves something as it was, that is the last frame's cover. Under an opaque one that is as it
    // should be (and saves drawing the desktop nobody sees); one that lets something through needs it all drawn anew.
    wf::effect_hook_t damage_hook = [this] ()
    {
        frame_time = wf::get_current_time();
        state.tick(frame_time);
        state.frame(frame_time);
        if (!state.opaque(frame_time))
        {
            output->render->damage_whole();
        }
    };

    wf::effect_hook_t draw_hook = [this] ()
    {
        const auto now    = frame_time;
        const auto target = output->render->get_target_framebuffer();
        if (capture)
        {
            capture = false;
            OpenGL::render_begin();
            copy.allocate(target.viewport_width, target.viewport_height);
            GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, target.fb));
            GL_CALL(glBindFramebuffer(GL_DRAW_FRAMEBUFFER, copy.fb));
            GL_CALL(glBlitFramebuffer(0, 0, target.viewport_width, target.viewport_height, 0, 0,
                target.viewport_width, target.viewport_height, GL_COLOR_BUFFER_BIT, GL_NEAREST));
            OpenGL::render_end();
            return;        // the screen itself is what it shows in this frame
        }

        if (state.gone(now))
        {
            go();
            return;
        }

        if (first && (what == what_t::PICTURE))
        {
            first = false;
            wake_console();
            note("desktop: the cover is on %s, %dx%d%s", output->handle->name, output->handle->width,
                output->handle->height, file.head ? "" : ", one colour: no picture for this size");
        }

        const float a = (float)state.alpha(now);        // Wayfire's texture shader multiplies the colours by it
        if (what == what_t::SCREEN)
        {
            // Copied from the framebuffer as it is, whichever way the screen is turned, and drawn back the same.
            OpenGL::render_begin(target);
            OpenGL::render_transformed_texture(wf::texture_t{copy.tex}, gl_geometry{-1, -1, 1, 1}, {},
                glm::mat4(1.0f), glm::vec4(1, 1, 1, a), OpenGL::TEXTURE_TRANSFORM_INVERT_Y);
            OpenGL::render_end();
        } else if (file.head)
        {
            OpenGL::render_begin();
            load(kite_cover_frame(&file, now));
            OpenGL::render_end();
            OpenGL::render_begin(target);
            OpenGL::render_texture(wf::texture_t{picture}, target, output->get_relative_geometry(),
                glm::vec4(1, 1, 1, a), OpenGL::TEXTURE_TRANSFORM_INVERT_Y);
            OpenGL::render_end();
        } else
        {
            OpenGL::render_begin(target);
            OpenGL::render_rectangle(output->get_relative_geometry(),
                {plain.r * a, plain.g * a, plain.b * a, a}, target.get_orthographic_projection());
            OpenGL::render_end();
        }

        // A graphics chip's driver shows a frame when it is finished. Drawn by the processor (a virtual machine)
        // it would be shown half done: the desktop where the cover is still to come.
        if (in_software())
        {
            OpenGL::render_begin();
            GL_CALL(glFinish());
            OpenGL::render_end();
        }

        always(state.moving(now) || (state.leave >= 0));
    };

    static bool in_software()
    {
        static const bool answer = [] ()
        {
            OpenGL::render_begin();
            const char *name = (const char*)glGetString(GL_RENDERER);
            const std::string renderer = name ? name : "";
            OpenGL::render_end();
            return (renderer.find("llvmpipe") != std::string::npos) || (renderer.find("softpipe") != std::string::npos);
        } ();
        return answer;
    }
};

std::function<void()> cover_output_t::on_gone;

class kite_cover_t : public wf::plugin_interface_t, private wf::per_output_tracker_mixin_t<cover_output_t>
{
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::string start;              // the start's picture, for screens found a moment later too
    int64_t start_end = 0;
    bool cursor_hidden = false;

  public:
    void init() override
    {
        if (const char *pattern = getenv("KITE_COVER"))
        {
            start     = pattern;
            const char *limit = getenv("KITE_COVER_LIMIT");
            start_end = wf::get_current_time() +
                (limit ? std::clamp<int64_t>(atoll(limit), START_LIMIT, START_MOST) : START_LIMIT);
            unsetenv("KITE_COVER");        // once: not when the plug-in list changes, not for the apps
            unsetenv("KITE_COVER_LIMIT");
            hide_cursor(true);
        }

        cover_output_t::on_gone = [this] () { hide_cursor(cursor_hidden && any()); };
        init_output_tracking();
        ipc->register_method("kite-cover/show", show);
        ipc->register_method("kite-cover/hold", hold);
        ipc->register_method("kite-cover/release", release);
        ipc->register_method("kite-cover/state", state);
    }

    void fini() override
    {
        for (auto name : {"show", "hold", "release", "state"})
        {
            ipc->unregister_method(std::string("kite-cover/") + name);
        }

        cover_output_t::on_gone = {};
        fini_output_tracking();
        hide_cursor(false);
    }

    void handle_new_output(wf::output_t *output) override
    {
        per_output_tracker_mixin_t::handle_new_output(output);
        const auto now = wf::get_current_time();
        if (!start.empty() && (now < start_end))
        {
            output_instance[output]->show(start, 0, start_end - now, &PLAIN);
        } else
        {
            hide_cursor(cursor_hidden && any());
        }
    }

    void handle_output_removed(wf::output_t *output) override
    {
        per_output_tracker_mixin_t::handle_output_removed(output);
        hide_cursor(cursor_hidden && any());
    }

  private:
    void hide_cursor(bool hide)
    {
        if (hide == cursor_hidden)
        {
            return;
        }

        cursor_hidden = hide;
        if (hide)
        {
            wf::get_core().hide_cursor();
        } else
        {
            wf::get_core().unhide_cursor();
            wf::get_core().set_cursor("default");
        }
    }

    static int64_t number(const nlohmann::json& data, const char *name, int64_t fallback)
    {
        return (data.is_object() && data.contains(name) && data[name].is_number()) ?
               std::clamp<int64_t>(data[name].get<double>(), 0, LONGEST) : fallback;
    }

    wf::ipc::method_callback show = [this] (nlohmann::json data)
    {
        if (!data.is_object() || !data.contains("file") || !data["file"].is_string())
        {
            return wf::ipc::json_error("no file");
        }

        const bool black = data.contains("black") && data["black"].is_boolean() && data["black"].get<bool>();
        for (auto& [wo, inst] : output_instance)
        {
            inst->show(data["file"].get<std::string>(), number(data, "fade", 200), number(data, "limit", 8000),
                black ? &BLACK : nullptr);
        }

        hide_cursor(any());
        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback hold = [this] (nlohmann::json data)
    {
        for (auto& [wo, inst] : output_instance)
        {
            inst->hold(number(data, "limit", 700));
        }

        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback release = [this] (nlohmann::json data)
    {
        start.clear();
        for (auto& [wo, inst] : output_instance)
        {
            inst->release(number(data, "delay", 0), number(data, "fade", 250));
        }

        // The pointer comes back when the last cover has gone (on_gone), not over it.
        hide_cursor(cursor_hidden && any());
        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback state = [this] (nlohmann::json)
    {
        auto answer = wf::ipc::json_ok();
        answer["active"]  = any();
        answer["covered"] = !output_instance.empty() && std::all_of(output_instance.begin(), output_instance.end(),
            [] (auto& entry) { return entry.second->covered(); });
        return answer;
    };

    bool any() const
    {
        return std::any_of(output_instance.begin(), output_instance.end(),
            [] (auto& entry) { return entry.second->active(); });
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_cover_t);
