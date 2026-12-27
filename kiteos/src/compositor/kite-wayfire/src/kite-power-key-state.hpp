// The rules behind kite-power-key, kept apart from Wayfire so that
// tests/power-key-state.cpp can check them without a compositor:
//
// - how long the power key was held: from its press to its release, by the
//   key events' own times (the kernel's), so a button whose driver sends
//   both at once (ACPI's Power Button, intel-hid) reads 0 ms;
// - the screen this plug-in switched off comes back on with the next input
//   (a key or the pointer: touch and pen are off meanwhile), except the
//   power key's own release (the press that asked for it, let go afterwards)
//   and anything within GRACE_MS of switching off (a finger coming off the
//   touchpad);
// - the screens are dark when at least one is switched off (DPMS) and none
//   shows a picture (its own or a mirror): then the touchscreen and pen are
//   switched off too (owner, 2026-12-12), whoever darkened them.
//
// Times are milliseconds on one clock (CLOCK_MONOTONIC, as wlroots' key
// events and wf::get_current_time()).
#pragma once

#include <linux/input-event-codes.h>

#include <cstdint>
#include <vector>

namespace kite
{
// Where an output's picture comes from (Wayfire's output_image_source_t).
enum class source_t
{
    self,   // it draws itself
    none,   // switched off for good (lid closed with another screen in use)
    dpms,   // asleep: the idle timer or kite-power-key
    mirror, // shows another output
    other,
};

inline bool screens_dark(const std::vector<source_t>& sources)
{
    bool asleep = false;
    for (auto s : sources)
    {
        if ((s == source_t::self) || (s == source_t::mirror))
        {
            return false;
        }

        asleep = asleep || (s == source_t::dpms);
    }

    return asleep;
}

// A phone's way out when its shell does not answer: the power key and Volume up,
// both held for LONG_MS: less than the five seconds after which logind switches the phone off when no shell holds the key
// (60-kite.conf). change() says what to do with the clock that counts it.
class both_keys_t
{
  public:
    static constexpr uint32_t LONG_MS = 4000;
    enum class clock_t { leave, start, stop };

    clock_t change(bool power, bool volume)
    {
        bool now = power && volume;
        if (now == both)
        {
            return clock_t::leave;
        }

        both = now;
        return now ? clock_t::start : clock_t::stop;
    }

  private:
    bool both = false;
};

class power_key_state_t
{
  public:
    static constexpr uint32_t GRACE_MS = 300;

    // The power key went down at T.
    void press(uint32_t t)
    {
        down    = true;
        down_at = t;
    }

    // The power key came up at T: how long it was held, or -1 when no press
    // was seen (the plug-in was loaded with the key down). Its activity does
    // not wake a screen switched off meanwhile.
    int release(uint32_t t)
    {
        skip_activity = off;
        if (!down)
        {
            return -1;
        }

        down = false;
        return (t >= down_at) ? (int)(t - down_at) : 0;
    }

    // This plug-in switched the screen off at NOW.
    void switched_off(uint32_t now)
    {
        off    = true;
        off_at = now;
        skip_activity = false;
    }

    // Input came at NOW: does the screen come back on?
    bool wakes(uint32_t now)
    {
        if (!off)
        {
            return false;
        }

        if (skip_activity)
        {
            skip_activity = false;
            return false;
        }

        if ((now >= off_at) && (now - off_at < GRACE_MS))
        {
            return false;
        }

        off = false;
        return true;
    }

    // The screen is on again, for whatever reason.
    void woke()
    {
        off = false;
        skip_activity = false;
    }

    bool is_off() const
    {
        return off;
    }

    bool is_down() const
    {
        return down;
    }

  private:
    bool down = false;
    uint32_t down_at = 0;
    bool off = false;
    uint32_t off_at = 0;
    bool skip_activity = false;
};

// Keys that do their work on a dark screen too.
inline bool works_in_the_dark(uint32_t key)
{
    switch (key)
    {
      case KEY_MUTE:
      case KEY_VOLUMEDOWN:
      case KEY_VOLUMEUP:
      case KEY_MICMUTE:
      case KEY_PLAYPAUSE:
      case KEY_PLAYCD:
      case KEY_PAUSECD:
      case KEY_STOPCD:
      case KEY_NEXTSONG:
      case KEY_PREVIOUSSONG:
      case KEY_BRIGHTNESSDOWN:
      case KEY_BRIGHTNESSUP:
      case KEY_KBDILLUMTOGGLE:
      case KEY_KBDILLUMDOWN:
      case KEY_KBDILLUMUP:
      case KEY_SLEEP:
      case KEY_SUSPEND:
        return true;

      default:
        return false;
    }
}
}
