// Checks kite-taskview-touch.hpp, the rules behind a finger on a window in
// Task view (kite-overview). Exit status 0 when every case holds; each
// failure is printed.
#include <algorithm>
#include <cmath>
#include <cstdio>

#include "kite-taskview-touch.hpp"

namespace
{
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
    using T = kite::taskview_touch_t;

    // A tap picks the window.
    {
        T t;
        t.down(0, 1000, 400, 300, true);
        expect(t.busy(), "a touch is in progress");
        expect(t.deadline() == 1500, "the hold is due at 500 ms");
        t.motion(0, 1050, 405, 303);
        expect(t.get_state() == T::PENDING, "a wobble keeps it pending");
        expect(t.up(0, 1100, 405, 303) == T::TAP, "lifted quickly: a tap");
        expect(!t.busy() && t.get_state() == T::IDLE, "and it is over");
    }

    // A sideways swipe takes the desktops along, anywhere (over a window too).
    {
        T t;
        t.down(0, 0, 600, 300, true);
        expect(t.motion(0, 40, 570, 305) == T::SWIPE, "30 px left: a swipe");
        expect(t.deadline() == 0, "a moving finger never grabs the window");
        expect(!t.fire(600), "even after the hold time");
        t.motion(0, 200, 480, 420);
        expect(t.get_state() == T::SWIPE, "it stays one wherever the finger goes on to");
        expect(t.up(0, 300, 480, 310) == T::NOTHING, "the lift is no tap");
        expect(!t.busy(), "and it is over");
    }

    // Up and down: nothing (no window drag either).
    {
        T t;
        t.down(0, 0, 300, 300, true);
        expect(t.motion(0, 50, 305, 360) == T::OTHER, "60 px down: not a swipe");
        expect(!t.fire(600), "and no grab");
        expect(t.up(0, 700, 305, 360) == T::NOTHING, "nothing");
        t.down(0, 0, 300, 300, true);
        t.motion(0, 50, 330, 330);
        expect(t.get_state() == T::OTHER, "45 degrees: not a swipe");
        t.up(0, 100, 330, 330);
    }

    // Touch and hold grabs the window; lifting drops it.
    {
        T t;
        t.down(0, 1000, 400, 300, true);
        expect(!t.fire(1499), "not before 500 ms");
        expect(t.fire(1500) && t.held(), "held at 500 ms: grabbed");
        expect(!t.fire(1600), "once only");
        t.motion(0, 1700, 700, 650);
        expect(t.held(), "it follows the finger, however far");
        expect(t.up(0, 1800, 700, 650) == T::DROP, "lifting drops it");
        t.down(0, 3000, 400, 300, true);
        t.fire(3500);
        expect(t.up(0, 3600, 401, 300) == T::DROP, "held and lifted in place: dropped where it was");
    }

    // A hold on no window grabs nothing.
    {
        T t;
        t.down(0, 0, 10, 10, false);
        expect(t.deadline() == 0 && !t.fire(600), "no window: no hold");
        expect(t.up(0, 700, 10, 10) == T::TAP, "a long tap on nothing is a tap");
    }

    // A second finger.
    {
        T t;
        t.down(0, 0, 300, 300, true);
        t.down(1, 50, 500, 300, true);
        expect(t.get_state() == T::DEAD, "before anything is decided: nothing");
        expect(!t.fire(600), "no grab then");
        expect(t.up(1, 100, 500, 300) == T::NOTHING, "the second lift is nothing");
        expect(t.busy(), "the first finger is still down");
        expect(t.up(0, 150, 300, 300) == T::NOTHING, "nor is the first");
        expect(!t.busy(), "over");

        t.down(0, 1000, 300, 300, true);
        t.fire(1500);
        t.down(1, 1600, 500, 300, true);
        expect(t.held(), "a second finger leaves a grabbed window grabbed");
        t.up(1, 1700, 500, 300);
        expect(t.up(0, 1800, 350, 300) == T::DROP, "and the first finger drops it");
    }

    // The grabbed flash: two pulses within 350 ms, from and back to nothing.
    {
        expect(kite::grab_flash_alpha(0) < 0.001, "the flash starts from nothing");
        expect(kite::grab_flash_alpha(88) > 0.95, "the first pulse's peak (88 ms)");
        expect(kite::grab_flash_alpha(175) < 0.01, "dark between the pulses (175 ms)");
        expect(kite::grab_flash_alpha(262) > 0.95, "the second pulse's peak (262 ms)");
        expect(kite::grab_flash_alpha(350) == 0.0, "over at 350 ms");
        expect(kite::grab_flash_alpha(5000) == 0.0, "and stays over");
        expect(kite::grab_flash_alpha(100, 0) == 0.0, "no duration: no flash");
        double most = 0;
        for (uint32_t t = 16; t <= 350; t += 16)
        {
            most = std::max(most, std::fabs(kite::grab_flash_alpha(t) - kite::grab_flash_alpha(t - 16)));
        }

        expect(most < 0.45, "a pulse, not a jump, from one 16 ms frame to the next");
    }

    if (failures == 0)
    {
        std::puts("taskview-touch: all cases hold");
    }

    return failures ? 1 : 0;
}
