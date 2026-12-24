// When a cover (kite-cover) is how opaque: plain arithmetic on milliseconds, no Wayfire types, so that
// tests/cover-state.cpp can check it.
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <string>

namespace kite
{
struct cover_state_t
{
    static constexpr int64_t SLOW = 45;     // ms from one frame to the next: not a movement any more

    int64_t begun   = 0;    // when it was asked for
    int64_t fade_in = 0;    // ms until it is opaque; 0: from the first frame
    int64_t limit   = 0;    // at this moment it goes by itself, whatever happened to who asked for it
    int64_t leave   = -1;   // when it starts to go; -1: not yet
    int64_t fade_out = 0;
    int64_t last     = -1;  // the frame before, while it fades
    int64_t worst    = 0;   // the longest wait between two
    int steps = 0;          // frames of this fade

    // A fade is on its way, or about to begin.
    bool fading(int64_t now) const
    {
        return (leave >= 0) ? (now >= leave) : (now < begun + fade_in);
    }

    // Before each frame. A fade begins with its third: the first two draw what is behind anew, which takes longer.
    // Where even the next one is late the fade is over at once, as also later: a clean cut is better than a stutter.
    void frame(int64_t now)
    {
        if (!fading(now))
        {
            last  = -1;
            steps = 0;
            return;
        }

        const int64_t gap = (last < 0) ? 0 : now - last;
        last = now;
        steps++;
        if (steps > 2)
        {
            worst = std::max(worst, gap);
        }

        if ((steps > 2) && (gap > SLOW))
        {
            (leave >= 0 ? fade_out : fade_in) = 0;
        } else if (steps <= 3)
        {
            (leave >= 0 ? leave : begun) = now;
        }
    }

    static double ease(double t)
    {
        t = std::clamp(t, 0.0, 1.0);
        return t * t * (3 - 2 * t);
    }

    // It is asked to go: DELAY ms from now, over FADE ms. A cover that is going already goes on as it was,
    // unless this is sooner.
    void release(int64_t now, int64_t delay, int64_t fade)
    {
        const int64_t at = now + std::max<int64_t>(0, delay);
        if ((leave < 0) || (at + fade < leave + fade_out))
        {
            leave    = at;
            fade_out = std::max<int64_t>(0, fade);
            last     = -1;
            worst    = 0;
            steps    = 0;
        }
    }

    void tick(int64_t now)
    {
        if ((leave < 0) && (now >= limit))
        {
            release(now, 0, 250);
        }
    }

    double alpha(int64_t now) const
    {
        const double in = (fade_in > 0) ? ease(double(now - begun) / fade_in) : 1.0;
        if ((leave < 0) || (now < leave))
        {
            return in;
        }

        // never quite opaque from here on: what is behind is drawn, so that its cost is known before it moves
        return in * ((fade_out > 0) ? std::min(0.996, 1.0 - ease(double(now - leave) / fade_out)) : 0.0);
    }

    bool opaque(int64_t now) const
    {
        return alpha(now) >= 1.0;
    }

    bool gone(int64_t now) const
    {
        return (leave >= 0) && (now >= leave + fade_out);
    }

    bool moving(int64_t now) const
    {
        return !gone(now) && ((now < begun + fade_in) || ((leave >= 0) && (now >= leave)));
    }
};

// PATTERN with its one "%ux%u" replaced by the size; empty when it is not such a pattern (it comes from the
// environment and over IPC, so it is never given to printf).
inline std::string cover_path(const std::string& pattern, unsigned width, unsigned height)
{
    static const std::string size = "%ux%u";
    const auto at = pattern.find(size);
    if (pattern.empty() || (pattern[0] != '/') || (at == std::string::npos))
    {
        return "";
    }

    const auto rest = pattern.substr(0, at) + pattern.substr(at + size.size());
    if (rest.find('%') != std::string::npos)
    {
        return "";
    }

    return pattern.substr(0, at) + std::to_string(width) + "x" + std::to_string(height) +
           pattern.substr(at + size.size());
}
}
