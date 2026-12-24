// The Back button kite-decor draws on a KiteOS Phone window's title bar (an
// Android app shown by scrcpy, app id "phone.<phone>.<package>"): kite-decor
// emits this signal on the core when it is clicked, and kite-phone-keys
// answers with a right click inside the window, which scrcpy turns into
// Android's Back (its default mouse binding). Either plug-in works alone.
//
// The fit switch beside it (owner, 2026-12-08): a phone app either follows
// the window (scrcpy's flex display, the default) or keeps the phone's own
// screen size. kite-phone remembers the apps kept at the phone's size, one
// package name a line, in ~/.config/kite/phone-fit; kite-decor reads it to
// draw the switch and runs `phonectl fit APP-ID` when it is clicked (the app
// reopens the other way). A full-screen button sits beside it (kite-decor
// alone: Wayfire's fullscreen request; F11 leaves it). Left of the fit
// switch, the keys button runs `phonectl keys APP-ID` and the quality button
// `phonectl quality APP-ID` (owner, 2026-12-12): the window's own menu of
// picture quality steps, for that window only.
#pragma once

#include <cstdlib>
#include <fstream>
#include <string>

#include <wayfire/toplevel-view.hpp>

namespace kite
{
struct phone_back_signal
{
    wayfire_toplevel_view view;
};

inline bool is_phone_view(wayfire_view view)
{
    return view && (view->get_app_id().rfind("phone.", 0) == 0);
}

// "phone.<phone>.<package>" -> package ("" when it is not one); the phone's
// id has letters and digits only.
inline std::string phone_package(const std::string& app_id)
{
    if (app_id.rfind("phone.", 0) != 0)
    {
        return "";
    }

    const auto dot = app_id.find('.', 6);
    return (dot == std::string::npos) ? "" : app_id.substr(dot + 1);
}

// The phone's own screen mirrored (phonectl screen): no fit switch, it has
// one size only.
inline bool is_phone_screen(const std::string& app_id)
{
    return phone_package(app_id) == "screen";
}

// Whether the app is kept at the phone's own size (phone-fit lists it).
inline bool kept_phone_size(const std::string& app_id)
{
    const std::string package = phone_package(app_id);
    if (package.empty())
    {
        return false;
    }

    const char *config = std::getenv("XDG_CONFIG_HOME");
    const char *home   = std::getenv("HOME");
    std::string path;
    if (config && *config)
    {
        path = std::string(config) + "/kite/phone-fit";
    } else if (home && *home)
    {
        path = std::string(home) + "/.config/kite/phone-fit";
    } else
    {
        return false;
    }

    std::ifstream in(path);
    std::string line;
    while (std::getline(in, line))
    {
        if (line == package)
        {
            return true;
        }
    }

    return false;
}

// Only letters, digits, dots, dashes and underscores: safe on a command line.
inline bool plain_app_id(const std::string& app_id)
{
    if (app_id.empty() || (app_id.size() > 240))
    {
        return false;
    }

    for (char c : app_id)
    {
        const bool ok = ((c >= 'a') && (c <= 'z')) || ((c >= 'A') && (c <= 'Z')) ||
            ((c >= '0') && (c <= '9')) || (c == '.') || (c == '-') || (c == '_');
        if (!ok)
        {
            return false;
        }
    }

    return true;
}
}
