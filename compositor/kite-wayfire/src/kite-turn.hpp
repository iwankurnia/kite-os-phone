// kite-turn.hpp: the maths of kite-rotate's turn (no Wayfire, so
// tests/turn.cpp checks it on its own).
#pragma once

#include <algorithm>
#include <cmath>

namespace kite
{
namespace turn
{
// wl_output_transform: 0 normal, 1 90, 2 180, 3 270; 4 to 7 the same flipped.
inline int quarter(int transform)
{
    return transform & 3;
}

// The turn from one transform to another, in degrees: 90, -90, 180 or 0
// (the shorter way round; flips are left out).
inline double degrees(int from, int to)
{
    int d = ((quarter(to) - quarter(from)) * 90) % 360;
    if (d < 0)
    {
        d += 360;
    }

    if (d > 180)
    {
        d -= 360;
    }

    return d;
}

// Ease in and out (cubic): a turn starts gently and settles gently.
inline double ease(double t)
{
    t = std::clamp(t, 0.0, 1.0);
    return t < 0.5 ? 4 * t * t * t : 1 - std::pow(-2 * t + 2, 3) / 2;
}

// How much a picture of W x H, turned a quarter, must shrink to fit in W x H.
inline double fit(int w, int h)
{
    if ((w <= 0) || (h <= 0))
    {
        return 1.0;
    }

    return std::min(w, h) / (double)std::max(w, h);
}

struct frame_t
{
    double old_angle, old_scale, old_alpha;
    double new_angle, new_scale, new_alpha;
};

// The frame at T (0 to 1) of a turn of DEG degrees on a screen whose
// quarter-turned picture fits at K: the old picture turns from 0 to DEG,
// shrinking to fit and fading out; the new one turns from -DEG to 0,
// growing from the fitted size, under it.
inline frame_t at(double t, double deg, double k)
{
    const double e = ease(t);
    const bool quarter_turn = std::fmod(std::abs(deg), 180.0) > 1.0;
    const double small = quarter_turn ? k : 1.0;
    frame_t f;
    f.old_angle = deg * e;
    f.new_angle = deg * (e - 1);
    f.old_scale = 1 + (small - 1) * e;
    f.new_scale = small + (1 - small) * e;
    f.old_alpha = 1 - e;
    f.new_alpha = 1; // under the old one, which hides it at first: with both half there the turn went through the dark
    return f;
}
}
}
