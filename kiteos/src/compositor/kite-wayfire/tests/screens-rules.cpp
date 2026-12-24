// kite-screens-rules.hpp: where a window goes on another screen.
#include "kite-screens-rules.hpp"

#include <cstdio>
#include <random>

using namespace kite::screens;
static int failed = 0;

static void check(const char *what, const rect_t& got, const rect_t& want)
{
    if (!(got == want))
    {
        failed++;
        std::printf("FAILED %s: %d,%d %dx%d, not %d,%d %dx%d\n", what, got.x, got.y, got.width, got.height,
            want.x, want.y, want.width, want.height);
    }
}

static void check(const char *what, bool ok)
{
    if (!ok)
    {
        failed++;
        std::printf("FAILED %s\n", what);
    }
}

int main()
{
    const rect_t big{0, 0, 1920, 1040}, small{0, 0, 1536, 920}, tiny{0, 40, 800, 520};

    // the desktop under a window's middle, and its place there
    auto spot = spot_of({100, 50, 600, 400}, 0, 1920);
    check("on the one in front", spot.desktop == 0);
    spot = spot_of({1920 * 2 + 100, 50, 600, 400}, 1, 1920);
    check("two to the right of the second", spot.desktop == 3);
    check("its place there", spot.at, {100, 50, 600, 400});
    spot = spot_of({-1920 + 100, 50, 600, 400}, 2, 1920);
    check("one to the left", spot.desktop == 1);
    spot = spot_of({-200, 50, 600, 400}, 0, 1920);
    check("over the left edge it stays", (spot.desktop == 0) && (spot.at.x == -200));
    check("back to where it was", x_of(spot_of({1920 * 2 + 100, 50, 600, 400}, 1, 1920), 1, 5, 1920) == 1920 * 2 + 100);
    check("another desktop in front", x_of({3, {100, 0, 600, 400}}, 0, 5, 1536) == 1536 * 3 + 100);
    check("a desktop that is not there: the last", x_of({7, {100, 0, 600, 400}}, 0, 3, 1536) == 1536 * 2 + 100);

    // inside the other work area, against the same edges
    check("top left", fit({0, 0, 600, 400}, big, small), {0, 0, 600, 400});
    check("bottom right", fit({1320, 640, 600, 400}, big, small), {936, 520, 600, 400});
    check("in the middle", fit({660, 320, 600, 400}, big, small), {468, 260, 600, 400});
    check("too large", fit({10, 10, 1800, 1000}, big, tiny), {0, 40, 800, 520});
    check("too large, and the app will not shrink", fit({10, 10, 1800, 1000}, big, tiny, 900, 100), {0, 40, 900, 520});
    check("smaller than the least it says", fit({0, 0, 200, 100}, big, small, 400, 300), {0, 0, 200, 100});
    check("half out on the left", fit({-300, 100, 600, 400}, big, small), {0, 81, 600, 400});

    std::mt19937 random(7);
    auto pick = [&] (int a, int b) { return std::uniform_int_distribution<int>(a, b)(random); };
    for (int i = 0; i < 20000; i++)
    {
        const rect_t from{pick(0, 60), pick(0, 60), pick(300, 3840), pick(200, 2160)};
        const rect_t to{pick(0, 60), pick(0, 60), pick(300, 3840), pick(200, 2160)};
        const rect_t g{pick(-500, 4000), pick(-500, 3000), pick(50, 4000), pick(50, 2400)};
        const auto r = fit(g, from, to);
        if ((r.x < to.x) || (r.y < to.y) || (r.x + r.width > to.x + to.width) || (r.y + r.height > to.y + to.height) ||
            (r.width < 1) || (r.height < 1))
        {
            check("always inside", false);
            break;
        }

        const int width = pick(300, 3840), current = pick(0, 8);
        const auto s = spot_of(g, current, width);
        if ((s.desktop >= 0) && (s.desktop < 40) && (x_of(s, current, 40, width) != g.x))
        {
            check("there and back is the same place", false);
            break;
        }
    }

    check("known by what it says", identity("Dell", "U2419H", "ABC", "DP-1") == identity("Dell", "U2419H", "ABC", "HDMI-A-1"));
    check("another serial", identity("Dell", "U2419H", "ABC", "DP-1") != identity("Dell", "U2419H", "ABD", "DP-1"));
    check("one that says nothing", identity(nullptr, "Unknown", "", "DP-1") == "DP-1");
    std::printf("%s\n", failed ? "screens-rules: FAILED" : "screens-rules: ok");
    return failed ? 1 : 0;
}
