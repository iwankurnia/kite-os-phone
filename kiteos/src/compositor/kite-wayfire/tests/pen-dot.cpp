// kite-pen-dot: the rules and the picture (meson test pen-dot).
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <vector>

#include "../src/kite-pen-dot-state.hpp"

using namespace kite::pen_dot;

static int failed = 0;
static void check(const char *what, bool ok)
{
    if (!ok)
    {
        std::printf("FAIL %s\n", what);
        ++failed;
    }
}

// Wayfire's hiding references, as the plug-in moves them.
struct cursor_t
{
    int holds = 0;
    bool dot = false;
    bool shield_in_scene = false;
    int looks = 0;

    void apply(const actions_t& a, const state_t& s, bool scene_now = true)
    {
        holds += a.hide ? 1 : 0;
        if (a.show)
        {
            dot = true;
        }

        if (a.clear)
        {
            dot = false;
        }

        if (a.unhide)
        {
            dot = false; // taken off before the reference goes
            holds -= 1;
        }

        if (a.shield && scene_now)
        {
            shield_in_scene = s.shield_up();
            looks += a.look ? 1 : 0;
        }
    }
};

static void rules()
{
    state_t s;
    cursor_t c;

    c.apply(s.pointer_event(), s);
    check("a mouse alone changes nothing", c.holds == 0 && !c.dot && !s.shield_up());

    c.apply(s.pen_event(tool_t::pen), s);
    check("the pen hides the cursor once and shows the dot", c.holds == 1 && c.dot && s.dot_shown());
    for (int i = 0; i < 50; i++)
    {
        c.apply(s.pen_event(tool_t::pen), s);
    }

    check("moving the pen takes no more references", c.holds == 1 && c.dot);

    c.apply(s.pen_event(tool_t::eraser), s);
    check("the eraser end shows its ring", s.tool() == tool_t::eraser && c.dot && c.holds == 1);

    auto a = s.pointer_event();
    c.apply(a, s);
    check("the mouse brings the cursor back", c.holds == 0 && !c.dot && !s.holding_cursor());
    check("with nothing to look at again", !a.look);

    // The pen leaves: no dot, cursor still hidden, the shield up at once.
    c.apply(s.pen_event(tool_t::pen), s);
    a = s.pen_out();
    c.apply(a, s);
    check("the pen leaves: the dot goes", !c.dot && !s.dot_shown());
    check("the cursor stays hidden", c.holds == 1);
    check("the shield is up before Wayfire gives the pointer its focus", c.shield_in_scene && s.shield_answers());
    a = s.pen_out();
    check("a second proximity out does nothing", !a.hide && !a.unhide && !a.shield && !a.clear);

    // A finger meanwhile: the shield stands aside while the touch-down is dispatched.
    s.touch_dispatch(true);
    check("a finger never lands on the shield", s.shield_up() && !s.shield_answers());
    s.touch_dispatch(false);
    check("after the touch-down it holds the pointer again", s.shield_answers());

    // The mouse after the pen left: back, the shield down with a look (the app's own cursor).
    a = s.pointer_event();
    c.apply(a, s);
    check("the mouse after the pen left: the cursor is back", c.holds == 0 && !c.dot);
    check("the shield comes down with a look", !c.shield_in_scene && a.look && c.looks == 1);

    // The pen comes back after leaving: the shield stops answering at once, leaves the scene later, no look.
    c.apply(s.pen_event(tool_t::pen), s);
    c.apply(s.pen_out(), s);
    a = s.pen_event(tool_t::pen);
    check("the pen back: the shield stops answering before Wayfire looks for the pen's surface", !s.shield_answers());
    check("and comes down without a look", a.shield && !a.look && !a.hide);
    c.apply(a, s, false);
    check("still one reference", c.holds == 1 && c.dot);
    c.apply(s.pointer_event(), s);
    check("balanced", c.holds == 0);

    // Off: nothing happens for the pen; turned off while in use: everything back.
    c.apply(s.pen_event(tool_t::pen), s);
    c.apply(s.pen_out(), s);
    a = s.set_enabled(false);
    c.apply(a, s);
    check("turned off: the cursor back, the shield down", c.holds == 0 && !c.dot && !c.shield_in_scene && a.look);
    c.apply(s.pen_event(tool_t::pen), s);
    c.apply(s.pen_out(), s);
    check("off: the pen changes nothing", c.holds == 0 && !c.dot && !s.shield_up());
    c.apply(s.set_enabled(true), s);
    c.apply(s.pen_event(tool_t::pen), s);
    check("on again", c.holds == 1 && c.dot);
    c.apply(s.reset(), s);
    check("unloaded: nothing left", c.holds == 0 && !c.dot && !s.shield_up());

    // A mouse while the pen still hovers, then the pen leaves: no shield (the cursor shows).
    c.apply(s.pen_event(tool_t::pen), s);
    c.apply(s.pointer_event(), s);
    a = s.pen_out();
    c.apply(a, s);
    check("the pen leaving after the mouse took over changes nothing", c.holds == 0 && !s.shield_up() && !a.clear);
}

static void random_sequences()
{
    // Whatever comes in whatever order: never more than one reference, never a
    // negative count, the dot only while holding, and a reset leaves nothing.
    uint32_t seed = 12345;
    auto next = [&seed] () { seed = seed * 1103515245u + 12345u; return (seed >> 16) % 7; };
    for (int round = 0; round < 200; round++)
    {
        state_t s;
        cursor_t c;
        for (int i = 0; i < 300; i++)
        {
            switch (next())
            {
              case 0: c.apply(s.pen_event(tool_t::pen), s, false); c.shield_in_scene = s.shield_up(); break;
              case 1: c.apply(s.pen_event(tool_t::eraser), s, false); c.shield_in_scene = s.shield_up(); break;
              case 2: c.apply(s.pen_out(), s); break;
              case 3: c.apply(s.pointer_event(), s); break;
              case 4: s.touch_dispatch(true); break;
              case 5: s.touch_dispatch(false); break;
              case 6: c.apply(s.set_enabled(!s.is_enabled() ? true : (next() != 0)), s); break;
            }

            if ((c.holds < 0) || (c.holds > 1) || (c.holds == 1) != s.holding_cursor() ||
                (c.dot && !s.holding_cursor()) || (c.shield_in_scene != s.shield_up()))
            {
                check("random sequence keeps the references balanced", false);
                return;
            }
        }

        c.apply(s.reset(), s);
        check("random sequence: reset leaves nothing", c.holds == 0 && !c.dot && !c.shield_in_scene);
    }
}

static uint32_t alpha(uint32_t p)
{
    return p >> 24;
}

static void picture()
{
    const double scales[] = {0.5, 1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0, 4.0};
    for (auto t : {tool_t::pen, tool_t::eraser})
    {
        for (double scale : scales)
        {
            const auto g = geometry(diameter(t), scale);
            const double d = diameter(t) * scale;
            check("shown pixel for pixel (never resampled)", drawn_size(g.size, (float)scale) == g.size);
            check("the pointer is the centre", std::fabs(drawn_hotspot(g.hotspot, (float)scale) - g.centre) < 1e-9);
            check("a clear pixel round the shape", (g.centre - d / 2 >= 1.0) && (g.centre + d / 2 <= g.size - 1.0));
            check("not much bigger than the shape", g.size <= (int)std::ceil(d) + 12);

            const auto px = paint(g, scale, t);
            check("one pixel per place", px.size() == (size_t)g.size * g.size);
            bool edge_clear = true;
            for (int i = 0; i < g.size; i++)
            {
                edge_clear &= !alpha(px[i]) && !alpha(px[(size_t)(g.size - 1) * g.size + i]) &&
                              !alpha(px[(size_t)i * g.size]) && !alpha(px[(size_t)i * g.size + g.size - 1]);
            }

            check("the border of the picture is clear", edge_clear);

            bool premultiplied = true, symmetric = true;
            for (int y = 0; y < g.size; y++)
            {
                for (int x = 0; x < g.size; x++)
                {
                    const uint32_t p = px[(size_t)y * g.size + x];
                    premultiplied &= ((p >> 16) & 0xff) <= alpha(p) && ((p >> 8) & 0xff) <= alpha(p) &&
                                     (p & 0xff) <= alpha(p);
                    symmetric &= p == px[(size_t)x * g.size + y];
                }
            }

            check("premultiplied", premultiplied);
            check("round (the same across both diagonals)", symmetric);

            // Across the middle row: how wide it is, what is in the middle.
            const int row = (int)std::floor(g.centre);
            int first = -1, last = -1;
            for (int x = 0; x < g.size; x++)
            {
                if (alpha(px[(size_t)row * g.size + x]) >= 128)
                {
                    first = (first < 0) ? x : first;
                    last = x;
                }
            }

            const int wide = (first < 0) ? 0 : last - first + 1;

            check("as wide as asked (within a pixel)", std::fabs(wide - d) <= 1.5);
            const uint32_t mid = px[(size_t)row * g.size + row];
            if (scale < 1.0)
            {
                continue; // too small to be solid or open in one pixel
            }

            if (t == tool_t::pen)
            {
                check("the pen: dark and solid in the middle", alpha(mid) == 255 && ((mid >> 16) & 0xff) < 64);
            } else
            {
                check("the eraser: open in the middle", alpha(mid) == 0);
            }
        }
    }

    // 125 %, the owner's screen: a dot 8 pixels across in a 10 x 10 buffer.
    const auto g = geometry(diameter(tool_t::pen), 1.25);
    check("125 %: 10 pixels, hotspot 4 (5 on the screen)", g.size == 10 && g.hotspot == 4 && g.centre == 5);
    check("the pen is 6 px, the eraser 10", diameter(tool_t::pen) == 6 && diameter(tool_t::eraser) == 10);
}

int main()
{
    rules();
    random_sequences();
    picture();
    if (!failed)
    {
        std::printf("pen-dot: all checks passed\n");
    }

    return failed ? 1 : 0;
}
