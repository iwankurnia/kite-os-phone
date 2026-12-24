// What kite-touch tells the other KiteOS plug-ins about its shield (the
// input-only node that holds the mouse pointer's focus after a finger, so
// nothing hovers; see kite-touch-shield.hpp):
//
// - shield_up(): true while the shield holds the pointer. The cursor position
//   is then where the mouse was left, not where anyone points, so a plug-in
//   that works out a hover from the cursor position (kite-overview) shows
//   none while it is up.
// - shield_signal: emitted on core when the shield goes up or down, so such a
//   plug-in can drop or redo its hover at once (no polling).
// - find_node_under(): what lies under a point with the shield standing
//   aside, for a plug-in that looks up a touch or a click's real target
//   before Wayfire does (kite-hang), whatever the plug-in order.
//
// - taken(): true while a plug-in has taken a touch for a gesture of its own
//   (kite-overview's touch in Task view: a tap, a sideways swipe or a
//   hold that grabs a window). kite-touchpad's long press then stays out:
//   in Task view a hold grabs the window, it is no right click.
// - point(): where a finger is in the output layout, for a plug-in that needs
//   it before Wayfire has registered the finger.
//
// Without kite-touch nothing is ever stored, so shield_up() is false and
// find_node_under() is a plain scene lookup. The flags are looked up by name
// and never cast, so no type is shared between the plug-ins' libraries apart
// from the signal, a plain struct in a named namespace (Wayfire matches
// signals by type name, as kite-hang-mark.hpp's close request does).
#pragma once

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/object.hpp>
#include <wayfire/scene-input.hpp>
#include <wayfire/scene.hpp>

#include <algorithm>
#include <memory>
#include <optional>
#include <string>

namespace kite
{
namespace touch
{
// Stored on core by kite-touch while the shield is up.
inline const std::string SHIELD_UP = "kite-touch/shield-up";

// Stored on core for the length of one find_node_under() lookup: the shield
// answers nothing while it is there.
inline const std::string ASIDE = "kite-touch/aside";

// Stored on core by a plug-in while it has taken a touch (see taken()).
inline const std::string TAKEN = "kite-touch/taken";

// The plain data the names above are stored as.
struct flag_t : public wf::custom_data_t
{};

// Emitted on core by kite-touch when the shield goes up or down.
struct shield_signal
{
    bool up = false;
};

inline bool shield_up()
{
    return wf::get_core().has_data(SHIELD_UP);
}

inline bool taken()
{
    return wf::get_core().has_data(TAKEN);
}

inline void set_taken(bool on)
{
    auto& core = wf::get_core();
    if (on && !core.has_data(TAKEN))
    {
        core.store_data(std::make_unique<flag_t>(), TAKEN);
    } else if (!on && core.has_data(TAKEN))
    {
        core.erase_data(TAKEN);
    }
}

/** Where a finger at X, Y (0..1 of the touch screen DEVICE) is in the layout,
 *  as Wayfire works it out itself: on the screen kite-touch mapped the device
 *  to, else over the whole layout. Never past the screen's last pixel: on a
 *  turned screen wlroots makes a 1 of the edge's 0, which is the first pixel
 *  of the screen beside it. */
inline wf::pointf_t point(wlr_touch *device, double x, double y)
{
    double lx = 0, ly = 0;
    wlr_cursor_absolute_to_layout_coords(wf::get_core().get_wlr_cursor(), device ? &device->base : nullptr,
        std::min(x, 0.99999), std::min(y, 0.99999), &lx, &ly);
    return {lx, ly};
}

inline bool standing_aside()
{
    return wf::get_core().has_data(ASIDE);
}

// What lies under AT (layout coordinates) for Wayfire's own touch and click
// handling, which never meet the shield.
inline std::optional<wf::scene::input_node_t> find_node_under(wf::pointf_t at)
{
    auto& core = wf::get_core();
    if (!shield_up())
    {
        return core.scene()->find_node_at(at);
    }

    core.store_data(std::make_unique<flag_t>(), ASIDE);
    auto hit = core.scene()->find_node_at(at);
    core.erase_data(ASIDE);
    return hit;
}
}
}
