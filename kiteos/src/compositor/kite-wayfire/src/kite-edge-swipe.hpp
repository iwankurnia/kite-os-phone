// The rules behind kite-edge's touch screen edge swipes (owner, 2026-12-07),
// kept apart from Wayfire so that tests/edge-swipe.cpp can check them
// without a compositor.
//
// A swipe starts with ONE finger in a narrow strip at the very edge of the
// screen (STRIP_MM, a few millimetres, worked out from the screen's physical
// size) and is recognised only after a clear movement inwards (TRAVEL_MM),
// mostly at a right angle to that edge (RATIO), within MAX_MS of the finger
// going down. Until then the touch is the app's as always, so a tap or a
// short move near an edge (a scroll bar, a button by the screen's edge, the
// taskbar) keeps working. A second finger, a movement along the edge or
// outwards, or a finger that waits too long ends the watch for that touch.
//
// Edges: LEFT (swipe right: Back), RIGHT (swipe left: notifications and the
// calendar), BOTTOM (swipe up: Task view) and TOP (swipe down: the tablet
// layout's status bar over a full-screen app, owner 2026-12-13).
//
// Back is decided here, on the lift (owner, 2026-12-07, as Android's back
// gesture): a recognised swipe that is not cancelled is "armed" while the
// finger is at least COMMIT_MM in from where it went down, and commits() when
// it lifts armed. Moved back towards the edge below that and lifted, it does
// nothing. The shell's floating Back indicator shows the same state (it is
// told armed or not with each move) but never decides. The top edge is left alone
// (title bars) unless the caller allows it for the touch in down(): kite-edge
// does so only while a client asked for it and the window in front is full
// screen (it has no title bar). Its rules are the bottom edge's, downwards.
// In a corner both strips are candidates and the direction of the movement
// decides.
//
// All positions are in layout pixels; the area is the output the touch screen
// is mapped to. Times are the touch events' own milliseconds.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace kite
{
enum class edge_t
{
    NONE   = 0,
    LEFT   = 1,
    RIGHT  = 2,
    BOTTOM = 4,
    TOP    = 8,
};

inline const char *edge_name(edge_t e)
{
    switch (e)
    {
      case edge_t::LEFT:
        return "left";

      case edge_t::RIGHT:
        return "right";

      case edge_t::BOTTOM:
        return "bottom";

      case edge_t::TOP:
        return "top";

      default:
        return "none";
    }
}

/** Layout pixels per millimetre of a screen WIDTH_PX wide and PHYS_MM wide,
 *  or FALLBACK when the screen does not say (0) or says something no laptop
 *  or monitor is (projectors report odd sizes). */
inline double px_per_mm(double width_px, double phys_mm, double fallback = 4.0)
{
    if ((width_px <= 0) || (phys_mm < 40) || (phys_mm > 2000))
    {
        return fallback;
    }

    const double ppm = width_px / phys_mm;
    return ((ppm < 1.0) || (ppm > 40.0)) ? fallback : ppm;
}

struct edge_config_t
{
    double strip_mm  = 3.0;   // the strip at the edge a swipe starts in
    double min_strip = 10.0;  // px: never narrower (fingers hardly land at 0)
    double max_strip = 40.0;  // px: never wider (on a big screen with few px/mm)
    double travel_mm = 10.0;  // inward movement before it counts
    double ratio     = 1.5;   // inward at least this many times the sideways
    uint32_t max_ms  = 700;   // from the finger going down to recognition
    double commit_mm = 12.0;  // left edge: Back on the lift only this far in
};

class edge_swipe_t
{
  public:
    enum result_t
    {
        IDLE,       // nothing watched (no finger, or it is not an edge swipe)
        WATCHING,   // started in a strip, not recognised yet
        RECOGNISED, // this very event made it an edge swipe
        SWIPING,    // recognised earlier; the finger moves on
    };

    edge_config_t config;

    /** The output's box (layout px) and its pixels per millimetre. */
    void set_area(double x, double y, double w, double h, double ppm)
    {
        ax  = x;
        ay  = y;
        aw  = w;
        ah  = h;
        ppm_ = (ppm > 0) ? ppm : 4.0;
    }

    double strip_px() const
    {
        return std::clamp(config.strip_mm * ppm_, config.min_strip, config.max_strip);
    }

    double travel_px() const
    {
        return config.travel_mm * ppm_;
    }

    /** How far in (from where the finger went down) a lift commits. */
    double commit_px() const
    {
        return config.commit_mm * ppm_;
    }

    /** (X, Y) lies in the top strip of the area: the caller then decides
     *  whether the top edge is allowed for this touch (read before down()). */
    bool in_top_strip(double x, double y) const
    {
        return (aw > 0) && (ah > 0) && (x >= ax) && (x < ax + aw) && (y >= ay) && (y < ay + ah) &&
               (y - ay < strip_px());
    }

    /** A finger went down at (X, Y). True when it is being watched. The top
     *  strip is a candidate only when TOP_ALLOWED (else the touch there is
     *  the app's: title bars). */
    bool down(int id, uint32_t t, double x, double y, bool top_allowed = false)
    {
        fingers++;
        if (fingers > 1)
        {
            stop(); // a second finger: not an edge swipe (and not the end of one)
            return false;
        }

        reset_touch();
        const double s = strip_px();
        int mask = 0;
        if ((aw > 0) && (ah > 0) && (x >= ax) && (x < ax + aw) && (y >= ay) && (y < ay + ah))
        {
            if (x - ax < s)
            {
                mask |= (int)edge_t::LEFT;
            }

            if (ax + aw - x <= s)
            {
                mask |= (int)edge_t::RIGHT;
            }

            if (ay + ah - y <= s)
            {
                mask |= (int)edge_t::BOTTOM;
            }

            if (top_allowed && (y - ay < s))
            {
                mask |= (int)edge_t::TOP;
            }
        }

        if (!mask)
        {
            return false;
        }

        candidates = mask;
        this->id   = id;
        x0 = lx = x;
        y0 = ly = y;
        t0 = t;
        last_t = t;
        last_d = 0;
        speed  = 0;
        return true;
    }

    result_t motion(int id, uint32_t t, double x, double y)
    {
        if (id != this->id)
        {
            return IDLE;
        }

        lx = x;
        ly = y;
        if (chosen != edge_t::NONE)
        {
            const double d = inward(chosen, x, y);
            if (t > last_t)
            {
                // px/ms, smoothed a little: the speed when the finger lifts
                const double v = (d - last_d) / double(t - last_t);
                speed  = 0.5 * speed + 0.5 * v;
                last_t = t;
                last_d = d;
            }

            dist = d;
            return SWIPING;
        }

        if (!candidates)
        {
            return IDLE;
        }

        if (t - t0 > config.max_ms)
        {
            candidates = 0; // too slow: a press and a drag, not a swipe
            return IDLE;
        }

        const double need = travel_px();
        for (edge_t e : {edge_t::BOTTOM, edge_t::LEFT, edge_t::RIGHT, edge_t::TOP})
        {
            if (!(candidates & (int)e))
            {
                continue;
            }

            const double in = inward(e, x, y), side = sideways(e, x, y);
            if ((in < -need * 0.5) || (side > need))
            {
                // outwards, or along the edge (a scroll bar): not this edge
                candidates &= ~(int)e;
                continue;
            }

            if ((in >= need) && (in >= config.ratio * side))
            {
                chosen = e;
                candidates = 0;
                dist   = in;
                last_t = t;
                last_d = in;
                speed  = (t > t0) ? in / double(t - t0) : 0;
                return RECOGNISED;
            }
        }

        return candidates ? WATCHING : IDLE;
    }

    /** A finger lifted. True when it ended a recognised swipe (read edge(),
     *  distance() and speed() before the next down). */
    bool up(int id)
    {
        if (fingers > 0)
        {
            fingers--;
        }

        if (id != this->id)
        {
            return false;
        }

        candidates = 0;
        this->id   = -1;
        const bool was = (chosen != edge_t::NONE) && !stopped;
        ended = was;
        return was;
    }

    /** Stop watching the touch in progress before it is recognised (the
     *  plug-in found it starts somewhere it must not: Task view, the lock
     *  screen). The finger still counts. */
    void forget()
    {
        candidates = 0;
    }

    /** The touch being watched may still become a swipe from edge E (read
     *  right after down(): the left strip, where Back starts). */
    bool may_be(edge_t e) const
    {
        return (candidates & (int)e) != 0;
    }

    /** The edge of the swipe that is recognised (or just ended), else NONE. */
    edge_t edge() const
    {
        return chosen;
    }

    /** Finger ID's touch is an edge swipe now: not for the apps any more. */
    bool owns(int id) const
    {
        return (chosen != edge_t::NONE) && (id == this->id) && !ended;
    }

    /** True while a second finger cancelled a recognised swipe. */
    bool cancelled() const
    {
        return stopped && (chosen != edge_t::NONE);
    }

    /** A recognised swipe goes on (not cancelled, the finger not lifted). */
    bool active() const
    {
        return (chosen != edge_t::NONE) && !stopped && !ended;
    }

    /** The finger of a recognised, uncancelled swipe is past the commit
     *  line (it may have lifted there: see commits()). */
    bool armed() const
    {
        return (chosen != edge_t::NONE) && !stopped && (dist >= commit_px());
    }

    /** The swipe that just ended commits (the left edge: Back). Read after
     *  up() returned true; false after a cancel or below the line. */
    bool commits() const
    {
        return ended && armed();
    }

    /** Where the watched finger was last (layout px). */
    double x() const
    {
        return lx;
    }

    double y() const
    {
        return ly;
    }

    /** Inward travel from where the finger went down (px). */
    double distance() const
    {
        return dist;
    }

    /** Inward speed at the last movement (px per ms; negative: outwards;
     *  the top edge: positive downwards). */
    double speed_px_ms() const
    {
        return speed;
    }

    void reset()
    {
        fingers = 0;
        reset_touch();
    }

  private:
    double ax = 0, ay = 0, aw = 0, ah = 0, ppm_ = 4.0;
    int fingers    = 0;
    int id         = -1;
    int candidates = 0;
    edge_t chosen  = edge_t::NONE;
    bool stopped   = false, ended = false;
    double x0 = 0, y0 = 0, lx = 0, ly = 0, dist = 0, last_d = 0, speed = 0;
    uint32_t t0 = 0, last_t = 0;

    void reset_touch()
    {
        id = -1;
        candidates = 0;
        chosen  = edge_t::NONE;
        stopped = ended = false;
        dist    = last_d = speed = 0;
    }

    void stop()
    {
        candidates = 0;
        if (chosen != edge_t::NONE)
        {
            stopped = true;
        }
    }

    double inward(edge_t e, double x, double y) const
    {
        switch (e)
        {
          case edge_t::LEFT:
            return x - x0;

          case edge_t::RIGHT:
            return x0 - x;

          case edge_t::BOTTOM:
            return y0 - y;

          case edge_t::TOP:
            return y - y0;

          default:
            return 0;
        }
    }

    double sideways(edge_t e, double x, double y) const
    {
        return ((e == edge_t::BOTTOM) || (e == edge_t::TOP)) ? std::fabs(x - x0) : std::fabs(y - y0);
    }
};

// Which app a left-edge Back goes to (owner, 2026-12-07). The 3 mm strip at
// the screen's left edge often lies over the desktop (a layer-shell surface
// that takes the keyboard when touched) or the wallpaper, not over the app,
// so the touch-down itself moves the keyboard away from the app before the
// swipe is recognised. Back must still go to "the app in front": the window
// that had the keyboard on that output when the finger went down, or, when
// none had (the desktop had it), the topmost window on the current
// workspace. The plug-in records it before Wayfire handles the touch-down,
// gives it the keyboard back once the swipe is recognised
// (refocus_on_recognition()) and decides again as the swipe ends
// (back_end()).

/** What kite-edge knows of a view when it picks the app for Back. */
struct back_candidate_t
{
    bool app       = false; // an app's window (a toplevel): not the desktop,
                            // the panel, a menu or the lock screen
    bool mapped    = false;
    bool focusable = false; // it can take the keyboard
};

inline bool back_candidate_ok(const back_candidate_t& c)
{
    return c.app && c.mapped && c.focusable;
}

struct back_choice_t
{
    bool found      = false;
    bool was_active = false; // it had the keyboard (not the fallback)
    std::size_t index = 0;   // with !was_active: its place in the stack
};

/** The app a left-edge Back goes to: ACTIVE (what had the keyboard on the
 *  output at the touch-down) when that is an app, else the first app in
 *  STACK (the windows on the output's current workspace, front to back),
 *  else none. */
inline back_choice_t choose_back_target(const back_candidate_t& active,
    const std::vector<back_candidate_t>& stack)
{
    back_choice_t c;
    if (back_candidate_ok(active))
    {
        c.found = c.was_active = true;
        return c;
    }

    for (std::size_t i = 0; i < stack.size(); i++)
    {
        if (back_candidate_ok(stack[i]))
        {
            c.found = true;
            c.index = i;
            return c;
        }
    }

    return c;
}

/** Wayfire focuses and raises what a finger lands on at the very touch-down
 *  (wm.cpp: wayfire_focus's tap gesture completes on the down), before a
 *  swipe from the edge can be told from a tap. With a maximised window behind
 *  the app in front, the strip lies over that window, and it came forward for
 *  a moment on every edge swipe (owner, 2026-12-07). So in a strip that focus
 *  is held back while the touch may still be a swipe, and given afterwards
 *  if it is not one.
 *
 *  HOLD it when the touch is WATCHED (it started in a strip), lands ON_SURFACE
 *  (an app's or the desktop's own surface: never a window's title bar or
 *  border, whose move or resize must start at the down), on something that
 *  TAKES_KEYBOARD, and that IS_ACTIVE not already (then nothing would change). */
inline bool hold_focus(bool watched, bool on_surface, bool takes_keyboard, bool is_active)
{
    return watched && on_surface && takes_keyboard && !is_active;
}

/** What becomes of a held focus. */
enum class held_focus_t
{
    WAIT,  // the touch may still be an edge swipe
    FOCUS, // it is not one after all: focus what it landed on, as Wayfire would have
    DROP,  // it is one: the swipe's own rules decide the keyboard
};

/** The held focus after the watched finger's motion gave RESULT. */
inline held_focus_t held_focus_after_motion(edge_swipe_t::result_t result)
{
    switch (result)
    {
      case edge_swipe_t::RECOGNISED:
      case edge_swipe_t::SWIPING:
        return held_focus_t::DROP;
      case edge_swipe_t::IDLE:
        return held_focus_t::FOCUS; // too slow, along the edge or outwards
      case edge_swipe_t::WATCHING:
        break;
    }

    return held_focus_t::WAIT;
}

/** The held focus as the watched finger lifts: ENDED_SWIPE is what
 *  edge_swipe_t::up() returned (a recognised swipe ended). A tap in the strip
 *  focuses on the lift; a swipe drops it. */
inline held_focus_t held_focus_after_lift(bool ended_swipe)
{
    return ended_swipe ? held_focus_t::DROP : held_focus_t::FOCUS;
}

/** The held focus when a second finger comes before the swipe is
 *  recognised (RECOGNISED: it was already): not an edge swipe, so the first
 *  finger focuses what it landed on, as Wayfire would have at its down. */
inline held_focus_t held_focus_after_second_finger(bool recognised)
{
    return recognised ? held_focus_t::DROP : held_focus_t::FOCUS;
}

/** What has the keyboard as a left-edge swipe ends. */
enum class focus_now_t
{
    TARGET,    // the app in front (or a dialog of it)
    OTHER_APP, // another window (a second finger tapped it, one opened)
    NOT_APP,   // the desktop, a shell surface, or nothing
};

enum class back_end_t
{
    NOTHING,
    REFOCUS,          // give the app its keyboard back, no key
    BACK,             // the app has the keyboard: just the key
    REFOCUS_AND_BACK, // keyboard back to the app, then the key
};

/** At recognition: the app in front gets the keyboard back when it had it
 *  at the touch-down and has it no more. Only this swipe's own touch-down can
 *  have moved it (to the desktop or wallpaper under the strip, or to a window
 *  whose edge is there), so it goes back whatever took it. */
inline bool refocus_on_recognition(bool target_lives, bool was_active, focus_now_t now)
{
    return target_lives && was_active && (now != focus_now_t::TARGET);
}

/** What a recognised left-edge swipe does as it ends. COMMITS: lifted past
 *  the commit line (edge_swipe_t::commits()). TARGET_LIVES: the app in front
 *  at the touch-down still exists and is mapped. WAS_ACTIVE: it had the
 *  keyboard then. A swipe that does not commit leaves the keyboard where it
 *  was: with the app when the touch-down moved it to the desktop, and alone
 *  when another window took it meanwhile or the desktop had it before. */
inline back_end_t back_end(bool commits, bool target_lives, bool was_active, focus_now_t now)
{
    if (!target_lives)
    {
        return back_end_t::NOTHING; // never Back to the desktop instead
    }

    if (commits)
    {
        return (now == focus_now_t::TARGET) ? back_end_t::BACK : back_end_t::REFOCUS_AND_BACK;
    }

    return (was_active && (now == focus_now_t::NOT_APP)) ? back_end_t::REFOCUS : back_end_t::NOTHING;
}
}
