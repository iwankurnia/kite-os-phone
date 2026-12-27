// What a finger at the phone's edges means (docs/PHONE-UX.md, "Gestures"):
// which touches are the system's, how fast the finger is, and what becomes of
// a gesture when it is let go. Positions are logical pixels on the screen,
// times the touch events' own milliseconds. Free of Wayfire
// (tests/motion-gesture.cpp).
#pragma once

#include "kite-motion-spring.hpp"

#include <array>
#include <cstdint>

namespace kite
{
namespace motion
{
struct point_t
{
    double x = 0, y = 0;
};

/** The finger's speed over its last moments: the slope through the samples,
 *  not the last two of them (a touch screen's steps are uneven). */
class speed_t
{
  public:
    void clear()
    {
        count = 0;
    }

    void add(uint32_t ms, point_t p)
    {
        if (count && (at(0).ms == ms))
        {
            at(0).p = p; // two reports of one moment: the later one
            return;
        }

        head = (head + 1) % SIZE;
        samples[head] = {ms, p};
        count = std::min(count + 1, SIZE);
    }

    point_t get(uint32_t now) const
    {
        if ((count < 2) || (int32_t(now - at(0).ms) > tuning::SPEED_STALE_MS))
        {
            return {};
        }

        const uint32_t last = at(0).ms;
        double n = 0, t = 0, x = 0, y = 0, tt = 0, tx = 0, ty = 0;
        for (int i = 0; i < count; i++)
        {
            const auto& s = at(i);
            if (int32_t(last - s.ms) > tuning::SPEED_WINDOW_MS)
            {
                break;
            }

            const double ago = -double(int32_t(last - s.ms)) / 1000.0;
            n  += 1;
            t  += ago;
            x  += s.p.x;
            y  += s.p.y;
            tt += ago * ago;
            tx += ago * s.p.x;
            ty += ago * s.p.y;
        }

        const double d = n * tt - t * t;
        if ((n < 2) || (d < 1e-9))
        {
            return {};
        }

        return {(n * tx - t * x) / d, (n * ty - t * y) / d};
    }

  private:
    static constexpr int SIZE = 16;
    struct sample_t
    {
        uint32_t ms = 0;
        point_t p;
    };

    std::array<sample_t, SIZE> samples{};
    int head = 0, count = 0;

    const sample_t& at(int ago) const
    {
        return samples[(head - ago + SIZE) % SIZE];
    }

    sample_t& at(int ago)
    {
        return samples[(head - ago + SIZE) % SIZE];
    }
};

enum class edge_t
{
    NONE,
    BOTTOM,
    LEFT,
    RIGHT,
    TOP,
};

/** Which edges mean something now. */
struct edges_t
{
    bool bottom = true, sides = true, top = true;
};

/** One finger, from the touch to the lift. Until claimed() the touch is the
 *  app's like any other. */
class finger_t
{
  public:
    enum verdict_t
    {
        NOT_MINE, // another finger, or one that is the app's for good
        WATCHING, // the app's still
        CLAIMED,  // the system's from this moment on: cancel it for the app
        MOVING,   // the system's, once more
    };

    /** True when it is worth watching. */
    bool down(int id, uint32_t ms, point_t p, double width, double height, edges_t allowed)
    {
        if (this->id >= 0)
        {
            return false;
        }

        start = now = p;
        began = ms;
        maybe_bottom = allowed.bottom && (p.y >= height - tuning::BOTTOM_STRIP);
        maybe_top    = allowed.top && !maybe_bottom && (p.y < tuning::TOP_STRIP);
        maybe_left   = allowed.sides && !maybe_bottom && (p.x < tuning::SIDE_STRIP);
        maybe_right  = allowed.sides && !maybe_bottom && (p.x >= width - tuning::SIDE_STRIP);
        edge_ = edge_t::NONE;
        if (!maybe_bottom && !maybe_top && !maybe_left && !maybe_right)
        {
            return false;
        }

        this->id = id;
        speed.clear();
        speed.add(ms, p);
        return true;
    }

    /** A finger taken from the middle of the screen (follow_finger): claimed, and its way counted from FROM. */
    void take(int id, uint32_t ms, point_t p, edge_t as, point_t from)
    {
        this->id = id;
        start = from;
        now   = p;
        began = ms;
        edge_ = as;
        speed.clear();
        speed.add(ms, p);
    }

    verdict_t motion(int id, uint32_t ms, point_t p)
    {
        if ((id != this->id) || (this->id < 0))
        {
            return NOT_MINE;
        }

        now = p;
        speed.add(ms, p);
        if (edge_ != edge_t::NONE)
        {
            return MOVING;
        }

        const double dx = p.x - start.x, dy = p.y - start.y;
        const double ax = std::abs(dx), ay = std::abs(dy);
        if (maybe_bottom)
        {
            // Up, or along the bottom either way. Down is the edge of the glass.
            if ((-dy >= tuning::BOTTOM_SLOP) || (ax >= tuning::BOTTOM_SLOP * 2))
            {
                return claim(edge_t::BOTTOM);
            }

            return WATCHING;
        }

        if (maybe_top && (dy >= tuning::TOP_SLOP) && (dy > ax))
        {
            return claim(edge_t::TOP);
        }

        const double in = maybe_left ? dx : (maybe_right ? -dx : 0);
        if ((in >= tuning::SIDE_SLOP) && (in >= tuning::SIDE_ANGLE * ay))
        {
            if (int32_t(ms - began) <= tuning::SIDE_WAIT_MS)
            {
                return claim(maybe_left ? edge_t::LEFT : edge_t::RIGHT);
            }

            return give_up();
        }

        if (maybe_left || maybe_right)
        {
            if ((ay >= tuning::SIDE_GIVE_UP) || (in <= -tuning::SIDE_SLOP))
            {
                maybe_left = maybe_right = false;
            }
        }

        if (maybe_top && ((ax >= tuning::SIDE_GIVE_UP) || (dy <= -tuning::TOP_SLOP)))
        {
            maybe_top = false;
        }

        return (maybe_top || maybe_left || maybe_right) ? WATCHING : give_up();
    }

    /** Lifted (or lost): free for the next one. True when it was claimed. */
    bool up(int id)
    {
        if ((id != this->id) || (this->id < 0))
        {
            return false;
        }

        this->id = -1;
        return edge_ != edge_t::NONE;
    }

    void reset()
    {
        id    = -1;
        edge_ = edge_t::NONE;
    }

    bool owns(int id) const
    {
        return (id >= 0) && (id == this->id);
    }

    bool claimed() const
    {
        return (id >= 0) && (edge_ != edge_t::NONE);
    }

    int which() const
    {
        return id;
    }

    edge_t edge() const
    {
        return edge_;
    }

    point_t from() const
    {
        return start;
    }

    point_t at() const
    {
        return now;
    }

    /** Since the touch: 1:1 from its first pixel, what recognising took included. */
    point_t moved() const
    {
        return {now.x - start.x, now.y - start.y};
    }

    point_t velocity(uint32_t ms) const
    {
        return speed.get(ms);
    }

  private:
    int id = -1;
    edge_t edge_ = edge_t::NONE;
    point_t start, now;
    uint32_t began = 0;
    bool maybe_bottom = false, maybe_top = false, maybe_left = false, maybe_right = false;
    speed_t speed;

    verdict_t claim(edge_t e)
    {
        edge_ = e;
        return CLAIMED;
    }

    verdict_t give_up()
    {
        id = -1;
        return NOT_MINE;
    }
};

/** Where a movement at SPEED would have come to rest. */
inline double projected(double at, double speed)
{
    return at + speed * tuning::PROJECT;
}

// ------------------------------------------------- what a let-go gesture does --

enum class bottom_end_t
{
    BACK_TO_APP,
    HOME,
    TASKS,
    BEFORE, // the app on the left
    AFTER,  // the app on the right
};

/** A finger from the bottom edge over an app: LIFT is how far up it is, SHIFT
 *  how far to the right; UP and RIGHT its speed. */
inline bottom_end_t bottom_end(double lift, double shift, double up, double right, double width, double height,
    bool tasks_armed, bool has_before, bool has_after)
{
    const double pl = projected(lift, up), ps = projected(shift, right);
    if (tasks_armed && (up < tuning::TASKS_FLICK))
    {
        return (pl > tuning::TASKS_LEAVE * height) ? bottom_end_t::TASKS : bottom_end_t::BACK_TO_APP;
    }

    // Sideways when that is where it is mostly going.
    if (std::abs(ps) > std::abs(pl))
    {
        if ((ps > width / 2) && has_before)
        {
            return bottom_end_t::BEFORE;
        }

        if ((ps < -width / 2) && has_after)
        {
            return bottom_end_t::AFTER;
        }

        return bottom_end_t::BACK_TO_APP;
    }

    return (pl > tuning::HOME_RANGE * height / 2) ? bottom_end_t::HOME : bottom_end_t::BACK_TO_APP;
}

/** Which app a finger along the bottom is on its way to: the one before (-1), the one after (1), none (0). ASIDE is its
 *  way to the right, UP that upwards. At the first word of it that says so clearly; on the way Home nobody is woken for
 *  a finger that is not quite straight. */
inline int heads_aside(double aside, double up)
{
    const double far = std::abs(aside);
    const bool clear = (far >= tuning::BOTTOM_SLOP * 2) && (far > 2 * up);
    return clear || ((far > 12) && (far > up)) ? (aside > 0 ? -1 : 1) : 0;
}

/** Slow and high enough for Task view (asked on each move and each frame). */
inline bool tasks_arm(double lift, double shift, point_t speed, double width, double height)
{
    return (lift > tuning::TASKS_AT * height) && (std::hypot(speed.x, speed.y) < tuning::TASKS_SLOW) &&
           (std::abs(shift) < width * 0.75);
}

/** A surface pulled in or out: OPEN is how much of it is on the screen, SPEED
 *  towards open. */
inline bool sheet_opens(double open, double speed, double full, bool was_open, double range = tuning::SHEET_RANGE)
{
    const double middle = full * range / 2;
    const double end    = projected(open, speed);
    return was_open ? (full - end < middle) : (end > middle);
}

/** A finger IN from a side edge. */
inline bool back_goes(double in, double speed)
{
    return (projected(in, speed) >= tuning::BACK_COMMIT) && (speed > -tuning::BACK_REVERSE);
}

/** A pull with nothing behind it: follows less and less, to at most LIMIT. */
inline double rubber(double pull, double limit)
{
    const double a = std::abs(pull) * tuning::RUBBER;
    return std::copysign(limit * (1 - 1 / (a / limit + 1)), pull);
}
}
}
