// The process behind a window: a Wayland client's, or what an X11 program says.
#pragma once

#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/view.hpp>

#include <wayland-server-core.h>
#if WF_HAS_XWAYLAND
    #include <wlr/xwayland.h>
#endif

namespace kite
{
inline pid_t pid_of(wayfire_view view)
{
    pid_t pid = 0;
    if (!view)
    {
        return 0;
    }

#if WF_HAS_XWAYLAND
    auto surface = view->get_wlr_surface();
    if (auto xw = surface ? wlr_xwayland_surface_try_from_wlr_surface(surface) : nullptr)
    {
        return xw->pid;
    }
#endif

    if (auto client = view->get_client())
    {
        wl_client_get_credentials(client, &pid, nullptr, nullptr);
    }

    return pid;
}
}
