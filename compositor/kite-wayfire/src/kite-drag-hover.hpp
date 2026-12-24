// The timing behind kite-drag-raise ("hold a drag over a window in the back
// and it comes to the front"), kept apart from Wayfire so that
// tests/drag-hover.cpp can check it without a compositor. It is the same
// rule as the taskbar's (kiteshell/taskbar.py: DragHover):
//
// - the drag coming over a window starts one timer; moving about inside the
//   same window leaves it running;
// - another window starts it again; the desktop, a panel or nothing stops it;
// - when it runs out, that window comes up once per stay (not again while
//   the drag stays on it); leaving and coming back starts it again;
// - the window the drag started in is never brought up by it;
// - the drop (or a cancelled drag) stops it.
//
// A window is a non-zero number (Wayfire's view id); 0 is "no window that may
// come up" (the desktop, a panel, a pop-up, nothing).
#pragma once

#include <cstdint>

namespace kite
{
class drag_hover_t
{
  public:
    enum class action_t
    {
        none,  // leave the timer as it is
        start, // (re)start the timer
        stop,  // stop the timer
    };

    /** A drag started in SOURCE (0: unknown). */
    void begin(uint32_t source)
    {
        *this = drag_hover_t{};
        this->source = source;
    }

    /** The drag is over WINDOW now (0: none). */
    action_t over(uint32_t window)
    {
        if (window == current)
        {
            return action_t::none;
        }

        const bool was_timing = timing;
        current = window;
        timing  = (window != 0) && (window != source);
        if (timing)
        {
            return action_t::start;
        }

        return was_timing ? action_t::stop : action_t::none;
    }

    /** The timer ran out: the window to bring up (0: none). */
    uint32_t due()
    {
        if (!timing)
        {
            return 0;
        }

        timing = false;
        return current;
    }

    /** The drag ended: dropped or cancelled. */
    action_t end()
    {
        const bool was_timing = timing;
        *this = drag_hover_t{};
        return was_timing ? action_t::stop : action_t::none;
    }

    bool is_timing() const
    {
        return timing;
    }

    uint32_t window() const
    {
        return current;
    }

  private:
    uint32_t source  = 0;
    uint32_t current = 0;
    bool timing = false;
};
}
