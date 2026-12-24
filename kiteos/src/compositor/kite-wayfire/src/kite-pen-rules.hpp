// The rules behind a pen on what the compositor draws itself (title bars,
// Alt+Tab's card, the taskbar's previews; kite-pen.hpp has the Wayfire part),
// kept apart from Wayfire so that tests/pen-rules.cpp can check them without
// a compositor.
#pragma once

#include <cstdint>
#include <set>

namespace kite
{
namespace pen
{
/** The serials (wl_display's counter) that were given out while Wayfire handled
 *  one tip: after BEFORE, up to and including AFTER. An app that asks to be
 *  moved or resized must name one of them, not one of an earlier press. */
struct serials_t
{
    uint32_t before = 0, after = 0;

    bool has(uint32_t serial) const
    {
        // (Unsigned, so right too when the counter starts again at 0.)
        return (uint32_t)(serial - before - 1) < (uint32_t)(after - before);
    }
};

/** The tools within reach of the tablets. While there is any, a pen, an eraser
 *  or a puck, Wayfire keeps the pointer switched off. */
class near_t
{
  public:
    void comes(const void *tool)
    {
        tools.insert(tool);
    }

    /** It left, or it is no more (a tablet was unplugged). */
    void goes(const void *tool)
    {
        tools.erase(tool);
    }

    bool any() const
    {
        return !tools.empty();
    }

  private:
    std::set<const void*> tools; // compared only, never read through
};

/** Whose the pen's tip is, from landing to lifting. One tip at a time: with
 *  two drawing tablets, or a pen whose lift never came, the newest tip counts. */
class hold_t
{
  public:
    enum class end_t
    {
        NONE, // not ours
        LIFT, // the tip was lifted: a tap may count
        LOST, // the pen went out of reach with the tip down, or another tip
              // took its place: nothing is pressed, a drag ends where it is
    };

    /** TOOL's tip lands, before anyone is asked whether it is theirs. LOST:
     *  one that never lifted is to be given up first. */
    end_t lands()
    {
        return drop() ? end_t::LOST : end_t::NONE;
    }

    /** The tip that just landed at X, Y is ours. */
    void take(const void *tool, double x, double y)
    {
        held   = tool;
        last_x = x;
        last_y = y;
    }

    /** An event of TOOL with the cursor at X, Y: whether it moved a tip that
     *  is ours (pressure and tilt alone are no movement). */
    bool moves(const void *tool, double x, double y)
    {
        if (!held || (tool != held) || ((x == last_x) && (y == last_y)))
        {
            return false;
        }

        last_x = x;
        last_y = y;
        return true;
    }

    end_t lifts(const void *tool)
    {
        return ((tool == held) && drop()) ? end_t::LIFT : end_t::NONE;
    }

    end_t leaves(const void *tool)
    {
        return ((tool == held) && drop()) ? end_t::LOST : end_t::NONE;
    }

    bool holding() const
    {
        return held != nullptr;
    }

    bool drop()
    {
        const bool was = held != nullptr;
        held = nullptr;
        return was;
    }

  private:
    const void *held = nullptr; // compared only, never read through
    double last_x = 0, last_y = 0;
};
}
}
