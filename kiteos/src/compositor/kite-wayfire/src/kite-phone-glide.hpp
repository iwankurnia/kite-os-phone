// kite-phone-glide.hpp: two-finger touchpad scrolling in a KiteOS Phone
// window, tuned as KiteOS Phone for macOS does it (owner, 2026-12-11: "there
// is no momentum at all while scrolling using touchpad", then "Glide like the
// Mac"). kite-phone-keys feeds it the touchpad's scroll amounts over a phone
// window and sends the glide with its virtual pointer.
//
// - Speed: SDL (inside scrcpy) makes one Android scroll step of every 10
//   points the touchpad reports, and Android moves about 64 dp a step, so
//   the page ran about six times further than the fingers. Scaled so that
//   POINTS_PER_STEP / speed points of finger travel are one step; speed 1 is
//   the Mac's Geometry.trackpadPointsPerNotch, the page under the fingers,
//   which felt too slow here (owner, 2026-12-11: "sroll too slow now"), so
//   the speed is the kite-phone-keys/scroll_speed option, DEFAULT_SPEED.
// - One axis a gesture: the first LOCK_POINTS of travel decide; from then the
//   other axis is held at nothing until the fingers lift, glide included (the
//   Mac's ScrollAxisLock). Before that both pass.
// - The glide: Wayland sends no momentum (the touchpad only says "stop" when
//   the fingers lift), SDL makes none and Android does not fling a wheel
//   step, so the page stopped dead. At the lift, the fingers' speed over the
//   last VELOCITY_MS goes on at a share of it (kite-phone-keys/glide,
//   DEFAULT_SHARE; the Mac's momentumShare is 0.4) and slows away over
//   kite-phone-keys/glide_time ms (DEFAULT_GLIDE_TIME, the time it takes to
//   fall to a third, as iOS and macOS), sent every TICK_MS.
//   The defaults were tuned by the owner with sliders on the Fujitsu
//   (2026-12-11): speed 2.5, glide 0.5, from 2200 points a second, 500 ms.
//   Fingers that rested REST_MS before lifting leave no glide, and so do
//   fingers slower than kite-phone-keys/glide_from (DEFAULT_GLIDE_FROM points
//   a second) at the lift: only a quick flick glides, a slow scroll stops
//   where the fingers left it (owner, 2026-12-11: "make that momentum only
//   apply when I scroll fast").
// - Anything else stops a glide at once: new scrolling, a pointer movement or
//   a click (kite-phone-keys).
//
// Battery: a few sums per scroll event; the 16 ms timer runs only while a
// glide is on (a second and a half at most).
#pragma once

#include <cmath>
#include <cstdint>
#include <deque>

namespace kite::phone_glide
{
constexpr double SDL_UNIT        = 10.0;  // touchpad points SDL makes one wheel step of (WAYLAND_WHEEL_AXIS_UNIT)
constexpr double POINTS_PER_STEP = 64.0;  // finger travel for one Android scroll step (the Mac's)
constexpr double DEFAULT_SPEED   = 2.5;   // times the Mac's pace (tunable)
constexpr double LOCK_POINTS     = 3.0;   // travel that decides the gesture's axis
constexpr double DEFAULT_SHARE   = 0.5;   // the glide's share of the fingers' speed (tunable)
constexpr double DEFAULT_GLIDE_TIME = 500.0; // (ms) the glide's speed falls to a third (1/e) in this time (tunable)
constexpr int VELOCITY_MS        = 80;    // the fingers' speed is taken over this long before the lift
constexpr double DEFAULT_GLIDE_FROM = 2200.0; // (points a second) slower fingers at the lift: no glide (tunable)
constexpr int REST_MS            = 50;    // fingers still this long before lifting: no glide
constexpr int TICK_MS            = 16;    // a glide step this often
constexpr int GLIDE_MAX_MS       = 1500;  // and never longer
constexpr double STOP_SPEED      = 0.002; // (scaled points a ms) slower than this: over

enum class axis_t
{
    NONE,
    VERTICAL,
    HORIZONTAL,
};

// One two-finger scroll, from the first movement to the lift.
class gesture_t
{
  public:
    // SPEED: times the Mac's pace (out of range: DEFAULT_SPEED); SHARE: the
    // glide's share of the fingers' speed (out of range: DEFAULT_SHARE).
    // GLIDE_FROM: the fingers' speed at the lift (points a second) from which
    // they glide (out of range: DEFAULT_GLIDE_FROM).
    explicit gesture_t(double speed = DEFAULT_SPEED, double share = DEFAULT_SHARE,
        double glide_from = DEFAULT_GLIDE_FROM) :
        scale(((speed > 0.0) && (speed <= 20.0) ? speed : DEFAULT_SPEED) * SDL_UNIT / POINTS_PER_STEP),
        share(((share >= 0.0) && (share <= 1.0)) ? share : DEFAULT_SHARE),
        from(((glide_from >= 0.0) && (glide_from <= 10000.0) ? glide_from : DEFAULT_GLIDE_FROM) / 1000.0)
    {}

    // A scroll event (the touchpad's amount, VERTICAL or not, at TIME ms):
    // the amount to pass on, scaled, or nothing on the axis held still.
    double scroll(bool vertical, double delta, uint32_t time)
    {
        if (locked == axis_t::NONE)
        {
            (vertical ? travel_y : travel_x) += std::fabs(delta);
            if (std::hypot(travel_x, travel_y) >= LOCK_POINTS)
            {
                locked = (travel_y >= travel_x) ? axis_t::VERTICAL : axis_t::HORIZONTAL;
            }
        }

        if ((locked != axis_t::NONE) && (vertical != (locked == axis_t::VERTICAL)))
        {
            return 0.0;
        }

        const double out = delta * scale;
        if (locked != axis_t::NONE)
        {
            samples.push_back({time, out});
            while (!samples.empty() && (time - samples.front().time > (uint32_t)VELOCITY_MS * 2))
            {
                samples.pop_front();
            }
        }

        return out;
    }

    // The fingers lifted at TIME (the touchpad's stop on AXIS): the glide's
    // starting speed in scaled points a ms (0: no glide).
    double lift(bool vertical, uint32_t time) const
    {
        if ((locked == axis_t::NONE) || (vertical != (locked == axis_t::VERTICAL)) || (samples.size() < 2))
        {
            return 0.0;
        }

        const auto& last = samples.back();
        if (time - last.time > (uint32_t)REST_MS)
        {
            return 0.0;
        }

        // the events of the last VELOCITY_MS: their amounts over their span
        // (the first one's amount happened before the span begins)
        double sum = 0.0;
        uint32_t first = last.time;
        bool any = false;
        for (auto it = samples.rbegin(); it != samples.rend(); ++it)
        {
            if (last.time - it->time > (uint32_t)VELOCITY_MS)
            {
                break;
            }

            if (any)
            {
                sum += (it - 1)->amount;
            }

            first = it->time;
            any = true;
        }

        const uint32_t span = last.time - first;
        if (span == 0)
        {
            return 0.0;
        }

        const double v = sum / span;                    // scaled points a ms
        return (std::fabs(v) / scale < from) ? 0.0 : share * v;   // the fingers' own speed decides
    }

    axis_t axis() const
    {
        return locked;
    }

  private:
    struct sample_t
    {
        uint32_t time;
        double amount;
    };

    double scale, share, from;   // from: the fingers' points a ms
    axis_t locked = axis_t::NONE;
    double travel_x = 0.0, travel_y = 0.0;
    std::deque<sample_t> samples;
};

// The glide after a lift: SPEED scaled points a ms on one axis, slowing.
class glide_t
{
  public:
    // TIME: ms for the speed to fall to a third (out of range: DEFAULT_GLIDE_TIME).
    glide_t(bool vertical, double speed, double time = DEFAULT_GLIDE_TIME) :
        vertical(vertical), speed(speed),
        time(((time >= 20.0) && (time <= 3000.0)) ? time : DEFAULT_GLIDE_TIME)
    {}

    // DT ms on: the amount to send now; false once it is over.
    bool step(double dt, double& out)
    {
        elapsed += dt;
        if ((std::fabs(speed) < STOP_SPEED) || (elapsed > GLIDE_MAX_MS))
        {
            out = 0.0;
            return false;
        }

        // the distance covered while the speed falls by exp(-dt / time)
        const double keep = std::exp(-dt / time);
        out = speed * (1.0 - keep) * time;
        speed *= keep;
        return true;
    }

    const bool vertical;

  private:
    double speed;
    double time;
    double elapsed = 0.0;
};
}
