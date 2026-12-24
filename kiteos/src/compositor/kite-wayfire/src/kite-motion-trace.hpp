// How evenly a movement ran: for every movement its name, how many frames it
// had, how many came late and how long the slowest took. Nothing is measured,
// and nothing kept, while nothing moves. Free of Wayfire
// (tests/motion-trace.cpp).
//
// A frame is late when it is on the screen more than half a refresh after the
// moment it should have been: a movement of 20 frames that took 22 refreshes
// has two late ones.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <deque>
#include <string>

namespace kite
{
namespace motion
{
struct run_t
{
    std::string name;
    double began_ms = 0; // of the clock the frames are stamped with
    int frames = 0;
    int late   = 0;      // refreshes missed
    double worst_ms = 0; // the longest from one frame to the next
    double paint_ms = 0; // the compositor's own part, summed
    double worst_paint_ms = 0;
};

class trace_t
{
  public:
    static constexpr size_t KEEP = 64;

    void begin(const std::string& name, double now_ms)
    {
        if (on)
        {
            // One movement goes over into the next without standing still.
            end();
        }

        on  = true;
        now = {};
        now.name     = name;
        now.began_ms = now_ms;
        last = -1;
    }

    bool running() const
    {
        return on;
    }

    /** A frame reached the screen at AT; the screen shows one every REFRESH. */
    void shown(double at_ms, double refresh_ms)
    {
        if (!on)
        {
            return;
        }

        now.frames++;
        if ((last >= 0) && (refresh_ms > 0))
        {
            const double gap = at_ms - last;
            now.worst_ms = std::max(now.worst_ms, gap);
            now.late    += std::max(0, (int)std::floor(gap / refresh_ms + 0.5) - 1);
        }

        last = at_ms;
    }

    void painted(double ms)
    {
        if (on)
        {
            now.paint_ms      += ms;
            now.worst_paint_ms = std::max(now.worst_paint_ms, ms);
        }
    }

    void end()
    {
        if (!on)
        {
            return;
        }

        on = false;
        total_frames += now.frames;
        total_late   += now.late;
        runs.push_back(now);
        if (runs.size() > KEEP)
        {
            runs.pop_front();
        }
    }

    void clear()
    {
        runs.clear();
        total_frames = total_late = 0;
    }

    std::deque<run_t> runs;
    int64_t total_frames = 0, total_late = 0;

  private:
    run_t now;
    bool on = false;
    double last = -1;
};
}
}
