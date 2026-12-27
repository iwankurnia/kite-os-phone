// Checks kite-power-key-state.hpp, the rules behind kite-power-key (how long
// the power key was held; which input wakes a screen it switched off). Exit
// status 0 when every case holds; each failure is printed.
#include <cstdio>

#include "kite-power-key-state.hpp"

namespace
{
using state_t = kite::power_key_state_t;
int failures  = 0;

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
    // Held time, from the key events' own times.
    {
        state_t s;
        s.press(1000);
        expect(s.is_down(), "down after the press");
        expect(s.release(1120) == 120, "a short press: 120 ms");
        expect(!s.is_down(), "up after the release");
        s.press(5000);
        expect(s.release(6600) == 1600, "a hold: 1600 ms");
    }

    // The power key and Volume up together: the clock runs exactly while both are down.
    {
        using both_t = kite::both_keys_t;
        both_t b;
        expect(b.change(true, false) == both_t::clock_t::leave, "the power key alone");
        expect(b.change(true, true) == both_t::clock_t::start, "both: it counts");
        expect(b.change(true, true) == both_t::clock_t::leave, "still both: it goes on");
        expect(b.change(false, true) == both_t::clock_t::stop, "one let go: no more");
        expect(b.change(false, false) == both_t::clock_t::leave, "and the other");
        expect(b.change(false, true) == both_t::clock_t::leave, "Volume up alone");
        expect(b.change(true, true) == both_t::clock_t::start, "and the other way round");
    }

    // A driver that sends down and up together reads 0 ms.
    {
        state_t s;
        s.press(2000);
        expect(s.release(2000) == 0, "down and up at once: 0 ms");
    }

    // A release without a press (loaded with the key down) is not a press.
    {
        state_t s;
        expect(s.release(10) == -1, "release without press: -1");
    }

    // A clock that went backwards never gives a negative time.
    {
        state_t s;
        s.press(500);
        expect(s.release(400) == 0, "backwards: 0 ms");
    }

    // Nothing wakes a screen this plug-in did not switch off.
    {
        state_t s;
        expect(!s.wakes(100), "not ours: no wake");
    }

    // Input wakes the screen after the grace time.
    {
        state_t s;
        s.switched_off(1000);
        expect(s.is_off(), "off after switching off");
        expect(!s.wakes(1000 + state_t::GRACE_MS - 1), "within the grace time: stays off");
        expect(s.is_off(), "still off after a graced input");
        expect(s.wakes(1000 + state_t::GRACE_MS), "after the grace time: wakes");
        expect(!s.is_off(), "on after waking");
        expect(!s.wakes(5000), "already on: no second wake");
    }

    // The power key's own release (a hold let go after the screen went off)
    // does not wake it; the next input does.
    {
        state_t s;
        s.press(1000);
        s.switched_off(1500);
        expect(s.release(2600) == 1600, "held across switching off");
        expect(!s.wakes(2600), "its release's activity is skipped");
        expect(s.is_off(), "still off after the release");
        expect(s.wakes(4000), "the next input wakes it");
    }

    // A press while it is off wakes it (its activity comes after the press).
    {
        state_t s;
        s.switched_off(1000);
        s.press(3000);
        expect(s.wakes(3000), "a press wakes it");
        expect(s.release(3080) == 80, "and its release is timed");
        expect(!s.wakes(3080), "the release of a waking press changes nothing");
    }

    // Woken by someone else (Wayfire's idle plug-in): nothing left to skip.
    {
        state_t s;
        s.switched_off(1000);
        s.woke();
        expect(!s.is_off(), "on after woke()");
        expect(!s.wakes(9000), "no wake when already on");
    }

    // The screens are dark: asleep, and nothing shows a picture.
    {
        using kite::source_t;
        using kite::screens_dark;
        expect(screens_dark({source_t::dpms}), "the one screen asleep: dark");
        expect(screens_dark({source_t::dpms, source_t::dpms}), "every screen asleep: dark");
        expect(screens_dark({source_t::dpms, source_t::none}), "asleep beside one off for good: dark");
        expect(!screens_dark({source_t::dpms, source_t::self}), "another screen still shows: not dark");
        expect(!screens_dark({source_t::dpms, source_t::mirror}), "a mirror still shows: not dark");
        expect(!screens_dark({source_t::self}), "on: not dark");
        expect(!screens_dark({source_t::none}), "off for good, none asleep: not dark");
        expect(!screens_dark({}), "no screen: not dark");
    }

    // The key that lights the screen does nothing else, but for those used without looking.
    {
        using kite::works_in_the_dark;
        expect(works_in_the_dark(KEY_VOLUMEUP) && works_in_the_dark(KEY_PLAYPAUSE) && works_in_the_dark(KEY_BRIGHTNESSUP),
            "volume, play and brightness work in the dark");
        expect(!works_in_the_dark(KEY_A) && !works_in_the_dark(KEY_SPACE) && !works_in_the_dark(KEY_ENTER) &&
            !works_in_the_dark(KEY_LEFTMETA) && !works_in_the_dark(KEY_ESC), "a letter, Space, Enter, Super only light it");
    }

    if (failures)
    {
        std::fprintf(stderr, "%d failure(s)\n", failures);
        return 1;
    }

    std::printf("power-key-state: all cases hold\n");
    return 0;
}
