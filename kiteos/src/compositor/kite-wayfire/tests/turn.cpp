// Checks kite-turn.hpp, the maths behind kite-rotate (the screen turns with an
// animation). Exit status 0 when every case holds; each failure is printed.
#include <cmath>
#include <cstdio>

#include "kite-turn.hpp"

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

bool near(double a, double b)
{
    return std::abs(a - b) < 1e-6;
}
}

int main()
{
    using namespace kite::turn;

    // The shorter way round between transforms (0 normal, 1 90, 2 180, 3 270).
    expect(near(degrees(0, 1), 90), "normal to 90 is a quarter turn one way");
    expect(near(degrees(1, 0), -90), "90 back to normal is a quarter turn the other way");
    expect(near(degrees(0, 3), -90), "normal to 270 is the short way, -90");
    expect(near(degrees(3, 0), 90), "270 to normal is 90");
    expect(near(std::abs(degrees(0, 2)), 180), "normal to 180 is a half turn");
    expect(near(degrees(2, 2), 0), "no change is no turn");
    expect(near(degrees(0, 5), 90), "a flipped transform counts as its turn");

    // Easing: from 0 to 1, gentle at both ends, halfway at the middle.
    expect(near(ease(0), 0) && near(ease(1), 1) && near(ease(0.5), 0.5), "ease ends and middle");
    expect(ease(0.1) < 0.1 && ease(0.9) > 0.9, "ease starts and ends gently");
    expect(near(ease(-1), 0) && near(ease(2), 1), "ease is held to 0..1");

    // A landscape picture turned a quarter fits at the height over the width.
    expect(near(fit(1920, 1080), 1080.0 / 1920.0) && near(fit(1080, 1920), 1080.0 / 1920.0), "fit");
    expect(near(fit(0, 10), 1.0), "fit of nothing");

    // The start, middle and end of a quarter turn.
    const double k = fit(1920, 1080);
    auto s = at(0, 90, k);
    expect(near(s.old_angle, 0) && near(s.old_scale, 1) && near(s.old_alpha, 1), "start: the old picture as it was");
    expect(near(s.new_angle, -90) && near(s.new_scale, k) && near(s.new_alpha, 1), "start: the new picture turned back, under the old one");
    auto e = at(1, 90, k);
    expect(near(e.old_angle, 90) && near(e.old_scale, k) && near(e.old_alpha, 0), "end: the old picture turned, gone");
    expect(near(e.new_angle, 0) && near(e.new_scale, 1) && near(e.new_alpha, 1), "end: the new picture in place");
    auto m = at(0.5, 90, k);
    expect(near(m.old_angle, 45) && near(m.new_angle, -45) && near(m.old_alpha, 0.5), "middle: half way, half faded");

    // A half turn keeps the size (the picture fits either way up).
    auto h = at(0.5, 180, k);
    expect(near(h.old_scale, 1) && near(h.new_scale, 1), "a half turn does not shrink");

    if (failures == 0)
    {
        std::printf("turn: all cases hold\n");
    }

    return failures == 0 ? 0 : 1;
}
