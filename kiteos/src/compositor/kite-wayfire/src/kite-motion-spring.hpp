// The movement of one number: a damped spring that takes over any speed, can
// be sent elsewhere while it runs, and ends exactly. Solved exactly for each
// step, so a late frame is only late and never wrong. Free of Wayfire
// (tests/motion-spring.cpp).
#pragma once

#include "kite-easing.hpp"
#include "kite-motion-tuning.hpp"

#include <algorithm>
#include <cmath>

namespace kite
{
namespace motion
{
inline constexpr cubic_bezier_t STANDARD{0.2, 0.0, 0.0, 1.0};

class spring_t
{
  public:
    double value = 0, velocity = 0, target = 0;
    /** What counts as one pixel: 1 for lengths, 1 / the length it stands for
     *  when it runs from 0 to 1. */
    double unit = 1;

    spring_t() = default;
    explicit spring_t(double at, double unit = 1) : value(at), target(at), unit(unit)
    {}

    bool resting() const
    {
        return rest;
    }

    /** There, at once, and still. */
    void set(double at)
    {
        value    = target = at;
        velocity = 0;
        rest     = true;
        landing  = false;
    }

    /** Under a finger: at AT now, moving at SPEED. */
    void hold(double at, double speed = 0)
    {
        value    = target = at;
        velocity = speed;
        rest     = true;
        landing  = false;
    }

    /** On to TO from where it is, with the speed it has. */
    void to(double to, spring_spec_t how)
    {
        target = to;
        spec   = how;
        rest   = false;
        landing = false;
        settle();
    }

    void to(double to, spring_spec_t how, double speed)
    {
        velocity = speed;
        this->to(to, how);
    }

    void step(double dt)
    {
        if (rest || !(dt > 0))
        {
            return;
        }

        if (landing)
        {
            const double left = target - value, most = tuning::LAST_SPEED * unit * dt;
            if (std::abs(left) <= most)
            {
                set(target);
            } else
            {
                velocity = std::copysign(tuning::LAST_SPEED * unit, left);
                value   += velocity * dt;
            }

            return;
        }

        const double w  = 2 * M_PI / std::max(0.01, spec.response);
        const double z  = std::clamp(spec.damping, 0.05, 1.0);
        const double x0 = value - target, v0 = velocity;
        const double fall = std::exp(-z * w * dt);
        double x, v;
        if (z < 0.9999)
        {
            const double wd = w * std::sqrt(1 - z * z);
            const double c = std::cos(wd * dt), s = std::sin(wd * dt);
            x = fall * (x0 * c + (v0 + z * w * x0) / wd * s);
            v = fall * (v0 * c - (z * w * v0 + w * w * x0) / wd * s);
        } else
        {
            const double b = v0 + w * x0;
            x = fall * (x0 + b * dt);
            v = fall * (v0 - b * w * dt);
        }

        value    = target + x;
        velocity = v;
        settle();
    }

    /** At its end now. */
    void finish()
    {
        set(target);
    }

  private:
    spring_spec_t spec = tuning::MOVE;
    bool rest = true, landing = false;

    void settle()
    {
        if ((std::abs(value - target) < tuning::REST_DISTANCE * unit) &&
            (std::abs(velocity) < tuning::REST_SPEED * unit))
        {
            landing = true;
            if (value == target)
            {
                set(target);
            }
        }
    }
};

/** A fixed time from 0 to 1 on a curve, for fades and pages. */
class tween_t
{
  public:
    void start(double now_ms, int length_ms)
    {
        began  = now_ms;
        length = std::max(1, length_ms);
        on     = true;
    }

    void stop()
    {
        on = false;
    }

    bool running() const
    {
        return on;
    }

    /** 0 to 1 in time; 1 when it is not running. */
    double time(double now_ms) const
    {
        return on ? std::clamp((now_ms - began) / length, 0.0, 1.0) : 1.0;
    }

    double eased(double now_ms) const
    {
        return STANDARD(time(now_ms));
    }

    bool over(double now_ms) const
    {
        return time(now_ms) >= 1.0;
    }

  private:
    double began = 0;
    int length   = 1;
    bool on = false;
};

/** The moment a frame stands for. Frames are asked for a little early or late
 *  by the work before them; what moves must not: while frames follow each
 *  other their moments are whole refreshes apart. */
class frame_clock_t
{
  public:
    /** After a pause: the next frame is the first. */
    void restart()
    {
        running = false;
    }

    /** Milliseconds since the frame before. The first of a movement is seen
     *  one refresh after it was asked for, and has moved by that much. */
    double next(double now_ms, double refresh_ms)
    {
        if (!running || (refresh_ms <= 0))
        {
            running = true;
            at = asked = now_ms;
            return std::max(0.0, refresh_ms);
        }

        if (now_ms == asked)
        {
            return 0; // the same moment painted twice (only a test's clock stands still)
        }

        asked = now_ms;

        const double n    = std::max(1.0, std::floor((now_ms - at) / refresh_ms + 0.5));
        const double step = n * refresh_ms;
        at += step;
        if (std::abs(at - now_ms) > refresh_ms)
        {
            at = now_ms; // the clocks have drifted apart
        }

        return step;
    }

  private:
    double at = 0, asked = 0;
    bool running = false;
};

inline double mix(double a, double b, double p)
{
    return a + (b - a) * p;
}

/** 0 before FROM, 1 after TO, a straight line between. */
inline double ramp(double v, double from, double to)
{
    if (from == to)
    {
        return v < from ? 0.0 : 1.0;
    }

    return std::clamp((v - from) / (to - from), 0.0, 1.0);
}
}
}
