// The arithmetic of kite-screens: where a window goes on another screen. No
// Wayfire in here (tests/screens-rules.cpp).
#pragma once

#include <algorithm>
#include <cmath>
#include <string>
#include <vector>

namespace kite
{
namespace screens
{
struct rect_t
{
    int x = 0, y = 0, width = 0, height = 0;
    bool operator ==(const rect_t& o) const
    {
        return (x == o.x) && (y == o.y) && (width == o.width) && (height == o.height);
    }
};

/** A window's desktop and its place there. A window's X counts from the
 *  desktop in front (CURRENT), each desktop WIDTH further right; it is on the
 *  one under its middle. */
struct spot_t
{
    int desktop = 0;
    rect_t at;
};

inline spot_t spot_of(rect_t g, int current, int width)
{
    width = std::max(1, width);
    const int away = (int)std::floor((g.x + g.width / 2.0) / width);
    g.x -= away * width;
    return {current + away, g};
}

/** The X that puts a window at SPOT, on a screen whose desktop in front is
 *  CURRENT and that has COUNT desktops. */
inline int x_of(const spot_t& spot, int current, int count, int width)
{
    return spot.at.x + (std::clamp(spot.desktop, 0, std::max(1, count) - 1) - current) * width;
}

/** One side of fit(): as far along the free room as before; a window larger
 *  than the room gets the room, if its app can be that small. */
inline void fit_side(int& at, int& size, int from, int from_room, int to, int to_room, int smallest)
{
    const double free = from_room - size;
    const double part = free > 0 ? std::clamp((at - from) / free, 0.0, 1.0) : 0.0;
    size = std::max(std::min(size, to_room), std::min(size, smallest));
    at   = to + (int)std::lround(part * std::max(0, to_room - size));
}

/** The window G of a screen with the work area FROM, inside the work area TO
 *  of another one: against the same edges, in the middle if it was there. */
inline rect_t fit(rect_t g, const rect_t& from, const rect_t& to, int smallest_width = 1, int smallest_height = 1)
{
    fit_side(g.x, g.width, from.x, from.width, to.x, to.width, smallest_width);
    fit_side(g.y, g.height, from.y, from.height, to.y, to.height, smallest_height);
    return g;
}

/** Which screen it is, whatever it is plugged into (as kitesettings/randr.py,
 *  screen_id); the connector's name for one that does not say. */
inline std::string identity(const char *make, const char *model, const char *serial, const std::string& name)
{
    std::string id;
    bool known = false;
    for (const char *part : {make, model, serial})
    {
        std::string text = part ? part : "";
        text  = (text == "Unknown") || (text == "unknown") ? "" : text;
        known = known || !text.empty();
        id   += text + "|";
    }

    return known ? id : name;
}
}
}
