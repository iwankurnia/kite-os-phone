// kite-drag-raise: hold a drag (a file, text, a picture: anything dragged
// with the Wayland data device) over the part of a window that shows from
// behind others, and after `delay` ms (700) that window comes to the front, as a
// taskbar button does under a drag (kiteshell/taskbar.py) and as a
// spring-loaded folder opens. The drop still lands where the pointer is.
//
// How: wlroots tells the seat when a drag starts (wlr_seat start_drag) and
// tells the drag whenever the surface under it changes (wlr_drag focus;
// Wayfire sets that focus itself while a drag is on, in
// wlr_surface_pointer_interaction_t::handle_motion_dnd). Each focus change
// is mapped to its window; kite-drag-hover.hpp decides when the one-shot
// timer starts, stops, or brings the window up.
//
// Left alone: the window the drag started in, the desktop, panels and other
// layer-shell surfaces, pop-ups, windows kept above or below the rest, and
// anything while a plug-in holds the pointer (Task view, Alt+Tab). The window
// is only raised (wf::view_bring_to_front): the keyboard stays where it was,
// so the drag and its drop are not disturbed. A drag inside one app (no data
// source) only ever has that app's own windows under it (wlroots' rule), so
// only those can come up.
//
// Not seen: a drag between two X11 apps never leaves Xwayland (the compositor
// only sees a held button), so it does not raise anything. A drag from a
// Wayland app over an X11 window does.
//
// Battery: nothing at all while nothing is dragged (one listener on the
// seat). During a drag, a few comparisons each time the surface under it
// changes (not on every motion), and at most one one-shot timer.
#include <algorithm>

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/config/config-manager.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view-helpers.hpp>
#include <wayfire/view.hpp>

#include "kite-drag-hover.hpp"

namespace kite
{
class drag_raise_t : public wf::plugin_interface_t
{
    wf::wl_listener_wrapper on_start_drag, on_drag_focus, on_drag_destroy;
    wf::wl_timer<false> timer;
    wlr_drag *drag = nullptr;
    drag_hover_t hover;

  public:
    void init() override
    {
        on_start_drag.set_callback([=] (void *data) { started(static_cast<wlr_drag*>(data)); });
        on_start_drag.connect(&wf::get_core().get_current_seat()->events.start_drag);
    }

    void fini() override
    {
        finished();
        on_start_drag.disconnect();
    }

  private:
    /** [kite-drag-raise] delay. Looked up, not an option_wrapper_t: Wayfire
     * reads the plug-ins' XML only when it starts, so when kite-update
     * installs this plug-in into a running session and kite-shell-config adds
     * it to the list, a wrapper would find no option and Wayfire would abort.
     * Until the next start that is 700 ms, the XML's default. */
    static int delay_ms()
    {
        auto option = wf::get_core().config.get_option<int>("kite-drag-raise/delay");
        return option ? std::max(1, option->get_value()) : 700;
    }

    /** The window of VIEW (its top parent, for a dialog), 0 for none. */
    static uint32_t window_of(wayfire_view view)
    {
        auto toplevel = wf::toplevel_cast(view);
        return toplevel ? wf::find_topmost_parent(toplevel)->get_id() : 0;
    }

    /** The window SURFACE belongs to, when it may be brought up. */
    static wayfire_toplevel_view raisable(wlr_surface *surface)
    {
        if (!surface)
        {
            return nullptr;
        }

        auto root     = wlr_surface_get_root_surface(surface);
        auto toplevel = wf::toplevel_cast(wf::wl_surface_to_wayfire_view(root ? root->resource : nullptr));
        if (!toplevel)
        {
            return nullptr; // the desktop, a panel, a pop-up
        }

        toplevel = wf::find_topmost_parent(toplevel);
        if (!toplevel->is_mapped() || toplevel->minimized || !toplevel->get_output() ||
            (wf::get_view_layer(toplevel) != wf::scene::layer::WORKSPACE))
        {
            return nullptr; // kept above or below the rest
        }

        return toplevel;
    }

    void started(wlr_drag *d)
    {
        finished();
        drag = d;
        // A pointer drag: Wayfire keeps the pointer on the surface the button
        // went down on (an implicit grab) while wlroots has already cleared
        // its own focus. A touch drag starts with its focus on that surface.
        uint32_t source = (d->grab_type == WLR_DRAG_GRAB_KEYBOARD_POINTER) ?
            window_of(wf::get_core().get_cursor_focus_view()) :
            window_of(d->focus ?
                wf::wl_surface_to_wayfire_view(wlr_surface_get_root_surface(d->focus)->resource) :
                nullptr);
        hover.begin(source);
        on_drag_focus.set_callback([=] (void*) { focused(); });
        on_drag_focus.connect(&d->events.focus);
        on_drag_destroy.set_callback([=] (void*) { finished(); });
        on_drag_destroy.connect(&d->events.destroy);
    }

    void focused()
    {
        auto view = drag ? raisable(drag->focus) : nullptr;
        switch (hover.over(view ? view->get_id() : 0))
        {
          case drag_hover_t::action_t::start:
            timer.disconnect();
            timer.set_timeout(delay_ms(), [=] () { due(); });
            break;

          case drag_hover_t::action_t::stop:
            timer.disconnect();
            break;

          case drag_hover_t::action_t::none:
            break;
        }
    }

    void due()
    {
        uint32_t id = hover.due();
        // Looked up again: the window may have gone in the meantime.
        auto view = drag ? raisable(drag->focus) : nullptr;
        if (id && view && (view->get_id() == id))
        {
            wf::view_bring_to_front(view);
        }
    }

    void finished()
    {
        timer.disconnect();
        on_drag_focus.disconnect();
        on_drag_destroy.disconnect();
        drag = nullptr;
        hover.end();
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::drag_raise_t);
