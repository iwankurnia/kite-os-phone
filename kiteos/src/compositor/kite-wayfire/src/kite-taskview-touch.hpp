// The rules behind a finger in Task view (owner, 2026-12-07), kept apart from
// Wayfire so that tests/taskview-touch.cpp can check them without a
// compositor. kite-overview takes such a touch and does what these rules
// decide:
//
//   a TAP (lifted within `slop`, before `hold_ms`)   as a click
//   a sideways SWIPE (past `slop`, mostly sideways)  the desktops go along with
//                                                    the finger (swipe_t in
//                                                    kite-overview-rules.hpp
//                                                    says where they stop)
//   touch and HOLD still for `hold_ms`               picks the window up (it
//                                                    flashes, grab_flash_alpha,
//                                                    and lifts); it then follows
//                                                    the finger, and lifting
//                                                    drops it; on a desktop's
//                                                    thumbnail: asks its name
//   anything else (an up-and-down move, a second     nothing
//   finger before the hold)
//
// So a window is never dragged by a finger that starts moving at once: that
// is the desktops' swipe. Held and lifted without moving, the window simply
// goes back to its place (no menu: Task view has none). The hold time and the
// slop are kite-touchpad's long press (500 ms, 14 px), the rule every touch in
// KiteOS follows: hold to grab, move to drag.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

namespace kite
{
struct taskview_touch_config_t
{
    double slop      = 14.0; // px a tap or a hold stays within
    uint32_t hold_ms = 500;  // kite-touchpad's long press
    double ratio     = 1.2;  // sideways at least this many times the vertical
};

class taskview_touch_t
{
  public:
    enum state_t
    {
        IDLE,
        PENDING, // down, still within the slop, before the hold time
        SWIPE,   // moved sideways: the desktops follow
        OTHER,   // moved some other way: nothing
        HELD,    // held still for hold_ms on a window: it is grabbed
        DEAD,    // a second finger came before anything was decided
    };

    enum outcome_t
    {
        NOTHING,
        TAP,
        DROP, // a held window is let go
    };

    taskview_touch_config_t config;

    void down(int id, uint32_t t, double x, double y, bool on_window)
    {
        fingers++;
        if (fingers > 1)
        {
            if (state != HELD)
            {
                state = DEAD;
            }

            return;
        }

        state = PENDING;
        this->id = id;
        window   = on_window;
        x0 = lx = x;
        y0 = ly = y;
        t0 = t;
    }

    state_t motion(int id, uint32_t t, double x, double y)
    {
        (void)t;
        if (id != this->id)
        {
            return state;
        }

        lx = x;
        ly = y;
        if ((state == PENDING) && (std::hypot(x - x0, y - y0) > config.slop))
        {
            const double dx = std::fabs(x - x0), dy = std::fabs(y - y0);
            state = (dx >= config.ratio * dy) ? SWIPE : OTHER;
        }

        return state;
    }

    /** When fire() is due (ms); 0 when no hold is pending. */
    uint32_t deadline() const
    {
        return ((state == PENDING) && window) ? t0 + config.hold_ms : 0;
    }

    /** Time T has been reached: true once, when the window is grabbed. */
    bool fire(uint32_t t)
    {
        if ((state == PENDING) && window && (t >= t0 + config.hold_ms))
        {
            state = HELD;
            return true;
        }

        return false;
    }

    outcome_t up(int id, uint32_t t, double x, double y)
    {
        (void)t;
        if (fingers > 0)
        {
            fingers--;
        }

        outcome_t result = NOTHING;
        if (id == this->id)
        {
            lx = x;
            ly = y;
            switch (state)
            {
              case PENDING:
                result = (std::hypot(x - x0, y - y0) <= config.slop) ? TAP : NOTHING;
                break;

              case HELD:
                result = DROP;
                break;

              default:
                break;
            }

            state    = (fingers > 0) ? DEAD : IDLE;
            this->id = -1;
        } else if (fingers == 0)
        {
            state = IDLE;
        }

        return result;
    }

    state_t get_state() const
    {
        return state;
    }

    /** A touch is in progress (every finger of it belongs to Task view). */
    bool busy() const
    {
        return fingers > 0;
    }

    bool held() const
    {
        return state == HELD;
    }

    /** Where the touch went down. */
    double down_x() const
    {
        return x0;
    }

    double down_y() const
    {
        return y0;
    }

    void reset()
    {
        state   = IDLE;
        fingers = 0;
        id = -1;
    }

  private:
    state_t state = IDLE;
    int fingers   = 0;
    int id = -1;
    bool window = false;
    double x0 = 0, y0 = 0, lx = 0, ly = 0;
    uint32_t t0 = 0;
};

/** The grabbed flash (owner, 2026-12-07: the item flashes the moment a hold
 *  grabs it, as everywhere in KiteOS): how strong the accent pulse over a
 *  window just grabbed in Task view is, ELAPSED ms after the hold, 0 to 1:
 *  PULSES pulses (sin squared) within DURATION ms, from nothing and back to
 *  nothing, after which the window's lift (4 %) stays as its grabbed look.
 *  Reduce motion: not shown at all (the lift alone). */
inline double grab_flash_alpha(uint32_t elapsed, uint32_t duration = 350, int pulses = 2)
{
    if ((duration == 0) || (pulses <= 0) || (elapsed >= duration))
    {
        return 0.0;
    }

    const double s = std::sin(M_PI * pulses * (double)elapsed / duration);
    return s * s;
}
}
