// kite-popup-box.hpp: the box kite-place keeps a window's pop-ups (right-click
// menus, combo box lists, submenus) inside. Wayfire keeps them inside the
// whole screen, so a menu opened low in a window ran down over the taskbar;
// Windows keeps them out of it. Plain arithmetic, no Wayfire types, so
// tests/popup-box.cpp can check it.
#pragma once

namespace kite
{
struct popup_rect_t
{
    int x, y, width, height;
};

inline bool same_rect(const popup_rect_t& a, const popup_rect_t& b)
{
    return a.x == b.x && a.y == b.y && a.width == b.width && a.height == b.height;
}

// WORKAREA and SCREEN are output-local (the screen at 0,0); PARENT_X/Y is
// where the pop-up's window's surface starts, output-local too, as Wayfire's
// own unconstrain takes it. On true, BOX is the work area in that surface's
// coordinates (what wlr_xdg_popup_unconstrain_from_box wants). False when
// there is nothing to change: a full-screen window covers the taskbar, so its
// pop-ups may too; with no taskbar zone Wayfire's screen box is already
// right; an empty work area would only hide the menu.
inline bool popup_box(const popup_rect_t& workarea, const popup_rect_t& screen,
    int parent_x, int parent_y, bool fullscreen, popup_rect_t *box)
{
    if (fullscreen || (workarea.width <= 0) || (workarea.height <= 0) || same_rect(workarea, screen))
    {
        return false;
    }

    *box = {workarea.x - parent_x, workarea.y - parent_y, workarea.width, workarea.height};
    return true;
}
}
