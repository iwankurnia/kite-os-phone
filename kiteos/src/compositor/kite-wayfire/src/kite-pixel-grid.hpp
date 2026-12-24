// kite-pixel-grid.hpp: where a window has to sit so that its picture lands on
// whole screen pixels. At a scale such as 125 % a window's place is counted in
// logical pixels of 1.25 screen pixels each, so a picture that starts at 401
// starts at screen pixel 501.25: the compositor has to mix neighbouring pixels
// and the text goes soft, although the app drew it sharply. At a multiple of 4
// it starts on a whole pixel. Plain arithmetic, no Wayfire types, so
// tests/pixel-grid.cpp can check it.
#pragma once

#include <cmath>
#include <numeric>

namespace kite
{
// The smallest number of logical pixels that is a whole number of screen
// pixels at SCALE: 4 at 1.25 and 1.75, 2 at 1.5, 1 at 1 and 2 (nothing to do).
// Scales come in 120ths, as Wayland's fractional-scale protocol counts them.
// 1 as well when the step would be too big to move a window by unnoticed
// (1.0083 needs 120), or for a scale that is not one.
inline int pixel_step(double scale)
{
    constexpr int MOST = 12;
    if (!std::isfinite(scale) || (scale <= 0) || (scale > 100))
    {
        return 1;
    }

    const int parts = (int)std::lround(scale * 120);
    if ((parts <= 0) || (std::abs(parts / 120.0 - scale) > 0.001))
    {
        return 1;
    }

    const int step = 120 / std::gcd(parts, 120);
    return (step > MOST) ? 1 : step;
}

// The same for a screen of PIXELS that is LOGICAL long at SCALE, one axis. 1 when
// the scale does not divide it evenly (1366 pixels at 1.25 are 1092 logical ones,
// and a bit): Wayfire 0.9 stretches its picture over the whole screen then, by
// a thousandth, and no place in it is sharp.
inline int pixel_step(double scale, int pixels, int logical)
{
    return (std::abs(logical * scale - pixels) < 0.01) ? pixel_step(scale) : 1;
}

// V rounded down to a multiple of STEP, below zero too.
inline int pixel_floor(int v, int step)
{
    const int rest = v % step;
    return v - ((rest < 0) ? rest + step : rest);
}

// The window's place (one axis) nearest to AT for which its picture, which
// starts OFFSET after the window does (its border and title bar; minus the
// shadow for an app that draws its own frame), starts on a whole screen pixel.
// Never before LEAST (the work area's top) when that is given. Between two
// equally near places the earlier one, so the answer is the same every time.
inline int pixel_place(int at, int offset, int step)
{
    if (step <= 1)
    {
        return at;
    }

    const int before = pixel_floor(at + offset, step) - offset;
    return (2 * (at - before) <= step) ? before : before + step;
}

inline int pixel_place(int at, int offset, int step, int least)
{
    const int place = pixel_place(at, offset, step);
    return ((step > 1) && (place < least)) ? place + step * ((least - place + step - 1) / step) : place;
}

// How much to add to a window's size (one axis) so that its picture, SIZE
// long now, ends on a whole screen pixel too; the nearest such size that keeps
// the window, WINDOW long now, between LEAST and MOST (0: no limit). 0 when
// there is none.
inline int pixel_grow(int size, int window, int step, int least, int most)
{
    if ((step <= 1) || (size <= 0))
    {
        return 0;
    }

    const int less = pixel_floor(size, step) - size, more = less ? less + step : 0;
    auto fits = [&] (int d)
    {
        return (size + d > 0) && (window + d >= least) && ((most <= 0) || (window + d <= most));
    };
    const int first = (-less <= more) ? less : more, second = (first == less) ? more : less;
    return fits(first) ? first : (fits(second) ? second : 0);
}
}
