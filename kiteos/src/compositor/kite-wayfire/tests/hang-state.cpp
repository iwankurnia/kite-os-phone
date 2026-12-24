// Checks kite-hang-state.hpp, the rules behind kite-hang (when a program is
// pinged, when it counts as not responding, when it responds again). Exit
// status 0 when every case holds; each failure is printed.
#include <cstdio>

#include "kite-hang-state.hpp"

namespace
{
using state_t   = kite::hang_state_t;
using trigger_t = state_t::trigger_t;
using recheck_t = state_t::recheck_t;
int failures = 0;

void expect(bool ok, const char *what)
{
    if (!ok)
    {
        std::fprintf(stderr, "FAIL: %s\n", what);
        failures++;
    }
}
}

int main()
{
    const state_t::client_t app = 11, host = 12, none = 0;
    const state_t::view_t win = 101, other = 102;

    // A click pings a program it has not pinged before.
    {
        state_t s;
        expect(s.should_ping(app, trigger_t::click, 0, false), "a first click pings");
        expect(!s.should_ping(none, trigger_t::click, 0, false), "no program, no ping");
        expect(!s.should_ping(app, trigger_t::click, 0, true), "never while a ping waits");
        expect(!s.any_hung(), "nothing is hung at the start");
    }

    // At most one ping per program every 2 s for clicks and keys.
    {
        state_t s;
        s.pinged(app, win, 1000);
        expect(!s.should_ping(app, trigger_t::click, 1500, false), "a click 0.5 s later does not ping");
        expect(!s.should_ping(app, trigger_t::key, 2999, false), "a key 1.999 s later does not ping");
        expect(s.should_ping(app, trigger_t::key, 3000, false), "a key 2 s later pings");
        expect(s.should_ping(app, trigger_t::focus, 1001, false), "a focus change is not rate-limited");
        expect(s.should_ping(app, trigger_t::close, 1001, false), "a close attempt is not rate-limited");
        expect(!s.should_ping(app, trigger_t::close, 1001, true), "not even a close while a ping waits");
        expect(s.should_ping(host, trigger_t::click, 1500, false), "the limit is per program");
    }

    // ping -> timeout -> hung -> commit -> responding
    {
        state_t s;
        s.pinged(app, win, 0);
        auto t = s.timed_out(app, 5000);
        expect(t.newly_hung, "a timeout makes it hung");
        expect(t.ask_close == 0, "no close was asked");
        expect(s.is_hung(app) && s.any_hung(), "it is hung");
        expect(!s.should_ping(app, trigger_t::click, 9000, false), "a hung program is not pinged by clicks");
        expect(!s.should_ping(app, trigger_t::focus, 9000, false), "nor by focus (the recheck does it)");
        auto again = s.timed_out(app, 5001);
        expect(!again.newly_hung, "a second timeout (another window of it) is not new");
        expect(s.committed(app), "a commit ends the hang");
        expect(!s.is_hung(app) && !s.any_hung(), "responding again");
        expect(!s.committed(app), "a commit from a responding program changes nothing");
        expect(s.should_ping(app, trigger_t::click, 9000, false), "it is pinged again after that");
    }

    // The recheck: wait while the ping waits, ping again after a timeout,
    // responding when the last ping was answered.
    {
        state_t s;
        s.pinged(app, win, 0);
        s.timed_out(app, 5000);
        expect(s.recheck(app, false) == recheck_t::ping, "timed out: ping again");
        s.pinged(app, win, 10000);
        expect(s.recheck(app, true) == recheck_t::wait, "the new ping still waits");
        s.timed_out(app, 15000);
        expect(s.is_hung(app), "still hung after the second timeout");
        expect(s.recheck(app, false) == recheck_t::ping, "and pinged again");
        s.pinged(app, win, 20000);
        expect(s.last_view(app) == win, "the ping went through that window");
        expect(s.recheck(app, false) == recheck_t::responding, "answered: responding");
        expect(!s.any_hung(), "nothing hung after that");
        expect(s.recheck(app, false) == recheck_t::none, "a responding program needs no recheck");
    }

    // Hung through someone else's ping: the recheck pings it first.
    {
        state_t s;
        s.timed_out(app, 100);
        expect(s.recheck(app, false) == recheck_t::ping, "never pinged by us: ping");
    }

    // Programs are separate; one recovering leaves the other hung.
    {
        state_t s;
        s.timed_out(app, 0);
        s.timed_out(host, 0);
        expect(s.hung_clients().size() == 2, "two hung programs");
        s.committed(app);
        expect(s.any_hung() && s.is_hung(host) && !s.is_hung(app), "only the one that drew responds");
        s.forget(host);
        expect(!s.any_hung(), "forgetting a program with no window ends its hang");
    }

    // A close attempt whose ping times out asks for the dialog, once.
    {
        state_t s;
        s.pinged(app, win, 0);
        s.close_attempt(app, other, 0);
        auto t = s.timed_out(app, 5000);
        expect(t.ask_close == other, "the timeout asks for the dialog for the closed window");
        s.committed(app);
        s.pinged(app, win, 6000);
        auto t2 = s.timed_out(app, 11000);
        expect(t2.ask_close == 0, "a later timeout does not ask again");
    }

    // ... but not when the close was long ago.
    {
        state_t s;
        s.close_attempt(app, win, 0);
        auto t = s.timed_out(app, state_t::CLOSE_WINDOW_MS + 1);
        expect(t.ask_close == 0, "a close attempt from long ago asks nothing");
    }

    // A recovery forgets the close attempt.
    {
        state_t s;
        s.close_attempt(app, win, 0);
        s.timed_out(app, 1000);
        s.committed(app);
        auto t = s.timed_out(app, 2000);
        expect(t.ask_close == 0, "a close attempt is used once");
    }

    // The timings the plug-in and the shell rely on.
    expect(state_t::RATE_LIMIT_MS == 2000, "2 s between pings for clicks and keys");
    expect(state_t::RECHECK_MS == 5000, "a 5 s recheck while hung");

    if (failures)
    {
        std::fprintf(stderr, "%d failure(s)\n", failures);
        return 1;
    }

    std::printf("hang-state: all cases hold\n");
    return 0;
}
