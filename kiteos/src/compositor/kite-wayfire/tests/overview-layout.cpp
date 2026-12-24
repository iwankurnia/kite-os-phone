// Checks where kite-overview puts things (src/kite-overview-layout.hpp),
// without a compositor: `meson test`, or by hand
//   c++ -std=c++17 -I src tests/overview-layout.cpp && ./a.out
#include "kite-overview-layout.hpp"

#include <cstdio>
#include <cstdlib>

using namespace kite::overview;

static int failures = 0;
#define CHECK(what) \
    do { \
        if (!(what)) \
        { \
            std::printf("%s:%d: %s\n", __FILE__, __LINE__, #what); \
            failures++; \
        } \
    } while (0)

static bool near(double a, double b, double d = 0.01)
{
    return std::fabs(a - b) <= d;
}

static bool near(const rect_t& a, const rect_t& b, double d = 0.01)
{
    return near(a.x, b.x, d) && near(a.y, b.y, d) && near(a.w, b.w, d) && near(a.h, b.h, d);
}

static bool inside(const rect_t& r, const rect_t& o, double d = 0.5)
{
    return (r.x >= o.x - d) && (r.y >= o.y - d) && (r.right() <= o.right() + d) && (r.bottom() <= o.bottom() + d);
}

struct computer_t
{
    const char *name;
    double w, h, bar;
};

// The owner's laptop at 125 %, the Chromebook, a large screen, a tall one.
static const computer_t computers[] = {
    {"1536x864", 1536, 864, 40}, {"1366x768", 1366, 768, 48}, {"1093x614", 1093, 614, 40}, {"960x540", 960, 540, 40},
    {"2560x1440", 2560, 1440, 48}, {"3440x1440", 3440, 1440, 48}, {"768x1366", 768, 1366, 48},
};

static frame_in_t input(const computer_t& c, int thumbs)
{
    frame_in_t in;
    in.output = {0, 0, c.w, c.h};
    in.work   = {0, 0, c.w, c.h - c.bar};
    in.thumbs = thumbs;
    return in;
}

static void frames()
{
    for (auto& c : computers)
    {
        for (int thumbs : {0, 2, 3, 9})
        {
            const auto in = input(c, thumbs);
            const auto f  = frame(in);
            // The card has the work area's shape and is in the middle.
            CHECK(near(f.card.w / f.card.h, in.work.w / in.work.h, 0.02));
            CHECK(near(f.card.cx(), c.w / 2));
            // Under the search field, over the taskbar.
            CHECK(f.card.y >= SEARCH_TOP + SEARCH_H + 4);
            CHECK(f.card.bottom() <= in.work.bottom() - 8);
            CHECK(f.card.h <= CARD_MAX * in.work.h + 0.01);
            CHECK(f.card.h >= 0.55 * in.work.h * std::min(1.0, 0.92 * c.w / (CARD_MAX * c.w)) || c.h > c.w);
            // A neighbour shows at the side.
            const auto next = card_at(in.output, f, 1, 1);
            CHECK(next.x < c.w - 20);
            CHECK(next.x >= f.card.right() + GAP_MIN - 0.01);
            CHECK(near(next.w, f.card.w * INACTIVE));
            CHECK(near(next.cy(), f.card.cy()));
            if (thumbs)
            {
                CHECK(inside(f.strip, {0, SEARCH_TOP + SEARCH_H, c.w, f.card.y - SEARCH_TOP - SEARCH_H}));
                const auto t = kite::overview::thumbs(f, std::vector<double>(thumbs, 1.0));
                CHECK(near(t.front().x - 0, c.w - t.back().right())); // centred
                CHECK(t.back().right() - t.front().x <= THUMB_FILL * c.w + thumbs);
                CHECK(near(t[1].x - t[0].right(), THUMB_GAP));
                for (auto& one : t)
                {
                    // The name is under it, in the row; the X on its corner, clear of the search field.
                    CHECK(thumb_name(one).y >= one.bottom() && thumb_name(one).bottom() <= f.strip.bottom() + 6);
                    CHECK(thumb_name(one).bottom() < f.card.y);
                    CHECK(thumb_close(one).meets(one) && (thumb_close(one).y > SEARCH_TOP + SEARCH_H));
                }
            }
        }

        // The thumbnails and their names leave the card most of its size.
        if (c.w > c.h)
        {
            const auto a = frame(input(c, 0)), b = frame(input(c, 3));
            CHECK(b.card.w >= 0.80 * a.card.w);
        }
    }

    // A taskbar that hides keeps its room while it is up.
    auto in = input(computers[0], 0);
    in.work.h = 864;
    in.lift   = 40;
    CHECK(frame(in).card.bottom() <= 864 - 40 - 8);
    // Another screen has no search field: its card is in the middle.
    in = input(computers[0], 0);
    in.search = false;
    CHECK(near(frame(in).card.cy(), in.work.cy(), 1));
}

static void opening()
{
    const auto in = input(computers[0], 3);
    const auto f  = frame(in);
    // Shut: the card is the whole screen and no neighbour can be seen.
    CHECK(near(card_at(in.output, f, 0, 0), in.output));
    CHECK(card_at(in.output, f, 1, 0).x >= in.output.right());
    CHECK(card_at(in.output, f, -1, 0).right() <= 0);
    CHECK(near(card_at(in.output, f, 0, 1), f.card));
    // The neighbours only ever come in.
    double last = 1e9;
    for (double p = 0; p <= 1; p += 0.05)
    {
        const double x = card_at(in.output, f, 1, p).x;
        CHECK(x < last);
        CHECK(x > card_at(in.output, f, 0, p).right());
        last = x;
    }

    // A place on the card is the same place on its neighbour, and back.
    const rect_t r{400, 300, 200, 100};
    const auto there = on_card(r, in.output, f, -1.3, 0.7);
    CHECK(near(off_card(there, in.output, f, -1.3, 0.7), r));
    CHECK(near(on_card(r, in.output, f, 0, 0.4), r));
}

static std::vector<rect_t> some_windows(int n, const rect_t& work, unsigned seed)
{
    std::srand(seed);
    std::vector<rect_t> out;
    for (int i = 0; i < n; i++)
    {
        const double w = 340 + std::rand() % (int)(work.w - 340), h = 240 + std::rand() % (int)(work.h - 240);
        out.push_back({(double)(std::rand() % (int)(work.w - w + 1)), (double)(std::rand() % (int)(work.h - h + 1)), w, h});
    }

    return out;
}

static void windows()
{
    for (auto& c : computers)
    {
        if (c.w < c.h || c.w < 1000)
        {
            continue;
        }

        const auto in = input(c, 0);
        const auto f  = frame(in);
        for (int n : {1, 2, 3, 5, 8, 12, 25, 40})
        {
            for (unsigned seed = 1; seed <= 20; seed++)
            {
                const auto real = some_windows(n, in.work, seed * 100 + n);
                const auto s    = spread(real, in.work, f.card);
                CHECK((int)s.slots.size() == n);
                for (int i = 0; i < n; i++)
                {
                    const auto& r = s.slots[i];
                    CHECK(inside(r, f.card));                          // on the card
                    CHECK(near(r.w / r.h, real[i].w / real[i].h, 0.05)); // its own shape
                    CHECK(r.w <= WINDOW_MAX * real[i].w + 0.01);       // never enlarged
                    for (int j = 0; j < i; j++)
                    {
                        CHECK(!r.grown(-0.5).meets(s.slots[j].grown(-0.5))); // none covers another
                    }
                }

                CHECK((s.icon >= 16) && (s.icon <= 64));
                if (n <= 5)
                {
                    CHECK(s.icon >= 48);
                }
            }
        }
    }

    // A window that fills the screen stays inside the card's edges; a lone
    // small one is no larger than on the desktop's own picture.
    const auto in = input(computers[0], 0);
    const auto f  = frame(in);
    auto s = spread({in.work}, in.work, f.card);
    CHECK(s.slots[0].w < f.card.w - 2 * SPREAD_PAD + 0.01);
    CHECK(near(s.slots[0].cx(), f.card.cx()));
    s = spread({{600, 200, 340, 596}}, in.work, f.card);
    CHECK(s.slots[0].h <= 596 * WINDOW_MAX + 0.01);
    CHECK(s.slots[0].h >= 596 * f.card.w / in.work.w * 0.9);
    // Side by side on the desktop, side by side in the same order on the card.
    s = spread({{800, 0, 700, 824}, {0, 0, 700, 824}}, in.work, f.card);
    CHECK(s.slots[1].right() < s.slots[0].x);
    CHECK(near(s.slots[0].cy(), s.slots[1].cy()));
    // Small windows count for more than large ones.
    s = spread({{0, 0, 1400, 800}, {0, 0, 300, 200}}, in.work, f.card);
    CHECK(s.slots[1].w / 300 > s.slots[0].w / 1400 * 1.2);
    CHECK(spread({}, in.work, f.card).slots.empty());
}

static void keys()
{
    // 0 1 2 over 3 4
    const std::vector<rect_t> r{{0, 0, 100, 80}, {120, 10, 100, 70}, {240, 0, 100, 80}, {50, 100, 100, 80},
        {180, 100, 100, 80}};
    CHECK(neighbour(r, 0, 1, 0) == 1);
    CHECK(neighbour(r, 1, 1, 0) == 2);
    CHECK(neighbour(r, 2, 1, 0) == 2); // none further: it stays
    CHECK(neighbour(r, 0, 0, 1) == 3);
    CHECK(neighbour(r, 2, 0, 1) == 4);
    CHECK(neighbour(r, 4, 0, -1) == 1 || neighbour(r, 4, 0, -1) == 2);
    CHECK(neighbour(r, 3, 0, -1) == 0 || neighbour(r, 3, 0, -1) == 1);
    CHECK(neighbour(r, -1, 1, 0) == 0);
    CHECK(neighbour({}, 0, 1, 0) == -1);
    CHECK((reading_order(r) == std::vector<int>{0, 1, 2, 3, 4}));
    CHECK((reading_order({{240, 0, 100, 80}, {180, 100, 100, 80}, {0, 5, 100, 80}}) == std::vector<int>{2, 0, 1}));
}

static void dragging()
{
    CHECK(near(drag_scale(512, 300), 0.5));
    CHECK(near(drag_scale(200, 100), 1));
    CHECK(near(drag_scale(100, 1024), 0.25));
    const std::vector<rect_t> t{{100, 60, 120, 66}, {230, 60, 120, 66}, {360, 60, 120, 66}};
    CHECK(strip_hit(t, 160, 90, true).desk == 0);
    CHECK(strip_hit(t, 290, 90, true).desk == 1);
    CHECK(strip_hit(t, 225, 90, true).before == 1); // between the first two
    CHECK(strip_hit(t, 235, 90, true).before == 1);
    CHECK(strip_hit(t, 215, 90, true).before == 1);
    CHECK(strip_hit(t, 95, 90, true).before == 0);  // before the first
    CHECK(strip_hit(t, 225, 90, false).desk == -1);
    CHECK(strip_hit(t, 235, 90, false).desk == 1);  // a click there is on the desktop
    CHECK(strip_hit(t, 160, 200, true).desk == -1);
    CHECK(strip_hit(t, 160, 200, true).before == -1);
    // The opening for a new desktop pushes the others apart evenly.
    frame_t f;
    f.strip   = {100, 60, 380, 66};
    f.thumb_w = 120;
    f.thumb_h = 66;
    const auto open = thumbs(f, {1, 1, 1}, 1, PLACEHOLDER);
    CHECK(near(open[1].x - open[0].right(), THUMB_GAP + PLACEHOLDER));
    CHECK(near(open[2].x - open[1].right(), THUMB_GAP));
    CHECK(near(open[0].x + open[2].right(), 2 * f.strip.cx()));
    // Held for the next click: "New desktop" (the last) stays where it was
    // when one more comes, and so does what comes after one that goes.
    f.strip.x = 600;
    const auto held = thumbs(f, {1, 1, 1}, -1, 0, 0), more = thumbs(f, {1, 1, 1, 1}, -1, 0, -(120 + THUMB_GAP) / 2);
    CHECK(near(more[3].x, held[2].x));
    const auto fewer = thumbs(f, {1, 1}, -1, 0, -(120 + THUMB_GAP) / 2);
    CHECK(near(fewer[0].x, held[0].x) && near(fewer[1].x, held[1].x));
    // But never past the screen's edges.
    CHECK(thumbs(f, {1, 1, 1}, -1, 0, -5000)[0].x >= ROW_EDGE - 0.01);
    CHECK(thumbs(f, {1, 1, 1}, -1, 0, 5000)[2].right() <= 2 * f.strip.cx() - ROW_EDGE + 0.01);
    // How far that is, for every click in the row: what the next one is meant
    // for lies where the last one was. (The last place is "New desktop"; with
    // nine desktops it has no width.)
    const double step = 120 + THUMB_GAP;
    auto row = [&] (int desktops, double shift)
    {
        std::vector<double> share(desktops + 1, 1.0);
        share.back() = (desktops < 9) ? 1 : 0;
        return thumbs(f, share, -1, 0, shift);
    };
    auto places = [] (int desktops) { return std::min(desktops + 1, 9); };
    f.strip.x = 2000; // (room enough on both sides)
    for (int n = 1; n < 8; n++)
    {
        CHECK(near(row(n + 1, hold_shift(places(n + 1) - places(n), step, false)).back().x, row(n, 0).back().x));
    }

    for (int n = 2; n <= 9; n++)
    {
        for (int gone = 0; gone < n; gone++)
        {
            const bool last  = gone == n - 1;
            const auto then  = row(n - 1, hold_shift(places(n - 1) - places(n), step, last));
            const auto under = then[last ? gone - 1 : gone];
            CHECK(near(thumb_close(under).x, thumb_close(row(n, 0)[gone]).x));
        }
    }

    // One that is leaving gives its place back.
    const auto less = thumbs(f, {1, 0, 1});
    CHECK(near(less[2].x - less[0].right(), THUMB_GAP));
}

int main()
{
    frames();
    opening();
    windows();
    keys();
    dragging();
    std::printf("overview-layout: %s\n", failures ? "FAILED" : "ok");
    return failures ? 1 : 0;
}
