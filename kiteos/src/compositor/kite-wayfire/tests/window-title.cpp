// A window's title without its app's own name, and app ids that are no icon's
// name (kite-window-title.hpp; meson test window-title).
#include <cstdio>

#include "kite-window-title.hpp"

int main()
{
    int failed = 0;
    auto is = [&] (const std::string& title, const std::string& name, const std::string& wanted)
    {
        const auto got = kite::title_without_app(title, name);
        if (got != wanted)
        {
            std::printf("FAIL \"%s\" of %s: \"%s\", not \"%s\"\n", title.c_str(), name.c_str(), got.c_str(), wanted.c_str());
            ++failed;
        }
    };
    is("Documents - Files", "Files", "Documents");
    is("a - b - Files", "Files", "a - b");
    is("GitHub - Brave", "Brave Web Browser", "GitHub");
    is("News \u2014 Mozilla Firefox", "Firefox", "News");
    is("main.py - project - Visual Studio Code", "Visual Studio Code", "main.py - project");
    is("letter.odt \u2013 LIBREOFFICE Writer", "LibreOffice Writer", "letter.odt");
    is("Chat | Microsoft Teams", "Microsoft Teams", "Chat");
    is("Files", "Files", "Files");
    is(" - Files", "Files", " - Files");
    is("Documents - Pictures", "Files", "Documents - Pictures");
    is("Brave New World - Notes", "Brave Web Browser", "Brave New World - Notes");
    is("a - b", "b", "a - b");
    is("Documents - Files", "", "Documents - Files");
    is("", "Files", "");
    is("Profiles - My Files", "Files", "Profiles"); // (said with another word before it)
    for (auto id : {"/etc/passwd", "../../x", "a/b", ""})
    {
        failed += kite::is_icon_name(id) ? (std::printf("FAIL %s is a file\n", id), 1) : 0;
    }

    failed += kite::is_icon_name("org.kiteos.Files") ? 0 : 1;
    return failed ? 1 : 0;
}
