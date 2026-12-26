// Checks kite-touchpad-gesture.hpp, the gestures behind kite-touchpad (the
// touch screen as a laptop touchpad). Exit status 0 when every case holds;
// each failure is printed.
#include <cstdio>

#include "kite-touchpad-gesture.hpp"

namespace
{
using kite::touchpad_action_t;
using kite::touchpad_t;
using K = touchpad_action_t;
int failures = 0;

void expect(bool ok, const char *what)
{
    if (!ok)
    {
        std::fprintf(stderr, "FAIL: %s\n", what);
        failures++;
    }
}

int count(const std::vector<touchpad_action_t>& a, touchpad_action_t::kind_t k, uint32_t button = 0,
    int pressed = -1)
{
    int c = 0;
    for (auto& x : a)
    {
        if (x.kind == k && (!button || x.button == button) &&
            (pressed < 0 || x.pressed == (pressed == 1)))
        {
            c++;
        }
    }

    return c;
}

double sum_x(const std::vector<touchpad_action_t>& a, touchpad_action_t::kind_t k)
{
    double s = 0;
    for (auto& x : a)
    {
        if (x.kind == k)
        {
            s += x.dx;
        }
    }

    return s;
}

double sum_y(const std::vector<touchpad_action_t>& a, touchpad_action_t::kind_t k)
{
    double s = 0;
    for (auto& x : a)
    {
        if (x.kind == k)
        {
            s += x.dy;
        }
    }

    return s;
}
}

int main()
{
    // The gain: slow is precise, fast is amplified, never backwards.
    {
        touchpad_t p;
        expect(p.gain(0.01) > 0 && p.gain(0.01) <= p.config.speed * p.config.base_gain + 1e-9,
            "slow movement keeps the base gain");
        expect(p.gain(1.0) > p.gain(0.3), "a quicker finger moves the pointer further");
        expect(p.gain(100) <= p.config.base_gain * (1 + p.config.gain_extra) + 1e-9, "the gain is capped");
        double prev = 0;
        bool mono   = true;
        for (double v = 0; v < 4; v += 0.05)
        {
            mono = mono && p.gain(v) >= prev;
            prev = p.gain(v);
        }

        expect(mono, "the gain never falls as the speed rises");
        p.config.speed = 2;
        expect(p.gain(0.1) > 1.5, "the speed option scales the gain");
    }

    // One finger slides: relative movement, no clicks, no button left over.
    {
        touchpad_t p;
        p.down(0, 1000, 100, 100);
        for (int i = 1; i <= 10; i++)
        {
            p.motion(0, 1000 + i * 16, 100 + i * 5, 100 + i * 2);
        }

        p.up(0, 1200);
        auto a = p.take();
        expect(count(a, K::MOVE) == 10, "a slide gives a move per step");
        expect(sum_x(a, K::MOVE) > 0 && sum_y(a, K::MOVE) > 0, "moves follow the finger direction");
        expect(count(a, K::BUTTON) == 0, "a slide is not a click");
        expect(p.deadline() == 0, "nothing is waiting after a slide");
    }

    // A tap: press at lift, release when nothing follows.
    {
        touchpad_t p;
        p.down(0, 1000, 50, 50);
        p.motion(0, 1030, 52, 51); // stays inside the slop
        p.up(0, 1080);
        auto a = p.take();
        expect(count(a, K::BUTTON, kite::TP_BTN_LEFT, 1) == 1, "a quick tap presses left");
        expect(count(a, K::BUTTON, kite::TP_BTN_LEFT, 0) == 0, "its release waits for a second touch");
        expect(p.deadline() > 1080, "the release has a deadline");
        p.tick(1100);
        expect(p.take().empty(), "too early: still held");
        p.tick(p.deadline());
        a = p.take();
        expect(count(a, K::BUTTON, kite::TP_BTN_LEFT, 0) == 1, "the tap is released when nothing follows");
        expect(p.deadline() == 0, "no deadline afterwards");
    }

    // Too slow or too far is not a tap.
    {
        touchpad_t p;
        p.down(0, 1000, 50, 50);
        p.up(0, 1600);
        expect(p.take().empty(), "a hold is not a tap");
        p.down(0, 2000, 50, 50);
        p.motion(0, 2020, 90, 50);
        p.up(0, 2060);
        expect(count(p.take(), K::BUTTON) == 0, "a slide that ends fast is not a tap");
    }

    // Tap to click off: taps do nothing.
    {
        touchpad_t p;
        p.config.tap_to_click = false;
        p.down(0, 1000, 50, 50);
        p.up(0, 1050);
        expect(p.take().empty() && p.deadline() == 0, "no tap to click, no click");
    }

    // Two-finger tap is a right click, three is a middle click.
    {
        touchpad_t p;
        p.down(0, 1000, 50, 50);
        p.down(1, 1010, 90, 50);
        p.up(0, 1070);
        p.up(1, 1075);
        auto a = p.take();
        expect(count(a, K::BUTTON, kite::TP_BTN_RIGHT, 1) == 1 && count(a, K::BUTTON, kite::TP_BTN_RIGHT, 0) == 1,
            "two fingers tapping is a right click");
        expect(count(a, K::BUTTON, kite::TP_BTN_LEFT) == 0, "and not a left one");
        expect(p.deadline() == 0, "a right click leaves nothing waiting");

        p.down(0, 2000, 50, 50);
        p.down(1, 2005, 90, 50);
        p.down(2, 2008, 130, 50);
        p.up(0, 2060);
        p.up(1, 2062);
        p.up(2, 2064);
        expect(count(p.take(), K::BUTTON, kite::TP_BTN_MIDDLE) == 2, "three fingers tapping is a middle click");
    }

    // Two-finger slide scrolls (natural: the content follows the fingers).
    {
        touchpad_t p;
        p.down(0, 1000, 100, 200);
        p.down(1, 1005, 140, 200);
        for (int i = 1; i <= 8; i++)
        {
            p.motion(0, 1005 + i * 16, 100, 200 - i * 10);
            p.motion(1, 1005 + i * 16, 140, 200 - i * 10);
        }

        auto a = p.take();
        expect(count(a, K::SCROLL) > 0, "two fingers sliding scroll");
        expect(count(a, K::MOVE) == 0, "and do not move the pointer");
        expect(sum_y(a, K::SCROLL) > 0, "fingers up, natural scroll: content up, a positive delta");
        p.up(0, 1200);
        p.up(1, 1202);
        a = p.take();
        bool stop = false;
        for (auto& x : a)
        {
            stop = stop || (x.kind == K::SCROLL && x.stop);
        }

        expect(stop, "lifting ends the scroll with a stop");
        expect(count(a, K::BUTTON) == 0, "a scroll is not a click");
    }
    {
        touchpad_t p;
        p.config.natural_scroll = false;
        p.down(0, 1000, 100, 200);
        p.down(1, 1005, 140, 200);
        for (int i = 1; i <= 8; i++)
        {
            p.motion(0, 1005 + i * 16, 100, 200 - i * 10);
            p.motion(1, 1005 + i * 16, 140, 200 - i * 10);
        }

        expect(sum_y(p.take(), K::SCROLL) < 0, "without natural scroll the direction is reversed");
    }

    // Tap and drag: one press, held through the slide, released on lift.
    {
        touchpad_t p;
        p.down(0, 1000, 50, 50);
        p.up(0, 1060);
        p.take();
        p.down(0, 1150, 60, 60);
        expect(p.deadline() == 0, "the second touch ends the wait");
        for (int i = 1; i <= 6; i++)
        {
            p.motion(0, 1150 + i * 16, 60 + i * 15, 60);
        }

        p.tick(1500);
        auto a = p.take();
        expect(count(a, K::MOVE) == 6, "the drag moves the pointer");
        expect(count(a, K::BUTTON) == 0, "the button stays as the tap left it (no second press)");
        p.up(0, 1300);
        a = p.take();
        expect(count(a, K::BUTTON, kite::TP_BTN_LEFT, 0) == 1, "lifting ends the drag");
    }

    // Double tap: two clicks.
    {
        touchpad_t p;
        p.down(0, 1000, 50, 50);
        p.up(0, 1050);
        p.down(0, 1150, 50, 50);
        p.up(0, 1200);
        p.tick(p.deadline());
        auto a = p.take();
        expect(count(a, K::BUTTON, kite::TP_BTN_LEFT, 1) == 2 && count(a, K::BUTTON, kite::TP_BTN_LEFT, 0) == 2,
            "two taps are two clicks, every press released");
    }

    // A second touch after the window is a new touch, not a drag.
    {
        touchpad_t p;
        p.down(0, 1000, 50, 50);
        p.up(0, 1050);
        p.take();
        p.down(0, 1500, 50, 50);
        auto a = p.take();
        expect(count(a, K::BUTTON, kite::TP_BTN_LEFT, 0) == 1, "a late touch lets the button of the tap go");
        p.motion(0, 1520, 80, 50);
        p.up(0, 1540);
        expect(count(p.take(), K::BUTTON, 0, 1) == 0, "and starts no drag");
    }

    // The touch screen going away mid-gesture leaves no button held.
    {
        touchpad_t p;
        p.down(0, 1000, 50, 50);
        p.up(0, 1050);
        p.down(0, 1100, 50, 50);
        p.reset(1120);
        auto a = p.take();
        expect(count(a, K::BUTTON, kite::TP_BTN_LEFT, 0) == 1, "reset releases a held button");
        expect(p.fingers_down() == 0 && p.deadline() == 0, "reset clears everything");
    }

    // Long press: one finger held still for 500 ms.
    {
        kite::longpress_t l;
        l.down(0, 1000, 100, 100);
        expect(l.deadline() == 1500, "the long press is due 500 ms after the touch");
        l.motion(0, 105, 104);
        expect(!l.fire(1499), "not before the time");
        expect(l.deadline() == 1500, "a small wobble keeps it");
        expect(l.fire(1500) && l.held(0), "at 500 ms the touch is held");
        expect(!l.fire(1600) && l.deadline() == 0, "and once only");
        l.motion(0, 110, 108);
        expect(l.held(0) && !l.dragged(), "a held finger that wobbles stays held");
        expect(l.up(0), "held and lifted without a drag: the right click");
        expect(!l.held(0), "lifting ends it");

        // A busy compositor: its timer ran out before the lift was read.
        l.down(0, 1000, 100, 100);
        l.fire(1500);
        expect(!l.up(0, 1156), "a finger that lifted after 156 ms was a tap, whatever the timer says");
        l.down(0, 2000, 100, 100);
        l.fire(2500);
        expect(l.up(0, 2500), "one that lifted when the time was over was not");
        l.down(0, 0xffffff00u, 100, 100);
        l.fire(0xffffff00u + 500);
        expect(l.up(0, 0xffffff00u + 700), "nor when the clock begins anew");

        // The drag threshold: kitetouch's (4 mm, at least 16 px).
        expect(l.drag_px() == 20, "5 px/mm: 20 px");
        l.px_per_mm = 3.0;
        expect(l.drag_px() == 16, "a coarse screen: never under 16 px");
        l.px_per_mm = 5.0;
        expect(l.drag_px() > l.slop, "above the slop");

        l.down(0, 1700, 100, 100);
        l.fire(2200);
        l.motion(0, 115, 100);
        expect(l.held(0), "15 px: still held");
        l.motion(0, 121, 100);
        expect(l.dragged() && !l.held(0), "21 px: a drag (the app's)");
        l.motion(0, 101, 100);
        expect(l.dragged(), "and it stays a drag when it comes back");
        expect(!l.up(0), "a drag that lifts is no right click");

        l.down(0, 2000, 100, 100);
        l.motion(0, 130, 100);
        expect(l.deadline() == 0 && !l.fire(2600), "moving past the slop first cancels it");
        expect(!l.up(0), "and its lift is nothing");

        l.down(0, 3000, 100, 100);
        l.down(1, 3100, 200, 100);
        expect(l.deadline() == 0 && !l.fire(3600), "a second finger cancels it");
        expect(!l.up(1), "the second finger's lift is nothing");
        expect(l.deadline() == 0, "and it does not come back while a finger is down");
        expect(!l.up(0), "nor is the first one's");

        l.down(0, 3700, 100, 100);
        l.fire(4200);
        l.down(1, 4300, 300, 100);
        expect(!l.up(1) && !l.up(0), "a second finger on a held touch: no menu");

        l.down(0, 4000, 100, 100);
        expect(!l.up(0), "a quick tap is nothing");
        expect(l.deadline() == 0 && !l.fire(4600), "lifting early cancels it");

        l.down(0, 5000, 10, 10);
        expect(l.deadline() == 5500, "a new touch arms it again");
        l.reset();
        expect(l.deadline() == 0, "reset clears it");
    }

    if (failures)
    {
        std::fprintf(stderr, "%d failure(s)\n", failures);
        return 1;
    }

    std::puts("touchpad-gesture: all cases hold");
    return 0;
}
