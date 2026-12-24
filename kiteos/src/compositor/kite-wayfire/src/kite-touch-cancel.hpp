// Taking a touch away from the app that has it, for the KiteOS plug-ins that
// turn a touch into something of their own (kite-touchpad's long press,
// kite-edge's edge swipes).
//
// wlr_seat_touch_notify_cancel (wlroots 0.18, types/seat/wlr_seat_touch.c)
// sends wl_touch.cancel through the active touch grab and then drops the
// client's touch points, so the finger's later motion and lift reach the app
// as nothing. An open menu's grab (wlr_xdg_popup.c, xdg_touch_grab_interface)
// has no wl_cancel, so a cancel on or beside an open menu dropped the points
// without telling the app: GTK kept a touch that never ends (no lift follows
// either), and with it every later finger in that app lost its pointer
// emulation. The cancel is then sent here, as the default grab would
// (default_touch_wl_cancel does just this). (kite-touchpad, 2026-12-07.)
//
// Wayfire still gets the lift afterwards, so its own finger state and touch
// focus stay consistent; the plug-in should IGNORE the finger's motion.
#pragma once

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>

namespace kite
{
namespace touch
{
/** Sends the app holding touch point TOUCH_ID a cancel. True when there was
 *  an app to tell (a scene node such as kite-decor's title bar is not one). */
inline bool cancel_client_touch(int touch_id)
{
    auto seat  = wf::get_core().get_current_seat();
    auto point = seat ? wlr_seat_touch_get_point(seat, touch_id) : nullptr;
    if (!point || !point->client)
    {
        return false;
    }

    auto grab = seat->touch_state.grab;
    if (grab && grab->interface && !grab->interface->wl_cancel)
    {
        wlr_seat_touch_send_cancel(seat, point->client);
    }

    wlr_seat_touch_notify_cancel(seat, point->client);
    return true;
}
}
}
