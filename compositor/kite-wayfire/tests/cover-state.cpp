// When a cover is how opaque, and which file it is (src/kite-cover-state.hpp).
#include "kite-cover-state.hpp"

#include <cstdio>

static int failed = 0;
#define CHECK(what) do { if (!(what)) { printf("FAIL line %d: %s\n", __LINE__, #what); ++failed; } } while (0)

int main()
{
    kite::cover_state_t s;
    s.begun = 1000;
    s.limit = 5000;
    CHECK(s.opaque(1000) && !s.moving(1000) && !s.gone(4999));      // no fade-in: opaque from the first frame

    s.release(2000, 120, 200);
    CHECK(s.opaque(2100) && !s.moving(2100));                       // the delay
    CHECK(s.moving(2150) && (s.alpha(2220) > 0.49) && (s.alpha(2220) < 0.51));
    CHECK(s.gone(2320) && (s.alpha(2320) == 0) && !s.moving(2320));
    s.release(2130, 1000, 200);                                     // later than it is going already: no change
    CHECK(s.gone(2320));
    s.release(2130, 0, 50);                                         // sooner
    CHECK(s.gone(2180));

    kite::cover_state_t in;
    in.begun = 0;
    in.fade_in = 200;
    in.limit = 1000;
    CHECK((in.alpha(0) == 0) && in.moving(0) && !in.opaque(199) && in.opaque(200) && !in.moving(200));
    double before = -1;
    for (int t = 0; t <= 200; t += 10)
    {
        CHECK(in.alpha(t) >= before);
        before = in.alpha(t);
    }

    in.tick(999);
    CHECK(in.leave < 0);
    in.tick(1000);                                                  // nobody released it
    CHECK((in.leave == 1000) && in.gone(1250) && !in.gone(1249));

    // Frames in time: the clock of a fade begins with its third frame, and it is the whole of it that is seen.
    kite::cover_state_t smooth;
    smooth.limit = 5000;
    smooth.frame(1000);
    CHECK(smooth.opaque(1000));
    smooth.release(1010, 0, 200);
    for (int64_t t = 1010; t <= 1100; t += 16)
    {
        smooth.frame(t);
    }

    CHECK((smooth.leave == 1042) && !smooth.opaque(1042) && (smooth.alpha(1042) > 0.99) && (smooth.worst == 16));
    CHECK((smooth.alpha(1142) > 0.49) && (smooth.alpha(1142) < 0.51) && smooth.gone(1242));

    // The first two frames may take long. After them a late one ends the fade at once.
    kite::cover_state_t slow;
    slow.limit = 5000;
    slow.release(1000, 0, 200);
    slow.frame(1000);
    slow.frame(1200);
    CHECK(!slow.gone(1200) && (slow.alpha(1200) > 0.99));
    slow.frame(1220);
    slow.frame(1240);
    CHECK(!slow.gone(1240));
    slow.frame(1300);
    CHECK(slow.gone(1300) && (slow.alpha(1300) == 0));

    kite::cover_state_t late_in;                                    // coming, too: there at once
    late_in.fade_in = 200;
    late_in.limit   = 5000;
    late_in.frame(0);
    late_in.frame(16);
    late_in.frame(100);
    CHECK(late_in.opaque(100) && !late_in.moving(100));

    kite::cover_state_t early;                                      // released while it still fades in: no jump
    early.fade_in = 200;
    early.limit   = 1000;
    early.release(100, 0, 200);
    CHECK((early.alpha(100) > 0.49) && (early.alpha(100) < 0.51) && early.gone(300));

    CHECK(kite::cover_path("/a/w-%ux%u.cover", 1920, 1080) == "/a/w-1920x1080.cover");
    CHECK(kite::cover_path("/a/%s-%ux%u", 1, 1).empty() && kite::cover_path("/a/%ux%u%ux%u", 1, 1).empty());
    CHECK(kite::cover_path("a/%ux%u", 1, 1).empty() && kite::cover_path("", 1, 1).empty());
    CHECK(kite::cover_path("plain", 1, 1).empty());
    if (!failed)
    {
        printf("cover-state: ok\n");
    }

    return failed ? 1 : 0;
}
