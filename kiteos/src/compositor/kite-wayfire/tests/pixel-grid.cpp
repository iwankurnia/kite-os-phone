// Checks kite-pixel-grid.hpp, where kite-place puts a window so that its
// picture lands on whole screen pixels.
// Exit status 0 when every case holds; each failure is printed.
#include <cstdio>
#include <initializer_list>

#include "kite-pixel-grid.hpp"

namespace
{
int failures = 0;

void expect(int got, int want, const char *what)
{
    if (got != want)
    {
        std::fprintf(stderr, "FAIL: %s: %d, not %d\n", what, got, want);
        failures++;
    }
}

bool whole(int logical, double scale)
{
    const double px = logical * scale;
    return std::abs(px - std::round(px)) < 1e-6;
}
}

int main()
{
    using namespace kite;
    expect(pixel_step(1.0), 1, "100 %: every place is a whole pixel");
    expect(pixel_step(2.0), 1, "200 %: every place is a whole pixel");
    expect(pixel_step(1.25), 4, "125 %");
    expect(pixel_step(1.5), 2, "150 %");
    expect(pixel_step(1.75), 4, "175 %");
    expect(pixel_step(1.25f), 4, "125 % as the float wlroots keeps");
    expect(pixel_step(1.1f), 10, "110 % as a float");
    expect(pixel_step(121 / 120.0), 1, "a step of 120 is too far to move a window");
    expect(pixel_step(1.2345), 1, "not a scale in 120ths");
    expect(pixel_step(0), 1, "no scale");
    expect(pixel_step(NAN), 1, "not a number");

    expect(pixel_step(1.25, 1920, 1536), 4, "1920 at 125 %");
    expect(pixel_step(1.5, 1080, 720), 2, "1080 at 150 %");
    expect(pixel_step(1.25, 1366, 1092), 1, "1366 at 125 %: no place is sharp");
    expect(pixel_step(1.75, 1080, 617), 1, "1080 at 175 %: no place is sharp");

    expect(pixel_floor(7, 4), 4, "down");
    expect(pixel_floor(-1, 4), -4, "down, below zero");
    expect(pixel_floor(-4, 4), -4, "a multiple below zero");

    // KiteOS's frame: the picture starts 1 px right of and 32 px below the window.
    expect(pixel_place(400, 1, 4), 399, "left border");
    expect(pixel_place(403, 1, 4), 403, "already there");
    expect(pixel_place(401, 1, 4), 399, "between two: the earlier");
    expect(pixel_place(402, 1, 4), 403, "the nearest, to the right");
    expect(pixel_place(41, 32, 4), 40, "title bar");
    expect(pixel_place(-300, 1, 4), -301, "a desktop to the left");
    // An app's own frame: its surface starts 23 px before the window (the shadow).
    expect(pixel_place(100, -23, 4), 99, "own shadow");
    expect(pixel_place(401, 1, 1), 401, "nothing to do at 100 %");

    expect(pixel_place(1, 32, 4, 0), 0, "top of the work area");
    expect(pixel_place(0, 31, 4, 0), 1, "never above the top");
    expect(pixel_place(50, 31, 4, 49), 49, "below a bar at the top");
    expect(pixel_place(-9, 0, 1, 0), -9, "at 100 % not even the top is this file's business");

    expect(pixel_grow(700, 702, 4, 1, 0), 0, "already whole");
    expect(pixel_grow(747, 780, 4, 1, 0), 1, "one more");
    expect(pixel_grow(749, 782, 4, 1, 0), -1, "one less");
    expect(pixel_grow(750, 783, 4, 1, 0), -2, "between two: the smaller");
    expect(pixel_grow(749, 782, 4, 782, 0), 3, "not below the smallest");
    expect(pixel_grow(747, 780, 4, 1, 780), -3, "not above the largest");
    expect(pixel_grow(747, 780, 4, 780, 780), 0, "a window of one size");
    expect(pixel_grow(1, 34, 4, 1, 0), 3, "never to nothing");
    expect(pixel_grow(747, 780, 1, 1, 0), 0, "nothing to do at 100 %");

    for (double scale : {1.25, 1.5, 1.75, 1.1, 1.2, 4 / 3.0})
    {
        const int step = pixel_step(scale);
        for (int offset : {0, 1, 32, -23})
        {
            for (int at = -50; at <= 50; at++)
            {
                const int p = pixel_place(at, offset, step);
                expect(whole(p + offset, scale), true, "lands on a whole pixel");
                expect(2 * std::abs(p - at) <= step, true, "no further than half a step");
                expect(pixel_place(p, offset, step), p, "stays where it was put");
                expect(pixel_place(at, offset, step, -7) >= -7, true, "never before the least");
                expect(whole(pixel_place(at, offset, step, -7) + offset, scale), true, "whole with a least");
            }
        }
    }

    if (failures == 0)
    {
        std::printf("pixel-grid: all cases hold\n");
    }

    return failures == 0 ? 0 : 1;
}
