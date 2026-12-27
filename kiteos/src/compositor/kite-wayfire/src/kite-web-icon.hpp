// The icon names to try for an app whose desktop file points at a picture
// (".../icons/hicolor/512x512/apps/brave-<id>-Default.png"), in order: the
// window switcher, Task view and title bars find KiteOS's own drawing the way
// the shell does (kiteshell/appicon.py).
//
// A web app installed from Brave or Chrome is asked by its own name first,
// because one address can be two apps: WhatsApp Business is web.whatsapp.com
// again, told apart only by the name the owner gave it (2026-12-20). Then the
// picture's file name, then the same web app in the Default profile, so one in
// "...-Profile 1" or "...-Default_2" finds the drawing of its Default twin.
// Any other picture is asked by its file name only.
#pragma once

#include <cctype>
#include <string>
#include <vector>

namespace kite_web_icon
{
// The launcher ("kite-webapp-chat3f2a") of a web app's window (KiteOS's Web Apps), by the window's app id:
// "brave-chat.example.org__room_7-kite-webapp-chat3f2a", where only the end is the same for every page it begins with.
// Empty for any other window. As kiteshell/webapps.py's of_window().
inline std::string launcher(const std::string& app_id)
{
    const std::string mark = "-kite-webapp-";
    const size_t at = app_id.rfind(mark);
    if (at == std::string::npos || at == 0)
    {
        return "";
    }

    const std::string id = app_id.substr(at + mark.size());
    if (id.size() < 4 || id.size() > 24)
    {
        return "";
    }

    for (unsigned char c : id)
    {
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')))
        {
            return "";
        }
    }

    return app_id.substr(at + 1);
}

// "WhatsApp Business" -> "whatsapp-business", as the theme names brands.
inline std::string slug(const std::string& label)
{
    std::string out;
    bool gap = false;
    for (unsigned char c : label)
    {
        if (std::isalnum(c) && c < 128)
        {
            if (gap && !out.empty())
            {
                out += '-';
            }

            out += (char)std::tolower(c);
            gap = false;
        } else
        {
            gap = true;
        }
    }

    return out;
}

// "brave-<32 letters a-p>-<profile>": true, with BROWSER and ID filled in.
inline bool web_app(const std::string& name, std::string& browser, std::string& id)
{
    static const char *browsers[] = {"brave", "chrome", "chromium", "msedge", "vivaldi"};
    for (auto b : browsers)
    {
        const std::string head = std::string(b) + "-";
        if (name.compare(0, head.size(), head) != 0)
        {
            continue;
        }

        const size_t at = head.size();
        if (name.size() < at + 32 + 2 || name[at + 32] != '-')
        {
            return false;
        }

        for (size_t i = at; i < at + 32; i++)
        {
            if (name[i] < 'a' || name[i] > 'p')
            {
                return false;
            }
        }

        browser = b;
        id = name.substr(at, 32);
        return true;
    }

    return false;
}

// The names to try for the picture whose file name (no folder, no extension)
// is FILE_NAME, of the app called LABEL; none repeated, none empty.
inline std::vector<std::string> names(const std::string& file_name, const std::string& label)
{
    std::vector<std::string> tries;
    std::string browser, id;
    const bool web = web_app(file_name, browser, id);
    if (web)
    {
        tries.push_back(slug(label));
    }

    tries.push_back(file_name);
    if (web)
    {
        tries.push_back(browser + "-" + id + "-Default");
    }

    std::vector<std::string> out;
    for (auto& t : tries)
    {
        bool seen = t.empty();
        for (auto& o : out)
        {
            seen = seen || o == t;
        }

        if (!seen)
        {
            out.push_back(t);
        }
    }

    return out;
}
}
