// A finger on something the compositor draws itself, for kite-switcher's card
// and kite-peek's previews (2026-12-24): one finger at a time, and only what
// it was put on and lifted from counts.
//
// Wayfire tells a node of a finger's lift (handle_touch_up) also when another
// plug-in takes the touch over or the node goes away. At a real lift the
// finger is already off Wayfire's list, so its place is not a number.
#pragma once

#include <wayfire/core.hpp>

#include <cmath>

namespace kite
{
namespace finger
{
/** Whether finger ID is on the screen, as far as Wayfire knows. */
inline bool on_screen(int id)
{
    return (id >= 0) && !std::isnan(wf::get_core().get_touch_position(id).x);
}
}
}
