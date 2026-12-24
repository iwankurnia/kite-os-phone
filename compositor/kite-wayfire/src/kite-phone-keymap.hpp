// kite-phone-keymap.hpp: what kite-phone-keys does with a key pressed in a
// KiteOS Phone window. Every key reaches the app as typed (owner, 2026-12-10:
// detecting typing, videos and pagers on the phone was too complicated and
// unreliable, and is gone), except
//
//   Ctrl+Up / Ctrl+Down   one mouse-wheel step; held: again after 400 ms,
//                         then every 120 ms
//
// Shift, Alt or Super held as well: nothing is taken.
#pragma once

#include <cstdint>

#include <linux/input-event-codes.h>

namespace kite::phone_keymap
{
constexpr int FIRST_REPEAT_MS = 400;
constexpr int WHEEL_REPEAT_MS = 120;

enum class action_t
{
    PASS,   // the key goes to the app
    WHEEL,
};

struct decision_t
{
    action_t action = action_t::PASS;
    bool repeats = false;          // held: again and again
};

// KEY pressed with CTRL (and OTHER: Shift, Alt or Super) in a phone window.
inline decision_t decide(uint32_t key, bool ctrl, bool other)
{
    if (ctrl && !other && ((key == KEY_UP) || (key == KEY_DOWN)))
    {
        return {action_t::WHEEL, true};
    }

    return {};
}
}
