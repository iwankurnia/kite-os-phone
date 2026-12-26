// The moments a movement is drawn for, and the count of late frames
// (kite-frame-clock.hpp; meson test frame-clock).
#include <cstdio>

#include "../src/kite-frame-clock.hpp"

int main()
{
    int failed = 0;
    auto check = [&] (const char *what, bool ok)
    {
        if (!ok)
        {
            std::printf("FAIL %s\n", what);
            ++failed;
        }
    };
    const double R = 1000.0 / 60;
    {
        // painted up to 4 ms early or late
        const double off[] = {0, 3, -2, 4, -4, 1, 0, 3.5, -3.9, 2};
        kite::frame_clock_t clock;
        double before = clock.frame(5000, R);
        check("the first frame stands for its own time", before == 5000);
        for (int i = 1; i < 40; i++)
        {
            const double at = clock.frame(5000 + i * R + off[i % 10], R);
            check("one refresh after the one before", std::abs(at - before - R) < 1e-6);
            check("asked again while it is made: the same", clock.frame(5000 + i * R + off[i % 10] + 2, R) == at);
            before = at;
        }

        const double late = clock.frame(5000 + 41 * R, R); // one was missed
        check("a missed refresh is made up for", std::abs(late - before - 2 * R) < 1e-6);
        const double again = clock.frame(9000, R);
        check("after a pause the time is the clock's", again == 9000);
        check("the clock went back: as well", clock.frame(100, R) == 100);
    }

    {
        kite::frame_clock_t clock; // the screen is slower than it says: never far from the real time
        double worst = 0;
        for (int i = 0; i < 2000; i++)
        {
            const double now = 1000 + i * R * 1.01;
            worst = std::max(worst, std::abs(clock.frame(now, R) - now));
        }

        check("a screen of another rate: never a refresh away", worst < R);
        check("no rate: the clock itself", kite::frame_clock_t{}.frame(1234.5, 0) == 1234.5);
    }

    {
        kite::trace_t trace;
        trace.shown(1, R);
        check("nothing is kept while nothing moves", trace.runs.empty() && !trace.running());
        trace.begin("open", 10000);
        const double t = 10000 + 2 * R;
        for (int i : {0, 1, 2, 4, 5, 9})
        {
            trace.shown(t + i * R + ((i % 2) ? 2 : 0), R);
        }

        trace.end(t + 10 * R, R);
        trace.end(t + 90 * R, R);
        const auto& r = trace.runs.front();
        check("one movement", (trace.runs.size() == 1) && (trace.total_runs == 1));
        check("its frames", (r.name == "open") && (r.frames == 6));
        check("and four late ones", r.late == 4);
        check("the slowest", std::abs(r.worst_ms - (4 * R)) < 0.1);
        trace.begin("close", 20000);
        trace.shown(20000 + 12 * R, R); // the first frame took a long time
        trace.end(20000 + 13 * R, R);
        check("a late first frame counts", trace.runs.back().late == 10);
        trace.begin("close", 30000);
        trace.shown(30000 + R, R);
        trace.end(30000 + 14 * R, R); // and so does a movement that hung to its end
        check("and one that hangs", trace.runs.back().late == 12);
        check("in all", (trace.total_frames == 8) && (trace.total_late == 26));
        for (int i = 0; i < 100; i++)
        {
            trace.begin("x", 40000 + i);
        }

        trace.end(50000, 0);
        check("only the last ones are kept", trace.runs.size() == kite::trace_t::KEEP);
    }

    return failed ? 1 : 0;
}
