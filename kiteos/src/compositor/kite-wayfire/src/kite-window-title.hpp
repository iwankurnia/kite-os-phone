// What a window's title says beside its app's own name. The taskbar's pop-up
// shows the windows of one app under that app's button: "Documents - Files",
// "Music - Files" differ in their first word only, and a title that is too
// long loses its middle for a name that every one of them has.
//
// Free of Wayfire (tests/window-title.cpp).
#pragma once

#include <cctype>
#include <string>

namespace kite
{
inline std::string lower_ascii(std::string s)
{
    for (auto& c : s)
    {
        c = (static_cast<unsigned char>(c) < 128) ? (char)std::tolower((unsigned char)c) : c;
    }

    return s;
}

/** TITLE without " - APP" at its end, where APP is the app's NAME or the part of it that says which app it is ("Brave"
 *  of "Brave Web Browser", "Mozilla Firefox" of "Firefox"). Unchanged when it does not end so, or nothing is left. */
inline std::string title_without_app(const std::string& title, const std::string& name)
{
    size_t cut = std::string::npos, after = 0;
    for (const char *gap : {" - ", " \u2013 ", " \u2014 ", " | "})
    {
        const std::string g = gap;
        const auto at = title.rfind(g);
        if ((at != std::string::npos) && ((cut == std::string::npos) || (at > cut)))
        {
            cut   = at;
            after = at + g.size();
        }
    }

    if ((cut == std::string::npos) || (title.find_first_not_of(' ') >= cut))
    {
        return title;
    }

    const std::string last = lower_ascii(title.substr(after)), app = lower_ascii(name);
    const bool own = (last.size() >= 3) && (app.size() >= 3) &&
        ((last == app) || (app.compare(0, last.size() + 1, last + " ") == 0) ||
         ((last.size() > app.size()) && (last.compare(last.size() - app.size() - 1, std::string::npos, " " + app) == 0)));
    return own ? title.substr(0, cut) : title;
}

/** An app says itself what it is called; as the name of its icon that may be used, as the place of a file not: with a
 *  "/" in it the compositor would open whatever lies there. */
inline bool is_icon_name(const std::string& app_id)
{
    return !app_id.empty() && (app_id.size() < 256) && (app_id.find('/') == std::string::npos);
}
}
