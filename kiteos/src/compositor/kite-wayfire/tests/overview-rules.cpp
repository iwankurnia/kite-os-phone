// Checks kite-overview's rules (src/kite-overview-rules.hpp): motion, how a
// swipe ends, how desktops come and go, the search. No compositor: `meson test`, or
//   c++ -std=c++17 -I src tests/overview-rules.cpp && ./a.out
#include "kite-overview-rules.hpp"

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

static bool near(double a, double b, double d = 0.001)
{
    return std::fabs(a - b) <= d;
}

using plan_t = std::vector<int>;

static void motion()
{
    for (auto c : {LINEAR, OUT_QUAD, OUT_CUBIC, OUT_SINE})
    {
        CHECK(near(ease(c, 0), 0));
        CHECK(near(ease(c, 1), 1));
        double last = -1;
        for (double t = -0.2; t <= 1.2; t += 0.01)
        {
            const double v = ease(c, t);
            CHECK((v >= last) && (v >= 0) && (v <= 1));
            last = v;
        }
    }

    glide_t g;
    g.jump(0);
    CHECK(!g.running(100));
    g.go(1, 1000, 200, OUT_QUAD);
    CHECK(near(g.at(1000), 0) && near(g.at(1100), 0.75) && near(g.at(1200), 1) && near(g.at(5000), 1));
    CHECK(g.running(1199) && !g.running(1200));
    // Turned round half way: it goes back from where it is, without a jump.
    g.go(0, 1100, 200, OUT_QUAD);
    CHECK(near(g.at(1100), 0.75));
    // Asked again for what it does already: it is not started anew.
    const auto start = g.start;
    g.go(0, 1150, 200, OUT_QUAD);
    CHECK(g.start == start);
    g.go(1, 2000, 0);
    CHECK(near(g.at(2000), 1) && !g.running(2000));
}

static swipe_t swiped(double from, double lo, double hi, double units, int steps, int step_ms, int64_t& t)
{
    swipe_t s;
    s.begin(TOUCHPAD, from, UP_DOWN, lo, hi, t);
    for (int i = 0; i < steps; i++)
    {
        t += step_ms;
        s.move(units / steps, t);
    }

    return s;
}

static void swipes()
{
    int64_t t = 1000;
    // Slowly past the middle, and a rest: open. Not as far: shut.
    auto s = swiped(0, 0, 1, 200, 50, 20, t);
    CHECK(near(s.at(), 200 / UP_DOWN));
    t += 300;
    CHECK(s.end(t).to == 1);
    s  = swiped(0, 0, 1, 100, 50, 20, t);
    t += 300;
    CHECK(s.end(t).to == 0);
    // A quick flick opens it however short it was, and shuts it again.
    s = swiped(0, 0, 1, 60, 6, 8, t);
    auto end = s.end(t);
    CHECK((end.to == 1) && (end.ms >= 100) && (end.ms <= 400));
    s = swiped(1, 0, 1, -60, 6, 8, t);
    CHECK(s.end(t).to == 0);
    // It never goes past either end.
    s = swiped(0, 0, 1, 5000, 10, 8, t);
    CHECK(near(s.at(), 1));
    CHECK(s.end(t).to == 1);
    s = swiped(0, 0, 1, -500, 10, 8, t);
    CHECK(near(s.at(), 0));
    // Called off: back to where it began, whatever the speed.
    s = swiped(0, 0, 1, 250, 6, 8, t);
    CHECK(s.cancel(t).to == 0);
    // A flick from desktop 2 of 5 goes at least one on, a hard one further.
    s = swiped(2, 0, 4, 60, 6, 8, t);
    CHECK(s.end(t).to == 3);
    s   = swiped(2, 0, 4, -900, 8, 8, t);
    end = s.end(t);
    CHECK(end.to == 0);
    // Turned back at the end of the movement: that way counts.
    s = swiped(1, 0, 4, 280, 30, 8, t);
    for (int i = 0; i < 20; i++)
    {
        s.move(-12, t += 8);
    }

    CHECK(s.end(t).to <= 1);
    CHECK(near(s.speed(t + 1000), 0));

    swipe_lock_t lock;
    CHECK(lock.move(3, -5) == swipe_lock_t::UNDECIDED);
    CHECK(lock.move(2, -12) == swipe_lock_t::VERTICAL);
    CHECK(lock.move(200, 0) == swipe_lock_t::VERTICAL); // settled once
    lock.reset();
    CHECK(lock.move(-17, 4) == swipe_lock_t::HORIZONTAL);
}

static void desktops()
{
    // Only what was asked for goes, wherever it is, and the order stays.
    CHECK((without(3, {}) == plan_t{0, 1, 2}));
    CHECK((without(3, {0}) == plan_t{1, 2}));
    CHECK((without(3, {1}) == plan_t{0, 2}));
    CHECK((without(3, {2}) == plan_t{0, 1}));
    CHECK((without(5, {3, 0}) == plan_t{1, 2, 4}));
    CHECK((without(2, {7, -1}) == plan_t{0, 1}));
    // There is always one.
    CHECK((without(1, {0}) == plan_t{0}));
    CHECK((without(3, {0, 1, 2}) == plan_t{0}));
    // The windows of one that goes: to the desktop before it, the first one's
    // to the next (which is the first now).
    CHECK(place_in(without(4, {2}), 2) == 1);
    CHECK(place_in(without(4, {0}), 0) == 0);
    CHECK(place_in(without(4, {1, 2}), 2) == 0);
    CHECK(place_in(without(4, {2}), 3) == 2); // the ones after it move up
    // Any row of changes keeps a row that makes sense.
    std::srand(7);
    int count = 1;
    for (int i = 0; i < 3000; i++)
    {
        const bool add  = std::rand() % 2;
        const auto plan = (add && (count < MOST_DESKTOPS)) ? insert(count, std::rand() % (count + 1)) :
            without(count, {std::rand() % count});
        int last = -1;
        for (int p : plan)
        {
            CHECK((p == -1) || ((p > last) && (p < count)));
            last = (p >= 0) ? p : last;
        }

        for (int old = 0; old < count; old++)
        {
            const int place = place_in(plan, old);
            CHECK((place >= 0) && (place < (int)plan.size()));
        }

        CHECK((plan.size() >= 1) && ((int)plan.size() <= MOST_DESKTOPS));
        CHECK(std::abs((int)plan.size() - count) <= 1);
        count = plan.size();
    }

    CHECK((insert(3, 1) == plan_t{0, -1, 1, 2}));
    CHECK((insert(3, 0) == plan_t{-1, 0, 1, 2}));
    CHECK((insert(3, 3) == plan_t{0, 1, 2, -1}));
    CHECK(place_in({0, -1, 1, 2}, 2) == 3);
    CHECK(place_in({0, 2, 3}, 1) == 0); // gone: the one before it
    CHECK(same({0, 1, 2}, 3) && !same({0, 1}, 3) && !same({0, 2, 1}, 3));
}

static void quick_clicks()
{
    same_click_t c;
    CHECK(!c.astray(4, 100, 100, 5000, 4)); // nothing before it
    c.done(5, 100, 100, 5000);
    CHECK(!c.astray(5, 100, 100, 5010, 4)); // the next X
    CHECK(c.astray(4, 102, 100, 5200, 4));  // a thumbnail that slid under the pointer
    CHECK(c.astray(0, 100, 100, 5200, 4));  // or nothing at all, which would shut Task view
    CHECK(!c.astray(4, 110, 100, 5200, 4)); // the pointer has moved: meant
    CHECK(c.astray(4, 110, 100, 5200, 24)); // (a finger is less exact)
    CHECK(!c.astray(4, 100, 100, 5000 + SAME_MS, 4));
}

static void search()
{
    CHECK(matches("Home \u2014 Files", "kite-files", ""));
    CHECK(matches("Home \u2014 Files", "kite-files", "HOME"));
    CHECK(matches("Untitled", "kite-text", "text"));
    CHECK(!matches("Untitled", "kite-text", "calc"));
    CHECK(matches("Untitled", "kite-text", "te"));
    CHECK(!matches("Home \u2014 Files", "kite-files", "te")); // not for the "te" in "kite"
    CHECK(!matches("Holiday", "org.kiteos.Phone", "org"));
    CHECK(matches("Holiday", "org.kiteos.Phone", "phone"));
    CHECK(matches("notes.md", "org.gnome.TextEditor", "gnome"));
    CHECK(matches("(3) Chats", "brave-web.whatsapp.com__-Default", "whatsapp"));
    CHECK(own_part("kite-") == "kite-");
}

int main()
{
    motion();
    swipes();
    desktops();
    quick_clicks();
    search();
    std::printf("overview-rules: %s\n", failures ? "FAILED" : "ok");
    return failures ? 1 : 0;
}
