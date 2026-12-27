// kite-damage: which textures may be changed in place (meson test damage-rule).
#include <cstdio>

#include "../src/kite-damage-rule.hpp"

// wlroots 0.18, wlr_client_buffer_apply_damage: a new texture when this is true.
static bool held_by_others(size_t n_locks, size_t n_ignore_locks)
{
    return n_locks - n_ignore_locks > 1;
}

int main()
{
    int failed = 0;
    auto check = [&] (const char *what, bool ok)
    {
        if (!ok)
        {
            std::printf("FAIL %s\n", what);
            ++failed;
        }
    };

    check("without the plug-in a window on the screen is copied whole", held_by_others(2, 0));
    check("a window on the screen is changed in place", !held_by_others(2, kite::ignored_locks(2)));
    check("a window Wayfire does not hold still is", !held_by_others(1, kite::ignored_locks(1)));
    int flushes = 0;
    for (unsigned n = 1; n <= 800; n++)
    {
        flushes += kite::flush_now(n);
    }

    check("the driver gets its copies every eighth commit", (flushes == 100) && kite::flush_now(8) && !kite::flush_now(9));
    for (size_t n = 3; n < 8; n++)
    {
        check("a picture someone else keeps is left as it is", held_by_others(n, kite::ignored_locks(n)));
        // the count may be from an earlier commit (a synchronised subsurface)
        check("also with the count from before they took it", held_by_others(n, kite::ignored_locks(2)));
    }

    return failed ? 1 : 0;
}
