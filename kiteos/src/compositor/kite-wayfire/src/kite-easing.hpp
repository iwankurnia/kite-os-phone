// KiteOS compositor plug-ins: the easing curve of the window animations.
//
// A CSS-style cubic Bezier curve from (0, 0) to (1, 1) with the control points
// (x1, y1) and (x2, y2). Windows 11 moves windows with (0.1, 0.9, 0.2, 1): fast
// at first, then easing out, with no overshoot.
//
// Header only and free of Wayfire, so the small test program in tests/ can
// check the table without a compositor.
#pragma once

#include <cmath>

namespace kite
{
struct cubic_bezier_t
{
    double x1, y1, x2, y2;

    // One coordinate of the curve at parameter t, the end points being 0 and 1.
    static double coord(double a, double b, double t)
    {
        const double u = 1.0 - t;
        return 3.0 * u * u * t * a + 3.0 * u * t * t * b + t * t * t;
    }

    // The progress (0 to 1) at time x (0 to 1). x is solved for t by
    // bisection, which needs the x control points in [0, 1] (the curve's x is
    // then monotonic); the result is clamped, so it can never overshoot.
    double operator ()(double x) const
    {
        if (!(x > 0.0))
        {
            return 0.0;
        }

        if (x >= 1.0)
        {
            return 1.0;
        }

        double lo = 0.0, hi = 1.0, t = x;
        for (int i = 0; i < 40; i++)
        {
            t = 0.5 * (lo + hi);
            if (coord(x1, x2, t) < x)
            {
                lo = t;
            } else
            {
                hi = t;
            }
        }

        const double y = coord(y1, y2, t);
        return y < 0.0 ? 0.0 : (y > 1.0 ? 1.0 : y);
    }
};

// Windows 11's "decelerate" curve, used for every window animation.
inline constexpr cubic_bezier_t windows_decelerate{0.1, 0.9, 0.2, 1.0};
}
