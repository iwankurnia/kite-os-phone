// Checks kite-drag-hover.hpp, the timing behind kite-drag-raise (the same
// rule as the taskbar's DragHover in kiteshell/taskbar.py). Exit status 0
// when every case holds; each failure is printed.
#include <cstdio>

#include "kite-drag-hover.hpp"

namespace
{
using action = kite::drag_hover_t::action_t;
int failures = 0;

void expect(bool ok, const char *what)
{
    if (!ok)
    {
        std::fprintf(stderr, "FAIL: %s\n", what);
        failures++;
    }
}
}

int main()
{
    const uint32_t source = 1, back = 2, other = 3, none = 0;
    kite::drag_hover_t h;

    // Nothing runs before the drag reaches a window.
    h.begin(source);
    expect(!h.is_timing(), "no timer when a drag starts");
    expect(h.due() == 0, "nothing to raise when a drag starts");

    // The window the drag started in never comes up.
    expect(h.over(source) == action::none, "the source window starts no timer");
    expect(!h.is_timing(), "still no timer over the source window");

    // Over a window in the back: one timer, kept while the drag moves inside it.
    expect(h.over(back) == action::start, "a window in the back starts the timer");
    expect(h.over(back) == action::none, "moving inside it keeps the timer");
    expect(h.due() == back, "the timer brings that window up");
    expect(h.due() == 0, "only once");
    expect(h.over(back) == action::none, "staying on it does not start it again");

    // Another window starts the timer again; the desktop stops it.
    expect(h.over(other) == action::start, "another window restarts the timer");
    expect(h.over(none) == action::stop, "the desktop or a panel stops it");
    expect(h.due() == 0, "a stopped timer raises nothing");
    expect(h.over(none) == action::none, "nothing to stop twice");

    // Back on a window after leaving it: again.
    expect(h.over(back) == action::start, "coming back starts it again");
    expect(h.over(source) == action::stop, "the source window stops it");
    expect(h.over(back) == action::start, "and back again");

    // The drop stops it.
    expect(h.end() == action::stop, "the drop stops a running timer");
    expect(h.due() == 0, "nothing after the drop");
    expect(h.end() == action::none, "a second end is harmless");

    // A drag whose source is not known (0) still works.
    h.begin(0);
    expect(h.over(back) == action::start, "unknown source: a window starts the timer");
    expect(h.due() == back, "unknown source: it comes up");

    if (failures == 0)
    {
        std::printf("drag-hover: all cases hold\n");
    }

    return failures ? 1 : 0;
}
