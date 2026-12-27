// One screen's frames, for a plug-in that moves things on it: the moment the
// frame that is being painted stands for, and how many of them came late
// (kite-frame-clock.hpp). Asked for over IPC: PLUG-IN/frames {"clear": true}.
//
// Cost: a listener on the screen's own "present" event while something moves
// there; nothing otherwise.
#pragma once

#include "kite-frame-clock.hpp"

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/output.hpp>
#include <wayfire/signal-provider.hpp>
#include <wayfire/util.hpp>

#include <chrono>
#include <map>
#include <memory>

namespace kite
{
/** The time, in ms; a test's (tests/film) when there is one. */
class beat_time_t
{
    wf::signal::connection_t<test_clock_signal> on_test = [this] (test_clock_signal *ev) { test = ev->now_ms; };
    double test = 0;

  public:
    beat_time_t()
    {
        wf::get_core().connect(&on_test);
    }

    bool tested() const
    {
        return test > 0;
    }

    double now() const
    {
        return tested() ? test : screen();
    }

    /** What the screen's own news go by (CLOCK_MONOTONIC). */
    static double screen()
    {
        return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
    }
};

class beat_t
{
  public:
    beat_t(wf::output_t *output, const beat_time_t& time) : output(output), time(time)
    {
        on_present.set_callback([this] (void *data)
        {
            auto ev = static_cast<wlr_output_event_present*>(data);
            if (ev->presented && ev->when)
            {
                trace.shown(ev->when->tv_sec * 1000.0 + ev->when->tv_nsec / 1e6, refresh());
            }
        });
    }

    beat_t(const beat_t&) = delete;
    beat_t& operator =(const beat_t&) = delete;

    /** The moment of the frame that is painted now; the same as often as it is asked while that is so. */
    double frame()
    {
        return time.tested() ? time.now() : clock.frame(time.now(), refresh());
    }

    /** Something moves from now on (NAME: what), and does not any more. */
    void begin(const std::string& name)
    {
        if (moving++ == 0)
        {
            trace.begin(name, beat_time_t::screen());
            on_present.connect(&output->handle->events.present);
        }
    }

    void end()
    {
        if ((moving > 0) && (--moving == 0))
        {
            trace.end(beat_time_t::screen(), refresh());
            on_present.disconnect();
        }
    }

    trace_t trace;

  private:
    wf::output_t *output;
    const beat_time_t& time;
    frame_clock_t clock;
    wf::wl_listener_wrapper on_present;
    int moving = 0;

    double refresh() const
    {
        const int mhz = output->handle->refresh;
        return mhz > 0 ? 1e6 / mhz : 0;
    }
};

/** Those of every screen. */
class beats_t
{
  public:
    beat_time_t time;

    beat_t& of(wf::output_t *output)
    {
        auto& beat = beats[output];
        if (!beat)
        {
            beat = std::make_unique<beat_t>(output, time);
        }

        return *beat;
    }

    /** The screen goes. */
    void forget(wf::output_t *output)
    {
        beats.erase(output);
    }

#ifdef KITE_HAVE_IPC
    /** What moved, screen by screen, the last movements first to last. */
    nlohmann::json report(bool clear)
    {
        nlohmann::json out;
        out["result"] = "ok";
        out["runs"]   = nlohmann::json::array();
        int64_t runs = 0, frames = 0, late = 0;
        for (auto& [output, beat] : beats)
        {
            auto& t = beat->trace;
            for (auto& r : t.runs)
            {
                out["runs"].push_back({{"output", std::string(output->handle->name)}, {"name", r.name}, {"frames", r.frames},
                    {"late", r.late}, {"worst_ms", r.worst_ms}});
            }

            runs   += t.total_runs;
            frames += t.total_frames;
            late   += t.total_late;
            if (clear)
            {
                t.clear();
            }
        }

        out["movements"] = runs;
        out["frames"]    = frames;
        out["late"]      = late;
        return out;
    }
#endif

  private:
    std::map<wf::output_t*, std::unique_ptr<beat_t>> beats;
};
}
