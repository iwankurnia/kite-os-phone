// Checks kite-phone-glide.hpp: two-finger scrolling in a phone window at the
// fingers' pace, one axis a gesture, and the glide after the lift. Exit
// status 0 when every case holds; each failure is printed.
#include <cmath>
#include <cstdio>

#include "kite-phone-glide.hpp"

namespace
{
namespace g = kite::phone_glide;
int failures = 0;

void expect(bool ok, const char *what)
{
    if (!ok)
    {
        std::fprintf(stderr, "FAIL: %s\n", what);
        failures++;
    }
}

bool near(double a, double b, double eps = 1e-6)
{
    return std::fabs(a - b) < eps;
}

// A steady vertical scroll: AMOUNT every 8 ms for N events from time 1000.
g::gesture_t steady(double amount, int n, uint32_t& t)
{
    g::gesture_t s;
    t = 1000;
    for (int i = 0; i < n; i++, t += 8)
    {
        s.scroll(true, amount, t);
    }

    t -= 8;
    return s;
}
}

int main()
{
    // speed 1, the Mac's pace: 64 points of travel are one SDL step of 10
    {
        g::gesture_t s(1.0);
        expect(near(s.scroll(true, 64.0, 1000), 10.0), "64 points of finger travel: one wheel step");
        g::gesture_t fast(2.0);
        expect(near(fast.scroll(true, 32.0, 1000), 10.0), "speed 2: 32 points are one step");
        g::gesture_t bad(-1.0, 7.0), plain;
        expect(near(bad.scroll(true, 8.0, 1000), plain.scroll(true, 8.0, 1000)), "options out of range: the defaults");
    }

    // one axis a gesture, decided by the first 3 points
    {
        g::gesture_t s;
        s.scroll(true, 3.0, 1000);
        expect(s.axis() == g::axis_t::VERTICAL, "3 points down: the gesture is vertical");
        expect(s.scroll(false, 1.0, 1000) == 0.0, "then a little across: held at nothing");
        expect(s.scroll(false, 5.0, 1008) == 0.0, "sideways is held at nothing once vertical");
        expect(s.scroll(true, 5.0, 1008) != 0.0, "down still passes");
    }
    {
        g::gesture_t s;
        expect(s.scroll(false, 1.0, 1000) != 0.0, "before the axis is decided, both pass");
        expect(s.axis() == g::axis_t::NONE, "1 point: not decided yet");
        s.scroll(false, 3.0, 1008);
        expect(s.axis() == g::axis_t::HORIZONTAL, "mostly across: horizontal");
        expect(s.scroll(true, 9.0, 1016) == 0.0, "down is held at nothing once horizontal");
    }

    // the glide: a share of the fingers' speed at the lift
    {
        uint32_t t = 0;
        auto s = steady(24.0, 10, t);              // 24 points every 8 ms = 3 points a ms, a flick
        const double v = s.lift(true, t + 8);
        expect(near(v, g::DEFAULT_SHARE * 3.0 * g::DEFAULT_SPEED * g::SDL_UNIT / g::POINTS_PER_STEP),
            "lift: the default share of the fingers' speed, scaled");
        expect(s.lift(false, t + 8) == 0.0, "the other axis' stop starts no glide");
        expect(s.lift(true, t + g::REST_MS + 1) == 0.0, "fingers that rested before lifting: no glide");
    }
    {
        uint32_t t = 0;
        auto slow = steady(4.0, 10, t);              // 0.5 points a ms = 500 a second
        expect(slow.lift(true, t + 8) == 0.0, "a slow scroll (500 points a second): no glide");
        g::gesture_t low(1.0, 0.4, 400.0);
        for (int i = 0; i < 10; i++)
        {
            low.scroll(true, 4.0, 1000 + i * 8);
        }

        expect(low.lift(true, 1080) > 0.0, "glide_from 400: 500 points a second glides");
        g::gesture_t bad(1.0, 0.4, -5.0);
        for (int i = 0; i < 10; i++)
        {
            bad.scroll(true, 4.0, 1000 + i * 8);
        }

        expect(bad.lift(true, 1080) == 0.0, "glide_from out of range: the default (2200)");
    }
    {
        g::gesture_t s;
        s.scroll(true, 8.0, 1000);
        expect(s.lift(true, 1008) == 0.0, "a single event: no speed to tell, no glide");
        g::gesture_t tiny;
        tiny.scroll(true, 1.0, 1000);
        tiny.scroll(true, 1.0, 1008);
        expect(tiny.lift(true, 1010) == 0.0, "under 3 points (axis not decided): no glide");
    }

    // the glide slows and ends; its distance is about speed x its time
    {
        g::glide_t glide(true, 0.5);
        double total = 0.0, out = 0.0, prev = 1e9;
        int steps = 0;
        bool slowing = true;
        while (glide.step(g::TICK_MS, out))
        {
            total += out;
            slowing = slowing && (out <= prev);
            prev = out;
            steps++;
        }

        const double ideal = 0.5 * g::DEFAULT_GLIDE_TIME;
        expect(slowing, "each step sends less than the one before");
        expect((total > ideal * 0.9) && (total <= ideal), "the glide covers about speed / ln(1/friction)");
        expect(steps * g::TICK_MS <= g::GLIDE_MAX_MS + g::TICK_MS, "never longer than GLIDE_MAX_MS");
        expect(glide.vertical, "the glide keeps the gesture's axis");
        g::glide_t quick(true, 0.5, 100.0), slow(true, 0.5, 500.0);
        double a = 0.0, b = 0.0;
        int qa = 0, sb = 0;
        while (quick.step(g::TICK_MS, out)) { a += out; qa++; }
        while (slow.step(g::TICK_MS, out)) { b += out; sb++; }
        expect((qa < sb) && (a < b), "a shorter glide_time: over sooner, and less far");
    }
    {
        g::glide_t glide(true, -0.5);
        double out = 0.0;
        glide.step(g::TICK_MS, out);
        expect(out < 0.0, "upwards glides go upwards");
        g::glide_t slow(true, g::STOP_SPEED / 2);
        expect(!slow.step(g::TICK_MS, out) && (out == 0.0), "too slow to see: no glide");
    }

    return failures ? 1 : 0;
}
