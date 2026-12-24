// Places and repainting in kite-mobile-motion (kite-motion-layout.hpp), and
// the count of late frames (kite-motion-trace.hpp).
#include "kite-motion-layout.hpp"
#include "kite-motion-trace.hpp"

#include <cstdio>

using namespace kite::motion;

static int failed = 0;
#define CHECK(what) do { if (!(what)) { failed++; std::printf("FAIL line %d: %s\n", __LINE__, #what); } } while (0)

static bool near(double a, double b, double by = 1e-9)
{
    return std::abs(a - b) <= by;
}

static item_t item(uint64_t key, rect_t r, item_t::kind_t kind = item_t::FILL)
{
    item_t i;
    i.kind = kind;
    i.key  = key;
    i.dst  = i.clip = r;
    return i;
}

int main()
{
    const screen_t s{360, 740};

    // The card's lower edge is under the finger, wherever it is; its upper
    // edge stays on the screen.
    CHECK(card_under_finger(0, 0, s).at == s.whole());
    CHECK(card_under_finger(0, 0, s).radius == 0);
    double last = 2;
    for (double lift = 0; lift <= 700; lift += 5)
    {
        const auto c = card_under_finger(lift, lift / 4, s);
        CHECK(near(c.at.bottom(), 740 - lift));
        CHECK(near(c.at.cx(), 180 + lift / 4));
        CHECK(near(c.at.h / c.at.w, 740.0 / 360));
        CHECK(c.at.w / 360 <= last);
        CHECK((lift > 500) || (c.at.y >= 0));
        last = c.at.w / 360;
    }

    CHECK(card_under_finger(-20, 0, s).at.w == 360);
    CHECK(near(card_beside(card_under_finger(0, 0, s), -1).at.right(), -tuning::CARD_GAP));
    CHECK(near(card_beside(card_under_finger(0, 0, s), 1).at.x, card_step(s)));

    // The whole screen into a card.
    CHECK(into(s.whole(), s.whole(), s) == s.whole());
    const auto half = into({0, 370, 360, 370}, {90, 185, 180, 370}, s);
    CHECK(near(half.x, 90) && near(half.y, 370) && near(half.w, 180) && near(half.h, 185));

    // Task view: inside the screen, nothing on anything else, on every size.
    for (screen_t t : {screen_t{360, 740}, {360, 640}, {430, 932}, {740, 360}})
    {
        for (int n = 0; n <= 9; n++)
        {
            const auto l = tasks_layout(n, t);
            CHECK((int)l.cards.size() == n);
            for (int i = 0; i < n; i++)
            {
                const auto& c = l.cards[i];
                CHECK((c.x >= 8) && (c.right() <= t.w - 8) && (c.y >= l.TOP + l.HEADER - 1e-9) && (c.w > 60) && (c.h > 60));
                for (int j = 0; j < i; j++)
                {
                    CHECK(!c.meets(l.cards[j]));
                }
            }
        }

        CHECK((t.w > t.h) || (tasks_layout(4, t).full == 0)); // four apps without scrolling
        const auto two = tasks_layout(2, t).cards;
        CHECK((two[1].x < two[0].x) && (two[1].y == two[0].y)); // the one before at the left
        CHECK(near(t.w - two[0].right(), t.w > t.h ? t.w - two[0].right() : 16) && near(two[0].w, two[1].w));
        CHECK(near(two[0].x - two[1].right(), 12));
        CHECK(near(tasks_layout(1, t).cards[0].cx(), t.w / 2)); // alone in the middle
        CHECK(tasks_layout(9, t).full > 0);
    }

    // The preview of Back: 90 % at most, 10 at most, 8 from the edge.
    for (bool left : {true, false})
    {
        CHECK(back_preview(0, left, s).at == s.whole());
        const auto e = back_preview(300, left, s).at;
        CHECK(near(e.w, 324) && near(left ? 360 - e.right() : e.x, 8) && near(e.cy(), 370));
        CHECK(back_preview(1000, left, s).at == e);
        const double first = 360 - back_preview(10, left, s).at.w, second = 360 - back_preview(20, left, s).at.w;
        CHECK((first > 2) && (second > first) && (second < 2 * first)); // from the first pixel, slowing down
    }

    // A spring on each side of a card: leaves with the finger's speed, ends exactly.
    card_spring_t c;
    const auto a = card_under_finger(200, 0, s).at, b = card_under_finger(201, 0, s).at;
    c.set(a);
    c.push(a, b, 0.001); // 1000 a second upwards
    c.to({100, 300, 60, 60}, tuning::MOVE, 0);
    c.step(0.001);
    CHECK(near(c.at().bottom(), 740 - 201, 0.2));
    for (int i = 0; i < 60; i++)
    {
        c.step(1 / 60.0);
    }

    CHECK(c.resting() && (c.at() == rect_t{100, 300, 60, 60}) && (c.alpha.value == 0));

    // Repainting: nothing when nothing changed, both places when a thing
    // moved, a corner of a picture when only that is new.
    std::vector<item_t> one{item(1, s.whole()), item(2, {10, 10, 100, 100}, item_t::PICTURE)};
    auto two = one;
    CHECK(repaint(one, two, s).empty());
    two[1].dst = two[1].clip = {20, 10, 100, 100};
    CHECK(repaint(one, two, s).size() == 2);
    two = one;
    two[1].version = 5;
    two[1].changed = {{12, 12, 4, 4}, {500, 0, 4, 4}};
    CHECK((repaint(one, two, s).size() == 1) && (repaint(one, two, s)[0] == rect_t{12, 12, 4, 4}));
    two.pop_back();
    CHECK((repaint(one, two, s).size() == 1) && (repaint(one, two, s)[0] == s.whole()));
    two = {one[1], one[0]};
    CHECK(repaint(one, two, s)[0] == s.whole());

    // What covers what lies below.
    auto p = one[1];
    CHECK(p.solid().empty()); // may have holes
    p.opaque = true;
    p.top    = 20;
    CHECK(p.solid() == rect_t({10, 30, 100, 80}));
    p.alpha = 0.99f;
    CHECK(p.solid().empty());
    auto shadow = item(3, {50, 50, 10, 10}, item_t::SHADOW);
    shadow.top = 12;
    CHECK((shadow.reach() == rect_t{38, 38, 34, 34}) && shadow.solid().empty());

    // Late frames.
    trace_t t;
    t.shown(5, 16.667); // nothing runs
    t.begin("home", 0);
    double at = 100;
    for (int i = 0; i < 10; i++)
    {
        t.shown(at, 1000 / 60.0);
        at += (i == 4) ? 3 * 1000 / 60.0 : 1000 / 60.0 + ((i % 2) ? 2 : -2);
    }

    t.painted(4);
    t.painted(6);
    t.end();
    CHECK((t.runs.size() == 1) && (t.runs[0].frames == 10) && (t.runs[0].late == 2) && (t.total_late == 2));
    CHECK((t.runs[0].paint_ms == 10) && (t.runs[0].worst_paint_ms == 6) && near(t.runs[0].worst_ms, 50, 0.01));
    for (int i = 0; i < 200; i++)
    {
        t.begin("x", i);
    }

    CHECK(t.runs.size() == trace_t::KEEP);

    std::printf("motion-layout: %s\n", failed ? "FAILED" : "ok");
    return failed ? 1 : 0;
}
