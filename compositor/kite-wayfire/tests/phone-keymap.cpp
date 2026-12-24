// Checks kite-phone-keymap.hpp, what kite-phone-keys does with each key in a
// phone window. Exit status 0 when every case holds; each failure is printed.
#include <cstdio>
#include <initializer_list>

#include "kite-phone-keymap.hpp"

namespace
{
namespace k = kite::phone_keymap;
using a = k::action_t;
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
    // owner, 2026-12-10: no detection; every key is the app's but Ctrl+Up / Ctrl+Down
    for (uint32_t key : {KEY_UP, KEY_DOWN, KEY_SPACE, KEY_LEFT, KEY_RIGHT, KEY_A})
    {
        expect(k::decide(key, false, false).action == a::PASS, "a plain key is the app's");
    }

    auto d = k::decide(KEY_DOWN, true, false);
    expect(d.action == a::WHEEL && d.repeats, "Ctrl+Down: a wheel step, repeating");
    d = k::decide(KEY_UP, true, false);
    expect(d.action == a::WHEEL && d.repeats, "Ctrl+Up: a wheel step, repeating");
    for (uint32_t key : {KEY_SPACE, KEY_LEFT, KEY_RIGHT})
    {
        expect(k::decide(key, true, false).action == a::PASS, "Ctrl with another key is the app's");
    }

    expect(k::decide(KEY_DOWN, true, true).action == a::PASS, "Shift, Alt or Super as well: the app's");
    return failures ? 1 : 0;
}
