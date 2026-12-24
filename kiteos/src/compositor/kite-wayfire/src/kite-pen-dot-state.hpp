// The rules and the picture behind kite-pen-dot ("make pen cursor become dot
// instead of mouse cursor ... everywhere", owner 2026-12-19), kept apart from
// Wayfire so that tests/pen-dot.cpp can check them without a compositor.
//
// While a pen is the input in use the pointer is a small dot (the pen's
// eraser end: a ring), in every app and on the desktop; the first mouse or
// touchpad event brings the normal cursor back. Fingers change nothing.
//
// - The dot is the real cursor's picture (wlr_cursor_set_buffer), so it moves
//   with the cursor the pen moves, on the hardware cursor plane where there
//   is one: nothing is composited and nothing is damaged for it.
// - Nothing may put another picture over it: while the pen is in use the
//   plug-in holds one of Wayfire's cursor-hiding references (hide_cursor).
//   Wayfire 0.9 then refuses every other picture (cursor.cpp: an app's
//   wl_pointer.set_cursor, the tablet protocol's set_cursor that GTK and
//   Brave send for a pen, core.set_cursor such as the tablet's "crosshair"
//   and the plug-ins' resize arrows). The hold is given back at the first
//   mouse or touchpad event; holds are counted, so Wayfire's own hiding for
//   touch is not disturbed.
// - When the pen leaves (proximity out) the dot goes and the cursor stays
//   hidden, as in Windows. Wayfire gives the pointer its focus back there,
//   so the surface under the resting cursor would get an enter (a hover
//   where the pen was) and ask for a cursor picture that is refused, and the
//   mouse would come back with a plain arrow over a text field. So a shield
//   is put up, as kite-touch does for a finger: an input-only node that is
//   what lies under the cursor, and only exactly there. The first mouse or
//   touchpad event takes it down and Wayfire looks again, so the app gets a
//   fresh enter and sets its own cursor (I-beam, hand), now shown. The pen
//   coming back takes it down too, without a look (Wayfire takes the
//   pointer's focus away for a pen in proximity). While a finger's
//   touch-down is dispatched it stands aside (kite-decor puts the cursor
//   under finger 0 then, and the touch must reach the app).
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace kite
{
namespace pen_dot
{
/** What is drawn: the pen's tip end or its eraser end. */
enum class tool_t
{
    pen,
    eraser,
};

/** What the plug-in does after an event. */
struct actions_t
{
    bool hide   = false; // take a hiding reference (wf hide_cursor)
    bool unhide = false; // give it back (after taking the dot off)
    bool show   = false; // the dot (for tool()) on the cursor; also re-applied
                         // when it is already there (cheap: wlroots compares)
    bool clear  = false; // the dot off the cursor, which stays hidden
    bool shield = false; // the scene must now match shield_up()
    bool look   = false; // ... and Wayfire must look again under the cursor
};

class state_t
{
  public:
    /** [kite-pen-dot] enabled. Off: back to the normal cursor at once. */
    actions_t set_enabled(bool on)
    {
        enabled = on;
        return on ? actions_t{} : back_to_pointer();
    }

    /** A pen's tip or eraser end: proximity in, motion, tip, a button. */
    actions_t pen_event(tool_t t)
    {
        actions_t a;
        if (!enabled)
        {
            return a;
        }

        a.hide = !holding;
        holding = true;
        near = true;
        kind = t;
        a.show = true;
        if (shield_raised)
        {
            // Down without a look: Wayfire takes the pointer's focus away for
            // a pen in proximity, and what the pen is over is found by the
            // tablet code, which must not meet the shield from now on.
            shield_raised = false;
            a.shield = true;
        }

        return a;
    }

    /** The pen left (proximity out), before Wayfire handles it. */
    actions_t pen_out()
    {
        actions_t a;
        if (!enabled || !holding)
        {
            return a;
        }

        a.clear = near;
        near = false;
        if (!shield_raised)
        {
            // Up before Wayfire gives the pointer its focus back.
            shield_raised = true;
            a.shield = true;
        }

        return a;
    }

    /** A mouse, a touchpad, or a tablet's puck (a "mouse" tool). */
    actions_t pointer_event()
    {
        return back_to_pointer();
    }

    /** A finger's touch-down is being dispatched / has been. */
    void touch_dispatch(bool on)
    {
        touch_down = on;
    }

    /** Gone (the plug-in unloads). */
    actions_t reset()
    {
        auto a = back_to_pointer();
        touch_down = false;
        return a;
    }

    bool holding_cursor() const
    {
        return holding;
    }

    bool dot_shown() const
    {
        return holding && near;
    }

    bool shield_up() const
    {
        return shield_raised;
    }

    /** Whether the shield takes the pointer (and the cursor position only). */
    bool shield_answers() const
    {
        return shield_raised && !touch_down;
    }

    tool_t tool() const
    {
        return kind;
    }

    bool is_enabled() const
    {
        return enabled;
    }

  private:
    actions_t back_to_pointer()
    {
        actions_t a;
        if (holding)
        {
            a.clear  = near;
            a.unhide = true;
        }

        if (shield_raised)
        {
            a.shield = a.look = true;
        }

        holding = near = shield_raised = false;
        return a;
    }

    bool enabled = true;
    bool holding = false;       // our hiding reference is taken
    bool near    = false;       // the pen is in proximity: the dot is shown
    bool shield_raised = false; // after the pen left, until another input
    bool touch_down    = false;
    tool_t kind = tool_t::pen;
};

// ------------------------------------------------------------ the picture --

/** The cursor buffer for a screen scale: SIZE x SIZE pixels, the pointer at
 *  CENTRE (pixel-corner coordinates, both axes), HOTSPOT in logical pixels
 *  as wlr_cursor_set_buffer wants it. */
struct geometry_t
{
    int size = 0;
    int hotspot = 0;
    double centre = 0;
};

/** wlroots 0.18 (wlr_cursor.c, output/cursor.c): a buffer of N pixels at
 *  buffer scale S is int(N / S) logical pixels, drawn as roundf(that * S)
 *  pixels on a screen of scale S; the hotspot lands on roundf(H * S). */
inline int drawn_size(int n, float scale)
{
    const int logical = (int)((float)n / scale);
    return (int)std::roundf((float)logical * scale);
}

inline int drawn_hotspot(int h, float scale)
{
    return (int)std::roundf((float)h * scale);
}

/** A buffer that a screen of SCALE shows pixel for pixel (never resampled,
 *  so the dot stays sharp at 125 %), with a pixel clear round a shape
 *  DIAMETER logical pixels across, centred on the hotspot. */
inline geometry_t geometry(double diameter, double scale)
{
    const float s = (float)std::clamp(scale, 0.5, 4.0);
    const double d = diameter * s;
    geometry_t g;
    const int first = (int)std::ceil(d) + 2;
    for (int n = first; n < first + 64; n++)
    {
        if (drawn_size(n, s) != n)
        {
            continue;
        }

        const int h = (int)std::lround(n / 2.0 / s);
        const double c = drawn_hotspot(h, s);
        if ((c - d / 2 < 1.0) || (c + d / 2 > n - 1.0))
        {
            continue;
        }

        g.size = n;
        g.hotspot = h;
        g.centre = c;
        return g;
    }

    // Not reached for the scales Wayfire allows; a resampled dot then.
    g.size = first;
    g.hotspot = (int)std::lround(first / 2.0 / s);
    g.centre = drawn_hotspot(g.hotspot, s);
    return g;
}

/** A band of the shape: from radius INNER to OUTER (logical pixels), one
 *  colour (straight alpha). */
struct band_t
{
    double inner, outer;
    double r, g, b, a;
};

// The pen: a dark dot 4 px across in a 1 px light ring (6 px in all), seen
// on white pages and dark windows alike.
inline const std::vector<band_t>& pen_bands()
{
    static const std::vector<band_t> bands = {
        {2.0, 3.0, 1.0, 1.0, 1.0, 0.9},       // light ring
        {0.0, 2.0, 0.12, 0.12, 0.13, 1.0},    // dark dot
    };
    return bands;
}

// The eraser end: a ring 10 px across, dark between two light edges, open
// in the middle (it shows what it will rub out).
inline const std::vector<band_t>& eraser_bands()
{
    static const std::vector<band_t> bands = {
        {4.0, 5.0, 1.0, 1.0, 1.0, 0.9},
        {2.75, 4.0, 0.12, 0.12, 0.13, 1.0},
        {1.75, 2.75, 1.0, 1.0, 1.0, 0.9},
    };
    return bands;
}

inline double diameter(tool_t t)
{
    return 2 * (t == tool_t::eraser ? eraser_bands() : pen_bands()).front().outer;
}

/** The pixels, premultiplied ARGB8888 (DRM_FORMAT_ARGB8888 on a
 *  little-endian computer), row by row, SIZE x SIZE; each pixel is the mean
 *  of 8 x 8 samples, so the edges are smooth. */
inline std::vector<uint32_t> paint(const geometry_t& g, double scale, tool_t t)
{
    const auto& bands = (t == tool_t::eraser) ? eraser_bands() : pen_bands();
    const int samples = 8;
    std::vector<uint32_t> px((size_t)g.size * g.size, 0);
    for (int y = 0; y < g.size; y++)
    {
        for (int x = 0; x < g.size; x++)
        {
            double a = 0, r = 0, gr = 0, b = 0;
            for (int j = 0; j < samples; j++)
            {
                for (int i = 0; i < samples; i++)
                {
                    const double dx = x + (i + 0.5) / samples - g.centre;
                    const double dy = y + (j + 0.5) / samples - g.centre;
                    const double radius = std::sqrt(dx * dx + dy * dy) / scale;
                    for (const auto& band : bands)
                    {
                        if ((radius >= band.inner) && (radius < band.outer))
                        {
                            a  += band.a;
                            r  += band.r * band.a;
                            gr += band.g * band.a;
                            b  += band.b * band.a;
                            break;
                        }
                    }
                }
            }

            const double n = samples * samples;
            auto byte = [n] (double v) { return (uint32_t)std::lround(std::clamp(v / n, 0.0, 1.0) * 255); };
            px[(size_t)y * g.size + x] = (byte(a) << 24) | (byte(r) << 16) | (byte(gr) << 8) | byte(b);
        }
    }

    return px;
}
}
}
