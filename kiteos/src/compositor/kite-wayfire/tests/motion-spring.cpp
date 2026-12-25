// The springs of kite-mobile-motion (kite-motion-spring.hpp).
#include "kite-motion-spring.hpp"

#include <cstdio>

using namespace kite::motion;

static int failed = 0;
#define CHECK(what) do { if (!(what)) { failed++; std::printf("FAIL line %d: %s\n", __LINE__, #what); } } while (0)

static bool near(double a, double b, double by = 1e-6)
{
    return std::abs(a - b) <= by;
}

// How long it takes to stand still, in ms, at 60 frames a second.
static double length(spring_t s, double *highest = nullptr)
{
    int n = 0;
    while (!s.resting() && (n < 1000))
    {
        s.step(1 / 60.0);
        if (highest)
        {
            *highest = std::max(*highest, s.value);
        }

        n++;
    }

    return n * 1000 / 60.0;
}

// When it is as good as there, to stay: within 2 % of the way.
static double seen(double way, spring_spec_t how, double speed)
{
    spring_t s(0);
    s.to(way, how, speed);
    int last = 0;
    for (int n = 1; n < 60; n++)
    {
        s.step(1 / 60.0);
        last = (std::abs(s.value - way) > 0.02 * way) ? n + 1 : last;
    }

    return last * 1000 / 60.0;
}

int main()
{
    // Ends exactly, and still.
    spring_t s(0);
    s.to(300, tuning::MOVE);
    CHECK(!s.resting());
    double highest = 0;
    CHECK(length(s, &highest) <= 470);
    CHECK(highest >= 300 - 1e-9);
    CHECK(highest < 300 * 1.01);    // a little life in it, no bouncing
    while (!s.resting())
    {
        s.step(1 / 60.0);
    }

    CHECK(s.value == 300);
    CHECK(s.velocity == 0);

    // The longest ways of this phone's screen: there within 0.3 s, still within
    // half a second, also pushed.
    for (double speed : {-3000.0, 0.0, 3000.0})
    {
        for (double way : {60.0, 360.0, 740.0})
        {
            spring_t m(0);
            m.to(way, tuning::MOVE, speed);
            CHECK(length(m) <= 540);
            CHECK((way < 100) || (seen(way, tuning::MOVE, speed) <= 320));
            spring_t p(0);
            highest = 0;
            p.to(way, tuning::SHEET);
            CHECK(length(p, &highest) <= 510);
            CHECK(seen(way, tuning::SHEET, 0) <= 300);
            CHECK(highest <= way + 1e-9); // no overshoot
        }
    }

    // The end is no jump: the last steps are a third of a pixel, one of the
    // screen's, also from the top of its swing.
    for (auto spec : {tuning::MOVE, tuning::SHEET})
    {
        for (double way : {-740.0, -90.0, 24.0, 60.0, 360.0, 740.0})
        {
            for (double speed : {-2000.0, 0.0, 2500.0})
            {
                spring_t e(0);
                e.to(way, spec, speed);
                double last = 0;
                while (!e.resting())
                {
                    const double was = e.value;
                    e.step(1 / 60.0);
                    last = std::abs(e.value - was);
                }

                CHECK((e.value == way) && (last < 0.35));
            }
        }
    }

    // One large step and many small ones end in the same place: a late frame
    // changes nothing.
    for (auto spec : {tuning::MOVE, tuning::SHEET})
    {
        spring_t a(0), b(0);
        a.to(500, spec, 900);
        b.to(500, spec, 900);
        a.step(0.12);
        for (int i = 0; i < 120; i++)
        {
            b.step(0.001);
        }

        CHECK(near(a.value, b.value, 1e-6));
        CHECK(near(a.velocity, b.velocity, 1e-5));
    }

    // It leaves with the speed it was given: no jump at the release.
    spring_t v(100);
    v.to(400, tuning::MOVE, 1200);
    v.step(0.001);
    CHECK(near(v.value, 101.2, 0.1));

    // Sent elsewhere while it runs: place and speed go on from where they are.
    spring_t t(0);
    t.to(300, tuning::MOVE);
    t.step(0.08);
    const double at = t.value, speed = t.velocity;
    t.to(0, tuning::SHEET);
    CHECK((t.value == at) && (t.velocity == speed));
    t.step(0.0001);
    CHECK(near(t.value, at + speed * 0.0001, 0.01));

    // From 0 to 1, with a unit: the same rules.
    spring_t o(0, 1.0 / 740);
    o.to(1, tuning::SHEET);
    CHECK(length(o) <= 510);
    spring_t already(1, 1.0 / 740);
    already.to(1, tuning::SHEET);
    CHECK(already.resting());

    // Nonsense in, nothing strange out.
    spring_t n(0);
    n.to(10, {0, 0});
    n.step(-1);
    n.step(0);
    n.step(1e6);
    CHECK(near(n.value, 10, 1));

    // Tweens.
    tween_t w;
    CHECK(w.time(5) == 1);
    w.start(1000, 200);
    CHECK((w.time(900) == 0) && (w.time(1100) == 0.5) && !w.over(1199) && w.over(1200));
    CHECK((w.eased(1000) == 0) && (w.eased(1200) == 1) && (w.eased(1100) > 0.5));
    CHECK((ramp(5, 0, 10) == 0.5) && (ramp(-1, 0, 10) == 0) && (ramp(11, 0, 10) == 1) && (ramp(1, 1, 1) == 1));

    // Frames that are asked for unevenly are still whole refreshes apart.
    frame_clock_t f;
    CHECK(f.next(1000, 16) == 16);
    CHECK(f.next(1000, 16) == 0); // the same moment again
    CHECK((f.next(1014, 16) == 16) && (f.next(1034, 16) == 16) && (f.next(1047, 16) == 16));
    CHECK(f.next(1081, 16) == 32); // one was missed
    f.restart();
    CHECK(f.next(5000, 16) == 16);

    std::printf("motion-spring: %s\n", failed ? "FAILED" : "ok");
    return failed ? 1 : 0;
}
