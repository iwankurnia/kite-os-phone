// Frame callbacks for KiteOS Phone's own windows (kite-phone-window, app id
// "phone.<phone>.<package>"), part of kite-phone-keys.
//
// The phone's picture is drawn by GStreamer's waylandsink on an opaque
// subsurface that covers the whole GTK window. With
// workarounds/enable_opaque_region_damage_optimizations (KiteOS's wayfire.ini
// since 2.1.36, "covered windows rest"), Wayfire subtracts that opaque
// subsurface from what is visible of the window under it, finds nothing left
// and stops sending the window frame callbacks. GTK 3 lays out and draws only
// when one comes, so the window froze after its first picture: a resized
// window never took its new size (the phone's display stayed as it was) and
// Edit keys... never showed (its editor is a subsurface of the window, which
// appears only when the window commits). Found on the Fujitsu, 2026-12-13.
//
// The fix: after every commit of a phone window's own surface, its frame
// callbacks are sent FRAME_MS later. A callback Wayfire already sent is gone
// by then, so a window that is visible sees no change.
//
// Battery: nothing runs while the window's GTK side is still, which is almost
// always (the picture is the subsurface's, not GTK's); one timer per GTK
// commit while it resizes or the editor is open.
#pragma once

#include <ctime>
#include <map>
#include <memory>

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view.hpp>

#include "kite-phone-back.hpp"

namespace kite
{
namespace phone_frames
{
constexpr int FRAME_MS = 16;    // about one frame at 60 Hz

class watch_t
{
  public:
    explicit watch_t(wlr_surface *surface) : surface(surface)
    {
        on_commit.set_callback([this] (void*)
        {
            if (!later.is_connected())
            {
                later.set_timeout(FRAME_MS, [this] () { send(); });
            }
        });
        on_commit.connect(&surface->events.commit);
        on_destroy.set_callback([this] (void*) { forget(); });
        on_destroy.connect(&surface->events.destroy);
        send();     // a window frozen before this plug-in loaded
    }

    ~watch_t()
    {
        forget();
    }

    watch_t(const watch_t&) = delete;
    watch_t& operator =(const watch_t&) = delete;

  private:
    wlr_surface *surface;
    wf::wl_listener_wrapper on_commit, on_destroy;
    wf::wl_timer<false> later;

    void send()
    {
        if (surface)
        {
            timespec now;
            clock_gettime(CLOCK_MONOTONIC, &now);
            wlr_surface_send_frame_done(surface, &now);
        }
    }

    void forget()
    {
        later.disconnect();
        on_commit.disconnect();
        on_destroy.disconnect();
        surface = nullptr;
    }
};

class frames_t
{
  public:
    void init()
    {
        wf::get_core().connect(&on_mapped);
        wf::get_core().connect(&on_unmapped);
        for (auto& view : wf::get_core().get_all_views())
        {
            if (view->is_mapped())
            {
                watch(view);
            }
        }
    }

    void fini()
    {
        on_mapped.disconnect();
        on_unmapped.disconnect();
        watches.clear();
    }

  private:
    std::map<wf::view_interface_t*, std::unique_ptr<watch_t>> watches;

    void watch(wayfire_view view)
    {
        if (!is_phone_view(view) || watches.count(view.get()))
        {
            return;
        }

        if (auto surface = view->get_wlr_surface())
        {
            watches[view.get()] = std::make_unique<watch_t>(surface);
        }
    }

    wf::signal::connection_t<wf::view_mapped_signal> on_mapped = [this] (wf::view_mapped_signal *ev)
    {
        watch(ev->view);
    };

    wf::signal::connection_t<wf::view_unmapped_signal> on_unmapped = [this] (wf::view_unmapped_signal *ev)
    {
        if (ev->view)
        {
            watches.erase(ev->view.get());
        }
    };
};
}
}
