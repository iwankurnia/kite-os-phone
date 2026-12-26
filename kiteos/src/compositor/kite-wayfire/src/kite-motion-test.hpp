// What the test plug-in (tests/film) says to kite-mobile-motion, and nothing
// else does: the time. From the first signal on the movements run on a clock
// that goes on by exactly one frame for each frame that is painted, so a film
// of them is the same on every machine, however slow.
#pragma once

namespace kite
{
namespace motion
{
struct test_clock_signal // emitted on core
{
    double now_ms = 0;
};
}
}
