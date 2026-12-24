// Which screen a touch screen or a pen belongs to (kite-touch applies it).
// Without an answer wlroots spreads the device over the whole desktop: right
// with one screen, and with a second one every finger lands somewhere else
// (owner's laptop, 2026-12-24). No Wayfire in here: tests/touch-map.cpp.
//
// - What the owner wrote (`[input-device:NAME] output`) or udev says counts.
// - A tablet without a screen of its own (its events are not "direct") keeps
//   the whole desktop, as Windows has it. So does a program's made-up device.
// - A device on the computer's own wires (I2C, SPI, serial) is part of it: the
//   built-in screen's. Many built-in touch screens are on USB, though, and a
//   touch monitor always is. With no monitor connected there is only one
//   answer. Else a port the kernel calls "fixed" is the computer's; then the
//   size decides, which a digitiser shares with its screen (the nearest one,
//   so a 14" touch monitor beside a 13" laptop is told apart). "removable" is
//   only a hint: some firmware says it of ports inside the case.
// - Without a fitting size: from a port that can be unplugged a touch screen
//   is the only monitor's; from one that does not say it is the computer's own
//   if the size is missing on either side. A pen is nobody's then: tablets
//   without a screen often claim to have one.
// - The screen that shows the picture: a screen that is a copy of another one
//   stands for that one. A screen that is off stands for the whole desktop.
#pragma once

#include <algorithm>
#include <cmath>
#include <sstream>
#include <string>
#include <vector>

namespace kite
{
namespace touch
{
struct map_screen_t
{
    std::string name;
    bool lit = false;          // has a picture of its own
    std::string copy_of;       // shows that screen's picture
    double w_mm = 0, h_mm = 0; // 0: it does not say
};

struct map_device_t
{
    std::string wanted;        // the setting's or udev's screen
    bool direct = false;       // touched on a screen
    bool pen = false;          // a pen's tablet, not a touch screen
    enum bus_t { INSIDE, PLUGGED, MADE_UP } bus = INSIDE; // PLUGGED: USB or Bluetooth
    enum port_t { UNKNOWN, FIXED, REMOVABLE } port = UNKNOWN;
    double w_mm = 0, h_mm = 0; // 0: it does not say
};

/** eDP-1, LVDS-1, DSI-1 ... (as kiteshell/lid.py; OVERRIDE, names with commas
 *  between them, for the test session). */
inline bool built_in(const std::string& name, const std::string& override = "")
{
    if (!override.empty())
    {
        std::stringstream names(override);
        for (std::string one; std::getline(names, one, ',');)
        {
            if (one == name)
            {
                return true;
            }
        }

        return false;
    }

    const auto kind = name.substr(0, name.find('-'));
    return (kind == "eDP") || (kind == "LVDS") || (kind == "DSI");
}

/** By which part DEVICE's size is off SCREEN's (0.05: 5 %), either way round;
 *  1 when one of them does not say. */
inline double size_off(const map_device_t& device, const map_screen_t& screen)
{
    if (std::min({device.w_mm, device.h_mm, screen.w_mm, screen.h_mm}) <= 0)
    {
        return 1;
    }

    auto off = [&] (double w, double h)
    {
        return std::max(std::fabs(device.w_mm - w) / w, std::fabs(device.h_mm - h) / h);
    };
    return std::min({1.0, off(screen.w_mm, screen.h_mm), off(screen.h_mm, screen.w_mm)});
}

/** As large as each other, near enough. */
constexpr double SAME_SIZE = 0.1;

/** The name of the screen DEVICE belongs to, one that is lit; "" for the
 *  whole desktop. */
inline std::string screen_for(const map_device_t& device, const std::vector<map_screen_t>& screens,
    const std::string& override = "")
{
    auto shown_on = [&] (const map_screen_t *screen) -> std::string
    {
        const std::string name = !screen ? "" : screen->lit ? screen->name : screen->copy_of;
        for (auto& other : screens)
        {
            if (other.lit && (other.name == name))
            {
                return name;
            }
        }

        return "";
    };

    const map_screen_t *own = nullptr, *monitor = nullptr;
    int monitors = 0;
    for (auto& screen : screens)
    {
        if (!device.wanted.empty() && (screen.name == device.wanted))
        {
            return shown_on(&screen);
        }

        if (built_in(screen.name, override))
        {
            own = own ? own : &screen;
        } else if (!override.empty() || (screen.name.rfind("HEADLESS-", 0) != 0)) // not a cast's screen
        {
            monitors++;
            monitor = &screen;
        }
    }

    if (!device.wanted.empty() || !device.direct || (device.bus == map_device_t::MADE_UP))
    {
        return "";
    }

    if ((device.bus == map_device_t::INSIDE) || (device.port == map_device_t::FIXED) || (own && !monitors))
    {
        return shown_on(own);
    }

    // The screen of its size; with two alike the port's word decides.
    const bool pulled = device.port == map_device_t::REMOVABLE;
    const map_screen_t *same = nullptr;
    double best = SAME_SIZE;
    for (auto& screen : screens)
    {
        const double off  = size_off(device, screen);
        const bool wins_tie = !same || ((&screen == own) != pulled);
        if ((off < best) || ((off == best) && wins_tie))
        {
            same = &screen;
            best = off;
        }
    }

    if (same || device.pen)
    {
        return shown_on(same);
    }

    if (pulled)
    {
        return shown_on(monitors == 1 ? monitor : nullptr);
    }

    const bool untold = (device.w_mm <= 0) || (own && (own->w_mm <= 0));
    return shown_on(untold ? own : nullptr);
}
}
}
