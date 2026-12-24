// kite-follow-focus: focus follows the mouse. The window under the pointer
// gets the keyboard once the pointer has rested on it for `delay` ms; it is
// not raised (unless `raise` is set), so a window half under another can be
// typed into without coming to the front.
//
// Left alone: the desktop, panels and pop-ups of the shell (a menu or Task
// view that holds the keyboard keeps it), and anything while a plug-in holds
// the pointer (moving or resizing a window, Task view, Alt+Tab).
//
// Battery: nothing when the pointer is still. A motion only re-arms one timer;
// when it fires, one look at what is under the pointer.
#include <wayfire/core.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view-helpers.hpp>
#include <wayfire/window-manager.hpp>

namespace kite
{
class follow_focus_t : public wf::plugin_interface_t
{
    wf::option_wrapper_t<int> delay{"kite-follow-focus/delay"};
    wf::option_wrapper_t<bool> raise{"kite-follow-focus/raise"};
    wf::wl_timer<false> timer;

  public:
    void init() override
    {
        wf::get_core().connect(&on_motion);
        wf::get_core().connect(&on_motion_absolute);
    }

    void fini() override
    {
        on_motion.disconnect();
        on_motion_absolute.disconnect();
        timer.disconnect();
    }

  private:
    void moved()
    {
        timer.disconnect();
        timer.set_timeout(std::max(0, (int)delay), [=] () { settle(); });
    }

    wf::signal::connection_t<wf::post_input_event_signal<wlr_pointer_motion_event>> on_motion =
        [=] (auto) { moved(); };
    wf::signal::connection_t<wf::post_input_event_signal<wlr_pointer_motion_absolute_event>> on_motion_absolute =
        [=] (auto) { moved(); };

    void settle()
    {
        auto under = wf::toplevel_cast(wf::get_core().get_cursor_focus_view());
        if (!under || !under->is_mapped() || !under->get_keyboard_focus_surface())
        {
            return; // the desktop, a panel, a grab (Task view, a move), nothing
        }

        auto view = wf::find_topmost_parent(under);
        auto active = wf::get_core().seat->get_active_view();
        if (active && !wf::toplevel_cast(active))
        {
            return; // a shell surface (a menu, Task view's search) has the keyboard
        }

        auto active_top = wf::toplevel_cast(active);
        if (active_top && (wf::find_topmost_parent(active_top) == view))
        {
            return; // already (a dialog of it may have the focus)
        }

        if (raise)
        {
            wf::get_core().default_wm->focus_raise_view(view);
        } else
        {
            wf::get_core().seat->focus_view(view);
        }
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::follow_focus_t);
