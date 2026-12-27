// The fingers of kite-mobile-motion (kite-motion-gesture.hpp).
#include "kite-motion-gesture.hpp"

#include <cstdio>

using namespace kite::motion;

static int failed = 0;
#define CHECK(what) do { if (!(what)) { failed++; std::printf("FAIL line %d: %s\n", __LINE__, #what); } } while (0)

static const double W = 360, H = 740;

// A finger that goes from A to B in MS, a report every 8 ms. The last verdict
// that was not WATCHING, or WATCHING.
static finger_t::verdict_t drag(finger_t& f, point_t a, point_t b, int ms, edges_t e = {}, int rest = 0)
{
    if (!f.down(3, 1000, a, W, H, e))
    {
        return finger_t::NOT_MINE;
    }

    auto last = finger_t::WATCHING;
    const uint32_t from = 1000 + rest;
    for (int t = 8; t <= ms; t += 8)
    {
        const double p = double(t) / ms;
        const auto v   = f.motion(3, from + t, {a.x + (b.x - a.x) * p, a.y + (b.y - a.y) * p});
        if ((v != finger_t::WATCHING) && (last != finger_t::CLAIMED))
        {
            last = v;
        }
    }

    return last;
}

static edge_t edge_of(point_t a, point_t b, edges_t e = {}, int rest = 0)
{
    finger_t f;
    drag(f, a, b, 200, e, rest);
    return f.claimed() ? f.edge() : edge_t::NONE;
}

int main()
{
    // Each edge.
    CHECK(edge_of({180, 735}, {180, 500}) == edge_t::BOTTOM);
    CHECK(edge_of({180, 735}, {60, 733}) == edge_t::BOTTOM); // along the bottom
    CHECK(edge_of({4, 300}, {90, 310}) == edge_t::LEFT);
    CHECK(edge_of({356, 300}, {250, 290}) == edge_t::RIGHT);
    CHECK(edge_of({80, 5}, {90, 200}) == edge_t::TOP);

    // Not an edge, or not in its direction: the app's.
    CHECK(edge_of({180, 400}, {180, 100}) == edge_t::NONE);
    CHECK(edge_of({4, 300}, {8, 500}) == edge_t::NONE);   // a list scrolled at its edge
    CHECK(edge_of({4, 300}, {60, 420}) == edge_t::NONE);  // more down than in
    CHECK(edge_of({80, 5}, {200, 12}) == edge_t::NONE);
    CHECK(edge_of({17, 300}, {120, 300}) == edge_t::NONE); // just past the strip
    CHECK(edge_of({180, 715}, {180, 500}) == edge_t::NONE);

    // A tap in any strip is never claimed.
    for (point_t p : {point_t{180, 735}, {4, 300}, {356, 300}, {100, 5}, {2, 738}, {2, 2}})
    {
        finger_t f;
        CHECK(f.down(0, 10, p, W, H, {}));
        CHECK(f.motion(0, 20, {p.x + 1, p.y - 1}) == finger_t::WATCHING);
        CHECK(f.motion(0, 30, {p.x - 1, p.y + 1}) == finger_t::WATCHING);
        CHECK(!f.up(0));
        CHECK(!f.claimed());
    }

    // The corners: the gesture bar has the bottom ones, at the top the
    // direction decides.
    CHECK(edge_of({4, 738}, {120, 730}) == edge_t::BOTTOM);
    CHECK(edge_of({4, 10}, {120, 14}) == edge_t::LEFT);
    CHECK(edge_of({4, 10}, {8, 200}) == edge_t::TOP);

    // Edges that mean nothing now.
    CHECK(edge_of({4, 300}, {90, 300}, {true, false, true}) == edge_t::NONE);
    CHECK(edge_of({80, 5}, {90, 200}, {true, true, false}) == edge_t::NONE);
    CHECK(edge_of({180, 735}, {180, 500}, {false, true, true}) == edge_t::NONE);

    // A finger that rested in the side strip first is a long press or a
    // selection of the app's.
    CHECK(edge_of({4, 300}, {90, 300}, {}, 600) == edge_t::NONE);
    CHECK(edge_of({180, 735}, {180, 500}, {}, 600) == edge_t::BOTTOM);

    // 1:1 from the first pixel: what recognising took is not lost.
    {
        finger_t f;
        f.down(1, 0, {180, 736}, W, H, {});
        CHECK(f.motion(1, 8, {180, 734}) == finger_t::WATCHING);
        CHECK(f.motion(1, 16, {181, 732}) == finger_t::CLAIMED);
        CHECK((f.moved().y == -4) && (f.moved().x == 1));
        CHECK(f.motion(1, 24, {181, 700}) == finger_t::MOVING);
        CHECK(f.moved().y == -36);
        CHECK(f.motion(2, 24, {100, 100}) == finger_t::NOT_MINE); // another finger
        CHECK(!f.down(2, 25, {5, 5}, W, H, {}));                  // is not listened to
        CHECK(f.up(1) && !f.claimed() && (f.edge() == edge_t::BOTTOM));
    }

    // Speed: a steady drag, uneven reports, a finger that stopped.
    {
        finger_t f;
        drag(f, {180, 735}, {180, 435}, 200); // 300 in 0.2 s
        const auto v = f.velocity(1200);
        CHECK((std::abs(v.y + 1500) < 1) && (std::abs(v.x) < 1));
        CHECK((f.velocity(1300).y == 0)); // no news: at rest
        speed_t s;
        for (uint32_t t : {0u, 3u, 16u, 19u, 33u, 48u, 50u})
        {
            s.add(t, {double(t), 0});
        }

        CHECK(std::abs(s.get(50).x - 1000) < 1);
        speed_t one;
        one.add(5, {1, 1});
        CHECK(one.get(5).x == 0);
        one.add(5, {9, 1});
        CHECK(one.get(5).x == 0); // the same moment twice is no speed
        speed_t wrap; // the clock runs over
        wrap.add(0xfffffff0u, {0, 0});
        wrap.add(0x00000000u, {16, 0});
        wrap.add(0x00000010u, {32, 0});
        CHECK(std::abs(wrap.get(0x10).x - 1000) < 1);
    }

    // Let go from the bottom edge.
    auto end = [] (double lift, double shift, double up, double right, bool armed = false, bool b = true, bool a = true)
    {
        return bottom_end(lift, shift, up, right, W, H, armed, b, a);
    };
    CHECK(end(160, 0, 0, 0) == bottom_end_t::HOME);
    CHECK(end(60, 0, 1200, 0) == bottom_end_t::HOME);        // a flick
    CHECK(end(100, 0, 0, 0) == bottom_end_t::BACK_TO_APP);
    CHECK(end(200, 0, -900, 0) == bottom_end_t::BACK_TO_APP); // thrown back down
    CHECK(end(10, 200, 0, 0) == bottom_end_t::BEFORE);
    CHECK(end(10, -200, 0, 0) == bottom_end_t::AFTER);
    CHECK(end(10, 90, 0, 900) == bottom_end_t::BEFORE);
    CHECK(end(10, 200, 0, 0, false, false) == bottom_end_t::BACK_TO_APP); // there is none
    CHECK(end(10, 200, 0, -1200) == bottom_end_t::BACK_TO_APP);
    CHECK(end(250, 0, 0, 0, true) == bottom_end_t::TASKS);
    CHECK(end(250, 0, 2000, 0, true) == bottom_end_t::HOME);
    CHECK(end(90, 0, 0, 0, true) == bottom_end_t::BACK_TO_APP);
    CHECK(tasks_arm(200, 0, {0, -100}, W, H) && !tasks_arm(200, 0, {0, -400}, W, H) &&
        !tasks_arm(150, 0, {0, 0}, W, H));

    // Which app beside the one in front goes on: at its first word, but not on the way Home.
    CHECK((heads_aside(6, 0) == -1) && (heads_aside(-7, 3) == 1) && (heads_aside(5, 0) == 0));
    CHECK((heads_aside(9, 200) == 0) && (heads_aside(7, 5) == 0) && (heads_aside(-13, 12) == 1));

    // Sheets, shades, Start.
    CHECK(sheet_opens(160, 0, H, false) && !sheet_opens(140, 0, H, false));
    CHECK(sheet_opens(90, 1200, H, false));
    CHECK(!sheet_opens(300, -1200, H, false));
    CHECK(sheet_opens(56, 840, H, false)); // a short throw
    CHECK(sheet_opens(H - 100, 0, H, true) && !sheet_opens(H - 160, 0, H, true) && !sheet_opens(H - 60, -1500, H, true));

    // Back.
    CHECK(back_goes(30, 0) && !back_goes(15, 0) && back_goes(15, 200) && !back_goes(40, -200));
    CHECK((rubber(0, 40) == 0) && (rubber(1000, 40) < 40) && (rubber(-1000, 40) > -40) && (rubber(10, 40) > 2));

    std::printf("motion-gesture: %s\n", failed ? "FAILED" : "ok");
    return failed ? 1 : 0;
}
