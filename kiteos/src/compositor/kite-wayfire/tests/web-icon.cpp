// Checks kite-web-icon.hpp: the icon names the plug-ins try for an app whose
// desktop file points at a picture, the same order as kiteshell/appicon.py.
// Exit status 0 when every case holds; each failure is printed.
#include <cstdio>
#include <string>
#include <vector>

#include "kite-web-icon.hpp"

namespace
{
int failures = 0;

void expect(const std::vector<std::string>& got, const std::vector<std::string>& want, const char *what)
{
    if (got != want)
    {
        std::string text;
        for (auto& g : got)
        {
            text += " [" + g + "]";
        }

        std::fprintf(stderr, "FAIL: %s:%s\n", what, text.c_str());
        failures++;
    }
}

void expect(const std::string& got, const std::string& want, const char *what)
{
    if (got != want)
    {
        std::fprintf(stderr, "FAIL: %s: [%s], not [%s]\n", what, got.c_str(), want.c_str());
        failures++;
    }
}
}

int main()
{
    using kite_web_icon::names;
    using kite_web_icon::launcher;
    expect(launcher("brave-chat.example.org__-kite-webapp-chat3f2a"), "kite-webapp-chat3f2a", "a web app's window");
    expect(launcher("brave-chat.example.org__room_7-x-kite-webapp-chat3f2a"), "kite-webapp-chat3f2a", "begun at another page");
    expect(launcher("brave-kite-webapp-evil.example__-kite-webapp-chat3f2a"), "kite-webapp-chat3f2a", "a site with our word in its name");
    expect(launcher("brave-a.org__-kite-webapp-../../x"), "", "no path");
    expect(launcher("brave-browser"), "", "the browser itself");
    expect(launcher("brave-a.org__-Default"), "", "Brave's own web app");
    using kite_web_icon::slug;
    const std::string wa = "hnpfjngllnobngcgfapefoaidbinmjnm";

    expect(slug("WhatsApp Business"), "whatsapp-business", "slug of two words");
    expect(slug("  YouTube   Music! "), "youtube-music", "slug drops the gaps at the ends");
    expect(slug("Outlook (PWA)"), "outlook-pwa", "slug of brackets");
    expect(slug(""), "", "slug of nothing");

    expect(names("brave-" + wa + "-Default_2", "WhatsApp Business"),
        {"whatsapp-business", "brave-" + wa + "-Default_2", "brave-" + wa + "-Default"},
        "WhatsApp Business in a second profile: its name first, then the Default twin");
    expect(names("brave-" + wa + "-Default", "WhatsApp"),
        {"whatsapp", "brave-" + wa + "-Default"}, "WhatsApp in the Default profile: nothing twice");
    expect(names("chrome-" + wa + "-Profile 1", ""),
        {"chrome-" + wa + "-Profile 1", "chrome-" + wa + "-Default"}, "no name: the file, then the twin");
    expect(names("foo", "WhatsApp"), {"foo"}, "not a web app: the file name only");
    expect(names("brave-browser", "Brave"), {"brave-browser"}, "the browser itself is no web app");
    expect(names("brave-" + wa.substr(0, 31) + "z-Default", "WhatsApp"),
        {"brave-" + wa.substr(0, 31) + "z-Default"}, "an ID with a letter past p is no web app");

    if (failures == 0)
    {
        std::printf("web-icon: every case holds\n");
    }

    return failures == 0 ? 0 : 1;
}
