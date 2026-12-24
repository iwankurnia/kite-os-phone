// The rules behind kite-touch ("no hover from a finger", owner 2026-12-07),
// kept apart from Wayfire so that tests/touch-shield.cpp can check them
// without a compositor.
//
// The mouse pointer keeps its pointer focus while a finger is used: Wayfire
// 0.9 only hides the cursor picture (cursor.cpp, set_touchscreen_mode), and
// any change in the scene (a window opens, a menu or tooltip appears, a
// layer surface moves) makes it look again at what is under the hidden
// cursor (pointer.cpp, on_root_node_updated). kite-decor and kite-touchpad
// put that cursor under the finger, so the widget just tapped got a real
// wl_pointer.enter: it stayed highlighted, showed its tooltip, and the
// taskbar opened its hover previews.
//
// The shield is an input-only scene node at the top of the scene. While it
// is up it is what lies under the cursor, and only exactly there, so the
// surfaces get wl_pointer.leave and nothing hovers; touches, which Wayfire
// sends to the surface under the finger, never meet it (while a touch-down
// is being dispatched it stands aside where that finger is, which is also
// where kite-decor has put the cursor; anywhere else it keeps the pointer,
// so a scene change in the middle of a touch gives nothing a hover). It goes
// up when Wayfire has handled a finger going down, and
// down at the first pointer or pen event (a mouse, a touchpad, a pen, or
// kite-touchpad's long-press right click, which must reach the app), so the
// mouse and the touchpad work exactly as before. A long press takes it down
// for its right click; it goes up again when the last finger lifts.
#pragma once

#include <cmath>
#include <set>

namespace kite
{
class touch_shield_t
{
  public:
    struct point_t
    {
        double x = 0, y = 0;
    };

    /** A finger went down at AT (layout coordinates); Wayfire has not
     *  handled it yet. Not called for a touch that never reaches the apps
     *  (Touchpad mode, an IGNOREd event). */
    void finger_down(int id, point_t at)
    {
        fingers.insert(id);
        dispatching = true;
        finger_known = true;
        finger = at;
    }

    /** The same when where the finger is cannot be worked out: the shield
     *  then stands aside everywhere until Wayfire has handled it. */
    void finger_down(int id)
    {
        fingers.insert(id);
        dispatching = true;
        finger_known = false;
    }

    /** Wayfire has handled the finger. True: make the scene match
     *  is_raised() (the shield goes up) and look again under the cursor. */
    bool down_done()
    {
        if (!dispatching)
        {
            return false;
        }

        dispatching = false;
        finger_known = false;
        raised = true;
        return true;
    }

    /** A finger went up; Wayfire has not handled it yet. */
    void finger_up(int id)
    {
        if (fingers.erase(id) && fingers.empty())
        {
            lifted = true;
        }
    }

    /** Wayfire has handled the lift. True when the last finger is up: the
     *  shield goes up again (a long press took it down for its click). */
    bool up_done()
    {
        if (!lifted)
        {
            return false;
        }

        lifted = false;
        raised = true;
        return true;
    }

    /** Pointer or pen input, before Wayfire handles it. True when the
     *  shield was up and must come down now, so the event reaches what is
     *  under the cursor (which gets its enter at once). */
    bool pointer_input()
    {
        const bool was = raised;
        raised = false;
        return was;
    }

    /** Whether the shield takes the pointer at AT (layout coordinates);
     *  CURSOR is where the cursor is. Exact comparison: Wayfire asks with
     *  the cursor's own coordinates. While a touch-down is dispatched it
     *  stands aside within a pixel of that finger (Wayfire's touch code and
     *  this plug-in may round the finger's place differently). */
    bool hits(point_t at, point_t cursor) const
    {
        if (!raised || (at.x != cursor.x) || (at.y != cursor.y))
        {
            return false;
        }

        if (!dispatching)
        {
            return true;
        }

        return finger_known && ((std::fabs(at.x - finger.x) > 1.0) || (std::fabs(at.y - finger.y) > 1.0));
    }

    bool is_raised() const
    {
        return raised;
    }

    bool touching() const
    {
        return !fingers.empty();
    }

    void reset()
    {
        fingers.clear();
        raised = dispatching = lifted = finger_known = false;
    }

  private:
    std::set<int> fingers;
    bool raised = false;
    bool dispatching = false;
    bool lifted = false;
    bool finger_known = false; // FINGER is where the dispatched touch is
    point_t finger;
};
}
