// kite-damage's rule, apart so that tests/damage-rule.cpp can check it: how
// many of the locks on a window's texture wlroots may disregard when it
// decides whether to change the texture in place (it does while
// n_locks - n_ignore_locks is at most 1).
#pragma once

#include <cstddef>

namespace kite
{
// 1: the surface alone (a window not on the screen). 2: the surface and
// Wayfire's node, which only draws from it. More: someone who needs the old
// picture to stay as it is.
constexpr size_t ignored_locks(size_t n_locks)
{
    return n_locks == 2 ? 1 : 0;
}

// Whether the driver is given what was copied so far, before the COMMITSth
// commit of any window: so at most eight copies wait for a frame that may not
// come.
constexpr bool flush_now(unsigned commits)
{
    return commits % 8 == 0;
}
}
