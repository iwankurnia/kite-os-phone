// What kite-mobile-motion.cpp keeps in mind: an app, a card, a sheet, one of
// the shell's surfaces; and the small conversions around them.
#pragma once

#include "kite-motion-gesture.hpp"
#include "kite-motion-layout.hpp"
#include "kite-motion-picture.hpp"
#include "kite-motion-protocol.hpp"
#include "kite-motion-spring.hpp"
#include "kite-preview.hpp"

#include <nlohmann/json.hpp>

#include <wayfire/toplevel-view.hpp>
#include <wayfire/view-transform.hpp>
#include <wayfire/view.hpp>

#include <memory>
#include <optional>
#include <string>
#include <vector>

namespace kite
{
namespace motion
{
using json_t = nlohmann::json;

inline rect_t rect_of(const wf::geometry_t& g)
{
    return {(double)g.x, (double)g.y, (double)g.width, (double)g.height};
}

inline std::optional<rect_t> rect_from(const json_t& j)
{
    for (auto k : {"x", "y", "width", "height"})
    {
        if (!j.is_object() || !j.contains(k) || !j[k].is_number())
        {
            return {};
        }
    }

    const rect_t r{j["x"].get<double>(), j["y"].get<double>(), j["width"].get<double>(), j["height"].get<double>()};
    return r.empty() ? std::optional<rect_t>{} : std::optional<rect_t>{r};
}

inline std::string text_from(const json_t& j, const char *key)
{
    return j.is_object() && j.contains(key) && j[key].is_string() ? j[key].get<std::string>() : "";
}

/** "#rrggbb". */
inline std::optional<uint32_t> colour_from(const json_t& j, const char *key)
{
    const auto s = text_from(j, key);
    if ((s.size() != 7) || (s[0] != '#') || (s.find_first_not_of("0123456789abcdefABCDEF", 1) != std::string::npos))
    {
        return {};
    }

    return (uint32_t)std::stoul(s.substr(1), nullptr, 16);
}

inline void ink(item_t& i, uint32_t rgb)
{
    i.r = ((rgb >> 16) & 255) / 255.0f;
    i.g = ((rgb >> 8) & 255) / 255.0f;
    i.b = (rgb & 255) / 255.0f;
}

inline uint32_t rgb_of(const wf::color_t& c)
{
    return ((uint32_t)(c.r * 255 + 0.5) << 16) | ((uint32_t)(c.g * 255 + 0.5) << 8) | (uint32_t)(c.b * 255 + 0.5);
}

/** Something drawn with cairo. */
struct drawn_t
{
    const uint64_t id = next_id();
    wf::simple_texture_t tex;

    wf::texture_t texture() const
    {
        wf::texture_t t{tex.tex};
        t.invert_y = true; // cairo's first row is the top one
        return t;
    }
};

/** A dialog of an app: a sheet over it. */
struct sheet_t
{
    const uint64_t id = next_id();
    std::weak_ptr<wf::toplevel_view_interface_t> view;
    std::shared_ptr<live_t> picture;
    motion_surface_t *motion = nullptr;
    spring_t in;           // how much of it is up
    double height = 0;
    double wish   = 0;     // as high as it asked to be: the keyboard may leave it less
    bool leaving  = false; // on its way out
    bool gone     = false; // its window has closed
    double leave_until = 0; // put away: its window has to close by then
    bool off = false;      // its window takes no touches (it is on its way out)
};

/** A page on its way in or out. */
struct page_move_t
{
    int kind = -1;       // of kite_motion_surface_v1.page; -1: none moves
    uint32_t serial = 0;
    bool answer = false; // the client waits for page_done
    tween_t time;
    std::shared_ptr<still_t> from;
    card_pose_t pose;    // where FROM starts (Back under a finger)
    bool posed  = false;
    double side = 1;     // which way it leaves
    double dim = 0, lift = 0; // how dark it was behind it under the finger, and its shadow
};

struct task_t
{
    const uint64_t id = next_id();
    std::weak_ptr<wf::toplevel_view_interface_t> view;
    std::shared_ptr<live_t> picture;
    motion_surface_t *motion = nullptr;

    std::string app_id, title, icon_file, chip;
    uint32_t colour = 0xf3f3f3;
    rect_t icon;              // where it was started from
    double started   = 0;     // waits for its window since then (0: no)
    bool seen        = false; // its window has been shown
    tween_t first;            // its first picture fades in over the plain page
    bool gone        = false; // the window has closed: a picture is all there is
    bool asked_to_close = false;
    bool kept        = false; // ended to save memory: a card of its last picture
    std::shared_ptr<still_t> last;
    std::string words;        // what the shell says on that card
    std::shared_ptr<drawn_t> note;

    // The pages below the one shown, the nearest last (null: only its colour).
    std::vector<std::shared_ptr<still_t>> below;
    std::shared_ptr<still_t> announced; // what page() found on the screen
    double announced_until = 0;
    page_move_t page;
    // After Back: the kept picture of the page below, until the real one is there.
    std::shared_ptr<still_t> cover;
    bool covered = false;
    double cover_until = 0;
    tween_t cover_off;

    // A window that cannot be as narrow as the phone.
    double least = 0;
    int reminded = 0;      // how often it was asked again for the same place
    int waited   = 0;      // and how often once more after a pause
    bool actual  = false;
    double zoom  = 1, pan_x = 0, pan_y = 0;
    wf::geometry_t place{0, 0, 0, 0};
    std::shared_ptr<wf::scene::view_2d_transformer_t> shrink;

    std::vector<std::unique_ptr<sheet_t>> sheets;
    std::shared_ptr<drawn_t> label, badge;
    std::string label_is;

    wayfire_toplevel_view window() const
    {
        auto v = view.lock();
        return v && v->is_mapped() ? wayfire_toplevel_view{v.get()} : wayfire_toplevel_view{nullptr};
    }

    uint32_t page_colour() const
    {
        // While its window fades in, the page it was started with stays.
        return motion && motion->colour_said && !first.running() ? motion->colour : colour;
    }
};

struct card_t
{
    enum use_t
    {
        ARRIVING, // to the whole screen
        LEAVING,  // Home, or out of sight
        PLACED,   // in Task view
        UNDER,    // stays where it is until another covers it
    };

    uint64_t task = 0;
    card_spring_t s;
    rect_t icon;            // the icon it comes from or goes to
    bool has_icon = false;
    use_t use     = PLACED;
    double label  = 0;      // the width its name has, in Task view
};

/** One of the shell's surfaces that is there all the time. */
struct panel_t
{
    std::weak_ptr<wf::view_interface_t> view;
    std::shared_ptr<live_t> picture;
    motion_surface_t *motion = nullptr;
    spring_t in;             // how much of it is on the screen
    spring_t rise;           // Start, pushed off upwards
    bool open   = false;     // where it is going, or is
    bool parked = false;     // its node is off
    bool above  = true;      // Start: over the cards
    page_move_t page;        // a page inside it on its way
    std::shared_ptr<still_t> announced; // what page() found on it

    bool there() const
    {
        return picture && !view.expired();
    }

    bool visible() const
    {
        return there() && ((in.value > 0) || open);
    }

    bool is(wayfire_view v) const
    {
        auto w = view.lock();
        return w && v && (w.get() == v.get());
    }
};

/** The keyboard for a field that stands at the foot of a panel (Start's search):
 *  the panel keeps its size and lays itself out above the keyboard in one go.
 *  On the screen the field and what is below it go there with the keyboard,
 *  over a list that stands still. */
struct typing_t
{
    std::weak_ptr<wf::view_interface_t> of; // that panel
    std::shared_ptr<still_t> before;        // as it was laid out before
    bool up = false, fresh = false;         // FRESH: it has laid itself out
    double was = -1, is = -1;               // the middle of the cursor, before and since
    double from = 0;                        // the keyboard's part when that was
    double until = 0;
    double top = 0;             // and where its line was as it said so
};

struct keyboard_t
{
    std::weak_ptr<wf::view_interface_t> view;
    motion_surface_t *motion = nullptr;
    std::shared_ptr<live_t> picture; // when its window has gone before it was down
    std::shared_ptr<wf::scene::view_2d_transformer_t> slide;
    double height = 0;
    spring_t in;
    bool up     = false;
    bool parked = false;
    bool for_app = false; // the app in front types; else a shade, Start or a card does
    // The app makes room in the same movement: its picture moves by what its
    // field needs to stay in sight, and when it has drawn itself in the new
    // size that fades in on the way.
    std::shared_ptr<still_t> before;
    uint64_t before_of = 0;
    bool before_short  = false; // BEFORE was drawn for the room above the keyboard
    bool fresh = false;         // the app has answered
    double room = 0;            // how far the page has moved up when the keyboard is up
    double caret_y = -1;        // where its cursor was before
    double from = 0;            // the part that was up when it said so: the way begins there
    double gone = 0;            // and so far the page had come by then
    double head = 0;            // BEFORE's title row, which does not move
    double until = 0;
    tween_t fade;

    /** 0 down, 1 up. */
    double part() const
    {
        return height > 0 ? std::clamp(in.value / height, 0.0, 1.0) : 0;
    }

    /** The same from FROM on: 0 there, 1 up. */
    double rest() const
    {
        return from < 0.99 ? std::clamp((part() - from) / (1 - from), 0.0, 1.0) : 1;
    }

    /** How far the page is up now, in both its pictures: the field is one, not two on their way past each other. */
    double went() const
    {
        if (up)
        {
            return gone + (room - gone) * rest();
        }

        if (before_short)
        {
            // Down: it stands until the app has drawn the longer page, whose upper part comes to sight.
            return fresh ? room * (from > 0.01 ? std::clamp(part() / from, 0.0, 1.0) : 0) : room;
        }

        return room * part();
    }
};

struct back_t
{
    enum kind_t
    {
        MENU,
        KEYBOARD,
        CARD, // a question of the shell's, the power menu
        PANEL,
        TASKS,
        SHEET,
        LEAVE,
        PAGE,
        QUIET,
        KEY,
    };

    bool on = false, left = true;
    kind_t kind = QUIET;
    spring_t in;
    double y = 0;
};

/** A finger in Task view. */
struct tap_t
{
    int id = -1;
    point_t from, now;
    uint64_t card = 0;
    bool swipe = false, scrolls = false;
    double scroll_from = 0;
    speed_t speed;
};

struct pinch_t
{
    std::map<int, point_t> at; // every finger there is
    bool on = false;
    double apart = 0, zoom = 1, pan_x = 0, pan_y = 0;
    point_t mid;
};

/** An app says itself what it is called, and a file's place is no name: the
 *  compositor would open whatever lies there, and wait for ever at a pipe. */
inline std::string icon_name(const task_t& t)
{
    return !t.icon_file.empty() ? t.icon_file : (t.app_id.find('/') == std::string::npos ? t.app_id : "");
}
}
}
