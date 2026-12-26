// The gestures behind kite-touchpad ("the touch screen as a laptop touchpad"),
// kept apart from Wayfire so that tests/touchpad-gesture.cpp can check them
// without a compositor. Positions are in pixels (the caller scales the
// screen's 0..1 touch positions), times in milliseconds.
//
//   one finger slides      the pointer moves relative to where it is, faster
//                          when the finger is quicker (a gain curve)
//   quick tap              left click (press and release)
//   two fingers tap        right click
//   three fingers tap      middle click
//   two fingers slide      smooth scroll (axis deltas; a stop when they lift)
//   tap, then touch again  the left button was pressed by the tap and is held
//   and slide              while the finger slides (drag); lifting releases it
//
// As libinput does on a touchpad, the press of a tap is sent when the finger
// lifts and its release waits `drag_window` ms for a second touch to turn it
// into a drag; without one, tick() releases it. So a tap and a double tap
// are two clicks, and a tap-drag on a file is one press, not a double click.
//
// Battery: pure arithmetic per event; the only thing in time is deadline(),
// which is non-zero for at most `drag_window` ms after a tap (the plug-in
// arms one one-shot timer for it).
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace kite
{
// Linux input event codes (<linux/input-event-codes.h>), kept here so the
// header needs nothing.
constexpr uint32_t TP_BTN_LEFT   = 0x110;
constexpr uint32_t TP_BTN_RIGHT  = 0x111;
constexpr uint32_t TP_BTN_MIDDLE = 0x112;

struct touchpad_action_t
{
    enum kind_t
    {
        MOVE,   // dx, dy: the pointer moves by this many pixels
        BUTTON, // button, pressed
        SCROLL, // dx, dy: axis deltas (0, 0 with `stop` set: the fingers lifted)
    };

    kind_t kind;
    double dx = 0, dy = 0;
    uint32_t button = 0;
    bool pressed    = false;
    bool stop = false; // SCROLL: the scroll has ended
    uint32_t time = 0;
};

struct touchpad_config_t
{
    double speed = 1.0;          // pointer speed multiplier
    double scroll_speed = 1.0;   // scroll multiplier
    bool natural_scroll = true;  // the content follows the fingers
    bool tap_to_click   = true;
    uint32_t tap_ms     = 220;   // longer than this is a hold, not a tap
    uint32_t drag_window = 220;  // a second touch within this is a tap-drag
    double tap_slop = 14.0;      // pixels a finger may stray and still tap
    double scroll_slop = 10.0;   // pixels before two fingers start scrolling
    // Pointer gain: base up to base * (1 + extra) between the two speeds
    // (pixels per millisecond). Slow movements stay precise, a flick crosses
    // the screen.
    double base_gain  = 0.9;
    double gain_extra = 2.2;
    double slow_speed = 0.25;
    double fast_speed = 2.5;
};

class touchpad_t
{
  public:
    touchpad_config_t config;
    /** What to do, in order, since the last take(). */
    std::vector<touchpad_action_t> out;

    /** The actions so far, cleared. */
    std::vector<touchpad_action_t> take()
    {
        std::vector<touchpad_action_t> r;
        r.swap(out);
        return r;
    }

    void down(int id, uint32_t t, double x, double y)
    {
        if (count() >= MAX)
        {
            return;
        }

        const int before = count();
        finger_t f;
        f.id = id;
        f.x  = f.x0 = x;
        f.y  = f.y0 = y;
        f.t0 = t;
        fingers[n++] = f;
        if (before == 0)
        {
            session_start = t;
            peak = 1;
            moved = false;
            scrolling = false;
            if (state == state_t::tapped && (t - tap_up) <= config.drag_window)
            {
                state = state_t::drag_pending; // the button is still held
                second_down = t;
            } else
            {
                finish_tap(t); // too late: the held button goes up
                state = state_t::touching;
            }
        } else
        {
            peak = std::max(peak, count());
            if (state == state_t::drag_pending || state == state_t::dragging)
            {
                // a second finger while dragging: leave it to the first
            } else
            {
                state = state_t::touching;
            }

            two_x0 = cx();
            two_y0 = cy();
            last_cx = two_x0;
            last_cy = two_y0;
        }
    }

    void motion(int id, uint32_t t, double x, double y)
    {
        int i = index(id);
        if (i < 0)
        {
            return;
        }

        finger_t& f  = fingers[i];
        const double dx = x - f.x, dy = y - f.y;
        const uint32_t dt = std::max<uint32_t>(1, t - f.last_t());
        f.x = x;
        f.y = y;
        f.t_last = t;
        if (dx == 0 && dy == 0)
        {
            return;
        }

        if (count() == 1)
        {
            if (!moved && (std::hypot(x - f.x0, y - f.y0) > config.tap_slop))
            {
                moved = true;
            }

            if (state == state_t::drag_pending && (moved || (t - second_down) > config.tap_ms))
            {
                state = state_t::dragging; // the button stays held
            }

            pointer_move(t, dx, dy, dt);
        } else if (count() == 2 && (state != state_t::dragging) && (state != state_t::drag_pending))
        {
            const double mx = cx(), my = cy();
            if (!scrolling && (std::hypot(mx - two_x0, my - two_y0) > config.scroll_slop))
            {
                scrolling = true;
                moved     = true;
                last_cx   = mx;
                last_cy   = my;
            }

            if (scrolling)
            {
                scroll(t, mx - last_cx, my - last_cy);
                last_cx = mx;
                last_cy = my;
            }
        } else if (count() >= 3)
        {
            if (std::hypot(x - f.x0, y - f.y0) > config.tap_slop)
            {
                moved = true;
            }
        }
    }

    void up(int id, uint32_t t)
    {
        int i = index(id);
        if (i < 0)
        {
            return;
        }

        const double strayed = std::hypot(fingers[i].x - fingers[i].x0, fingers[i].y - fingers[i].y0);
        if (strayed > config.tap_slop)
        {
            moved = true;
        }

        const int before = count();
        for (int k = i; k + 1 < n; k++)
        {
            fingers[k] = fingers[k + 1];
        }

        n--;
        if (before == 2 && scrolling && n == 1)
        {
            scrolling = false;
            end_scroll(t);
            fingers[0].x0 = fingers[0].x;
            fingers[0].y0 = fingers[0].y;
            moved = true; // the finger left on the screen is not a tap
        }

        if (n > 0)
        {
            return;
        }

        // The last finger is up.
        if (scrolling)
        {
            scrolling = false;
            end_scroll(t);
        }

        const bool quick = (t - session_start) <= config.tap_ms;
        const bool tap   = quick && !moved && config.tap_to_click;
        switch (state)
        {
          case state_t::drag_pending:
            if (tap)
            {
                // A second tap: the first click ends, a second one begins.
                button(t, TP_BTN_LEFT, false);
                button(t, TP_BTN_LEFT, true);
                state  = state_t::tapped;
                tap_up = t;
            } else
            {
                // Held without a slide: still a drag of nothing.
                button(t, TP_BTN_LEFT, false);
                state = state_t::idle;
            }

            break;

          case state_t::dragging:
            button(t, TP_BTN_LEFT, false);
            state = state_t::idle;
            break;

          case state_t::touching:
            state = state_t::idle;
            if (tap && peak == 1)
            {
                button(t, TP_BTN_LEFT, true);
                state  = state_t::tapped;
                tap_up = t;
            } else if (tap && peak == 2)
            {
                click(t, TP_BTN_RIGHT);
            } else if (tap && peak == 3)
            {
                click(t, TP_BTN_MIDDLE);
            }

            break;

          default:
            state = state_t::idle;
            break;
        }

        peak = 0;
    }

    /** When tick() must be called: 0 for never, else a time in ms. */
    uint32_t deadline() const
    {
        return state == state_t::tapped ? tap_up + config.drag_window + 1 : 0;
    }

    /** Time has reached T: a tap that nothing followed lets go of the button. */
    void tick(uint32_t t)
    {
        if (state == state_t::tapped && t > tap_up + config.drag_window)
        {
            finish_tap(t);
        }
    }

    /** Every finger lifted at once (the touch screen went away, a cancel). */
    void reset(uint32_t t)
    {
        if (scrolling)
        {
            end_scroll(t);
        }

        if (state == state_t::tapped || state == state_t::drag_pending || state == state_t::dragging)
        {
            button(t, TP_BTN_LEFT, false);
        }

        n = 0;
        scrolling = false;
        state     = state_t::idle;
        peak = 0;
    }

    int fingers_down() const
    {
        return n;
    }

    /** The pointer gain for a speed in pixels per millisecond. */
    double gain(double v) const
    {
        double u = (v - config.slow_speed) / std::max(1e-6, config.fast_speed - config.slow_speed);
        u = std::min(1.0, std::max(0.0, u));
        u = u * u * (3 - 2 * u); // smoothstep: no kink where it starts and ends
        return config.speed * config.base_gain * (1 + config.gain_extra * u);
    }

  private:
    static constexpr int MAX = 5;
    enum class state_t
    {
        idle,
        touching,     // fingers down, deciding
        tapped,       // a tap's button is held, waiting for a second touch
        drag_pending, // the second touch is down, not yet sliding
        dragging,
    };

    struct finger_t
    {
        int id = -1;
        double x = 0, y = 0, x0 = 0, y0 = 0;
        uint32_t t0 = 0, t_last = 0;
        uint32_t last_t() const
        {
            return t_last ? t_last : t0;
        }
    };

    finger_t fingers[MAX];
    int n = 0;
    state_t state = state_t::idle;
    uint32_t session_start = 0, tap_up = 0, second_down = 0;
    int peak = 0;
    bool moved = false, scrolling = false;
    double two_x0 = 0, two_y0 = 0, last_cx = 0, last_cy = 0;

    int count() const
    {
        return n;
    }

    int index(int id) const
    {
        for (int i = 0; i < n; i++)
        {
            if (fingers[i].id == id)
            {
                return i;
            }
        }

        return -1;
    }

    double cx() const
    {
        double s = 0;
        for (int i = 0; i < n; i++)
        {
            s += fingers[i].x;
        }

        return n ? s / n : 0;
    }

    double cy() const
    {
        double s = 0;
        for (int i = 0; i < n; i++)
        {
            s += fingers[i].y;
        }

        return n ? s / n : 0;
    }

    void pointer_move(uint32_t t, double dx, double dy, uint32_t dt)
    {
        const double g = gain(std::hypot(dx, dy) / dt);
        touchpad_action_t a{touchpad_action_t::MOVE};
        a.dx   = dx * g;
        a.dy   = dy * g;
        a.time = t;
        out.push_back(a);
    }

    void scroll(uint32_t t, double dx, double dy)
    {
        const double s = config.scroll_speed * (config.natural_scroll ? -1.0 : 1.0);
        touchpad_action_t a{touchpad_action_t::SCROLL};
        a.dx   = dx * s;
        a.dy   = dy * s;
        a.time = t;
        out.push_back(a);
    }

    void end_scroll(uint32_t t)
    {
        touchpad_action_t a{touchpad_action_t::SCROLL};
        a.stop = true;
        a.time = t;
        out.push_back(a);
    }

    void button(uint32_t t, uint32_t code, bool pressed)
    {
        touchpad_action_t a{touchpad_action_t::BUTTON};
        a.button  = code;
        a.pressed = pressed;
        a.time    = t;
        out.push_back(a);
    }

    void click(uint32_t t, uint32_t code)
    {
        button(t, code, true);
        button(t, code, false);
    }

    /** The button of a tap nothing followed goes up. */
    void finish_tap(uint32_t t)
    {
        if (state == state_t::tapped)
        {
            button(t, TP_BTN_LEFT, false);
            state = state_t::idle;
        }
    }
};

/** Long press (Touchscreen mode), the touch rule (owner, 2026-12-07):
 *
 *   touch and HOLD still (within `slop`) for `delay_ms`: the touch is HELD
 *     (grabbed); nothing is sent yet and the app keeps the touch;
 *   held, then moved past the drag threshold (drag_px()): a DRAG, the app's
 *     own (it saw every movement); no menu;
 *   held, then lifted without passing the threshold: the RIGHT CLICK (the
 *     plug-in cancels the app's touch so it never sees that lift, then
 *     clicks with the right button where the finger is);
 *   moved past `slop` before `delay_ms`, a second finger, or lifted early:
 *     no long press at all (a scroll, a swipe, a tap).
 *
 * The drag threshold is the one KiteOS's apps use for a finger
 * (ui/kitetouch.py drag_px(): DRAG_MM 4 mm, at least DRAG_MIN_PX 16 px, so
 * above the slop); tests/shell/test_touchmode.py checks the two agree.
 * Only the timing and distances are here; the plug-in arms one one-shot timer
 * for deadline() and calls fire() when it runs out. */
class longpress_t
{
  public:
    uint32_t delay_ms  = 500;
    double slop        = 14.0;
    double drag_mm     = 4.0;   // ui/kitetouch.py DRAG_MM
    double drag_min_px = 16.0;  // ui/kitetouch.py DRAG_MIN_PX
    double px_per_mm   = 5.0;   // set by the plug-in; ui/kitetouch.py FALLBACK_PX_PER_MM

    /** How far a held finger moves before it is a drag (px). */
    double drag_px() const
    {
        return std::max(drag_min_px, std::round(drag_mm * px_per_mm));
    }

    void down(int id, uint32_t t, double x, double y)
    {
        fingers++;
        if (fingers == 1)
        {
            armed = true;
            held_ = dragged_ = false;
            this->id = id;
            x0 = x;
            y0 = y;
            t0 = t;
        } else
        {
            armed = false;     // a second finger: not a long press
            dragged_ = true;   // and a held one opens no menu
        }
    }

    void motion(int id, double x, double y)
    {
        if (id != this->id)
        {
            return;
        }

        if (armed && (std::hypot(x - x0, y - y0) > slop))
        {
            armed = false;
        }

        if (held_ && (std::max(std::fabs(x - x0), std::fabs(y - y0)) > drag_px()))
        {
            dragged_ = true;
        }
    }

    /** A finger lifted at T, the touch screen's own time. True when it is the
     *  held finger that never passed the drag threshold: the right click is
     *  due now. A busy compositor's timer can run out before the lift is read:
     *  the lift's time says whether the finger rested that long, so a short
     *  tap stays one (T 0: not known). */
    bool up(int id, uint32_t t = 0)
    {
        if (fingers > 0)
        {
            fingers--;
        }

        armed = false;
        const bool rested = !t || ((int32_t)(t - t0) >= (int32_t)delay_ms);
        const bool menu   = held_ && rested && !dragged_ && (id == this->id);
        if ((id == this->id) || (fingers == 0))
        {
            held_ = dragged_ = false;
            this->id = -1;
        }

        return menu;
    }

    /** When fire() is due (ms), 0 when no long press is pending. */
    uint32_t deadline() const
    {
        return armed ? t0 + delay_ms : 0;
    }

    /** Time T has been reached: true once, when the touch becomes held. */
    bool fire(uint32_t t)
    {
        if (armed && t >= t0 + delay_ms)
        {
            armed = false;
            held_ = true;
            return true;
        }

        return false;
    }

    /** Finger ID is held (and has not become a drag). */
    bool held(int id) const
    {
        return held_ && !dragged_ && (id == this->id);
    }

    /** The held finger moved past the drag threshold. */
    bool dragged() const
    {
        return held_ && dragged_;
    }

    /** No long press for the touch in progress (another gesture has it). */
    void disarm()
    {
        armed = false;
    }

    void reset()
    {
        armed = held_ = dragged_ = false;
        fingers = 0;
        id = -1;
    }

  private:
    bool armed = false, held_ = false, dragged_ = false;
    int fingers = 0, id = -1;
    double x0 = 0, y0 = 0;
    uint32_t t0 = 0;
};
}
