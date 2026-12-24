// The rules behind kite-hang ("an app that stops answering is shown as Not
// responding, as in Windows"), kept apart from Wayfire so that
// tests/hang-state.cpp can check them without a compositor.
//
// A client is the program behind windows: a Wayland connection (every window
// of kite-apphost's Files, Text Editor, Calculator, Screenshot and Settings
// shares one), or an X11 program found by its pid. It is pinged, never on a
// timer, only when the person does something with one of its windows:
//
// - a click or a key press: at most one ping per client every 2 s;
// - the keyboard going to one of its windows, or an attempt to close one:
//   always (wlroots itself never sends a second ping while one is unanswered,
//   and the plug-in does not ask it to).
//
// A ping that is not answered in time (5 s for Wayland apps, wlroots' fixed
// 10 s for X11 ones) makes the whole client hung. While a client is hung it
// is not pinged by clicks or keys; instead a recheck every 5 s (running only
// while some client is hung) asks wlroots whether the last ping is still
// waiting:
//
// - still waiting: nothing yet;
// - timed out since: ping again;
// - neither (answered, and wlroots keeps no record of an answer, only of the
//   wait): the client responds again.
//
// A commit on one of a hung client's windows (it drew something) also means
// it responds again, at once.
//
// A close attempt on a window whose client is not (yet) known to be hung
// pings it; when that very ping times out within CLOSE_WINDOW_MS, the
// timeout also asks for the close dialog, so a close that went unanswered
// leads to "Close the program?" as in Windows.
#pragma once

#include <cstdint>
#include <map>
#include <vector>

namespace kite
{
class hang_state_t
{
  public:
    using client_t = uint64_t; // 0: no client (never pinged, never hung)
    using view_t   = uint32_t; // Wayfire's view id; 0: none
    using ms_t     = int64_t;

    static constexpr ms_t RATE_LIMIT_MS   = 2000;
    static constexpr ms_t RECHECK_MS      = 5000;
    static constexpr ms_t CLOSE_WINDOW_MS = 15000;

    enum class trigger_t
    {
        click, // a button press on one of its windows
        key,   // a key press to its focused window
        focus, // the keyboard went to one of its windows
        close, // an attempt to close one of its windows
    };

    enum class recheck_t
    {
        none,       // the client is not hung
        wait,       // the last ping is still waiting
        ping,       // the last ping timed out: send another
        responding, // it answered: no longer hung
    };

    struct timeout_t
    {
        bool newly_hung = false; // it was not hung before this timeout
        view_t ask_close = 0;    // a close attempt on this window led here: ask
    };

    /** Whether to ping CLIENT now for TRIGGER at NOW. IN_FLIGHT: wlroots
     *  still waits for the answer to an earlier ping. */
    bool should_ping(client_t client, trigger_t trigger, ms_t now, bool in_flight) const
    {
        if ((client == 0) || in_flight)
        {
            return false;
        }

        auto it = clients.find(client);
        if (it == clients.end())
        {
            return true;
        }

        const auto& c = it->second;
        if (c.hung)
        {
            return false; // the recheck pings a hung client
        }

        const bool limited = (trigger == trigger_t::click) || (trigger == trigger_t::key);
        return !(limited && c.pinged && (now - c.last_ping < RATE_LIMIT_MS));
    }

    /** A ping went to CLIENT (through its window VIEW) at NOW. */
    void pinged(client_t client, view_t view, ms_t now)
    {
        if (client == 0)
        {
            return;
        }

        auto& c = clients[client];
        c.pinged    = true;
        c.last_ping = now;
        c.last_view = view;
        c.timed_out = false;
    }

    /** Someone tried to close VIEW of CLIENT at NOW (it was pinged too). */
    void close_attempt(client_t client, view_t view, ms_t now)
    {
        if (client == 0)
        {
            return;
        }

        auto& c = clients[client];
        c.close_view = view;
        c.close_at   = now;
    }

    /** A ping to CLIENT timed out at NOW. */
    timeout_t timed_out(client_t client, ms_t now)
    {
        timeout_t out;
        if (client == 0)
        {
            return out;
        }

        auto& c = clients[client];
        out.newly_hung = !c.hung;
        c.hung = true;
        c.timed_out = true;
        if (c.close_view && (now - c.close_at <= CLOSE_WINDOW_MS))
        {
            out.ask_close = c.close_view;
        }

        c.close_view = 0;
        return out;
    }

    /** One of CLIENT's windows drew something. True when that ends its hang. */
    bool committed(client_t client)
    {
        auto it = clients.find(client);
        if ((it == clients.end()) || !it->second.hung)
        {
            return false;
        }

        recover(it->second);
        return true;
    }

    /** The 5 s recheck for CLIENT. IN_FLIGHT as for should_ping. */
    recheck_t recheck(client_t client, bool in_flight)
    {
        auto it = clients.find(client);
        if ((it == clients.end()) || !it->second.hung)
        {
            return recheck_t::none;
        }

        auto& c = it->second;
        if (in_flight)
        {
            return recheck_t::wait;
        }

        if (c.timed_out || !c.pinged)
        {
            return recheck_t::ping;
        }

        recover(c);
        return recheck_t::responding;
    }

    /** CLIENT has no windows left: forget it. */
    void forget(client_t client)
    {
        clients.erase(client);
    }

    bool is_hung(client_t client) const
    {
        auto it = clients.find(client);
        return (it != clients.end()) && it->second.hung;
    }

    /** The recheck timer runs only while this is true. */
    bool any_hung() const
    {
        for (const auto& [_, c] : clients)
        {
            if (c.hung)
            {
                return true;
            }
        }

        return false;
    }

    std::vector<client_t> hung_clients() const
    {
        std::vector<client_t> out;
        for (const auto& [id, c] : clients)
        {
            if (c.hung)
            {
                out.push_back(id);
            }
        }

        return out;
    }

    /** The window the last ping to CLIENT went through (0: none). */
    view_t last_view(client_t client) const
    {
        auto it = clients.find(client);
        return (it == clients.end()) ? 0 : it->second.last_view;
    }

  private:
    struct client_info_t
    {
        bool hung      = false;
        bool pinged    = false; // a ping went out (since it last recovered)
        bool timed_out = false; // the last ping timed out
        ms_t last_ping = 0;
        view_t last_view  = 0;
        view_t close_view = 0;
        ms_t close_at     = 0;
    };

    static void recover(client_info_t& c)
    {
        c.hung = false;
        c.timed_out  = false;
        c.close_view = 0;
        // The rate limit still counts from the last ping.
    }

    std::map<client_t, client_info_t> clients;
};
}
