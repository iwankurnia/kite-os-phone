// What kite-hang tells the other KiteOS plug-ins about a window whose program
// does not respond: a mark kept on the view while it is hung (kite-decor adds
// " (Not responding)" to the title it draws), and the close request
// kite-decor's close button sends instead of closing such a window, which
// kite-hang turns into the shell's "Close the program?" dialog.
//
// Without kite-hang nothing is ever marked, so kite-decor closes as before.
// The mark is looked up by name and never cast, so no type is shared between
// the two plug-ins' libraries apart from the signal below, a plain struct in a
// named namespace (Wayfire matches signals by type name, as it does for its
// own plug-ins' shared data).
#pragma once

#include <wayfire/core.hpp>
#include <wayfire/object.hpp>
#include <wayfire/view.hpp>

#include <string>

namespace kite
{
namespace hang
{
// The name of the mark kite-hang stores on a hung view (a plain custom_data_t).
inline const std::string MARK = "kite-hang/not-responding";

// The words kite-decor adds to the title of a hung window.
inline const std::string TITLE_SUFFIX = " (Not responding)";

inline bool is_marked(wf::object_base_t *object)
{
    return object && object->has_data(MARK);
}

// Emitted on core by kite-decor's close button for a marked view.
struct close_request_signal
{
    wayfire_view view;
};

// Close VIEW, or, when its program does not respond, ask kite-hang to show
// the shell's dialog instead (the request would only wait in the queue of a
// program that reads nothing, and close it whenever it woke up).
inline void close_or_ask(wayfire_view view)
{
    if (!view)
    {
        return;
    }

    if (is_marked(view.get()))
    {
        close_request_signal ev;
        ev.view = view;
        wf::get_core().emit(&ev);
        return;
    }

    view->close();
}
}
}
