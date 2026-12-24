// Prints the easing curve of kite-animate as a table ("x y" per line, 101
// lines) and, with --check, fails when it does not start at 0, end at 1, or
// leaves [0, 1] or goes backwards anywhere.
#include <cstdio>
#include <cstring>

#include "kite-easing.hpp"

int main(int argc, char **argv)
{
    const bool check = (argc > 1) && (std::strcmp(argv[1], "--check") == 0);
    int failures     = 0;
    double previous  = -1.0;
    for (int i = 0; i <= 100; i++)
    {
        const double x = i / 100.0;
        const double y = kite::windows_decelerate(x);
        if (!check)
        {
            std::printf("%.2f %.6f\n", x, y);
        }

        if ((y < 0.0) || (y > 1.0) || (y < previous))
        {
            std::fprintf(stderr, "bad value at %.2f: %.6f\n", x, y);
            failures++;
        }

        previous = y;
    }

    if ((kite::windows_decelerate(0.0) != 0.0) || (kite::windows_decelerate(1.0) != 1.0))
    {
        std::fprintf(stderr, "the curve must give 0 at 0 and 1 at 1\n");
        failures++;
    }

    // Fast at first: half way through, most of the way there.
    if (kite::windows_decelerate(0.5) < 0.85)
    {
        std::fprintf(stderr, "the curve is not easing out (%.3f at 0.5)\n",
            kite::windows_decelerate(0.5));
        failures++;
    }

    return failures ? 1 : 0;
}
