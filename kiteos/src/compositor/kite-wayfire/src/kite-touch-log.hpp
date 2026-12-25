// What became of the last touches: when each finger came and went by the
// touch screen's clock, how much later the compositor heard of it, and who got
// it. For tests and for a phone on which a touch seems to be lost: with a
// lag, the compositor was busy; without an entry, it never came.
//
// A phone keeps no such log: any program of its owner's may ask for it, and the
// places of fingers are a telephone number, a bank's PIN pad, a letter. It is kept only
// while /run/kite/touch-log exists, which root makes (the tests do). And never a word of a
// touch on the lock screen or the keyboard, not even its moment: the time from key to key
// tells about a PIN as well. (kite-mobile/touches)
#pragma once

#include <cstdint>
#include <deque>
#include <nlohmann/json.hpp>
#include <string>

#include <unistd.h>

namespace kite
{
class touch_log_t
{
    struct finger_t
    {
        int id;
        double x, y;
        uint32_t down, up = 0;      // the touch screen's clock, ms
        int down_late, up_late = 0; // heard so much later
        int moves = 0;
        bool ours = false, there = true;
        std::string on;             // what was in front when it came
    };

    static constexpr size_t KEEP = 48;
    std::deque<finger_t> fingers;

    finger_t *find(int id)
    {
        for (auto it = fingers.rbegin(); it != fingers.rend(); ++it)
        {
            if (it->there && (it->id == id))
            {
                return &*it;
            }
        }

        return nullptr;
    }

  public:
    static bool wanted()
    {
        return access("/run/kite/touch-log", F_OK) == 0;
    }

    void down(int id, uint32_t ms, uint32_t now, double x, double y, bool ours, const std::string& on)
    {
        finger_t f;
        f.id   = id;
        f.x    = x;
        f.y    = y;
        f.down = ms;
        f.down_late = int(now - ms);
        f.ours = ours;
        f.on   = on;
        fingers.push_back(f);
        if (fingers.size() > KEEP)
        {
            fingers.pop_front();
        }
    }

    void motion(int id, bool ours)
    {
        if (auto f = find(id))
        {
            f->moves++;
            f->ours = f->ours || ours; // a gesture may take it on its way
        }
    }

    void up(int id, uint32_t ms, uint32_t now)
    {
        if (auto f = find(id))
        {
            f->there   = false;
            f->up      = ms;
            f->up_late = int(now - ms);
        }
    }

    nlohmann::json json() const
    {
        auto list = nlohmann::json::array();
        for (const auto& f : fingers)
        {
            list.push_back({{"at", f.down}, {"x", int(f.x)}, {"y", int(f.y)}, {"on", f.on},
                {"held", f.there ? -1 : int(f.up - f.down)}, {"moves", f.moves},
                {"heard_after", f.down_late}, {"lift_heard_after", f.up_late}, {"taken", f.ours}});
        }

        return list;
    }
};
}
