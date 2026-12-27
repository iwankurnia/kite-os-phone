// kite-overview: KiteOS's Task view (owner, 2026-12-22: "how gnome task viewer
// look and behave, please implement the same to our task viewer"), in place
// of Wayfire's `scale`. What GNOME does, what KiteOS takes from it and where it
// differs is in docs/notes/gnome-task-view.md.
//
// One movement: the desktop shrinks into a rounded card, its windows go from
// where they are to a place of their own on it, and the desktops beside it
// peek in at the sides. Three fingers up (or one from the screen's bottom
// edge) and it follows them; so do the desktops, sideways.
//
// How: nothing real is moved. On every screen one node, over the windows and
// under the taskbar, paints the whole picture: the wallpaper's and the windows'
// own pictures (kite-overview-picture.hpp) in the places kite-overview-layout.hpp
// works out. It is opaque, so Wayfire draws nothing below it. Shut, the picture
// is the desktop pixel for pixel, so it comes and goes unseen. A desktop is
// switched for real when its slide begins; the windows below jump, unseen.
//
// The shell (kiteshell/taskview.py) has the search field, the keyboard and
// the desktops' names. It hears of everything on kite-overview/watch:
//   {"event": "kite-overview", "state": "opening"|"open"|"closing"|"closed"}
//   {"event": "kite-overview", "state": "moved", "output-id": n}  the screen
//    with the search field went; it is on that one now, still open
//   {"event": "kite-overview/desktops", "map": [old index|null...],
//    "names": [...], "current": n}       desktops came, went or moved
//   {"event": "kite-overview/rename", "desktop": n, "x", "y", "width",
//    "height"}                            a click on a thumbnail's name, or a
//                                         right click on the thumbnail
// and asks (each answers the state: "open", "count", "current", "selected",
// "dragged", "matches", "windows"):
//   kite-overview/open {"output-id", "lift": px kept free at the foot,
//     "saving": bool, "follow": bool (a finger from the edge is still down)}
//   kite-overview/room {"lift", "saving"}   the same two, once it opens by itself
//   kite-overview/close, /state
//   kite-overview/filter {"text"}         search
//   kite-overview/select {"direction": left|right|up|down|next|prev}
//   kite-overview/activate, /close-selected
//   kite-overview/go {"desktop": n}, /step {"delta": n}
//   kite-overview/desktops {"names": [...]}  so many desktops, with these names
//     (null: none of its own); with "start": true only a compositor that has
//     not been told yet takes them (a shell that starts again reads the answer)
//   kite-overview/desktops {"desktop": n, "name": "..."} | {"close": n} | {}
//   kite-overview/add {"go": bool}        a new desktop at the end ("desktop")
//   kite-overview/desktop-picture {"x", "width", "height", "output-id"}
//     one desktop's windows as a PNG file, for the taskbar's flyout
//
// The desktops are the user's (owner, 2026-12-23: "it always show, dont
// automatically remove empty, can add new workspace even the previous is
// empty"): the row of thumbnails is always there, "New desktop" at its end adds
// one, the X on a thumbnail takes one away (its windows go to its neighbour),
// and nothing else changes how many there are. The shell writes them down.
//
// Battery: shut, it costs a comparison per touchpad swipe and touch, and
// nothing when a window opens or closes.
// Open and still, nothing is drawn: a frame is drawn only for something that
// moves or a window whose contents changed, and then only that place.
#include "kite-overview-draw.hpp"
#include "kite-overview-mark.hpp"
#include "kite-overview-parts.hpp"
#include "kite-taskview-touch.hpp"
#include "kite-touch-mark.hpp"

#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/input-device.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/per-output-plugin.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/move-drag-interface.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/common/util.hpp>
#include <wayfire/plugins/ipc/ipc-helpers.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/view-helpers.hpp>
#include <wayfire/view-transform.hpp>
#include <wayfire/window-manager.hpp>
#include <wayfire/workarea.hpp>
#include <wayfire/workspace-set.hpp>

#define KITE_HAVE_IPC
#include "kite-beat.hpp"

#include <linux/input-event-codes.h>
#include <sys/stat.h>

#include <cstdio>
#include <cstdlib>
#include <set>

namespace kite
{
namespace overview
{
namespace
{
constexpr double RING_W   = 3, RING_GAP = 3; // the keyboard's choice: a ring, and its distance
constexpr double NAME_PAD = 8;               // beside a desktop's name, in what lights up behind it
constexpr double GROW     = 5;               // px a picture grows on every side under the pointer
constexpr double DRAG_AT  = 8;               // px before a pressed picture comes along
constexpr double DRAG_ALPHA   = 0.85;
constexpr double LIFT         = 1.04;        // a picture a finger holds
constexpr float MINIMISED     = 0.6f;
constexpr double PIXEL_BUDGET = 24e6;        // pixels kept for the windows' pictures (96 MB)
constexpr uint32_t FLASH_MS   = 350;         // the flash of something a finger has grabbed
constexpr int SAVING_MS       = 200;         // Battery saver: a window's new contents at most this often
constexpr int MAX_PICTURE     = 1024;
constexpr int WARM_UP_MS      = 4000;
const std::string PILL_ID     = "kite-taskview-search"; // the search field's layer-shell namespace
const std::string PILL_TR     = "kite-overview";

const beat_time_t *the_time = nullptr; // while the plug-in is there

/** For looking at a movement frame by frame, KITE_OVERVIEW_SLOW=20 in the
 *  compositor's environment makes it all 20 times slower (tests/rig; never set
 *  in a real session). */
double slowly(double ms)
{
    static const int slow = [] ()
    {
        const char *text = getenv("KITE_OVERVIEW_SLOW");
        return std::clamp(text ? std::atoi(text) : 1, 1, 100);
    } ();
    return ms / slow;
}

/** The time everything moves by, in ms. What is drawn goes by the time of its
 *  frame instead (screen_t::now), or the steps would be uneven. */
ms_t clock_now()
{
    return slowly(the_time ? the_time->now() : wf::get_current_time());
}

rect_t to_rect(const wf::geometry_t& g)
{
    return {(double)g.x, (double)g.y, (double)g.width, (double)g.height};
}

wf::geometry_t to_box(const rect_t& r)
{
    const int x = (int)std::floor(r.x), y = (int)std::floor(r.y);
    return {x, y, (int)std::ceil(r.right()) - x, (int)std::ceil(r.bottom()) - y};
}

/** On whole pixels of a screen with SCALE pixels to one. */
rect_t snapped(const rect_t& r, double scale)
{
    auto s = [scale] (double v) { return std::round(v * scale) / scale; };
    const double x = s(r.x), y = s(r.y);
    return {x, y, std::max(1.0 / scale, s(r.w)), std::max(1.0 / scale, s(r.h))};
}
}

class overview_t;

/** Task view on one screen. */
struct screen_t : public wf::pointer_interaction_t
{
    overview_t *host = nullptr;
    wf::output_t *output = nullptr;
    wf::plugin_activation_data_t active;
    std::shared_ptr<picture_node_t> node; // while Task view is up
    wf::effect_hook_t hook;
    ms_t now = 0;                         // what the frame that is painted stands for (kite-beat.hpp)
    std::vector<item_ptr> items;          // bottom first
    std::unique_ptr<wallpaper_picture_t> wallpaper;
    wf::framebuffer_t icons;              // the wallpaper as it was, with the desktop's icons
    bool icons_kept = false, icons_due = false;
    rect_t laid_on;                       // the card the windows' places were worked out for
    glide_t cut;                          // the opening between two thumbnails (0 to 1)
    int cut_at = -1;
    bool whole = true;                    // all of it is drawn again next frame
    bool was_moving = false;              // the last frame was one of a movement: one more follows, at rest
    bool frozen = false;                  // a window was closed: the others wait
    wf::wl_timer<false> thaw;
    wf::framebuffer_t flat;               // Reduce motion: the picture that is faded in

    rect_t area() const
    {
        return to_rect(output->get_relative_geometry());
    }

    rect_t work() const
    {
        return to_rect(output->workarea->get_workarea());
    }

    wf::point_t corner() const
    {
        return wf::origin(output->get_layout_geometry());
    }

    void handle_pointer_enter(wf::pointf_t at) override;
    void handle_pointer_leave() override;
    void handle_pointer_motion(wf::pointf_t at, uint32_t ms) override;
    void handle_pointer_button(const wlr_pointer_button_event& ev) override;
    void handle_pointer_axis(const wlr_pointer_axis_event& ev) override;
};

struct hit_t
{
    enum what_t
    {
        NOTHING,
        WINDOW,
        CLOSE,
        CARD,
        THUMB,
        THUMB_CLOSE, // the X on a thumbnail
        THUMB_NAME,  // the name under it
        ADD,         // "New desktop"
    };

    what_t what = NOTHING;
    item_ptr item;
    int desk = -1; // its place in the row of desktops

    /** Something in the row of thumbnails. */
    bool in_row() const
    {
        return what >= THUMB;
    }

    bool same(const hit_t& o) const
    {
        return (what == o.what) && (item == o.item) && (desk == o.desk);
    }
};

class overview_t : public wf::plugin_interface_t, public wf::per_output_tracker_mixin_t<>,
    public wf::keyboard_interaction_t
{
  public:
    enum phase_t
    {
        SHUT,
        OPENING,
        OPEN,
        CLOSING,
    };

    void init() override
    {
        look = look_t::read();
        the_time = &beats.time;
        init_output_tracking();
        auto& core = wf::get_core();
        core.connect(&on_swipe_begin);
        core.connect(&on_swipe_update);
        core.connect(&on_swipe_end);
        core.connect(&on_edge);
        core.connect(&on_touch_down);
        core.connect(&on_touch_motion);
        core.connect(&on_touch_up);
        core.connect(&on_any_button);
        core.connect(&on_device_gone);
        core.connect(&on_pen_tip);
        core.connect(&on_pen_axis);
        core.connect(&on_pen_proximity);
        core.connect(&on_shield);
        core.connect(&on_other_wset);
        core.connect(&on_mapped);
        core.connect(&on_unmapped);
        core.connect(&on_pre_unmap);
        core.connect(&on_plugin);
        core.connect(&on_config);
        register_ipc();
        idle_tidy.run_once([this] () { tidy_now(); });
        warm_up.set_timeout(WARM_UP_MS, [this] () { warm(); });
    }

    /** Once, when the desktop has come up: what the first Task view would wait
     *  for in the middle of its movement (counted with "frames": 8 refreshes of
     *  15 missed on an Iris Xe that had never seen the shaders, 3 later on). */
    void warm()
    {
        if (phase == SHUT)
        {
            painter.warm();
            text_width(look.font, "Desktop 8");       // the fonts
            preview::app_name("org.kiteos.Files");    // the index of the apps
        }
    }

    void fini() override
    {
        warm_up.disconnect();
        finish();
        for (auto m : {"open", "room", "close", "state", "filter", "select", "activate", "close-selected", "go", "step",
                       "add", "desktops", "desktop-picture", "watch", "frames"})
        {
            ipc->unregister_method(std::string("kite-overview/") + m);
        }

        on_client_gone.disconnect();
        let_go_of_mouse();
        for (auto c : {(wf::signal::connection_base_t*)&on_swipe_begin, (wf::signal::connection_base_t*)&on_swipe_update,
                       (wf::signal::connection_base_t*)&on_swipe_end, (wf::signal::connection_base_t*)&on_edge,
                       (wf::signal::connection_base_t*)&on_touch_down, (wf::signal::connection_base_t*)&on_touch_motion,
                       (wf::signal::connection_base_t*)&on_touch_up, (wf::signal::connection_base_t*)&on_shield,
                       (wf::signal::connection_base_t*)&on_any_button, (wf::signal::connection_base_t*)&on_device_gone,
                       (wf::signal::connection_base_t*)&on_pen_tip, (wf::signal::connection_base_t*)&on_pen_axis,
                       (wf::signal::connection_base_t*)&on_pen_proximity,
                       (wf::signal::connection_base_t*)&on_other_wset,
                       (wf::signal::connection_base_t*)&on_mapped, (wf::signal::connection_base_t*)&on_unmapped,
                       (wf::signal::connection_base_t*)&on_pre_unmap,
                       (wf::signal::connection_base_t*)&on_plugin, (wf::signal::connection_base_t*)&on_config})
        {
            c->disconnect();
        }

        kite::touch::set_taken(false);
        idle_tidy.disconnect();
        idle_step.disconnect();
        idle_welcome.disconnect();
        idle_scan.disconnect();
        idle_look.disconnect();
        idle_finish.disconnect();
        idle_grid.disconnect();
        on_grid.disconnect();
        watchers.clear();
        fini_output_tracking();
        for (auto& view : wf::get_core().get_all_views())
        {
            if (is_pill(view))
            {
                view->get_transformed_node()->rem_transformer(PILL_TR);
            }
        }

        screens.clear();
        desks.clear();
        sheets.clear();
        painter.release();
        the_time = nullptr;
    }

    void handle_new_output(wf::output_t *output) override
    {
        auto s = std::make_unique<screen_t>();
        s->host   = this;
        s->output = output;
        s->active.name = "kite-overview";
        // The desktop is Task view's; the compositor's own keys (volume,
        // brightness, Super+W) go on working.
        // CUSTOM_RENDERER keeps vswitch from sliding over it: a switch asked for
        // by someone else happens at once, and the row follows (on_switched).
        s->active.capabilities = wf::CAPABILITY_MANAGE_DESKTOP | wf::CAPABILITY_CUSTOM_RENDERER;
        s->active.cancel = [this] () { finish(); };
        auto raw = s.get();
        s->hook  = [this, raw] () { on_frame(*raw); };
        output->connect(&on_moved);
        output->connect(&on_resized);
        output->connect(&on_workarea);
        output->connect(&on_minimised);
        output->connect(&on_switched);
        output->connect(&on_other_set);
        screens[output] = std::move(s);
        watch_grids();
        if (!desks.empty())
        {
            match_grids(count()); // (at once: another plug-in may bring windows back to it)
        }

        welcome(output);
    }

    /** Wayfire's stand-in while there is no screen at all: nobody sees it. */
    static bool is_stand_in(wf::output_t *output)
    {
        return std::string(output->handle->name) == "NOOP-1";
    }

    /** A screen that is new, or that got its windows back: as many desktops as
     *  the others, on the same one. Task view, when it is open, comes up there
     *  too. On the idle: Wayfire is still busy with it. */
    void welcome(wf::output_t *output)
    {
        newcomers.insert(output);
        settle_soon();
    }

    void settle_soon()
    {
        idle_welcome.run_once([this] () { settle_screens(); });
    }

    /** Screens have come or gone. */
    void settle_screens()
    {
        if (phase == CLOSING)
        {
            finish(); // (on its way out already)
        }

        if ((phase != SHUT) && std::all_of(screens.begin(), screens.end(), [] (auto& one) { return is_stand_in(one.first); }))
        {
            finish(); // no other one has come
        }

        if (phase == SHUT)
        {
            wf::output_t *old = nullptr;
            for (auto& [o, s] : screens)
            {
                old = newcomers.count(o) ? old : o;
            }

            held_over.reset();
            sync_desks();
            for (auto& [o, s] : screens)
            {
                if (old && newcomers.count(o))
                {
                    put_on(o->wset().get(), old->wset()->get_current_workspace().x);
                }
            }

            newcomers.clear();
            tidy_now();
            return;
        }

        // Task view stays (owner, 2026-12-24: "fix Task view closing when
        // unplugging a screen too"). The row is as it was; every screen's
        // windows, those that have just come over too, get their places in it.
        const int number = number_of(std::clamp((int)std::round(scroll.to), 0, (int)desks.size() - 1));
        match_grids(count());
        for (auto& [o, s] : screens)
        {
            put_on(o->wset().get(), number);
            if (!s->node && !is_stand_in(o) && !o->is_inhibited() && o->activate_plugin(&s->active))
            {
                raise(*s);
            }
        }

        for (auto& [o, s] : screens)
        {
            s->frozen = false; // (its thaw may have been called off with the screen that went)
        }

        newcomers.clear();
        if (home && is_stand_in(home))
        {
            // (a real one is there: not in a second, when Wayfire takes the stand-in away)
            for (auto& [o, s] : screens)
            {
                home = (s->node && !is_stand_in(o)) ? o : home;
            }

            home_went = true;
        }

        if (home_went)
        {
            // The search field, the thumbnails and the keys are here now.
            home_went = false;
            wf::get_core().seat->focus_output(home);
            tell_state("moved");
        }

        scan(true);
        for (auto& [o, s] : screens)
        {
            if (s->node)
            {
                arrange(*s, SETTLE_MS);
            }
        }

        regain();
        if (drag.item)
        {
            drag_to(drag.at);
        }

        refocus();
        look_under();
        kick(true);
        idle_tidy.run_once([this] () { tidy_now(); });
    }

    /** After a look at the windows: the one in the hand and the one with the
     *  ring may have gone to another screen meanwhile. Until they turn up
     *  there (whoever brings them may take its time) both are remembered. */
    void regain()
    {
        if ((phase != OPENING) && (phase != OPEN))
        {
            return;
        }

        if (drag.item && drag.item->gone && drag.item->view->is_mapped())
        {
            set_aside();
        }

        if (chosen_before)
        {
            choose_again();
        }

        if (held_over && carry_on(*held_over))
        {
            held_over.reset();
        }
    }

    /** The window that had the ring on the screen that went: it has it again
     *  when it is on the desktop in the middle here. */
    void choose_again()
    {
        const auto view = chosen_before;
        if (by_keys && selected.lock())
        {
            chosen_before = nullptr; // another one was chosen meanwhile
            return;
        }

        for (auto& i : shown_here())
        {
            if (i->view == view)
            {
                by_keys  = true;
                selected = i;
                i->hover.go(1, clock_now(), look.still ? 0 : HOVER_MS);
            }
        }

        for (auto& [o, s] : screens)
        {
            if (s->node && find_any(*s, view))
            {
                chosen_before = nullptr;
            }
        }
    }

    bool home_went = false;
    wayfire_toplevel_view chosen_before = nullptr; // compared only

    /** Before the screen goes: its windows are still on it, or on another one
     *  already (kite-screens may have heard of it first). */
    void handle_output_removed(wf::output_t *output) override
    {
        newcomers.erase(output);
        if (leader == output)
        {
            leader = nullptr;
        }

        const auto it = screens.find(output);
        if (it == screens.end())
        {
            return;
        }

        if (((phase == OPENING) || (phase == OPEN)) && it->second->node)
        {
            wait_for_another(output);
        }

        const bool others = std::any_of(screens.begin(), screens.end(),
            [output] (auto& one) { return (one.first != output) && one.second->node; });
        if ((phase != SHUT) && it->second->node && !others)
        {
            finish(); // the last one: there is nothing left to show it on
        }

        if (phase != SHUT)
        {
            leave_screen(*it->second);
        }

        screens.erase(output);
        beats.forget(output);
        if (home == output)
        {
            home = nullptr;
            if (phase != SHUT)
            {
                // The one Wayfire gives the windows and the keys to, if Task view is on it.
                home = wf::get_core().seat->get_active_output();
                home = (home == output) ? wf::get_core().output_layout->get_next_output(output) : home;
                for (auto& [o, s] : screens)
                {
                    if (!screens.count(home) || !screens.at(home)->node)
                    {
                        home = s->node ? o : home;
                    }
                }

                home_went = true;
            }
        }

        settle_soon();
    }

    /** The last screen with Task view on it goes. When one screen takes the
     *  other's place ("only this one" to "only that one", Super+P) Wayfire
     *  switches the old one off before it switches the new one on, with its
     *  stand-in between them: it waits there, where nobody sees it, until the
     *  idle knows whether another screen has come (settle_screens). */
    void wait_for_another(wf::output_t *going)
    {
        for (auto& [o, s] : screens)
        {
            if ((o != going) && s->node)
            {
                return;
            }
        }

        const int number = number_of(std::clamp((int)std::round(scroll.to), 0, (int)desks.size() - 1));
        match_grids(count());
        for (auto& [o, s] : screens)
        {
            if ((o != going) && !o->is_inhibited() && o->activate_plugin(&s->active))
            {
                put_on(o->wset().get(), number);
                raise(*s);
            }
        }
    }

    /** Lets go of everything that is on S, which goes while Task view is open. */
    void leave_screen(screen_t& s)
    {
        again.disconnect(); // (it may be about this one)
        if (drag.item && (drag.from == &s))
        {
            // The window in the hand goes over to another screen with the
            // others, and is picked up again there (regain).
            set_aside();
        } else if (drag.over == &s)
        {
            drag.over = nullptr;
            drag.desk = drag.before = -1;
            drag.on_strip = drag.on_add = false;
        }

        auto here = [&s] (const item_ptr& item)
        {
            return item && (std::find(s.items.begin(), s.items.end(), item) != s.items.end());
        };
        if (here(selected.lock()))
        {
            chosen_before = by_keys ? selected.lock()->view : nullptr;
            selected.reset();
            by_keys = false;
        }

        if (here(hovered.lock()))
        {
            hovered.reset();
        }

        if (here(pressed.item) || (pointer_on == &s))
        {
            pressed = {};
        }

        if (here(touch_hit.item) || (touch_on == &s))
        {
            touch_hold.disconnect();
            touch_on  = nullptr;
            touch_hit = {};
        }

        if (pointer_on == &s)
        {
            pointer_on = nullptr;
            linger.disconnect();
        }

        if (s.node)
        {
            put_away(s);
        }
    }

    // ------------------------------------------------- opening and closing --

    /** Brings Task view up, all the way or as far as a gesture says. */
    bool open(wf::output_t *on, bool gesture)
    {
        const auto now = clock_now();
        if (phase != SHUT)
        {
            if (phase == CLOSING)
            {
                phase = OPENING;
                idle_tidy.run_once([this] () { tidy_now(); }); // what was closed meanwhile
                for (auto& [o, s] : screens)
                {
                    if (s->wallpaper && s->icons_kept)
                    {
                        s->wallpaper->spoil(); // it may have the icons back by now
                    }
                }

                tell_state("opening");
                refocus();
            }

            if (!gesture)
            {
                open_to(1, now, OPEN_MS, OUT_SINE);
            }

            return true;
        }

        home = on ? on : wf::get_core().seat->get_active_output();
        if (home && is_stand_in(home))
        {
            // Wayfire keeps it for a second after a real screen is back.
            for (auto& [o, s] : screens)
            {
                home = is_stand_in(o) ? home : o;
            }
        }

        if (!home || !screens.count(home) || home->is_inhibited() || is_stand_in(home))
        {
            home = nullptr;
            return false;
        }

        if (!free_to_open(*screens[home]))
        {
            home = nullptr; // (a window that is being moved stays in Wayfire's hand)
            return false;
        }

        const auto held = take_drag();
        for (auto& [o, s] : screens)
        {
            make_way(o);
        }

        if (!home->activate_plugin(&screens[home]->active))
        {
            home = nullptr;
            return false;
        }

        look = look_t::read();
        text.clear();
        selected.reset();
        hovered.reset();
        by_keys = false;
        phase   = OPENING;
        progress.jump(0);
        fade.jump(look.still ? 0 : 1);
        sync_desks();
        scroll.jump(current_place());
        add_share.jump(count() < MOST_DESKTOPS ? 1 : 0);
        add_hover.jump(0);
        row_shift.jump(0);
        wf::get_core().connect(&on_title);
        for (auto& [o, s] : screens)
        {
            if ((o == home) || (!is_stand_in(o) && o->activate_plugin(&s->active)))
            {
                raise(*s);
            }
        }

        if (held)
        {
            carry_on(*held);
        }

        place_pill();
        if (!gesture)
        {
            open_to(1, now, OPEN_MS, OUT_SINE);
        }

        tell_state("opening");
        refocus(); // the keys are Task view's from now on, not of the window under the picture
        kick(true);
        return true;
    }

    /** Back to the desktop; TARGET's window comes to the front. */
    void close(wayfire_toplevel_view target = nullptr)
    {
        if ((phase == SHUT) || ((phase == CLOSING) && !target))
        {
            return;
        }

        const auto now = clock_now();
        drop_nothing();
        let_go_sideways();
        if (updown.active())
        {
            progress.jump(updown.at());
            updown = {};
        }

        three = edge = false;
        phase = CLOSING;
        open_to(0, now, CLOSE_MS, OUT_QUAD);
        set_hover(nullptr);
        set_hot({});
        selected.reset();
        by_keys = false;
        tell_state("closing");
        if (target)
        {
            wf::get_core().default_wm->focus_raise_view(target);
            scan(false);
        }

        for (auto& [o, s] : screens)
        {
            s->thaw.disconnect();
            set_quality(*s);
        }

        refocus();
        kick(true);
    }

    bool shut() const
    {
        return phase == SHUT;
    }

  private:
    phase_t phase = SHUT;
    wf::output_t *home = nullptr; // the screen with the search field and the thumbnails
    std::map<wf::output_t*, std::unique_ptr<screen_t>> screens;
    std::vector<desk_ptr> desks;  // left to right, those that are leaving too
    beats_t beats; // every screen's frames
    wf::wl_timer<false> warm_up;
    look_t look;
    painter_t painter;
    /** The small drawings for one scale (two screens may have two). */
    struct sheet_t
    {
        std::map<std::string, stamp_t> icons; // of the apps, while Task view is up
        stamp_t closes[3], small_closes[3];   // on the windows, on the thumbnails
    };
    std::map<int, sheet_t> sheets;

    sheet_t& sheet(double scale)
    {
        return sheets[(int)std::lround(scale * 120)];
    }

    glide_t progress; // 0 the desktop, 1 Task view
    glide_t scroll;   // the desktop in the middle, by place
    glide_t add_share, add_hover; // "New desktop": how much of its place it has (none with nine), its hover
    glide_t row_shift;            // the row is held where it was for the next click
    stamp_t add_label;
    std::string add_drawn;
    hit_t hot;                    // what the pointer is on in the row (its place may be old)
    std::weak_ptr<desk_t> hot_desk;
    std::vector<desk_ptr> doomed; // taken away by the user, still there while something slides
    bool told = false;            // the shell has said what desktops there are
    glide_t fade;     // Reduce motion: the whole picture
    double lift = 0;
    bool saving = false;
    std::string text; // the search
    std::weak_ptr<item_t> hovered, selected;
    bool by_keys = false;     // the keyboard was last: its choice has the ring
    ms_t pointer_moved = 0;
    screen_t *pointer_on = nullptr;
    wf::pointf_t pointer_at{0, 0};
    hit_t pressed;
    wf::pointf_t pressed_at{0, 0};
    uint32_t pressed_button = 0;
    close_look_t close_look = CLOSE_REST;
    ms_t wheel_at = 0;
    wf::wl_timer<false> linger, later, row_rest;
    wf::wl_idle_call idle_tidy, idle_scan, idle_look, idle_finish; // (one each: a second call replaces the first)

    swipe_t updown, sideways;
    swipe_lock_t lock;
    bool three = false; // a three-finger swipe is under way
    bool edge  = false; // a finger from the bottom edge opens it

    struct drag_t
    {
        item_ptr item;
        screen_t *from = nullptr;
        double w = 0, h = 0, gx = 0, gy = 0; // its size when it was picked up, and where it is held (0 to 1)
        wf::pointf_t at{0, 0};               // the pointer or finger, in the layout
        glide_t size;
        ms_t flash = 0;
        bool finger   = false;
        bool carried  = false;               // it was in the air already when Task view opened
        // what it is over: a desktop on a screen, or between two thumbnails
        screen_t *over = nullptr;
        int desk = -1, before = -1;
        bool on_strip = false, on_add = false;
    } drag;

    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::set<wf::ipc::client_interface_t*> watchers;

    friend struct screen_t;

    // -------------------------------------------------------------- state --

    double open_at(ms_t now) const
    {
        return updown.active() ? updown.at() : (look.still ? ((phase == SHUT) ? 0.0 : 1.0) : progress.at(now));
    }

    double scroll_at(ms_t now) const
    {
        return sideways.active() ? sideways.at() : scroll.at(now);
    }

    void open_to(double to, ms_t now, int ms, curve_t curve)
    {
        if (look.still)
        {
            fade.go(to, now, FADE_MS, LINEAR);
            progress.jump(to);
        } else
        {
            progress.go(to, now, ms, curve);
        }
    }

    bool settled(ms_t now) const
    {
        return (phase == OPEN) && !scroll.running(now) && !sideways.active() && !updown.active();
    }

    /** Where place INDEX of the row is, in desktops, while some come or go. */
    double place_x(double index, ms_t now) const
    {
        double x = 0;
        const int whole = (int)std::floor(index);
        for (int i = 0; i < whole; i++)
        {
            x += (i < (int)desks.size()) ? desks[i]->share.at(now) : 1.0;
        }

        const double part = index - whole;
        return x + part * ((whole < (int)desks.size()) && (whole >= 0) ? desks[whole]->share.at(now) : 1.0);
    }

    double offset(int place, ms_t now) const
    {
        return place_x(place, now) - place_x(scroll_at(now), now);
    }

    int place_of(const desk_ptr& d) const
    {
        for (size_t i = 0; i < desks.size(); i++)
        {
            if (desks[i] == d)
            {
                return i;
            }
        }

        return -1;
    }

    /** The compositor's number of the desktop at PLACE (those leaving have none).
     *  A place that was kept for a while may be past the end by now. */
    int number_of(int place) const
    {
        int n = 0;
        for (int i = 0; i < std::min(place, (int)desks.size()); i++)
        {
            n += desks[i]->leaving ? 0 : 1;
        }

        return n;
    }

    int place_of_number(int number) const
    {
        for (size_t i = 0; i < desks.size(); i++)
        {
            if (!desks[i]->leaving && (number-- == 0))
            {
                return i;
            }
        }

        return std::max(0, (int)desks.size() - 1);
    }

    int count() const
    {
        return number_of(desks.size());
    }

    static wf::output_t *any_output()
    {
        auto o = wf::get_core().seat->get_active_output();
        auto all = wf::get_core().output_layout->get_outputs();
        return o ? o : (all.empty() ? nullptr : all.front());
    }

    int current_number() const
    {
        auto o = home ? home : any_output();
        return o ? o->wset()->get_current_workspace().x : 0;
    }

    int current_place() const
    {
        return place_of_number(current_number());
    }

    /** The row of thumbnails is on the screen with the search field. */
    bool has_strip(const screen_t& s) const
    {
        return s.output == home;
    }

    void kick(bool all)
    {
        for (auto& [o, s] : screens)
        {
            if (s->node)
            {
                s->whole |= all;
                o->render->schedule_redraw();
            }
        }
    }

    void refocus()
    {
        wf::scene::update(wf::get_core().scene(), wf::scene::update_flag::REFOCUS);
    }

    // ----------------------------------------------------------- the desks --

    // Every screen's windows are in a workspace set. The row of desktops is
    // this plug-in's (desks), and every set is made to match it: a new screen's
    // set starts with one desktop, and nothing may be read back from that. A set
    // may be on no screen (Wayfire's preserve-output keeps the one of a screen
    // that was unplugged; KiteOS moves its windows to the other screens instead).

    static std::vector<wf::workspace_set_t*> sets()
    {
        std::vector<wf::workspace_set_t*> out;
        for (auto& set : wf::workspace_set_t::get_all())
        {
            out.push_back(set.get());
        }

        return out;
    }

    /** How wide one desktop of SET is (0: it was never on a screen). */
    static int width_of(wf::workspace_set_t *set)
    {
        if (auto o = set->get_attached_output())
        {
            return o->get_relative_geometry().width;
        }

        const auto last = set->get_last_output_geometry();
        return last ? last->width : 0;
    }

    /** SET shows desktop NUMBER from now on, at once. */
    void put_on(wf::workspace_set_t *set, int number)
    {
        const auto ws = set->get_current_workspace();
        if ((ws.x != number) && (number >= 0) && (number < set->get_workspace_grid_size().width) && width_of(set))
        {
            ours = true;
            set->set_workspace({number, ws.y});
            ours = false;
        }
    }

    bool ours = false; // the switch under way is this plug-in's own

    /** The row as it is, without those that are leaving, and every set of
     *  windows made as wide. It never gets shorter here. */
    void sync_desks()
    {
        const bool first = desks.empty();
        desks.erase(std::remove_if(desks.begin(), desks.end(), [] (auto& d) { return d->leaving; }), desks.end());
        int n = std::max<int>(1, desks.size());
        for (auto set : sets())
        {
            if (first)
            {
                n = std::max(n, set->get_workspace_grid_size().width);
            }

            for (auto& v : set->get_views(wf::WSET_MAPPED_ONLY))
            {
                n = (counts(v) && width_of(set)) ? std::max(n, number_for(set, v) + 1) : n;
            }
        }

        while ((int)desks.size() < n)
        {
            desks.push_back(std::make_shared<desk_t>());
        }

        for (auto& d : desks)
        {
            d->share.jump(1);
        }

        match_grids(n);
    }

    /** Every set of windows gets N desktops. */
    void match_grids(int n)
    {
        for (auto set : sets())
        {
            const auto grid = set->get_workspace_grid_size();
            if (grid.width != n)
            {
                ours = true;
                set->set_workspace_grid_size({n, std::max(1, grid.height)});
                ours = false;
            }
        }
    }

    /** The desktop VIEW is on (from where it will be, not where it was last
     *  drawn: a switch of desktop moves windows a moment later). */
    static int number_for(wf::workspace_set_t *set, wayfire_toplevel_view view)
    {
        const auto g    = view->get_pending_geometry();
        const int width = std::max(1, width_of(set));
        const int x     = set->get_current_workspace().x + (int)std::floor((g.x + g.width / 2.0) / width);
        return std::clamp(x, 0, std::max(0, set->get_workspace_grid_size().width - 1));
    }

    static int number_for(wf::output_t *o, wayfire_toplevel_view view)
    {
        return number_for(o->wset().get(), view);
    }

    static bool counts(wayfire_toplevel_view view)
    {
        return view->is_mapped() && !view->parent && (view->role == wf::VIEW_ROLE_TOPLEVEL);
    }

    /** Desktops can come and go now: nothing slides between them. */
    bool may_change() const
    {
        if (drag.item || sideways.active() || (phase == CLOSING) || scroll.running(clock_now()))
        {
            return false;
        }

        for (auto& [o, s] : screens)
        {
            if (o->is_plugin_active("vswitch") || o->is_plugin_active("vswipe") || o->is_plugin_active("expo"))
            {
                return false;
            }
        }

        return true;
    }

    /** Takes away the desktops the user closed, as soon as nothing slides. */
    void tidy_now()
    {
        if (screens.empty() || (doomed.empty() && !desks.empty()) || !may_change())
        {
            return; // asked again when that is over
        }

        if (phase == SHUT)
        {
            sync_desks();
        }

        std::vector<int> gone;
        for (auto& d : doomed)
        {
            if ((place_of(d) >= 0) && !d->leaving)
            {
                gone.push_back(number_of(place_of(d)));
            }
        }

        doomed.clear();
        const auto plan = without(count(), gone);
        if (!same(plan, count()))
        {
            apply(plan);
        }
    }

    bool is_doomed(int number) const
    {
        return std::find(doomed.begin(), doomed.end(), desks[place_of_number(number)]) != doomed.end();
    }

    /** Takes desktop NUMBER away; its windows go to the one before it (the
     *  first one's to the next). False for the last one there is. */
    bool close_desktop(int number)
    {
        if ((number < 0) || (number >= count()) || is_doomed(number))
        {
            return false;
        }

        std::vector<int> gone{number};
        for (int i = 0; i < count(); i++)
        {
            if (is_doomed(i))
            {
                gone.push_back(i);
            }
        }

        if ((int)gone.size() >= count())
        {
            return false;
        }

        doomed.push_back(desks[place_of_number(number)]);
        if ((phase == SHUT) && (current_number() == number))
        {
            // The one on screen, from the desktop: its windows go along with
            // the slide to the neighbour, and it goes when that is over.
            const auto plan = without(count(), gone);
            const int to    = plan[place_in(plan, number)];
            for (auto set : sets())
            {
                for (auto& v : set->get_views())
                {
                    if (!v->parent && !v->sticky && (number_for(set, v) == number))
                    {
                        shift(v, (to - number) * width_of(set));
                    }
                }
            }

            go_to(place_of_number(to));
        }

        tidy_now();
        return true;
    }

    /** A new desktop at the end: its number, or -1 when there are as many as
     *  there may be. */
    int add_desktop()
    {
        if (phase == SHUT)
        {
            sync_desks();
        }

        if (count() >= MOST_DESKTOPS)
        {
            return -1;
        }

        apply(insert(count(), count()));
        return count() - 1;
    }

    /** Makes the desktops PLAN: their windows go with them, nothing on the
     *  screen moves but what has to. */
    void apply(const std::vector<int>& plan)
    {
        const auto now = clock_now();
        const int was  = count(), before = current_number();
        const int after = place_in(plan, before);
        std::vector<int> place(was, -1);
        for (int i = 0; i < (int)plan.size(); i++)
        {
            if (plan[i] >= 0)
            {
                place[plan[i]] = i;
            }
        }

        for (auto wset : sets())
        {
            const int width  = width_of(wset);
            const int height = std::max(1, wset->get_workspace_grid_size().height);
            const int cur    = wset->get_current_workspace().x;
            std::vector<std::pair<wayfire_toplevel_view, int>> moves;
            for (auto& v : wset->get_views())
            {
                if (v->parent || v->sticky)
                {
                    continue;
                }

                const int n = std::min(number_for(wset, v), was - 1);
                const int to = (place[n] >= 0) ? place[n] : place_in(plan, n);
                if (to != n)
                {
                    moves.push_back({v, (to - n) * width});
                }
            }

            // Room for the windows first, then the windows, then the desktop
            // on screen, and the desktops that are not wanted any more last.
            ours = true;
            wset->set_workspace_grid_size({std::max(was, (int)plan.size()), height});
            ours = false;
            for (auto& [v, dx] : moves)
            {
                shift(v, dx);
            }

            put_on(wset, (cur == before) ? after : place_in(plan, cur));
            if (was > (int)plan.size())
            {
                ours = true;
                wset->set_workspace_grid_size({(int)plan.size(), height});
                ours = false;
            }
        }

        // The row: the old ones that go stay in their places while those close.
        const int glide   = look.still ? 0 : SETTLE_MS;
        const auto middle = (phase == SHUT) ? nullptr : desks[std::min((int)desks.size() - 1,
            std::max(0, (int)std::round(scroll.to)))];
        std::vector<desk_ptr> row;
        size_t next = 0; // in desks
        auto live_until = [&] (int number)
        {
            // the old desktops before NUMBER that are not in the plan
            while ((next < desks.size()) && (desks[next]->leaving || (number_of(next) < number)))
            {
                auto d = desks[next];
                if ((phase != SHUT) && std::find(row.begin(), row.end(), d) == row.end())
                {
                    if (!d->leaving)
                    {
                        d->share.go(0, now, glide, OUT_QUAD);
                        gone_soon.insert(d);
                    }

                    row.push_back(d);
                }

                next++;
            }
        };
        std::vector<desk_ptr> old;
        for (int i = 0; i < was; i++)
        {
            old.push_back(desks[place_of_number(i)]);
        }

        for (int from : plan)
        {
            if (from >= 0)
            {
                live_until(from);
                row.push_back(old[from]);
                next = std::max(next, (size_t)place_of(old[from]) + 1);
            } else
            {
                auto d = std::make_shared<desk_t>();
                if (phase != SHUT)
                {
                    d->share.jump(look.still ? 1 : 0);
                    d->share.go(1, now, SETTLE_MS, OUT_QUAD);
                }

                row.push_back(d);
            }
        }

        live_until(was);
        for (auto& d : gone_soon)
        {
            d->leaving = true;
        }

        gone_soon.clear();
        desks = std::move(row);
        if (phase != SHUT)
        {
            const int p = place_of(middle);
            if ((p >= 0) && !middle->leaving)
            {
                // (it may be on its way: then it goes on from where it is)
                const double moved = p - std::round(scroll.to);
                scroll.from += moved;
                scroll.to   += moved;
            } else
            {
                // The one in the middle goes: its neighbour takes its place.
                scroll.jump((p >= 0) ? p : current_place());
                scroll.go(current_place(), now, glide, OUT_QUAD);
            }

            add_share.go((count() < MOST_DESKTOPS) ? 1 : 0, now, glide, OUT_QUAD);
            scan(true);
            idle_look.run_once([this] () { look_under(); });
            kick(true);
        }

        tell_desktops(plan);
    }

    void tell_desktops(const std::vector<int>& plan)
    {
        nlohmann::json event;
        event["event"]   = "kite-overview/desktops";
        event["map"]     = nlohmann::json::array();
        for (int i : plan)
        {
            event["map"].push_back((i >= 0) ? nlohmann::json(i) : nlohmann::json(nullptr));
        }

        event["names"]   = names_json();
        event["current"] = current_number();
        tell(event);
    }

    std::set<desk_ptr> gone_soon;

    static void shift(wayfire_toplevel_view view, int dx)
    {
        for (auto& v : view->enumerate_views(false))
        {
            const auto g = v->get_pending_geometry();
            v->move(g.x + dx, g.y);
        }
    }

    nlohmann::json names_json() const
    {
        auto list = nlohmann::json::array();
        for (auto& d : desks)
        {
            if (!d->leaving)
            {
                list.push_back(d->name.empty() ? nlohmann::json(nullptr) : nlohmann::json(d->name));
            }
        }

        return list;
    }

    /** To the desktop at PLACE: the row slides there (MS, 0 for GNOME's own
     *  time), the desktop itself is switched at once. */
    void go_to(int place, int ms = SWITCH_MS, curve_t curve = OUT_CUBIC)
    {
        place = std::clamp(place, 0, std::max(0, (int)desks.size() - 1));
        while ((place > 0) && desks[place]->leaving)
        {
            place--;
        }

        const auto now   = clock_now();
        const int number = number_of(place);
        if (phase == SHUT)
        {
            ours = true;
            for (auto& [o, s] : screens)
            {
                o->wset()->request_workspace({number, o->wset()->get_current_workspace().y});
            }

            ours = false;
            return;
        }

        let_go_sideways(); // fingers still down: this is what counts now

        scroll.from = scroll_at(now); // (after a swipe: from where the fingers left it)
        scroll.to   = place;
        scroll.start = now;
        scroll.ms    = look.still ? 0 : ms;
        scroll.curve = curve;
        for (auto& [o, s] : screens)
        {
            put_on(o->wset().get(), number);
        }

        set_hover(nullptr);
        set_hot({});
        selected.reset();
        idle_scan.run_once([this] () { scan(true); });
        kick(true);
    }

    // -------------------------------------------------------- the pictures --

    /** Puts Task view's node on a screen. */
    void raise(screen_t& s)
    {
        auto o = s.output;
        s.node = std::make_shared<picture_node_t>();
        s.node->output = o;
        s.node->bbox   = [o] () { return o->get_relative_geometry(); };
        s.node->opaque = [this] () { return !look.still || (fade.at(clock_now()) >= 1); };
        s.node->wants_keyboard = [this] () { return (phase == OPENING) || (phase == OPEN); };
        s.node->pointer  = &s;
        s.node->keyboard = this;
        auto raw = &s;
        s.node->paint = [this, raw] (const wf::render_target_t& t, const wf::region_t& d) { paint(*raw, t, d); };
        s.wallpaper = wallpaper_of(s);
        s.whole  = true;
        s.now    = clock_now();
        s.frozen = false;
        s.items.clear();
        s.cut.jump(0);
        s.cut_at = -1;
        scan_screen(s, false);
        wf::scene::add_front(o->node_for_layer(wf::scene::layer::WORKSPACE), s.node);
        // A full-screen app has put the taskbar's layer away.
        wf::scene::set_node_enabled(o->node_for_layer(wf::scene::layer::TOP), true);
        o->render->add_effect(&s.hook, wf::OUTPUT_EFFECT_PRE);
        wf::scene::damage_node(s.node, s.node->get_bounding_box());
    }

    std::unique_ptr<wallpaper_picture_t> wallpaper_of(screen_t& s)
    {
        auto raw = &s;
        return std::make_unique<wallpaper_picture_t>(s.output, [this, raw] ()
        {
            // The shell takes the desktop's icons away as Task view opens: what
            // was there before is kept and faded out over the new picture.
            if ((phase == OPENING) && !raw->icons_kept)
            {
                raw->icons_due = true;
            }

            raw->whole = true;
            raw->output->render->schedule_redraw();
        });
    }

    /** Takes everything down at once. */
    void finish()
    {
        idle_finish.disconnect();
        if (phase == SHUT)
        {
            return;
        }

        phase = SHUT;
        let_go_of_mouse();
        scroll.jump(scroll.to); // (nothing slides any more: desktops may come and go)
        last_click = {};
        drag  = {};
        touch_forget();
        updown   = {};
        sideways = {};
        three    = edge = false;
        linger.disconnect();
        later.disconnect();
        row_rest.disconnect();
        again.disconnect();
        idle_scan.disconnect();
        idle_look.disconnect();
        on_title.disconnect();
        on_parent.disconnect();
        hovered.reset();
        selected.reset();
        set_hot({});
        pressed = {};
        pointer_on = nullptr;
        for (auto& [o, s] : screens)
        {
            if (!s->node)
            {
                continue;
            }

            put_away(*s);
        }

        held_over.reset();
        chosen_before = nullptr;
        home_went     = false;

        restyle();
        home = nullptr;
        lift = 0;
        sync_desks();
        pill_alpha(0);
        tell_state("closed");
        refocus();
        idle_tidy.run_once([this] () { tidy_now(); });
    }

    /** Takes Task view's picture off one screen. */
    void put_away(screen_t& s)
    {
        auto o = s.output;
        o->render->rem_effect(&s.hook);
        if (s.was_moving)
        {
            s.was_moving = false;
            beats.of(o).end();
        }

        wf::scene::damage_node(s.node, s.node->get_bounding_box());
        wf::scene::remove_child(s.node);
        s.node = nullptr;
        wf::scene::set_node_enabled(o->node_for_layer(wf::scene::layer::TOP), false);
        s.thaw.disconnect();
        s.items.clear();
        s.wallpaper = nullptr;
        forget_icons(s);
        if (s.flat.fb != (uint32_t)-1)
        {
            OpenGL::render_begin();
            s.flat.release();
            OpenGL::render_end();
        }

        o->deactivate_plugin(&s.active);
    }

    static void forget_icons(screen_t& s)
    {
        if (s.icons.fb != (uint32_t)-1)
        {
            OpenGL::render_begin();
            s.icons.release();
            OpenGL::render_end();
        }

        s.icons_kept = s.icons_due = false;
    }

    // --------------------------------------------------------- the windows --

    void scan(bool animate)
    {
        for (auto& [o, s] : screens)
        {
            if (s->node)
            {
                scan_screen(*s, animate);
            }
        }
    }

    /** Which windows there are, and where: what is known already is kept. */
    void scan_screen(screen_t& s, bool animate)
    {
        const auto now  = clock_now();
        auto o = s.output;
        const int width = o->get_relative_geometry().width;
        const int cur   = o->wset()->get_current_workspace().x;
        auto views = o->wset()->get_views(wf::WSET_MAPPED_ONLY | wf::WSET_SORT_STACKING);
        std::vector<item_ptr> found;
        bool changed = false;
        for (auto it = views.rbegin(); it != views.rend(); ++it)
        {
            auto v = *it;
            if (!counts(v))
            {
                continue;
            }

            const int number = number_for(o, v);
            for (int n = 0; n < count(); n++)
            {
                if (!v->sticky && (n != number))
                {
                    continue;
                }

                auto desk = desks[place_of_number(n)];
                auto item = find(s, v, desk);
                const bool fresh = !item;
                if (!fresh && (item->desk != desk))
                {
                    // Something else moved it to another desktop: it appears
                    // there, and the windows it left close up. (One that was
                    // dragged has its desktop already.)
                    item->desk = desk;
                    item->slot = {};
                    item->hover.jump(0);
                    if (animate && !look.still)
                    {
                        item->pop.jump(0);
                        item->pop.go(1, now, APPEAR_MS, OUT_CUBIC);
                    }

                    changed = true;
                }

                if (fresh)
                {
                    item = std::make_shared<item_t>();
                    item->view = v;
                    item->keep = v->shared_from_this();
                    item->desk = desk;
                    changed    = true;
                    v->connect(&on_parent);
                }

                changed |= update(s, *item, v->sticky ? 0 : (cur - n) * width);
                if (fresh)
                {
                    item->hidden = !matches(v->get_title(), v->get_app_id(), text);
                    if (animate && !look.still)
                    {
                        item->pop.jump(0);
                        item->pop.go(1, now, APPEAR_MS, OUT_CUBIC);
                    }

                    item->alpha.jump(item->hidden ? 0 : 1);
                }

                found.push_back(item);
            }
        }

        // What has closed fades where it is.
        for (auto& old : s.items)
        {
            if (std::find(found.begin(), found.end(), old) != found.end())
            {
                continue;
            }

            if (!old->gone)
            {
                old->gone = true;
                changed   = true;
                for (auto& p : old->parts)
                {
                    p.picture->freeze();
                }

                old->alpha.go(0, now, (animate && !look.still && !old->view->is_mapped()) ? HOVER_MS : 0);
            }

            if (old->alpha.running(now))
            {
                found.push_back(old);
            }
        }

        s.items = std::move(found);
        const bool arrived = std::any_of(s.items.begin(), s.items.end(), [&] (auto& i) { return i->slot.empty(); });
        if (changed && (!s.frozen || arrived || !animate))
        {
            s.frozen = false;
            arrange(s, animate ? SETTLE_MS : 0);
        }

        set_quality(s);
        s.whole = true;
        o->render->schedule_redraw();
    }

    static item_ptr find(screen_t& s, wayfire_toplevel_view v, const desk_ptr& desk)
    {
        for (auto& i : s.items)
        {
            // (a window that was moved to another desktop keeps its picture)
            if (!i->gone && (i->view == v) && ((i->desk == desk) || !v->sticky))
            {
                return i;
            }
        }

        return nullptr;
    }

    /** The window's parts and its real place; DX is what lies between its own
     *  desktop and the one on screen. True when its shape has changed. */
    bool update(screen_t& s, item_t& item, int dx)
    {
        auto family = item.view->enumerate_views();
        std::vector<item_t::part_t> parts;
        rect_t all;
        std::vector<rect_t> places;
        for (auto it = family.rbegin(); it != family.rend(); ++it)
        {
            auto v = *it;
            const auto g = to_rect(v->get_pending_geometry()).moved(-dx, 0);
            std::shared_ptr<window_picture_t> picture;
            for (auto& p : item.parts)
            {
                if (p.picture->view == v)
                {
                    picture = p.picture;
                }
            }

            if (!picture)
            {
                auto raw_item = &item;
                auto raw_s    = &s;
                picture = std::make_shared<window_picture_t>(v, [this, raw_item, raw_s] ()
                {
                    contents_changed(*raw_s, *raw_item);
                });
            }

            parts.push_back({picture, g});
            if (all.empty())
            {
                all = g;
            } else
            {
                const double x = std::min(all.x, g.x), y = std::min(all.y, g.y);
                all = {x, y, std::max(all.right(), g.right()) - x, std::max(all.bottom(), g.bottom()) - y};
            }
        }

        for (auto& p : parts)
        {
            p.at = p.at.moved(-all.x, -all.y);
        }

        const bool changed = (item.real.w != all.w) || (item.real.h != all.h) ||
            (item.minimised != item.view->minimized) || (item.parts.size() != parts.size());
        item.parts     = std::move(parts);
        item.real      = all;
        item.minimised = item.view->minimized;
        return changed;
    }

    /** Lays the windows out on their cards; they take MS to get there. */
    void arrange(screen_t& s, int ms)
    {
        const auto now = clock_now();
        const auto f   = frame_of(s);
        s.laid_on = f.card;
        for (auto& d : desks)
        {
            std::vector<item_ptr> here;
            std::vector<rect_t> real;
            for (auto& i : s.items)
            {
                if ((i->desk == d) && !i->hidden && !i->gone)
                {
                    here.push_back(i);
                    real.push_back(i->real);
                }
            }

            const auto places = spread(real, s.work(), f.card);
            for (size_t n = 0; n < here.size(); n++)
            {
                auto& i = *here[n];
                i.icon  = places.icon;
                if (i.slot.empty())
                {
                    i.put(places.slots[n]);
                } else
                {
                    i.settle_at(places.slots[n], now, look.still ? 0 : ms);
                }
            }
        }

        s.whole = true;
        s.output->render->schedule_redraw();
    }

    /** Battery saver: a window that keeps drawing (a film) gets its next turn
     *  only after a while; one that does not costs nothing either way. */
    void doze(window_picture_t& picture)
    {
        picture.rest();
        if (!later.is_connected())
        {
            later.set_timeout(SAVING_MS, [this] ()
            {
                for (auto& [o, s] : screens)
                {
                    bool any = false;
                    for (auto& i : s->items)
                    {
                        for (auto& p : i->parts)
                        {
                            any |= p.picture->wake();
                        }
                    }

                    if (any)
                    {
                        o->render->schedule_redraw(); // its frame tells them to go on
                    }
                }
            });
        }
    }

    /** Which windows' pictures are as sharp as the windows: all of them, but
     *  for a great many windows, when those that are only ever seen small are
     *  kept small. */
    void set_quality(screen_t& s)
    {
        const double scale = s.output->handle->scale;
        double left = PIXEL_BUDGET;
        const int here = (int)std::round(scroll.to);
        std::vector<item_t*> order;
        for (auto it = s.items.rbegin(); it != s.items.rend(); ++it)
        {
            order.push_back(it->get()); // front first
        }

        std::stable_sort(order.begin(), order.end(), [&] (item_t *a, item_t *b)
        {
            auto rank = [&] (item_t *i) { return (place_of(i->desk) != here) * 2 + i->minimised; };
            return rank(a) < rank(b);
        });
        for (auto i : order)
        {
            const double cost = i->real.w * i->real.h * scale * scale;
            i->full = cost <= left;
            left   -= i->full ? cost : cost / 4;
        }
    }

    double resolution_for(const item_t& i, double scale) const
    {
        if (i.full || i.slot.empty())
        {
            return scale;
        }

        // Twice what is shown, in steps, so it is not made anew all the time;
        // once on the desktops at the sides, which are most of the memory.
        const bool seen = place_of(i.desk) == (int)std::round(scroll.to);
        const double k  = (seen ? 2.0 : 1.0) * i.slot.w / std::max(1.0, i.real.w);
        return scale * std::clamp(std::ceil(k * 4) / 4, 0.25, 1.0);
    }

    /** A window drew something new. */
    void contents_changed(screen_t& s, item_t& item)
    {
        if (!s.node)
        {
            return;
        }

        const auto now = clock_now();
        if (!settled(now) || item.moving(now))
        {
            s.output->render->schedule_redraw();
            s.whole = true;
            return;
        }

        const auto f = frame_of(s);
        const int place = place_of(item.desk);
        if (std::fabs(offset(place, now)) < 1.5)
        {
            s.node->damage(to_box(around(pose(s, item, now, 1, f), item)));
        }

        if (has_strip(s) && (place >= 0))
        {
            const auto t = thumbs_now(s, now, f);
            s.node->damage(to_box(t[place].grown(2)));
        }
    }

    // ---------------------------------------------------------- the places --

    frame_t frame_of(const screen_t& s) const
    {
        frame_in_t in;
        in.output = s.area();
        in.work   = s.work();
        in.lift   = lift;
        in.search = s.output == home;
        in.thumbs = has_strip(s) ? std::min(count() + 1, MOST_DESKTOPS) : 0;
        return frame(in);
    }

    /** The thumbnails by place, "New desktop" after them. Closed up: where a
     *  dragged window would go is asked of the row without its opening, which
     *  would move away from under the pointer. */
    std::vector<rect_t> thumbs_now(const screen_t& s, ms_t now, const frame_t& f, bool closed_up = false) const
    {
        std::vector<double> share;
        for (auto& d : desks)
        {
            share.push_back(d->share.at(now));
        }

        share.push_back(add_share.at(now));
        const double shift = row_shift.at(now);
        return closed_up ? thumbs(f, share, -1, 0, shift) :
               thumbs(f, share, s.cut_at, s.cut.at(now) * PLACEHOLDER, shift);
    }

    /** Where ITEM's picture is on the card in the middle (as if its desktop
     *  were the one on screen), Task view P open. */
    rect_t on_middle(const screen_t& s, const item_t& item, ms_t now, double p, const frame_t& f) const
    {
        rect_t r = item.tile(now);
        if (s.laid_on != f.card)
        {
            r = mapped(r, s.laid_on, f.card);
        }

        const rect_t start = item.minimised ? r.scaled(0.85, r.cx(), r.cy()) : item.real;
        r = lerp(start, r, p);
        const double h = item.hover.at(now) * p;
        if (h > 0)
        {
            const double longest = std::max(r.w, r.h);
            r = r.scaled((longest + 2 * GROW * h) / std::max(1.0, longest), r.cx(), r.cy());
        }

        const double pop = item.pop.at(now);
        return (pop < 1) ? r.scaled(std::max(0.01, pop), r.cx(), r.cy()) : r;
    }

    rect_t pose(const screen_t& s, const item_t& item, ms_t now, double p, const frame_t& f) const
    {
        const auto r     = on_middle(s, item, now, p, f);
        const int place  = place_of(item.desk);
        const double off = (place < 0) ? 0 : offset(place, now);
        return (off == 0) ? r : on_card(r, s.area(), f, off, p);
    }

    /** Everything ITEM draws at R: its shadow, icon, title and close button. */
    static rect_t around(const rect_t& r, const item_t& item)
    {
        const double beside = std::max(48.0, (item.title_w - r.w) / 2 + 8);
        return {r.x - beside, r.y - 48, r.w + 2 * beside, r.h + 48 + 76};
    }

    /** The dragged window, on screen S. */
    rect_t drag_rect(const screen_t& s, ms_t now) const
    {
        const double k = drag.size.at(now);
        const auto c   = s.corner();
        return {drag.at.x - c.x - drag.gx * drag.w * k, drag.at.y - c.y - drag.gy * drag.h * k, drag.w * k, drag.h * k};
    }

    // --------------------------------------------------------- every frame --

    bool moving(ms_t now) const
    {
        if (progress.running(now) || scroll.running(now) || add_share.running(now) || row_shift.running(now) ||
            fade.running(now))
        {
            return true;
        }

        return std::any_of(desks.begin(), desks.end(), [now] (auto& d) { return d->share.running(now); });
    }

    /** Something in the row lights up or goes out (or just did: one frame
     *  more, at rest). */
    bool row_glows(ms_t now) const
    {
        auto on = [now] (const glide_t& g) { return (g.ms > 0) && (now - g.start < g.ms + 100); };
        return on(add_hover) || std::any_of(desks.begin(), desks.end(),
            [on] (auto& d) { return on(d->hover) || on(d->name_hover); });
    }

    bool moving(const screen_t& s, ms_t now) const
    {
        return s.cut.running(now) || std::any_of(s.items.begin(), s.items.end(),
            [now] (auto& i) { return i->moving(now); });
    }

    void on_frame(screen_t& s)
    {
        const auto now = s.now = slowly(beats.of(s.output).frame());
        advance(now);
        if (!s.node)
        {
            return;
        }

        const bool flashing = drag.item && drag.flash && (now - drag.flash < FLASH_MS + 40);
        const bool move = moving(now) || moving(s, now) || (drag.item && (drag.size.running(now) || flashing));
        if (move || s.whole || s.was_moving)
        {
            s.node->damage(s.node->get_bounding_box());
        } else
        {
            const auto f = frame_of(s);
            for (auto& i : s.items)
            {
                if (i->hover.running(now) || ((i->hover.ms > 0) && (now - i->hover.start < i->hover.ms + 100)))
                {
                    s.node->damage(to_box(around(pose(s, *i, now, 1, f), *i)));
                    s.output->render->schedule_redraw();
                }
            }

            if (has_strip(s) && row_glows(now))
            {
                s.node->damage(to_box({0, f.strip.y - 16, s.area().w, f.strip.h + 24}));
                s.output->render->schedule_redraw();
            }
        }

        if (move && !s.was_moving)
        {
            beats.of(s.output).begin((phase == OPENING) ? "open" : (phase == CLOSING) ? "close" : "move");
        } else if (!move && s.was_moving)
        {
            beats.of(s.output).end();
        }

        s.whole = false;
        if (move || s.was_moving)
        {
            s.output->render->schedule_redraw(); // (one more after the last: everything at rest)
        }

        s.was_moving = move;
    }

    /** What ends by itself. */
    void advance(ms_t now)
    {
        pill_alpha(look.still ? fade.at(now) : std::clamp((open_at(now) - 0.4) / 0.5, 0.0, 1.0));
        const bool on_way = progress.running(now) || fade.running(now) || updown.active();
        if ((phase == OPENING) && !on_way && (progress.to == 1))
        {
            phase = OPEN;
            tell_state("open");
            idle_tidy.run_once([this] () { tidy_now(); });
            idle_look.run_once([this] () { look_under(); });
        } else if ((phase == CLOSING) && !on_way && (progress.to == 0))
        {
            idle_finish.run_once([this] ()       // not inside the frame's own hook
            {
                if (phase == CLOSING)            // (not opened again meanwhile)
                {
                    finish();
                }
            });
            return;
        }

        const bool any_left = std::any_of(desks.begin(), desks.end(),
            [now] (auto& d) { return d->leaving && !d->share.running(now); });
        // Not while a window is being dragged: where it would land is kept as a place in the row.
        if (any_left && !drag.item && !scroll.running(now) && !sideways.active())
        {
            const auto middle = desks[std::clamp((int)std::round(scroll.to), 0, (int)desks.size() - 1)];
            desks.erase(std::remove_if(desks.begin(), desks.end(),
                [now] (auto& d) { return d->leaving && !d->share.running(now); }), desks.end());
            const int p = place_of(middle);
            scroll.jump((p >= 0) ? p : current_place());
            idle_look.run_once([this] () { look_under(); });
            kick(true);
        }

        if (unsettled && settled(now))
        {
            unsettled = false; // the slide is over: desktops may come and go again
            idle_tidy.run_once([this] ()
            {
                tidy_now();
                look_under();
            });
        }

        unsettled |= scroll.running(now) || sideways.active();
    }

    bool unsettled = false;

    // ------------------------------------------------------------ painting --

    const stamp_t *icon_stamp(const item_t& i, float scale)
    {
        const auto id  = i.view->get_app_id();
        const auto key = id + "@" + std::to_string((int)i.icon);
        auto& icons = sheet(scale).icons;
        auto it = icons.find(key);
        if (it == icons.end())
        {
            it = icons.emplace(std::piecewise_construct, std::forward_as_tuple(key), std::forward_as_tuple()).first;
            draw_app_icon(it->second, id, i.icon, scale);
        }

        return &it->second;
    }

    /** Whether ITEM shows its title and close button now, and how much. */
    double furniture(const item_t& i, ms_t now) const
    {
        return i.gone ? 0 : i.hover.at(now);
    }

    /** How much of ITEM's close button a finger sees: all of it, on every
     *  window, for as long as a finger is what Task view is used with (owner,
     *  2026-12-13 and again 2026-12-22: "make sure close button always show on
     *  touch"). It comes with the picture and goes with a desktop that leaves
     *  the middle. */
    double for_finger(const item_t& i, ms_t now) const
    {
        if (!kite::touch::shield_up() || i.gone || i.hidden)
        {
            return 0;
        }

        const double beside = std::fabs(offset(place_of(i.desk), now));
        return std::clamp((open_at(now) - 0.5) / 0.5, 0.0, 1.0) * std::clamp(1.0 - 1.6 * beside, 0.0, 1.0) *
               i.alpha.at(now);
    }

    rect_t close_place(const rect_t& r) const
    {
        const double all = CLOSE_SIZE + 2 * CLOSE_ROOM;
        return {r.right() - all / 2 - 3, r.y - all / 2 + 3, all, all};
    }

    /** What stands under desktop D's thumbnail. BRIEF: the number alone. */
    std::string shown_name(const desk_ptr& d, bool brief) const
    {
        const auto number = std::to_string(number_of(place_of(d)) + 1);
        return !d->name.empty() ? d->name : brief ? number : "Desktop " + number;
    }

    /** How much of the X on a thumbnail shows: under the pointer, and always
     *  while a finger is in use, as the windows'. Never on the only desktop. */
    double thumb_close_shown(const desk_t& d, ms_t now) const
    {
        if (d.leaving || (count() < 2))
        {
            return 0;
        }

        return kite::touch::shield_up() ? std::clamp((open_at(now) - 0.5) / 0.5, 0.0, 1.0) : d.hover.at(now);
    }

    /** Whatever cairo has to draw, before the painting begins. */
    void prepare(screen_t& s, float scale, ms_t now)
    {
        for (auto& i : s.items)
        {
            const double res = resolution_for(*i, scale);
            const double off = offset(place_of(i->desk), now);
            const bool shown = (std::fabs(off) < 2) || has_strip(s);
            if (i->gone || i->hidden || !shown)
            {
                continue;
            }

            for (auto& p : i->parts)
            {
                if (p.picture->dirty() || (std::fabs(p.picture->resolution() - res) > 0.01))
                {
                    p.picture->refresh(res);
                    if (saving && (phase == OPEN))
                    {
                        doze(*p.picture);
                    }
                }
            }

            icon_stamp(*i, scale);
            if ((furniture(*i, now) > 0) || (i == hovered.lock()) || (by_keys && (i == selected.lock())))
            {
                const double room = std::max<double>(TITLE_LEAST, i->slot.w);
                if ((i->title_scale != scale) || (std::fabs(i->title_room - room) > 1))
                {
                    draw_label(i->title, i->title_w, i->title_h, look, i->view->get_title(), (int)room, scale);
                    i->title_scale = scale;
                    i->title_room  = room;
                }
            }
        }

        auto& drawn = sheet(scale);
        for (int c : {(int)CLOSE_REST, (int)close_look})
        {
            if (drawn.closes[c].w == 0)
            {
                draw_close(drawn.closes[c], look, (close_look_t)c, scale);
            }
        }

        if (!has_strip(s))
        {
            return;
        }

        for (int c : {(int)CLOSE_REST, (int)thumb_close_look()})
        {
            if (drawn.small_closes[c].w == 0)
            {
                draw_close(drawn.small_closes[c], look, (close_look_t)c, scale, THUMB_CLOSE);
            }
        }

        // The names, each in the width of its thumbnail and a little of the gaps.
        const int room  = (int)(frame_of(s).thumb_w + THUMB_GAP - 4);
        const auto size = "\n" + std::to_string(room);
        auto label = [&] (stamp_t& stamp, std::string& was, const std::string& key, const std::string& name)
        {
            draw_label(stamp.tex, stamp.w, stamp.h, look, name, room + 2 * PILL_X, scale, true);
            was = key;
        };
        // On narrow thumbnails (a screen held upright) all of them are brief.
        auto brief = [&] (const char *words) { return text_width(look.font, words) + 3 > room; };
        for (auto& d : desks)
        {
            // (one that is leaving keeps what stood there)
            const auto key = std::to_string(d->name.empty() ? number_of(place_of(d)) : -1) + d->name + size;
            if ((d->drawn != key) && (!d->leaving || d->drawn.empty()))
            {
                label(d->label, d->drawn, key, shown_name(d, brief("Desktop 8")));
            }
        }

        if (add_drawn != size)
        {
            label(add_label, add_drawn, size, brief("New desktop") ? "New" : "New desktop");
        }
    }

    /** The colours, the font or the scale changed: every drawing again. */
    void restyle()
    {
        sheets.clear();
        for (auto& d : desks)
        {
            d->drawn.clear();
        }

        add_drawn.clear();
        for (auto& [o, s] : screens)
        {
            for (auto& i : s->items)
            {
                i->title_scale = 0;
            }
        }
    }

    void draw_window(const item_t& i, const rect_t& r, float alpha, double scale, bool rest)
    {
        const double k = r.w / std::max(1.0, i.real.w), kh = r.h / std::max(1.0, i.real.h);
        for (auto& p : i.parts)
        {
            if (!p.picture->ready())
            {
                continue;
            }

            rect_t window{r.x + p.at.x * k, r.y + p.at.y * kh, p.at.w * k, p.at.h * kh};
            if (rest)
            {
                window = snapped(window, scale);
            }

            // The picture reaches out past the window by its shadow.
            const auto& b = p.picture->box;
            const double kx = window.w / std::max(1.0, p.at.w), ky = window.h / std::max(1.0, p.at.h);
            const rect_t dst{window.x + b.x * kx, window.y + b.y * ky, b.w * kx, b.h * ky};
            painter.picture(p.picture->tex(), p.picture->width(), p.picture->height(), p.picture->flipped(), dst, p.picture->part,
                alpha);
        }
    }

    void draw_stamp(const stamp_t& t, const rect_t& at, float alpha, double scale, bool rest)
    {
        painter.picture(t.tex.tex, t.tex.width, t.tex.height, false, rest ? sharp(at, t.tex, scale) : at,
            {0, 0, 1, 1}, alpha);
    }

    /** AT on whole pixels; a drawing shown at its own size has exactly as many
     *  of them as were drawn (rounding the place alone would leave it one too
     *  many or too few, and the words soft). */
    static rect_t sharp(const rect_t& at, const wf::simple_texture_t& tex, double scale)
    {
        auto out = snapped(at, scale);
        const double w = tex.width / scale, h = tex.height / scale;
        if ((std::fabs(w - at.w) * scale < 1.5) && (std::fabs(h - at.h) * scale < 1.5))
        {
            out.w = w;
            out.h = h;
        }

        return out;
    }

    /** R as GL sees the wallpaper's picture: 0 to 1 from its top left. */
    static rect_t part_of(const rect_t& r, const rect_t& all)
    {
        return {(r.x - all.x) / all.w, (r.y - all.y) / all.h, r.w / all.w, r.h / all.h};
    }

    void draw_wallpaper(const screen_t& s, const rect_t& dst, const rect_t& src, double radius, float alpha, double p)
    {
        const auto part = part_of(src, s.area());
        painter.picture(s.wallpaper->tex(), s.wallpaper->width(), s.wallpaper->height(), true, dst, part, alpha, dst,
            radius);
        if (s.icons_kept && (p < 1))
        {
            painter.picture(s.icons.tex, s.icons.viewport_width, s.icons.viewport_height, true, dst, part,
                alpha * (1 - p), dst, radius);
        }
    }

    void paint(screen_t& s, const wf::render_target_t& target, const wf::region_t& region)
    {
        const auto now = s.now;
        const double p = open_at(now);
        // The wallpaper: not while Task view closes, when the icons come back
        // on the real one (the picture has them already, fading in).
        if (s.icons_due)
        {
            s.icons_due  = false;
            s.icons_kept = true;
            s.icons = s.wallpaper->take();
        }

        if (s.wallpaper->dirty() && !((phase == CLOSING) && s.icons_kept && s.wallpaper->ready()))
        {
            s.wallpaper->refresh(target.scale);
        }

        prepare(s, target.scale, now);
        const double f = look.still ? fade.at(now) : 1.0;
        if (f >= 1)
        {
            paint_all(s, target, region, now, p);
            return;
        }

        // Reduce motion: the finished picture fades over the desktop.
        const auto g = s.output->get_relative_geometry();
        const int w  = std::max(1, (int)std::round(g.width * target.scale));
        const int h  = std::max(1, (int)std::round(g.height * target.scale));
        OpenGL::render_begin();
        s.flat.allocate(w, h);
        OpenGL::render_end();
        wf::render_target_t flat;
        flat.fb  = s.flat.fb;
        flat.tex = s.flat.tex;
        flat.viewport_width  = w;
        flat.viewport_height = h;
        flat.geometry = g;
        flat.scale    = target.scale;
        paint_all(s, flat, wf::region_t{g}, now, 1);
        if (painter.begin(target, region))
        {
            painter.picture(s.flat.tex, w, h, true, s.area(), {0, 0, 1, 1}, f);
        }

        painter.end();
    }

    void paint_all(screen_t& s, const wf::render_target_t& target, const wf::region_t& region, ms_t now, double p)
    {
        const auto area = s.area(), work = s.work();
        const auto f    = frame_of(s);
        const double px = target.scale;
        const bool rest = settled(now) && (p >= 1);
        if (!painter.begin(target, region))
        {
            painter.end();
            return;
        }

        painter.fill(area.grown(1), look.backdrop, 0);
        if (has_strip(s))
        {
            paint_strip(s, f, now, px);
        }

        // The cards, the furthest first, each with its windows.
        std::vector<std::pair<double, int>> row;
        for (int i = 0; i < (int)desks.size(); i++)
        {
            row.push_back({offset(i, now), i});
        }

        std::stable_sort(row.begin(), row.end(),
            [] (auto& a, auto& b) { return std::fabs(a.first) > std::fabs(b.first); });
        const auto lifted = drag.item;
        for (auto& [off, i] : row)
        {
            auto card = card_at(area, f, off, p);
            if (!card.grown(24).meets(area))
            {
                continue;
            }

            if (rest)
            {
                card = snapped(card, px);
            }

            const float alpha = desks[i]->share.at(now);
            const double k    = card.w / std::max(1.0, lerp(area, f.card, p).w);
            const double radius = CARD_RADIUS * p * k;
            painter.shadow(card, radius, 4 * p, 20 * p + 0.01, 1, (look.dark() ? 0.45f : 0.20f) * p * alpha);
            draw_wallpaper(s, card, lerp(area, work, p), radius, alpha, p);
            const bool target_here = lifted && !drag.on_strip && (drag.over == &s) && (drag.desk == i);
            if (target_here)
            {
                painter.outline(card.grown(1), 3, look.accent, radius + 1);
            }

            for (auto& item : s.items)
            {
                if ((item->desk != desks[i]) || (item == lifted))
                {
                    continue;
                }

                const float a = item->alpha.at(now) * alpha * std::min(1.0, item->pop.at(now) * 2) *
                    (item->minimised ? MINIMISED * p : 1.0);
                if (a <= 0)
                {
                    continue;
                }

                const auto r = pose(s, *item, now, p, f);
                if (around(r, *item).meets(area))
                {
                    draw_window(*item, r, a, px, rest && !item->moving(now) && !item->hover.running(now));
                    paint_icon(*item, r, p, k, item->alpha.at(now) * alpha, px, rest);
                }
            }
        }

        // Titles, close buttons and the ring over every window.
        for (auto& item : s.items)
        {
            if ((item != lifted) && !item->hidden)
            {
                paint_furniture(s, *item, now, p, f, px);
            }
        }

        if (lifted)
        {
            paint_dragged(s, now, px);
        }

        painter.end();
    }

    void paint_icon(const item_t& i, const rect_t& r, double p, double k, float alpha, double px, bool rest)
    {
        auto& icons = sheet(px).icons;
        auto it = icons.find(i.view->get_app_id() + "@" + std::to_string((int)i.icon));
        if ((it == icons.end()) || (p <= 0) || (it->second.tex.tex == (GLuint)-1))
        {
            return;
        }

        const double size = i.icon * p * k, all = it->second.w * p * k;
        const double cy   = r.bottom() - ICON_ABOVE * size + size / 2;
        draw_stamp(it->second, {r.cx() - all / 2, cy - all / 2, all, all}, alpha, px, rest && (k == 1));
    }

    void paint_furniture(const screen_t& s, const item_t& i, ms_t now, double p, const frame_t& f, double px)
    {
        const bool chosen = by_keys && !selected.expired() && (selected.lock().get() == &i);
        const double show = furniture(i, now) * std::clamp((p - 0.8) / 0.2, 0.0, 1.0);
        const double finger = for_finger(i, now);
        if ((show <= 0) && (finger <= 0) && !chosen)
        {
            return;
        }

        const auto r = pose(s, i, now, p, f);
        if (chosen && (show > 0))
        {
            const auto ring = snapped(r.grown(RING_GAP + RING_W), px);
            painter.outline(ring, RING_W, look.accent, 10, show);
            painter.outline(ring.grown(-RING_W), 1, look.pill, 7.5, 0.9 * show);
            paint_icon(i, r, p, 1, show, px, settled(now)); // over the ring, not cut by it
        }

        if ((show > 0) && (i.title_scale > 0))
        {
            const auto area = s.area();
            const double x  = std::clamp(r.cx() - i.title_w / 2, 8.0 - PILL_ROOM,
                std::max(8.0 - PILL_ROOM, area.w - 8 + PILL_ROOM - i.title_w));
            const double y  = std::min(r.bottom() + (1 - ICON_ABOVE) * i.icon + 6 - PILL_ROOM,
                s.work().bottom() - lift - 4 + PILL_ROOM - i.title_h);
            const rect_t at{x, y, i.title_w, i.title_h};
            painter.picture(i.title.tex, i.title.width, i.title.height, false, sharp(at, i.title, px), {0, 0, 1, 1},
                show);
        }

        const bool hot  = !hovered.expired() && (hovered.lock().get() == &i);
        const auto& c   = sheet(px).closes[(hot && (finger <= 0)) ? close_look : CLOSE_REST];
        draw_stamp(c, close_place(r), std::max(finger, show), px, settled(now));
    }

    /** The row of thumbnails. */
    void paint_strip(const screen_t& s, const frame_t& f, ms_t now, double px)
    {
        const auto t    = thumbs_now(s, now, f);
        const auto work = s.work();
        const bool rest = settled(now);
        const auto ink  = look.dark() ? wf::color_t{1, 1, 1, 1} : wf::color_t{0, 0, 0, 1};
        for (size_t i = 0; i < desks.size(); i++)
        {
            auto& d = *desks[i];
            const float a = d.share.at(now);
            if ((a <= 0) || (t[i].w < 1))
            {
                continue;
            }

            const auto place = snapped(t[i], px);
            painter.shadow(place, 8, 1, 6, 0, (look.dark() ? 0.4f : 0.16f) * a);
            draw_wallpaper(s, place, work, 8, a, 1);
            for (auto& item : s.items)
            {
                if ((item->desk != desks[i]) || (item == drag.item))
                {
                    continue;
                }

                const auto r = lerp(item->dropped, mapped(item->tile(now), s.laid_on, place), item->landing.at(now));
                draw_window(*item, r, a * item->alpha.at(now) * (item->minimised ? MINIMISED : 1.0), px, false);
            }

            if (drag.item && drag.on_strip && (drag.over == &s) && (drag.desk == (int)i))
            {
                paint_landing(place, a);
            } else
            {
                painter.outline(place, 1, ink, 8, a * (look.dark() ? 0.14f : 0.10f));
                painter.outline(place.grown(1), 2, ink, 9, a * d.hover.at(now) * (look.dark() ? 0.40f : 0.30f));
            }

            paint_name(d.label, place, a, d.name_hover.at(now), px, rest);
        }

        // "New desktop": a place like the others, with a plus.
        const float add = add_share.at(now);
        if ((add > 0) && (t.back().w >= 1))
        {
            const auto place = snapped(t.back(), px);
            const double lit = add_hover.at(now);
            painter.fill(place, ink, 8, add * lerp(look.dark() ? 0.08 : 0.05, look.dark() ? 0.14 : 0.10, lit));
            painter.outline(place, 1, ink, 8, add * lerp(look.dark() ? 0.14 : 0.10, look.dark() ? 0.30 : 0.24, lit));
            const rect_t across = snapped({place.cx() - 7, place.cy() - 0.75, 14, 1.5}, px);
            const rect_t down   = snapped({place.cx() - across.h / 2, across.cy() - 7, across.h, 14}, px);
            painter.fill(across, look.text, 0, add * 0.8f);
            painter.fill({down.x, down.y, down.w, across.y - down.y}, look.text, 0, add * 0.8f);
            painter.fill({down.x, across.bottom(), down.w, down.bottom() - across.bottom()}, look.text, 0, add * 0.8f);
            if (drag.item && drag.on_add && (drag.over == &s))
            {
                paint_landing(place, add);
            }

            paint_name(add_label, place, add, 0, px, rest);
        }

        // The frame round the desktop on screen follows the slide.
        const double at = std::clamp(scroll_at(now), 0.0, std::max(0.0, desks.size() - 1.0));
        const int left  = (int)std::floor(at), right = std::min((int)desks.size() - 1, left + 1);
        const auto mark = lerp(t[left], t[right], at - left);
        if (!mark.empty())
        {
            // (it stands out beyond the thumbnails: opening, it would be the
            // first of them to show over the card's edge, a line by itself)
            const auto m  = rest ? snapped(mark, px) : mark;
            const float in = std::clamp((open_at(now) - 0.3) / 0.4, 0.0, 1.0);
            painter.outline(m.grown(5), 3, look.accent, 13, in);
        }

        // The X on each, over the frame.
        const auto look_now = thumb_close_look();
        for (size_t i = 0; i < desks.size(); i++)
        {
            const double show = thumb_close_shown(*desks[i], now) * desks[i]->share.at(now);
            if ((show > 0) && (t[i].w >= 1))
            {
                const bool hot_one = !hot_desk.expired() && (hot_desk.lock() == desks[i]);
                const auto& c = sheet(px).small_closes[hot_one ? look_now : CLOSE_REST];
                const auto place = thumb_close(snapped(t[i], px)).grown(CLOSE_ROOM);
                draw_stamp(c, place, show, px, rest);
            }
        }

        if ((s.cut_at >= 0) && (s.cut.at(now) > 0))
        {
            const auto& next = t[std::min(s.cut_at, (int)t.size() - 1)];
            const double x   = next.x - (THUMB_GAP + PLACEHOLDER * s.cut.at(now)) / 2;
            painter.fill({x - 3, f.strip.y + 4, 6, f.thumb_h - 8}, look.accent, 3, s.cut.at(now));
        }
    }

    /** A dragged window would land in PLACE of the row. */
    void paint_landing(const rect_t& place, float alpha)
    {
        painter.fill(place, look.accent, 8, 0.28f * alpha);
        painter.outline(place.grown(3), 3, look.accent, 11, alpha);
    }

    /** The name under the thumbnail at PLACE; LIT: the pointer is on it. */
    void paint_name(const stamp_t& n, const rect_t& place, float alpha, double lit, double px, bool rest)
    {
        if (n.w <= 0)
        {
            return;
        }

        const double cy = thumb_name(place).cy();
        const rect_t at{place.cx() - n.w / 2, cy - n.h / 2, n.w, n.h};
        if (lit > 0)
        {
            const auto back = at.grown(-PILL_ROOM);
            const auto ink  = look.dark() ? wf::color_t{1, 1, 1, 1} : wf::color_t{0, 0, 0, 1};
            const double beside = PILL_X - NAME_PAD;
            painter.fill(snapped({back.x + beside, cy - 10, back.w - 2 * beside, 20}, px), ink, 6,
                alpha * lit * (look.dark() ? 0.14f : 0.08f));
        }

        draw_stamp(n, at, alpha, px, rest);
    }

    void paint_dragged(const screen_t& s, ms_t now, double px)
    {
        const auto r = drag_rect(s, now);
        if (!r.grown(60).meets(s.area()))
        {
            return;
        }

        draw_window(*drag.item, r, DRAG_ALPHA, px, false);
        const double pulse = (drag.flash && !look.still) ? kite::grab_flash_alpha(now - drag.flash, FLASH_MS) : 0;
        if (pulse > 0)
        {
            painter.fill(r, look.accent, 6, 0.30 * pulse);
            painter.outline(r.grown(RING_GAP + RING_W), RING_W, look.accent, 10, pulse);
        }
    }

    // ------------------------------------------------- the search field --

    static bool is_pill(wayfire_view view)
    {
        return view && (view->get_app_id() == PILL_ID);
    }

    double pill = 0;

    /** The shell's search field comes and goes with the picture. */
    void pill_alpha(double alpha)
    {
        if (pill == alpha)
        {
            return;
        }

        pill = alpha;
        place_pill();
    }

    void place_pill()
    {
        for (auto& view : wf::get_core().get_all_views())
        {
            if (is_pill(view) && view->is_mapped())
            {
                fade_pill(view);
            }
        }
    }

    void fade_pill(wayfire_view view)
    {
        auto tr = wf::ensure_named_transformer<wf::scene::view_2d_transformer_t>(view, wf::TRANSFORMER_2D, PILL_TR,
            view);
        view->get_transformed_node()->begin_transform_update();
        tr->alpha = pill;
        view->get_transformed_node()->end_transform_update();
    }

    // -------------------------------------------- pointer, hover, clicks --

    /** What is at AT on screen S. */
    hit_t hit(const screen_t& s, wf::pointf_t at, ms_t now) const
    {
        hit_t h;
        const auto f = frame_of(s);
        // Close buttons first: they stand out over the corners.
        for (auto it = s.items.rbegin(); it != s.items.rend(); ++it)
        {
            auto& i = *it;
            const bool shown = (for_finger(*i, now) > 0.5) || (furniture(*i, now) > 0.3);
            if (i->gone || i->hidden || !shown || (std::fabs(offset(place_of(i->desk), now)) > 0.01))
            {
                continue;
            }

            const auto c = close_place(pose(s, *i, now, 1, f));
            if (std::hypot(at.x - c.cx(), at.y - c.cy()) <= CLOSE_SIZE / 2.0 + 1)
            {
                h.what = hit_t::CLOSE;
                h.item = i;
                h.desk = place_of(i->desk);
                return h;
            }
        }

        for (auto it = s.items.rbegin(); it != s.items.rend(); ++it)
        {
            auto& i = *it;
            if (i->gone || i->hidden || (i == drag.item))
            {
                continue;
            }

            const int place = place_of(i->desk);
            const auto r    = pose(s, *i, now, 1, f);
            const rect_t icon{r.cx() - i->icon / 2, r.bottom() - ICON_ABOVE * i->icon, i->icon, i->icon};
            if (r.has(at.x, at.y) || icon.has(at.x, at.y))
            {
                // A window on a neighbour's card is that desktop.
                const bool here = std::fabs(offset(place, now)) < 0.5;
                h.what = here ? hit_t::WINDOW : hit_t::CARD;
                h.item = here ? i : nullptr;
                h.desk = place;
                return h;
            }
        }

        if (has_strip(s))
        {
            const auto t = thumbs_now(s, now, f);
            const bool finger = kite::touch::shield_up();
            for (int i = 0; i < (int)desks.size(); i++)
            {
                const auto x = thumb_close(t[i]);
                if ((thumb_close_shown(*desks[i], now) > 0.3) &&
                    (std::hypot(at.x - x.cx(), at.y - x.cy()) <= THUMB_CLOSE / 2 + (finger ? 7 : 1)))
                {
                    h.what = hit_t::THUMB_CLOSE;
                    h.desk = i;
                    return h;
                }
            }

            for (int i = 0; i < (int)desks.size(); i++)
            {
                if (!desks[i]->leaving && thumb_name(t[i]).grown(finger ? 3 : 0).has(at.x, at.y))
                {
                    h.what = hit_t::THUMB_NAME;
                    h.desk = i;
                    return h;
                }
            }

            const auto over = strip_hit(t, at.x, at.y, false);
            const bool add  = (over.desk == (int)desks.size()) || thumb_name(t.back()).has(at.x, at.y);
            if (add || ((over.desk >= 0) && !desks[over.desk]->leaving))
            {
                h.what = add ? hit_t::ADD : hit_t::THUMB;
                h.desk = add ? -1 : over.desk;
                return h;
            }
        }

        for (int i = 0; i < (int)desks.size(); i++)
        {
            if (!desks[i]->leaving && card_at(s.area(), f, offset(i, now), 1).has(at.x, at.y))
            {
                h.what = hit_t::CARD;
                h.desk = i;
                return h;
            }
        }

        return h;
    }

    void set_hover(const item_ptr& item)
    {
        const auto now = clock_now();
        const auto old = hovered.lock();
        if (old == item)
        {
            return;
        }

        const int ms = look.still ? 0 : HOVER_MS;
        if (old)
        {
            old->hover.go((by_keys && (old == selected.lock())) ? 1 : 0, now, ms);
        }

        hovered = item;
        if (item)
        {
            item->hover.go(1, now, ms);
        }

        kick(look.still); // (at once: there is no movement to draw it)
    }

    close_look_t thumb_close_look() const
    {
        return (hot.what != hit_t::THUMB_CLOSE) ? CLOSE_REST :
               ((pressed.what == hit_t::THUMB_CLOSE) && (pressed.desk == hot.desk)) ? CLOSE_PRESSED : CLOSE_HOT;
    }

    /** The pointer is on H, as far as the row of thumbnails goes. */
    void set_hot(const hit_t& h)
    {
        const auto now  = clock_now();
        const int ms    = look.still ? 0 : HOVER_MS;
        const auto desk = (h.in_row() && (h.desk >= 0) && (h.desk < (int)desks.size())) ? desks[h.desk] : nullptr;
        const auto was  = thumb_close_look();
        const bool same = (hot.what == h.what) && (hot_desk.lock() == desk);
        hot = h.in_row() ? h : hit_t{};
        hot_desk = desk;
        if (!same)
        {
            for (auto& d : desks)
            {
                d->hover.go((d == desk) ? 1 : 0, now, ms);
                d->name_hover.go(((d == desk) && (h.what == hit_t::THUMB_NAME)) ? 1 : 0, now, ms);
            }

            add_hover.go((h.what == hit_t::ADD) ? 1 : 0, now, ms);
            const bool words = h.what == hit_t::THUMB_NAME;
            if (words != text_cursor)
            {
                text_cursor = words; // it can be written on
                wf::get_core().set_cursor(words ? "text" : "default");
            }
        }

        if (!same || (was != thumb_close_look()))
        {
            kick(look.still);
        }
    }

    bool text_cursor = false;

    /** A desktop came or went by a click in the row, which is centred: it is
     *  held so that what was clicked, or what takes its place, lies where the
     *  pointer or finger is, for the next click. There were BEFORE of
     *  them; LAST: the last one went. */
    void hold_row(int before, bool last)
    {
        if (!home || !screens.count(home))
        {
            return;
        }

        auto places = [] (int desktops) { return std::min(desktops + 1, MOST_DESKTOPS); };
        const double step = frame_of(*screens.at(home)).thumb_w + THUMB_GAP;
        row_shift.go(row_shift.to + hold_shift(places(count()) - places(before), step, last), clock_now(),
            look.still ? 0 : SETTLE_MS, OUT_QUAD);
        row_rest.disconnect();
        if (kite::touch::shield_up())
        {
            row_rest.set_timeout(ROW_MS, [this] () { free_row(); });
        }
    }

    void free_row()
    {
        row_rest.disconnect();
        if (row_shift.to != 0)
        {
            row_shift.go(0, clock_now(), look.still ? 0 : SETTLE_MS, OUT_QUAD);
            kick(true);
        }
    }

    /** The hover for where the pointer is now (nothing while a finger is in
     *  use: the hidden cursor is only where the mouse was left). */
    void look_under()
    {
        const auto now = clock_now();
        if (!settled(now) || drag.item)
        {
            return;
        }

        if (!pointer_on || kite::touch::shield_up())
        {
            linger.disconnect();
            set_hover(nullptr);
            set_hot({});
            if (!kite::touch::shield_up())
            {
                free_row();
            }

            kick(true);
            return;
        }

        const auto h = hit(*pointer_on, pointer_at, now);
        set_hot(h);
        const auto row = frame_of(*pointer_on).strip;
        if ((pointer_on->output != home) || (pointer_at.y < row.y - 16) || (pointer_at.y > row.bottom() + 8))
        {
            free_row(); // the pointer has left the row
        }

        const bool on_item = (h.what == hit_t::WINDOW) || (h.what == hit_t::CLOSE);
        const auto look_now = (h.what != hit_t::CLOSE) ? CLOSE_REST :
            ((pressed.what == hit_t::CLOSE) && (pressed.item == h.item)) ? CLOSE_PRESSED : CLOSE_HOT;
        if (look_now != close_look)
        {
            close_look = look_now;
            kick(true);
        }

        if (on_item)
        {
            linger.disconnect();
            set_hover(h.item);
        } else if (!hovered.expired() && !linger.is_connected())
        {
            // The title and the close button stay a moment, so the pointer
            // can miss the picture's edge on its way.
            linger.set_timeout(LINGER_MS, [this] () { set_hover(nullptr); });
        }
    }

    void pointer_moved_to(screen_t& s, wf::pointf_t at)
    {
        const auto now = clock_now();
        pointer_on     = &s;
        pointer_at     = at;
        pointer_moved  = now;
        const auto c   = s.corner();
        if (drag.item && !drag.finger)
        {
            drag_to({at.x + c.x, at.y + c.y});
            return;
        }

        if ((pressed.what == hit_t::WINDOW) && (pressed_button == BTN_LEFT) && (phase == OPEN) &&
            (std::hypot(at.x - pressed_at.x, at.y - pressed_at.y) > DRAG_AT))
        {
            const auto item = pressed.item;
            pressed = {};
            pick_up(s, item, pressed_at, false);
            drag_to({at.x + c.x, at.y + c.y});
            return;
        }

        if (by_keys)
        {
            by_keys = false; // the last one used wins
            if (auto chosen = selected.lock(); chosen && (chosen != hovered.lock()))
            {
                chosen->hover.go(0, now, look.still ? 0 : HOVER_MS);
            }

            selected.reset();
            kick(true);
        }

        look_under();
    }

    void button(screen_t& s, uint32_t button, bool down)
    {
        const auto now = clock_now();
        if (!down && drag.item && !drag.finger && (button == BTN_LEFT))
        {
            drop();
            return;
        }

        if (((phase != OPEN) && !((phase == OPENING) && (open_at(now) > 0.8))) || drag.item)
        {
            pressed = {};
            return;
        }

        const auto h = hit(s, pointer_at, now);
        if (down)
        {
            pressed    = h;
            pressed_at = pointer_at;
            pressed_button = button;
            look_under();
            return;
        }

        const auto was = pressed;
        pressed = {};
        if ((button != pressed_button) || !was.same(h))
        {
            look_under();
            return;
        }

        if (button == BTN_LEFT)
        {
            act(h, pointer_at);
        } else if ((button == BTN_MIDDLE) && (h.what == hit_t::WINDOW))
        {
            close_window(h.item);
        } else if ((button == BTN_RIGHT) && h.in_row() && (h.desk >= 0))
        {
            ask_name(s, h.desk);
        }

        look_under();
    }

    same_click_t last_click;

    /** A click or a tap on H, at AT on its screen. */
    void act(const hit_t& h, wf::pointf_t at)
    {
        if (last_click.astray(h.what, at.x, at.y, clock_now(), kite::touch::shield_up() ? 24 : 4))
        {
            return;
        }

        const int here = (int)std::round(scroll.to);
        switch (h.what)
        {
          case hit_t::WINDOW:
            choose(h.item);
            break;

          case hit_t::CLOSE:
            close_window(h.item);
            break;

          case hit_t::CARD:
            if (h.desk == here)
            {
                close();
            } else
            {
                go_to(h.desk);
            }

            break;

          case hit_t::THUMB: // there at once, as before 2026.12.11
            if (h.desk != here)
            {
                go_to(h.desk, CLOSE_MS, OUT_QUAD);
            }

            close();
            break;

          case hit_t::THUMB_CLOSE:
            last_click.done(h.what, at.x, at.y, clock_now());
            if (const int before = count(), number = number_of(h.desk);
                close_desktop(number) && (count() < before))
            {
                hold_row(before, number == before - 1);
            }

            break;

          case hit_t::THUMB_NAME:
            if (home && screens.count(home))
            {
                ask_name(*screens.at(home), h.desk);
            }

            break;

          case hit_t::ADD:
            last_click.done(h.what, at.x, at.y, clock_now());
            if (const int before = count(); add_desktop() >= 0)
            {
                hold_row(before, false);
            }

            break;

          case hit_t::NOTHING:
            close();
            break;
        }
    }

    /** That window: Task view closes on it. */
    void choose(const item_ptr& item)
    {
        if (!item || item->gone || !item->view->is_mapped())
        {
            return;
        }

        const int place = place_of(item->desk);
        if (!item->view->sticky && (place >= 0) && (place != (int)std::round(scroll.to)))
        {
            go_to(place, CLOSE_MS, OUT_QUAD);
        }

        close(item->view);
    }

    void close_window(const item_ptr& item)
    {
        if (item && !item->gone)
        {
            closing_from_here = clock_now();
            item->view->close();
        }
    }

    ms_t closing_from_here = -100000;

    void ask_name(const screen_t& s, int place)
    {
        if ((place < 0) || (place >= (int)desks.size()) || desks[place]->leaving)
        {
            return;
        }

        const auto now = clock_now();
        const auto t   = thumbs_now(s, now, frame_of(s));
        nlohmann::json event;
        event["event"]     = "kite-overview/rename";
        event["desktop"]   = number_of(place);
        event["output-id"] = s.output->get_id();
        event["x"]     = (int)t[place].x;
        event["y"]     = (int)t[place].y;
        event["width"] = (int)t[place].w;
        event["height"] = (int)t[place].h;
        tell(event);
    }

    void axis(screen_t& s, const wlr_pointer_axis_event& ev)
    {
        (void)s;
        const auto now = clock_now();
        if ((phase != OPEN) || drag.item)
        {
            return;
        }

        if (ev.source == WL_POINTER_AXIS_SOURCE_FINGER)
        {
            // Two fingers sideways on the touchpad: the desktops follow.
            if (ev.orientation != WL_POINTER_AXIS_HORIZONTAL_SCROLL)
            {
                return;
            }

            if (ev.delta == 0)
            {
                end_sideways(now, false);
                return;
            }

            if (!sideways.active())
            {
                begin_sideways(TOUCHPAD, SIDEWAYS, now);
            }

            sideways.move(ev.delta, now);
            kick(true);
            return;
        }

        const double step = ev.delta_discrete ? ev.delta_discrete : ev.delta;
        if ((step != 0) && (now - wheel_at >= WHEEL_MS))
        {
            wheel_at = now;
            this->step((step > 0) ? 1 : -1);
        }
    }

    void step(int delta)
    {
        int place = (phase == SHUT) ? current_place() : (int)std::round(scroll.to);
        do
        {
            place += (delta > 0) ? 1 : -1;
        } while ((place >= 0) && (place < (int)desks.size()) && desks[place]->leaving);

        if ((place >= 0) && (place < (int)desks.size()))
        {
            go_to(place);
        }
    }

    // ------------------------------------------------------------ dragging --

    void pick_up(screen_t& s, const item_ptr& item, wf::pointf_t at, bool finger)
    {
        const auto now = clock_now();
        const auto r   = pose(s, *item, now, 1, frame_of(s));
        const auto c   = s.corner();
        set_hover(nullptr);
        set_hot({});
        item->hover.jump(0);
        drag      = {};
        drag.item = item;
        drag.from = &s;
        drag.w    = std::max(1.0, r.w);
        drag.h    = std::max(1.0, r.h);
        drag.gx   = std::clamp((at.x - r.x) / drag.w, 0.0, 1.0);
        drag.gy   = std::clamp((at.y - r.y) / drag.h, 0.0, 1.0);
        drag.at   = {at.x + c.x, at.y + c.y};
        drag.finger = finger;
        drag.size.jump(1);
        if (finger)
        {
            drag.flash = look.still ? 0 : now;
            drag.size.go(LIFT, now, look.still ? 0 : HOVER_MS);
        } else
        {
            drag.size.go(drag_scale(drag.w, drag.h), now, look.still ? 0 : DRAG_MS);
        }

        kick(true);
    }

    // ------------------------------------- a window in the air already --
    //
    // A window is being moved (Wayfire's move plug-in, for the mouse, a finger
    // and, through kite-decor, the pen) and Task view opens. The move plug-in
    // has the screen the pointer is on for itself, so Task view could not come
    // up there (owner, 2026-12-24: "fix the Task view drag between screens").
    // Wayfire's move ends where the window is, as if it had been let go but
    // without snapping to an edge, and Task view picks it up at the same place:
    // on the screen nothing changes hands. The button, finger or tip is still
    // down and nobody else is told of its end, so it is followed here.

    wf::shared_data::ref_ptr_t<wf::move_drag::core_drag_t> wayfire_drag;
    bool pen_down = false; // the pen's tip, wherever it is

    struct held_t
    {
        wayfire_toplevel_view view;
        wf::pointf_t at;              // in the layout
        enum
        {
            MOUSE,
            TOUCH,
            TIP,
        } by = MOUSE;
        int finger = -1;
        bool several = false;         // fingers: the window follows their middle, from here on this one
        double width = 0;             // it was in Task view's hand already, this wide (its screen went)
    };

    template<class event_t>
    using input_t = wf::signal::connection_t<wf::input_event_signal<event_t>>;

    std::optional<held_t> held_over; // on its way from one screen to another

    std::set<uint32_t> buttons_down; // the mouse's, whoever they are for
    uint32_t hand_button = BTN_LEFT; // the one that holds the window
    input_t<wlr_pointer_button_event> on_any_button = [this] (wf::input_event_signal<wlr_pointer_button_event> *ev)
    {
        if (ev->event && (ev->event->state == WL_POINTER_BUTTON_STATE_PRESSED))
        {
            buttons_down.insert(ev->event->button);
        } else if (ev->event)
        {
            buttons_down.erase(ev->event->button);
        }
    };
    wf::signal::connection_t<wf::input_device_removed_signal> on_device_gone =
        [this] (wf::input_device_removed_signal *ev)
    {
        // Unplugged with something pressed: nobody hears of a lift.
        const auto type = ev->device->get_wlr_handle()->type;
        if (type == WLR_INPUT_DEVICE_POINTER)
        {
            buttons_down.clear();
        } else if (type == WLR_INPUT_DEVICE_TOUCH)
        {
            fingers_down.clear();
        }
    };

    /** Ends Wayfire's move; what was moved and by what. */
    std::optional<held_t> take_drag()
    {
        if (!wayfire_drag->view)
        {
            return {};
        }

        held_t held;
        held.view = wf::find_topmost_parent(wayfire_drag->view);
        const auto cursor = wf::get_core().get_cursor_position();
        auto tr = wayfire_drag->view->get_transformed_node()->get_transformer<wf::move_drag::scale_around_grab_t>();
        // The mouse may move it while a palm rests on the screen (Wayfire's move follows the palm then).
        const bool by_mouse = !buttons_down.empty();
        hand_button = !by_mouse || buttons_down.count(BTN_LEFT) ? BTN_LEFT : *buttons_down.begin();
        // (In touch mode Touchpad a finger moves the pointer: that is a mouse here.)
        if (!by_mouse && !fingers_down.empty() && (option<std::string>("kite-touchpad/mode", "") != "touchpad"))
        {
            // The window follows the fingers' middle (move.cpp).
            held.by = held_t::TOUCH;
            held.finger = *fingers_down.begin();
            held.several = fingers_down.size() > 1;
            held.at = tr ? wf::pointf_t{(double)tr->grab_position.x, (double)tr->grab_position.y} : cursor;
        } else
        {
            held.by = (pen_down && !by_mouse) ? held_t::TIP : held_t::MOUSE;
            held.at = cursor;
        }

        // No screen has it any more: every move plug-in forgets the edge it
        // would snap to and takes its preview away.
        wf::move_drag::drag_focus_output_signal nowhere;
        nowhere.previous_focus_output = wayfire_drag->current_output;
        nowhere.focus_output = nullptr;
        wayfire_drag->emit(&nowhere);
        wayfire_drag->handle_input_released();
        return held;
    }

    /** The desktops slide on this screen (a key, three fingers sideways). */
    static bool slides(wf::output_t *o)
    {
        return o->is_plugin_active("vswitch") || o->is_plugin_active("vswipe");
    }

    /** They slide and take a window along: vswitch hides it meanwhile, and
     *  shows it again only at the end. */
    static bool slides_with_window(wf::output_t *o)
    {
        if (!o->is_plugin_active("vswitch"))
        {
            return false;
        }

        const auto views = o->wset()->get_views();
        return std::any_of(views.begin(), views.end(), [] (auto& v)
        {
            return v->get_transformed_node()->template get_transformer<wf::scene::view_2d_transformer_t>(
                "vswitch-transformer") != nullptr;
        });
    }

    /** Nothing but what make_way() ends keeps Task view off this screen. */
    static bool free_to_open(screen_t& s)
    {
        auto o = s.output;
        if (slides(o))
        {
            return !slides_with_window(o);
        }

        return o->is_plugin_active("move") || o->is_plugin_active("resize") || o->can_activate_plugin(&s.active);
    }

    /** A window being resized would keep its screen out: it stays as large as
     *  it is. So would a slide between desktops: it is at its end at once. */
    static void make_way(wf::output_t *o)
    {
        if (o->is_plugin_active("resize") || (slides(o) && !slides_with_window(o)))
        {
            o->cancel_active_plugins();
        }
    }

    /** The window in the hand goes to another screen: until it is there it is
     *  in nobody's, but the button, finger or tip is still followed. */
    void set_aside()
    {
        held_t held;
        held.view   = drag.item->view;
        held.at     = drag.at;
        held.by     = !drag.finger ? held_t::MOUSE : (touch_id == PEN) ? held_t::TIP : held_t::TOUCH;
        held.finger = touch_id;
        held.width  = drag.w * drag.size.at(clock_now());
        if (!drag.carried)
        {
            hand_button = BTN_LEFT;
        }

        drag = {};
        for (auto& [o, s] : screens)
        {
            s->cut.go(0, clock_now(), look.still ? 0 : SETTLE_MS);
        }

        held_over = held;
        if (held.by == held_t::MOUSE)
        {
            follow_mouse();
        }
    }

    /** Task view is up: the window HELD is in the hand again. */
    bool carry_on(held_t held)
    {
        if (held.width)
        {
            held.at = (held.by == held_t::MOUSE) ? wf::get_core().get_cursor_position() : touch_at;
        }

        item_ptr item;
        screen_t *from = nullptr;
        for (auto& [o, s] : screens)
        {
            if (auto found = s->node ? find_any(*s, held.view) : nullptr)
            {
                item = found;
                from = s.get();
            }
        }

        if (!item || item->minimised || item->real.empty() || item->slot.empty())
        {
            return false; // (no window of the desktops', or its screen is locked)
        }

        const auto now = clock_now();
        const auto c   = from->corner();
        const wf::pointf_t at{held.at.x - c.x, held.at.y - c.y};
        const auto real = item->real;
        pick_up(*from, item, at, held.by != held_t::MOUSE);
        // It is held where it was held, and as large as it was: it gets
        // smaller in the hand while the desktops do.
        drag.carried = true;
        drag.flash   = 0;
        drag.gx = std::clamp((at.x - real.x) / real.w, 0.0, 1.0);
        drag.gy = std::clamp((at.y - real.y) / real.h, 0.0, 1.0);
        drag.size.jump(look.still ? drag_scale(drag.w, drag.h) : (held.width ? held.width : real.w) / drag.w);
        drag.size.go(drag_scale(drag.w, drag.h), now, look.still ? 0 : OPEN_MS);
        if (held.width)
        {
            drag.gx = drag.gy = 0.5; // (where it was held says nothing about where it is now)
        }

        if (held.by == held_t::MOUSE)
        {
            follow_mouse();
        } else if (!held.width) // (else it is this plug-in's touch already)
        {
            const int id     = (held.by == held_t::TIP) ? PEN : held.finger;
            const uint32_t t = wf::get_current_time();
            touch.reset();
            touch.down(id, t, held.at.x, held.at.y, true);
            touch.fire(t + touch.config.hold_ms); // held long enough
            touch_ids = {id};
            touch_id  = id;
            touch_on  = from;
            touch_at  = held.at;
            touch_hit = {};
            if (held.by == held_t::TOUCH)
            {
                // Wayfire saw this finger land, so it has to see it move and lift.
                shared_finger = id;
                finger_off    = {0, 0};
                finger_off_due = held.several;
            }

            kite::touch::set_taken(true);
        }

        if (held.width)
        {
            touch_on = drag.finger ? from : touch_on;
        }

        drag_to(held.at);
        return true;
    }

    std::set<int> fingers_down; // on the screen, whoever they are for
    int shared_finger = -1;
    wf::pointf_t finger_off{0, 0};
    bool finger_off_due = false; // known when it moves next

    // The mouse, wherever it goes (the taskbar and the search field are over
    // Task view), until the button is up again.
    template<class event_t>
    using after_input_t = wf::signal::connection_t<wf::post_input_event_signal<event_t>>;

    after_input_t<wlr_pointer_motion_event> on_mouse_moved = [this] (auto) { carried_by_mouse(); };
    after_input_t<wlr_pointer_motion_absolute_event> on_mouse_moved_to = [this] (auto) { carried_by_mouse(); };
    after_input_t<wlr_pointer_button_event> on_mouse_button =
        [this] (wf::post_input_event_signal<wlr_pointer_button_event> *ev)
    {
        if (ev->event && (ev->event->state == WL_POINTER_BUTTON_STATE_RELEASED) && (ev->event->button == hand_button))
        {
            const bool ours = drag.item && drag.carried && !drag.finger;
            let_go_of_mouse();
            if (held_over && (held_over->by == held_t::MOUSE))
            {
                held_over.reset(); // let go while it was on its way to another screen
            }

            if (ours)
            {
                drop();
                look_under();
            }
        }
    };

    void carried_by_mouse()
    {
        if (drag.item && drag.carried && !drag.finger)
        {
            drag_to(wf::get_core().get_cursor_position());
        }
    }

    void follow_mouse()
    {
        let_go_of_mouse(); // (never twice)
        wf::get_core().connect(&on_mouse_moved);
        wf::get_core().connect(&on_mouse_moved_to);
        wf::get_core().connect(&on_mouse_button);
    }

    void let_go_of_mouse()
    {
        on_mouse_moved.disconnect();
        on_mouse_moved_to.disconnect();
        on_mouse_button.disconnect();
    }

    /** The dragged window is at AT (layout) now. */
    void drag_to(wf::pointf_t at)
    {
        const auto now = clock_now();
        const bool moved = std::hypot(at.x - drag.at.x, at.y - drag.at.y) > 0;
        drag.at = at;
        screen_t *over = nullptr;
        for (auto& [o, s] : screens)
        {
            if (s->node && (o->get_layout_geometry() & at))
            {
                over = s.get();
            }
        }

        int desk = -1, before = -1;
        bool on_strip = false, on_add = false;
        double w = 0, h = 0;
        if (over)
        {
            const auto c = over->corner();
            const auto f = frame_of(*over);
            const double x = at.x - c.x, y = at.y - c.y;
            if (has_strip(*over))
            {
                const auto t = strip_hit(thumbs_now(*over, now, f, true), x, y, count() < MOST_DESKTOPS);
                if ((t.desk >= 0) || (t.before >= 0))
                {
                    desk     = t.desk;
                    before   = t.before;
                    on_strip = true;
                    if (desk == (int)desks.size())
                    {
                        on_add = true; // "New desktop"
                        before = desk;
                        desk   = -1;
                    }

                    w = f.thumb_w;
                    h = f.thumb_h;
                }
            }

            for (int i = 0; !on_strip && (i < (int)desks.size()); i++)
            {
                if (!desks[i]->leaving && card_at(over->area(), f, offset(i, now), 1).has(x, y))
                {
                    desk = i;
                }
            }
        }

        // Its own desktop on its own screen is no change.
        if (over && (over == drag.from) && (desk == place_of(drag.item->desk)))
        {
            desk = -1;
        }

        drag.over     = over;
        drag.desk     = desk;
        drag.before   = before;
        drag.on_strip = on_strip;
        drag.on_add   = on_add;
        const double rest = (drag.finger && !moved && (drag.size.to == LIFT)) ? LIFT : drag_scale(drag.w, drag.h);
        const double want = on_strip ? std::min({rest, 0.9 * w / drag.w, 0.9 * h / drag.h}) : rest;
        drag.size.go(want, now, look.still ? 0 : DRAG_MS);
        for (auto& [o, s] : screens)
        {
            const int cut = ((s.get() == over) && !on_add) ? before : -1;
            if (cut >= 0)
            {
                s->cut_at = cut;
            }

            s->cut.go((cut >= 0) ? 1 : 0, now, look.still ? 0 : SETTLE_MS);
        }

        kick(true);
    }

    /** Let go: onto a desktop, between two, or back to its place. */
    void drop()
    {
        const auto now = clock_now();
        if (drag.item && drag.from && drag.item->view->is_mapped() &&
            (drag.item->view->get_output() != drag.from->output))
        {
            scan(true); // it has just been taken to another screen
            regain();
        }

        let_go_of_mouse();
        held_over.reset();
        auto d = drag;
        drag   = {};
        for (auto& [o, s] : screens)
        {
            s->cut.go(0, now, look.still ? 0 : SETTLE_MS);
        }

        kick(true);
        auto item = d.item;
        if (!item || item->gone || !item->view->is_mapped() || !d.from || !d.from->node)
        {
            return;
        }

        drag = d; // (its place on the screen, once more)
        auto& s  = d.over ? *d.over : *d.from;
        rect_t r = drag_rect(s, now);
        drag     = {};
        int place = d.desk;
        if (d.on_strip && (d.before >= 0) && (count() < MOST_DESKTOPS))
        {
            // Between two thumbnails, or on "New desktop": a new one for it.
            const int number = number_of(d.before);
            apply(insert(count(), number));
            place = place_of_number(number);
        }

        if ((place < 0) || (place >= (int)desks.size()) || desks[place]->leaving)
        {
            fly_home(*d.from, *item, now, d);
            return;
        }

        auto to   = desks[place];
        auto view = item->view;
        if (view->sticky && (d.over == d.from))
        {
            fly_home(*d.from, *item, now, d); // it is on every desktop already
            return;
        }

        if (d.over != d.from)
        {
            wf::move_view_to_output(view, s.output, true);
        }

        shift(view, (number_of(place) - number_for(s.output, view)) * s.output->get_relative_geometry().width);
        if (d.over != d.from)
        {
            scan(true); // the other screen makes a picture of its own
        }

        item = find_any(s, view);
        if (!item)
        {
            return;
        }

        item->desk = to;
        item->pop.jump(1);
        // From where it was let go to its new place: into the thumbnail it was
        // dropped on (on that desktop's card it just appears), or on the card.
        const auto f = frame_of(s);
        if (d.on_strip)
        {
            item->slot    = {};
            item->dropped = r;
            item->landing.jump(look.still ? 1 : 0);
            item->landing.go(1, now, DRAG_MS, OUT_QUAD);
            item->pop.jump(look.still ? 1 : 0);
            item->pop.go(1, now, APPEAR_MS, OUT_CUBIC);
        } else
        {
            item->put(mapped(off_card(r, s.area(), f, offset(place, now), 1), f.card, s.laid_on));
        }

        scan(true);
        arrange(s, DRAG_MS);
        if (&s != d.from)
        {
            arrange(*d.from, SETTLE_MS);
        }

        idle_tidy.run_once([this] () { tidy_now(); });
    }

    static item_ptr find_any(screen_t& s, wayfire_toplevel_view v)
    {
        for (auto& i : s.items)
        {
            if (!i->gone && (i->view == v))
            {
                return i;
            }
        }

        return nullptr;
    }

    /** Dropped on nothing: it goes back. */
    void fly_home(screen_t& s, item_t& item, ms_t now, const drag_t& d)
    {
        drag = d;
        const auto r = drag_rect(s, now);
        drag = {};
        const auto place = item.slot;
        const int desk   = place_of(item.desk);
        const auto f     = frame_of(s);
        const auto start = mapped(off_card(r, s.area(), f, offset(desk, now), 1), f.card, s.laid_on);
        item.put(start);
        item.settle_at(place, now, look.still ? 0 : DRAG_MS);
        idle_tidy.run_once([this] () { tidy_now(); });
        kick(true);
    }

    /** Task view closes, or is taken down, with a window in the air. */
    void drop_nothing()
    {
        if (drag.item && drag.from && drag.from->node && !drag.item->gone)
        {
            const auto d = drag;
            fly_home(*d.from, *d.item, clock_now(), d);
        }

        let_go_of_mouse();
        held_over.reset();
        chosen_before = nullptr;
        drag = {};
        for (auto& [o, s] : screens)
        {
            s->cut.jump(0);
        }
    }

    // ------------------------------------------------------------ keyboard --

    /** The shell's search field has the keyboard; without the shell this node
     *  does, for the keys that matter. */
    void handle_keyboard_key(wf::seat_t*, wlr_keyboard_key_event ev) override
    {
        if (ev.state != WL_KEYBOARD_KEY_STATE_PRESSED)
        {
            return;
        }

        switch (ev.keycode)
        {
          case KEY_ESC:
            close();
            break;

          case KEY_ENTER:
          case KEY_KPENTER:
            activate();
            break;

          case KEY_LEFT:
            select("left");
            break;

          case KEY_RIGHT:
            select("right");
            break;

          case KEY_UP:
            select("up");
            break;

          case KEY_DOWN:
            select("down");
            break;

          case KEY_TAB:
            select("next");
            break;

          default:
            break;
        }
    }

    std::vector<item_ptr> shown_here() const
    {
        std::vector<item_ptr> out;
        if (!home || !screens.count(home))
        {
            return out;
        }

        const int here = std::clamp((int)std::round(scroll.to), 0, (int)desks.size() - 1);
        for (auto& i : screens.at(home)->items)
        {
            if ((i->desk == desks[here]) && !i->hidden && !i->gone)
            {
                out.push_back(i);
            }
        }

        return out;
    }

    /** The window Enter opens: the chosen one, else the last used that the
     *  search left, on this desktop before the others. */
    item_ptr target() const
    {
        if (auto chosen = selected.lock(); by_keys && chosen && !chosen->gone && !chosen->hidden)
        {
            return chosen;
        }

        auto latest = [] (const std::vector<item_ptr>& items)
        {
            item_ptr best;
            for (auto& i : items)
            {
                if (!i->gone && !i->hidden &&
                    (!best || (wf::get_focus_timestamp(i->view) > wf::get_focus_timestamp(best->view))))
                {
                    best = i;
                }
            }

            return best;
        };
        auto best = latest(shown_here());
        if (!best && !text.empty())
        {
            std::vector<item_ptr> all;
            for (auto& [o, s] : screens)
            {
                all.insert(all.end(), s->items.begin(), s->items.end());
            }

            best = latest(all);
        }

        return best;
    }

    void select(const std::string& direction)
    {
        const auto now = clock_now();
        const auto items = shown_here();
        if (items.empty() || (phase == CLOSING) || (phase == SHUT) || drag.item)
        {
            return;
        }

        std::vector<rect_t> slots;
        int from = -1;
        const auto old = by_keys ? selected.lock() : nullptr;
        const auto pointed = hovered.lock();
        for (size_t i = 0; i < items.size(); i++)
        {
            slots.push_back(items[i]->slot);
            if ((items[i] == old) || (!old && (items[i] == pointed)))
            {
                from = i;
            }
        }

        int to = from;
        if (from < 0)
        {
            // The first key shows the window Enter would open.
            const auto t = target();
            to = std::max<int>(0, std::find(items.begin(), items.end(), t) - items.begin());
            to = std::min<int>(to, items.size() - 1);
        } else if ((direction == "next") || (direction == "prev"))
        {
            const auto order = reading_order(slots);
            const int n  = order.size();
            const int at = std::find(order.begin(), order.end(), from) - order.begin();
            to = order[((at + ((direction == "next") ? 1 : -1)) % n + n) % n];
        } else
        {
            to = neighbour(slots, from, (direction == "right") - (direction == "left"),
                (direction == "down") - (direction == "up"));
        }

        const auto chosen = items[to];
        const int ms = look.still ? 0 : HOVER_MS;
        if (old && (old != chosen))
        {
            old->hover.go(0, now, ms);
        }

        linger.disconnect();
        by_keys  = true;
        selected = chosen;
        set_hover(nullptr);
        chosen->hover.go(1, now, ms);
        kick(true);
    }

    void activate()
    {
        if ((phase == OPENING) || (phase == OPEN))
        {
            choose(target());
        }
    }

    void close_selected()
    {
        const auto item = selected.lock();
        if (!by_keys || !item || item->gone)
        {
            return;
        }

        // The ring goes on to the next one; the windows settle at once.
        const auto items = shown_here();
        if (items.size() > 1)
        {
            select("next");
        } else
        {
            by_keys = false;
        }

        close_window(item);
    }

    /** Typing: the windows whose title or app does not hold TEXT go. */
    int filter(const std::string& words)
    {
        const auto now = clock_now();
        int here = 0, all = 0;
        text = words;
        const int place = std::clamp((int)std::round(scroll.to), 0, std::max(0, (int)desks.size() - 1));
        int elsewhere = -1;
        for (auto& [o, s] : screens)
        {
            bool changed = false;
            for (auto& i : s->items)
            {
                if (i->gone)
                {
                    continue;
                }

                const bool hide = !matches(i->view->get_title(), i->view->get_app_id(), text);
                changed |= hide != i->hidden;
                if (hide != i->hidden)
                {
                    i->hidden = hide;
                    i->alpha.go(hide ? 0 : 1, now, look.still ? 0 : HOVER_MS);
                }

                if (!hide)
                {
                    all++;
                    here += i->desk == desks[place];
                    if (i->desk != desks[place])
                    {
                        elsewhere = place_of(i->desk);
                    }
                }
            }

            if (changed)
            {
                arrange(*s, SETTLE_MS);
            }
        }

        if (!text.empty() && !here && (elsewhere >= 0))
        {
            go_to(elsewhere); // the only matches are on another desktop
        }

        if (auto chosen = selected.lock(); chosen && chosen->hidden)
        {
            selected.reset();
            by_keys = false;
        }

        return all;
    }

    // ------------------------------------------- three fingers, one edge --

    input_t<wlr_pointer_swipe_begin_event> on_swipe_begin =
        [this] (wf::input_event_signal<wlr_pointer_swipe_begin_event> *ev)
    {
        if (three)
        {
            swipe_over(true); // the last one's end never came
        }

        three = ev->event && (ev->event->fingers == 3);
        lock.reset();
    };

    input_t<wlr_pointer_swipe_update_event> on_swipe_update =
        [this] (wf::input_event_signal<wlr_pointer_swipe_update_event> *ev)
    {
        if (!three || !ev->event)
        {
            return;
        }

        const auto now  = clock_now();
        const auto was  = lock.axis;
        const auto axis = lock.move(ev->event->dx, ev->event->dy);
        if (axis == swipe_lock_t::UNDECIDED)
        {
            return;
        }

        if (was == swipe_lock_t::UNDECIDED)
        {
            if (axis == swipe_lock_t::VERTICAL)
            {
                if (!begin_updown(TOUCHPAD, UP_DOWN, lock.dy < 0, now))
                {
                    three = false;
                }
            } else if ((phase == OPEN) || (phase == OPENING))
            {
                begin_sideways(TOUCHPAD, SIDEWAYS, now);
            } else
            {
                three = false; // the desktops' own slide (vswipe)
            }

            return;
        }

        if (updown.active())
        {
            updown.move(-ev->event->dy, now);
        } else if (sideways.active())
        {
            sideways.move(-ev->event->dx, now);
        }

        kick(true);
    };

    input_t<wlr_pointer_swipe_end_event> on_swipe_end = [this] (wf::input_event_signal<wlr_pointer_swipe_end_event> *ev)
    {
        if (three)
        {
            swipe_over(ev->event && ev->event->cancelled);
        }
    };

    void swipe_over(bool cancelled)
    {
        three = false;
        const auto now = clock_now();
        if (updown.active())
        {
            end_updown(now, cancelled);
        } else if (sideways.active())
        {
            end_sideways(now, cancelled);
        }
    }

    /** Up from the desktop, or up and down with Task view there. */
    bool begin_updown(swipe_kind_t kind, double distance, bool up, ms_t now)
    {
        if (drag.item || touch_busy() || ((phase == SHUT) && !up))
        {
            return false;
        }

        const double from = open_at(now);
        if ((phase == SHUT) || (phase == CLOSING))
        {
            if (!open(nullptr, true))
            {
                return false;
            }
        }

        if (look.still)
        {
            // Nothing follows the fingers: up opens it, down closes it.
            up ? open_to(1, now, OPEN_MS, OUT_SINE) : close();
            return false;
        }

        phase = OPENING;
        set_hover(nullptr);
        updown.begin(kind, from, distance, 0, 1, now);
        progress.jump(from);
        return true;
    }

    void end_updown(ms_t now, bool cancelled)
    {
        const auto end = cancelled ? updown.cancel(now) : updown.end(now);
        progress.jump(updown.at());
        if (end.to >= 1)
        {
            progress.go(1, now, end.ms, OUT_CUBIC);
            phase = OPENING;
        } else
        {
            close();
            progress.jump(updown.at());
            progress.go(0, now, end.ms, OUT_CUBIC);
        }

        kick(true);
    }

    void begin_sideways(swipe_kind_t kind, double distance, ms_t now)
    {
        if (look.still || drag.item)
        {
            return;
        }

        set_hover(nullptr);
        sideways.begin(kind, scroll.at(now), distance, 0, std::max(0, (int)desks.size() - 1), now);
    }

    /** Stops following fingers that are still down. */
    void let_go_sideways()
    {
        if (sideways.active())
        {
            scroll.jump(sideways.at());
            sideways  = {};
            unsettled = true;
        }
    }

    void end_sideways(ms_t now, bool cancelled)
    {
        if (!sideways.active())
        {
            return;
        }

        const auto end = cancelled ? sideways.cancel(now) : sideways.end(now);
        scroll.jump(sideways.at());
        go_to((int)end.to, end.ms, OUT_CUBIC);
        unsettled = true;
    }

    /** A finger from the bottom edge (kite-edge), once the shell said yes. */
    wf::signal::connection_t<edge_swipe_signal> on_edge = [this] (edge_swipe_signal *ev)
    {
        edge_at    = ev->distance;
        edge_down  = ev->phase == edge_swipe_signal::MOVE;
        if (!edge)
        {
            return;
        }

        const auto now = clock_now();
        if (ev->phase == edge_swipe_signal::MOVE)
        {
            updown.move(ev->distance - edge_seen, now);
            edge_seen = ev->distance;
            kick(true);
        } else
        {
            edge = false;
            end_updown(now, ev->phase == edge_swipe_signal::CANCEL);
        }
    };
    double edge_at = 0, edge_seen = 0;
    bool edge_down = false;

    /** Opens under the finger that is on its way up from the edge. */
    bool follow_edge(wf::output_t *on)
    {
        const auto now = clock_now();
        if (!edge_down || look.still || (phase != SHUT))
        {
            return open(on, false);
        }

        if (!open(on, true))
        {
            return false;
        }

        updown.begin(FINGER, 0, 0.4 * home->get_relative_geometry().height, 0, 1, now);
        edge = true;
        edge_seen = edge_at;
        return true;
    }

    // -------------------------------------------------------------- touch --
    //
    // A finger on Task view is taken before Wayfire hands it on, so that
    // kite-touchpad's long press stays out (kite-touch-mark.hpp). The rules are
    // kite-taskview-touch.hpp's: a tap is a click, a sideways move takes the
    // desktops along, touch and hold picks a window up.

    kite::taskview_touch_t touch;
    wf::wl_timer<false> touch_hold;
    screen_t *touch_on = nullptr;
    int touch_id = -1;
    std::set<int> touch_ids; // the fingers taken; any other one is Wayfire's as always
    wf::pointf_t touch_at{0, 0};
    hit_t touch_hit;

    bool touch_busy() const
    {
        return touch.busy();
    }

    void touch_forget()
    {
        touch_hold.disconnect();
        touch_on  = nullptr;
        touch_hit = {};
        if (!touch.busy())
        {
            kite::touch::set_taken(false);
        }
    }

    static wf::pointf_t in_layout(wlr_input_device *device, double x, double y)
    {
        double lx = 0, ly = 0;
        wlr_cursor_absolute_to_layout_coords(wf::get_core().get_wlr_cursor(), device, x, y, &lx, &ly);
        return {lx, ly};
    }

    input_t<wlr_touch_down_event> on_touch_down = [this] (wf::input_event_signal<wlr_touch_down_event> *ev)
    {
        if (ev->event)
        {
            fingers_down.insert(ev->event->touch_id);
        }

        if (ev->event && ev->event->touch &&
            (touch.busy() || (ev->mode != wf::input_event_processing_mode_t::IGNORE)) &&
            taken_down(ev->event->touch_id, ev->event->time_msec,
                kite::touch::point(ev->event->touch, ev->event->x, ev->event->y)))
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }
    };

    /** A finger (or the pen's tip, PEN) lands at P: whether it is Task view's. */
    bool taken_down(int id, uint32_t ms, wf::pointf_t p)
    {
        if (touch.busy())
        {
            touch_ids.insert(id); // another finger of a touch that is ours
            touch.down(id, ms, 0, 0, false);
            if (!touch.deadline())
            {
                touch_hold.disconnect();
            }

            return true;
        }

        // (Touch mode Touchpad is about fingers: a pen points at things in it too.)
        if ((phase == SHUT) || drag.item ||
            ((id != PEN) && (option<std::string>("kite-touchpad/mode", "") == "touchpad")))
        {
            return false;
        }

        const auto hit = kite::touch::find_node_under(p);
        screen_t *on   = nullptr;
        for (auto& [o, s] : screens)
        {
            if (s->node && hit && (hit->node.get() == s->node.get()))
            {
                on = s.get();
            }
        }

        if (!on)
        {
            return false; // the search field, the taskbar: theirs
        }

        kite::touch::set_taken(true);
        const auto now = clock_now();
        const auto c   = on->corner();
        touch_ids = {id};
        touch_on  = on;
        touch_id  = id;
        touch_at  = p;
        touch_hit = (phase == OPEN) ? this->hit(*on, {p.x - c.x, p.y - c.y}, now) : hit_t{};
        touch.down(id, ms, p.x, p.y,
            (touch_hit.what == hit_t::WINDOW) || (touch_hit.what == hit_t::THUMB) ||
            (touch_hit.what == hit_t::THUMB_NAME));
        if (touch.deadline())
        {
            touch_hold.set_timeout(touch.config.hold_ms, [this] () { touch_held(); });
        }

        return true;
    }

    input_t<wlr_touch_motion_event> on_touch_motion = [this] (wf::input_event_signal<wlr_touch_motion_event> *ev)
    {
        if (!ev->event || !ev->event->touch || !touch_ids.count(ev->event->touch_id))
        {
            return;
        }

        auto at = kite::touch::point(ev->event->touch, ev->event->x, ev->event->y);
        if (ev->event->touch_id == shared_finger)
        {
            if (std::exchange(finger_off_due, false))
            {
                finger_off = {touch_at.x - at.x, touch_at.y - at.y};
            }

            at = {at.x + finger_off.x, at.y + finger_off.y};
        } else
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }

        taken_motion(ev->event->touch_id, ev->event->time_msec, at);
    };

    void taken_motion(int id, uint32_t ms, wf::pointf_t p)
    {
        if (id != touch_id)
        {
            return;
        }

        const auto now  = clock_now();
        const auto last = touch_at;
        touch_at = p;
        const auto was   = touch.get_state();
        const auto state = touch.motion(touch_id, ms, touch_at.x, touch_at.y);
        if (!touch.deadline())
        {
            touch_hold.disconnect();
        }

        if (!touch_on || (phase == SHUT) || (phase == CLOSING))
        {
            return;
        }

        if (held_over)
        {
            return; // the window it holds is on its way to another screen
        }

        if (drag.item && drag.finger)
        {
            drag_to(touch_at);
        } else if ((state == kite::taskview_touch_t::SWIPE) && (phase == OPEN))
        {
            if (was != state)
            {
                begin_sideways(FINGER, frame_of(*touch_on).pitch, now);
            }

            if (sideways.active())
            {
                sideways.move(last.x - touch_at.x, now);
                kick(true);
            }
        }
    }

    input_t<wlr_touch_up_event> on_touch_up = [this] (wf::input_event_signal<wlr_touch_up_event> *ev)
    {
        if (!ev->event)
        {
            return;
        }

        fingers_down.erase(ev->event->touch_id);
        const bool shared = ev->event->touch_id == shared_finger;
        if (shared)
        {
            shared_finger = -1;
        }

        if (taken_up(ev->event->touch_id, ev->event->time_msec) && !shared)
        {
            ev->mode = wf::input_event_processing_mode_t::IGNORE;
        }
    };

    /** Lifted again: whether it was Task view's. */
    bool taken_up(int id, uint32_t ms)
    {
        if (!touch_ids.erase(id))
        {
            return false;
        }

        const auto now     = clock_now();
        const bool ours    = id == touch_id;
        const auto outcome = touch.up(id, ms, touch_at.x, touch_at.y);
        if (ours && held_over && (held_over->by != held_t::MOUSE))
        {
            held_over.reset(); // let go while it was on its way to another screen
        }

        if (ours && (phase != SHUT))
        {
            if (drag.item && drag.finger)
            {
                drop();
            } else if (sideways.active() && !three)
            {
                end_sideways(now, false);
            } else if ((outcome == kite::taskview_touch_t::TAP) && touch_on && (phase == OPEN))
            {
                const auto h = touch_now();
                if ((h.what != hit_t::NOTHING) || (touch_hit.what == hit_t::NOTHING))
                {
                    const auto c = touch_on->corner();
                    act(h, {touch_at.x - c.x, touch_at.y - c.y});
                }
            }
        }

        if (ours)
        {
            touch_id = -1;
        }

        if (!touch.busy())
        {
            touch_forget();
        }

        return true;
    }

    // The pen's tip does what a finger does. Wayfire 0.9 gives a pen to apps
    // only (tablet.cpp, handle_tip: nothing without a surface that takes
    // tablets under it), so in Task view a tap of the pen did nothing. The
    // events go on to Wayfire, which moves the cursor (kite-pen-dot's dot).
    static constexpr int PEN = 1 << 24; // no finger's number

    static bool is_pen(wlr_tablet_tool *tool)
    {
        // A puck or a lens on a drawing tablet is a mouse.
        return tool && (tool->type != WLR_TABLET_TOOL_TYPE_MOUSE) && (tool->type != WLR_TABLET_TOOL_TYPE_LENS);
    }

    input_t<wlr_tablet_tool_tip_event> on_pen_tip = [this] (wf::input_event_signal<wlr_tablet_tool_tip_event> *ev)
    {
        if (!ev->event || !is_pen(ev->event->tool))
        {
            return;
        }

        if (std::isnan(ev->event->x) && (ev->event->state == WLR_TABLET_TOOL_TIP_UP))
        {
            return; // only for the app under it, whose window the pen moves now (kite-pen.hpp, end_for_app)
        }

        pen_down = ev->event->state == WLR_TABLET_TOOL_TIP_DOWN;
        if (!pen_down)
        {
            taken_up(PEN, ev->event->time_msec);
        } else if ((phase != SHUT) && !touch_ids.count(PEN))
        {
            taken_down(PEN, ev->event->time_msec, in_layout(&ev->event->tablet->base, ev->event->x, ev->event->y));
        }
    };

    input_t<wlr_tablet_tool_axis_event> on_pen_axis = [this] (wf::input_event_signal<wlr_tablet_tool_axis_event> *ev)
    {
        if (!ev->event || !is_pen(ev->event->tool) || (phase == SHUT) ||
            !(ev->event->updated_axes & (WLR_TABLET_TOOL_AXIS_X | WLR_TABLET_TOOL_AXIS_Y)))
        {
            return;
        }

        // (An axis that did not change is not in the event: the cursor's own, as Wayfire does.)
        const double x = (ev->event->updated_axes & WLR_TABLET_TOOL_AXIS_X) ? ev->event->x : NAN;
        const double y = (ev->event->updated_axes & WLR_TABLET_TOOL_AXIS_Y) ? ev->event->y : NAN;
        const auto at  = in_layout(&ev->event->tablet->base, x, y);
        if (touch_ids.count(PEN))
        {
            taken_motion(PEN, ev->event->time_msec, at);
        } else
        {
            pen_over(at);
        }
    };

    /** The pen is near, over AT: it points as the mouse does, or the X on a
     *  window and on a thumbnail would never show for it. */
    void pen_over(wf::pointf_t at)
    {
        const auto under = kite::touch::find_node_under(at);
        for (auto& [o, s] : screens)
        {
            if (s->node && under && (under->node.get() == s->node.get()))
            {
                const auto c = s->corner();
                pointer_moved_to(*s, {at.x - c.x, at.y - c.y});
                return;
            }
        }

        if (pointer_on)
        {
            pointer_on = nullptr; // on the search field or the taskbar
            look_under();
        }
    }

    /** The pen left without a lift first (it never should): lifted. */
    input_t<wlr_tablet_tool_proximity_event> on_pen_proximity =
        [this] (wf::input_event_signal<wlr_tablet_tool_proximity_event> *ev)
    {
        if (ev->event && is_pen(ev->event->tool) && (ev->event->state == WLR_TABLET_TOOL_PROXIMITY_OUT))
        {
            pen_down = false;
            taken_up(PEN, ev->event->time_msec);
            if ((phase != SHUT) && pointer_on)
            {
                pointer_on = nullptr;
                look_under();
            }
        }
    };

    /** What the finger is on as things are now. The row of desktops may have
     *  changed since it landed, so a place in it is looked up again; nothing
     *  when something else lies there meanwhile. */
    hit_t touch_now() const
    {
        if (!touch_on || (!touch_hit.in_row() && (touch_hit.what != hit_t::CARD)))
        {
            return touch_hit;
        }

        const auto c = touch_on->corner();
        const auto h = hit(*touch_on, {touch_at.x - c.x, touch_at.y - c.y}, clock_now());
        return (h.what == touch_hit.what) ? h : hit_t{};
    }

    /** Half a second on a window: it is picked up, and flashes. On a desktop's
     *  thumbnail: its name, as a right click. */
    void touch_held()
    {
        if (!touch.fire(touch.deadline()) || !touch_on || (phase != OPEN))
        {
            return;
        }

        if (touch_hit.in_row())
        {
            const auto h = touch_now();
            if (h.in_row() && (h.desk >= 0))
            {
                ask_name(*touch_on, h.desk);
            }
        }

        if (!touch_hit.item || touch_hit.item->gone)
        {
            return;
        }

        const auto c = touch_on->corner();
        pick_up(*touch_on, touch_hit.item, {touch_at.x - c.x, touch_at.y - c.y}, true);
    }

    wf::signal::connection_t<kite::touch::shield_signal> on_shield = [this] (kite::touch::shield_signal*)
    {
        if (phase != SHUT)
        {
            idle_look.run_once([this] () { look_under(); });
            kick(true);
        }
    };

    // ------------------------------------------------- the desktop's news --

    void soon()
    {
        if (phase != SHUT)
        {
            idle_scan.run_once([this] () { scan(true); regain(); look_under(); });
            idle_tidy.run_once([this] () { tidy_now(); }); // (a drag may have ended with its window)
        }
    }

    wf::signal::connection_t<wf::view_mapped_signal> on_mapped = [this] (wf::view_mapped_signal *ev)
    {
        if (is_pill(ev->view))
        {
            fade_pill(ev->view); // before its first frame
        } else if (wf::toplevel_cast(ev->view))
        {
            soon();
        }
    };

    /** A window is about to go: its picture fades, so there has to be one of our own. */
    wf::signal::connection_t<wf::view_pre_unmap_signal> on_pre_unmap = [this] (wf::view_pre_unmap_signal *ev)
    {
        for (auto& [o, s] : screens)
        {
            for (auto& i : s->items)
            {
                for (auto& p : i->parts)
                {
                    if (p.picture->view.get() == ev->view.get())
                    {
                        p.picture->keep();
                    }
                }
            }
        }
    };

    wf::signal::connection_t<wf::view_unmapped_signal> on_unmapped = [this] (wf::view_unmapped_signal *ev)
    {
        auto view = wf::toplevel_cast(ev->view);
        if (!view)
        {
            return;
        }

        if (held_over && (held_over->view == view))
        {
            held_over.reset();
        }

        chosen_before = (chosen_before == view) ? nullptr : chosen_before;
        for (auto& [o, s] : screens)
        {
            if (!s->node)
            {
                continue;
            }

            for (auto& i : s->items)
            {
                for (auto& p : i->parts)
                {
                    if (p.picture->view == view)
                    {
                        p.picture->freeze();
                    }
                }

                if (i->view != view)
                {
                    continue;
                }

                if (drag.item == i)
                {
                    drag = {};
                    for (auto& [other, t] : screens)
                    {
                        t->cut.go(0, clock_now(), look.still ? 0 : SETTLE_MS);
                    }
                }

                if (pressed.item == i)
                {
                    pressed = {};
                }

                // Closed with the pointer: the others keep their places until
                // it rests, so the next one's button is where it was.
                if ((clock_now() - closing_from_here < 3000) && !by_keys && !kite::touch::shield_up() &&
                    (pointer_on == s.get()))
                {
                    s->frozen = true;
                    wait_to_settle(*s);
                }
            }
        }

        soon();
    };

    void wait_to_settle(screen_t& s)
    {
        auto raw = &s;
        s.thaw.set_timeout(LINGER_MS, [this, raw] ()
        {
            const auto now = clock_now();
            if (!raw->frozen || (phase != OPEN))
            {
                return;
            }

            const bool on_window = (pointer_on == raw) && (hit(*raw, pointer_at, now).item != nullptr);
            if ((pointer_on == raw) && ((now - pointer_moved < LINGER_MS) || on_window))
            {
                again.run_once([this, raw] () { wait_to_settle(*raw); });
                return;
            }

            raw->frozen = false;
            arrange(*raw, SETTLE_MS);
        });
    }

    wf::wl_idle_call again;

    // (each output's own signal, and for a new parent each window's)
    wf::signal::connection_t<wf::view_minimized_signal> on_minimised = [this] (auto) { soon(); };
    wf::signal::connection_t<wf::view_parent_changed_signal> on_parent = [this] (auto) { soon(); };
    wf::signal::connection_t<wf::view_title_changed_signal> on_title = [this] (wf::view_title_changed_signal *ev)
    {
        for (auto& [o, s] : screens)
        {
            for (auto& i : s->items)
            {
                if (i->view == wf::toplevel_cast(ev->view))
                {
                    i->title_scale = 0;
                    kick(true);
                }
            }
        }
    };

    // A window changed its size or its desktop (each output's own signal).
    wf::signal::connection_t<wf::view_geometry_changed_signal> on_moved = [this] (auto)
    {
        if (phase != SHUT)
        {
            idle_scan.run_once([this] () { scan(true); regain(); });
        }
    };

    /** A window went to another screen (one of a screen that was unplugged, or
     *  back to it when it returned: whoever does that, and whenever). */
    wf::signal::connection_t<wf::view_moved_to_wset_signal> on_other_wset = [this] (auto) { soon(); };

    /** Something else set how many desktops there are (vwidth in the settings
     *  file, put back by "Reset the desktop"): the row is this plug-in's. */
    wf::signal::connection_t<wf::workspace_grid_changed_signal> on_grid = [this] (auto)
    {
        if (!ours && !desks.empty())
        {
            idle_grid.run_once([this] ()
            {
                if (phase == SHUT)
                {
                    sync_desks();
                }
            });
        }
    };
    wf::wl_idle_call idle_grid;

    void watch_grids()
    {
        on_grid.disconnect();
        for (auto& [o, s] : screens)
        {
            o->wset()->connect(&on_grid);
        }
    }

    /** Something else changed a screen's desktop (a notification brought a
     *  window forward, three fingers sideways): the others go along, as
     *  desktops change on every screen together, and Task view's row too. */
    wf::signal::connection_t<wf::workspace_changed_signal> on_switched = [this] (wf::workspace_changed_signal *ev)
    {
        if (!ours && ev->output && screens.count(ev->output))
        {
            leader = ev->output;
            idle_step.run_once([this] () { fall_in(); });
        }
    };

    void fall_in()
    {
        if (!leader || !screens.count(leader) || leader->is_plugin_active("vswipe"))
        {
            return; // (again when the fingers have lifted: on_plugin)
        }

        const int number = leader->wset()->get_current_workspace().x;
        leader = nullptr;
        if (number < count())
        {
            go_to(place_of_number(number));
        }
    }

    wf::output_t *leader = nullptr;
    wf::wl_idle_call idle_step, idle_welcome;
    std::set<wf::output_t*> newcomers;

    // A screen got another set of windows (one it had before it was unplugged).
    wf::signal::connection_t<wf::workspace_set_changed_signal> on_other_set =
        [this] (wf::workspace_set_changed_signal *ev)
    {
        if (ev->output && screens.count(ev->output))
        {
            watch_grids();
            welcome(ev->output);
        }
    };

    /** A screen has another size, scale or place (after a cable was pulled
     *  the others often move): Task view is drawn anew for it. */
    wf::signal::connection_t<wf::output_configuration_changed_signal> on_resized =
        [this] (wf::output_configuration_changed_signal *ev)
    {
        const auto it = ev->output ? screens.find(ev->output) : screens.end();
        if ((it == screens.end()) || !it->second->node)
        {
            return;
        }

        auto& s = *it->second;
        forget_icons(s);
        s.wallpaper = wallpaper_of(s);
        restyle();
        wf::scene::update(s.node, wf::scene::update_flag::GEOMETRY);
        settle_soon(); // (it is no newcomer: which desktop is on screen, it knows)
    };
    wf::signal::connection_t<wf::workarea_changed_signal> on_workarea = [this] (auto)
    {
        for (auto& [o, s] : screens)
        {
            if (s->node)
            {
                arrange(*s, SETTLE_MS);
            }
        }
    };

    wf::signal::connection_t<wf::output_plugin_activated_changed_signal> on_plugin =
        [this] (wf::output_plugin_activated_changed_signal *ev)
    {
        // Something had a screen for itself when Task view opened: it joins now.
        const auto late = screens.find(ev->output);
        if (!ev->activated && ((phase == OPENING) || (phase == OPEN)) && (late != screens.end()) &&
            !late->second->node && (ev->plugin_name != late->second->active.name))
        {
            settle_soon();
        }

        if (!ev->activated && ((ev->plugin_name == "vswitch") || (ev->plugin_name == "vswipe")))
        {
            idle_tidy.run_once([this] () { tidy_now(); }); // the slide between desktops is over
            if (leader)
            {
                idle_step.run_once([this] () { fall_in(); });
            }
        }
    };

    wf::signal::connection_t<wf::reload_config_signal> on_config = [this] (auto)
    {
        const auto old = look;
        look = look_t::read();
        if (phase != SHUT)
        {
            look.still = old.still; // not in the middle of it
            restyle();
            kick(true);
        } else
        {
            restyle();
        }
    };

    // ----------------------------------------------------------------- IPC --

    void tell(const nlohmann::json& event)
    {
        for (auto c : watchers)
        {
            c->send_json(event);
        }
    }

    void tell_state(const char *state)
    {
        nlohmann::json event;
        event["event"] = "kite-overview";
        event["state"] = state;
        if (home)
        {
            event["output-id"] = home->get_id();
        }

        tell(event);
    }

    nlohmann::json state_json() const
    {
        auto j = wf::ipc::json_ok();
        static const char *names[] = {"closed", "opening", "open", "closing"};
        const auto now = clock_now();
        j["state"]     = names[phase];
        j["open"]      = (phase == OPENING) || (phase == OPEN);
        j["progress"]  = (phase == SHUT) ? 0.0 : open_at(now);
        j["count"]     = std::max(1, count());
        j["names"]     = names_json();
        j["current"]   = current_number();
        j["home"]      = home ? nlohmann::json(home->get_id()) : nlohmann::json(nullptr); // the screen with the row
        j["selected"]  = nullptr;
        if (auto chosen = selected.lock(); by_keys && chosen)
        {
            j["selected"] = chosen->view->get_id();
        }

        j["dragged"] = drag.item ? nlohmann::json(drag.item->view->get_id()) : nlohmann::json(nullptr);
        if (drag.item && drag.from)
        {
            const auto c = drag.from->corner(); // where the picture in the hand is, in the layout
            j["hand"] = wf::ipc::geometry_to_json(to_box(drag_rect(*drag.from, now).moved(c.x, c.y)));
        }

        const auto t = (phase == SHUT) ? nullptr : target();
        j["target"]  = t ? nlohmann::json(t->view->get_id()) : nlohmann::json(nullptr);
        j["windows"] = nlohmann::json::array();
        for (auto& [o, s] : screens)
        {
            if (!s->node)
            {
                continue;
            }

            const auto f = frame_of(*s);
            for (auto& i : s->items)
            {
                if (i->gone)
                {
                    continue;
                }

                const auto r = pose(*s, *i, now, open_at(now), f);
                nlohmann::json w;
                w["id"]      = i->view->get_id();
                w["copied"]  = std::any_of(i->parts.begin(), i->parts.end(),
                    [] (auto& p) { return p.picture->ready() && !p.picture->borrowed(); });
                w["desktop"] = number_of(std::max(0, place_of(i->desk)));
                w["output"]  = o->get_id();
                w["hidden"]  = i->hidden;
                w["x"]     = r.x;
                w["y"]     = r.y;
                w["width"] = r.w;
                w["height"] = r.h;
                j["windows"].push_back(w);
            }

            if (o == home)
            {
                j["card"] = wf::ipc::geometry_to_json(to_box(f.card));
                j["thumbnails"] = nlohmann::json::array();
                const auto t = thumbs_now(*s, now, f);
                for (int i = 0; i < count(); i++)
                {
                    j["thumbnails"].push_back(wf::ipc::geometry_to_json(to_box(t[place_of_number(i)])));
                }

                j["new"] = (count() < MOST_DESKTOPS) ? wf::ipc::geometry_to_json(to_box(t.back())) :
                    nlohmann::json(nullptr);
            }
        }

        return j;
    }

    static int number(const nlohmann::json& data, const char *key, int fallback)
    {
        return (data.is_object() && data.contains(key) && data[key].is_number()) ? (int)data[key].get<double>() :
               fallback;
    }

    static bool flag(const nlohmann::json& data, const char *key)
    {
        return data.is_object() && data.contains(key) && data[key].is_boolean() && data[key].get<bool>();
    }

    static wf::output_t *output_in(const nlohmann::json& data)
    {
        const int id = number(data, "output-id", -1);
        return (id >= 0) ? wf::ipc::find_output_by_id(id) : wf::get_core().seat->get_active_output();
    }

    void register_ipc()
    {
        auto method = [this] (const std::string& name, std::function<nlohmann::json(const nlohmann::json&)> call)
        {
            ipc->register_method("kite-overview/" + name, wf::ipc::method_callback(
                [call] (nlohmann::json data) { return call(data); }));
        };
        method("open", [this] (const nlohmann::json& data)
        {
            lift   = std::clamp(number(data, "lift", 0), 0, 400);
            saving = flag(data, "saving");
            auto o = output_in(data);
            const bool ok = flag(data, "follow") ? follow_edge(o) : open(o, false);
            return ok ? state_json() : wf::ipc::json_error("Task view cannot open now");
        });
        method("room", [this] (const nlohmann::json& data)
        {
            lift   = std::clamp(number(data, "lift", 0), 0, 400);
            saving = flag(data, "saving");
            for (auto& [o, s] : screens)
            {
                if (s->node)
                {
                    arrange(*s, SETTLE_MS);
                }
            }

            return state_json();
        });
        method("close", [this] (const nlohmann::json&)
        {
            close();
            return state_json();
        });
        method("state", [this] (const nlohmann::json&) { return state_json(); });
        method("filter", [this] (const nlohmann::json& data)
        {
            if ((phase == SHUT) || !data.contains("text") || !data["text"].is_string())
            {
                return wf::ipc::json_error("text: a string, with Task view open");
            }

            const int n = filter(data["text"].get<std::string>());
            auto j = state_json();
            j["matches"] = n;
            return j;
        });
        method("select", [this] (const nlohmann::json& data)
        {
            static const std::set<std::string> known{"left", "right", "up", "down", "next", "prev"};
            if (!data.contains("direction") || !data["direction"].is_string() ||
                !known.count(data["direction"].get<std::string>()))
            {
                return wf::ipc::json_error("direction: left, right, up, down, next or prev");
            }

            select(data["direction"].get<std::string>());
            return state_json();
        });
        method("activate", [this] (const nlohmann::json&)
        {
            activate();
            return state_json();
        });
        method("close-selected", [this] (const nlohmann::json&)
        {
            close_selected();
            return state_json();
        });
        method("go", [this] (const nlohmann::json& data)
        {
            const int n = number(data, "desktop", -1);
            if ((n < 0) || (n >= count()))
            {
                return wf::ipc::json_error("no such desktop");
            }

            go_to(place_of_number(n));
            return state_json();
        });
        method("step", [this] (const nlohmann::json& data)
        {
            if (const int d = number(data, "delta", 0))
            {
                step(d);
            }

            return state_json();
        });
        method("add", [this] (const nlohmann::json& data)
        {
            const int n = add_desktop();
            if (n < 0)
            {
                return wf::ipc::json_error("no more than " + std::to_string(MOST_DESKTOPS) + " desktops");
            }

            if (flag(data, "go"))
            {
                go_to(place_of_number(n));
            }

            auto j = state_json();
            j["desktop"] = n;
            return j;
        });
        method("desktops", [this] (const nlohmann::json& data) { return set_desktops(data); });
        method("frames", [this] (const nlohmann::json& data)
        {
            return beats.report(data.is_object() && data.value("clear", false));
        });
        method("desktop-picture", [this] (const nlohmann::json& data) { return desktop_picture(data); });
        ipc->register_method("kite-overview/watch", wf::ipc::method_callback_full(
            [this] (nlohmann::json, wf::ipc::client_interface_t *client)
        {
            if (client)
            {
                watchers.insert(client);
            }

            return state_json();
        }));
        ipc->connect(&on_client_gone);
    }

    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev) { watchers.erase(ev->client); };

    /** What desktops there are ({"names"}), one's name, or one closes. */
    nlohmann::json set_desktops(const nlohmann::json& data)
    {
        if (phase == SHUT)
        {
            sync_desks();
        }

        const bool news = data.is_object() && data.contains("names") && data["names"].is_array() &&
            !(flag(data, "start") && told);
        if (news)
        {
            told = true;
            doomed.clear(); // this list is newer
            std::vector<std::string> names;
            for (auto& n : data["names"])
            {
                names.push_back(n.is_string() ? n.get<std::string>() : std::string());
            }

            // (none given: as many as the compositor was started with)
            const int wanted = names.empty() ? count() : std::min<int>(names.size(), MOST_DESKTOPS);
            names.resize(wanted);
            if (wanted > count())
            {
                auto plan = insert(count(), count());
                while ((int)plan.size() < wanted)
                {
                    plan.push_back(-1);
                }

                apply(plan);
            }

            for (int i = 0; i < wanted; i++)
            {
                desks[place_of_number(i)]->name = names[i];
            }

            for (int i = count() - 1; i >= wanted; i--)
            {
                doomed.push_back(desks[place_of_number(i)]);
            }

            tell_desktops(without(count(), {})); // with their names
            tidy_now();
            kick(true);
        }

        const int named = number(data, "desktop", -1);
        if ((named >= 0) && (named < count()) && data.contains("name") && data["name"].is_string())
        {
            desks[place_of_number(named)]->name = data["name"].get<std::string>();
            tell_desktops(without(count(), {})); // (one told before this one may still be on its way)
            kick(true);
        }

        const int gone = number(data, "close", -1);
        if ((gone >= 0) && !close_desktop(gone))
        {
            return wf::ipc::json_error("that desktop cannot be closed");
        }

        return state_json();
    }

    /** One desktop's windows, laid out as on its card, for a card of the
     *  shell's: a PNG file on a clear background. */
    nlohmann::json desktop_picture(const nlohmann::json& data)
    {
        auto o = output_in(data);
        const int n = number(data, "x", -1), w = number(data, "width", 0), h = number(data, "height", 0);
        if (!o || (n < 0) || (n >= o->wset()->get_workspace_grid_size().width))
        {
            return wf::ipc::json_error("no such desktop");
        }

        if ((w < 8) || (h < 8) || (w > MAX_PICTURE) || (h > MAX_PICTURE))
        {
            return wf::ipc::json_error("width and height: 8 to 1024");
        }

        const int width = o->get_relative_geometry().width;
        const int dx    = (n - o->wset()->get_current_workspace().x) * width;
        std::vector<wayfire_toplevel_view> views;
        std::vector<rect_t> real;
        auto all = o->wset()->get_views(wf::WSET_MAPPED_ONLY | wf::WSET_SORT_STACKING);
        for (auto it = all.rbegin(); it != all.rend(); ++it)
        {
            if (counts(*it) && ((*it)->sticky || (number_for(o, *it) == n)))
            {
                views.push_back(*it);
                real.push_back(to_rect((*it)->get_pending_geometry()).moved((*it)->sticky ? 0 : -dx, 0));
            }
        }

        const auto work = to_rect(o->workarea->get_workarea());
        const auto places = spread(real, work, work.scaled(CARD_MAX, work.cx(), work.cy()));
        const auto card   = work.scaled(CARD_MAX, work.cx(), work.cy());
        wf::render_target_t fb;
        OpenGL::render_begin();
        fb.allocate(w, h);
        OpenGL::render_end();
        fb.geometry = {0, 0, w, h};
        OpenGL::render_begin(fb);
        OpenGL::clear({0, 0, 0, 0});
        OpenGL::render_end();
        {
            std::vector<std::unique_ptr<window_picture_t>> pictures;
            for (auto& v : views)
            {
                pictures.push_back(std::make_unique<window_picture_t>(v, nullptr));
                const double k = 4.0 * w * places.slots[pictures.size() - 1].w / card.w /
                    std::max(1.0, real[pictures.size() - 1].w);
                pictures.back()->refresh(std::clamp(k, 0.1, 1.0));
            }

            if (painter.begin(fb, wf::region_t{fb.geometry}))
            {
                for (size_t i = 0; i < views.size(); i++)
                {
                    auto& p = *pictures[i];
                    const auto r   = mapped(places.slots[i], card, {0, 0, (double)w, (double)h});
                    const double k = r.w / std::max(1.0, real[i].w);
                    painter.picture(p.tex(), p.width(), p.height(), p.flipped(),
                        {r.x + p.box.x * k, r.y + p.box.y * k, p.box.w * k, p.box.h * k}, p.part,
                        views[i]->minimized ? MINIMISED : 1.0f);
                }
            }

            painter.end();
        }

        const auto path = save(fb, o, n);
        OpenGL::render_begin();
        fb.release();
        OpenGL::render_end();
        if (path.empty())
        {
            return wf::ipc::json_error("could not write the picture");
        }

        auto j = wf::ipc::json_ok();
        j["path"]    = path;
        j["windows"] = views.size();
        return j;
    }

    static std::string save(const wf::render_target_t& fb, wf::output_t *o, int n)
    {
        const int w = fb.viewport_width, h = fb.viewport_height;
        std::vector<uint8_t> pixels((size_t)w * h * 4);
        OpenGL::render_begin(fb);
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, fb.fb));
        GL_CALL(glPixelStorei(GL_PACK_ALIGNMENT, 1));
        GL_CALL(glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, pixels.data()));
        OpenGL::render_end();
        // GL's rows run from the bottom up; cairo wants ARGB, premultiplied as
        // it is already.
        auto image = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, w, h);
        const int stride = cairo_image_surface_get_stride(image);
        auto out = cairo_image_surface_get_data(image);
        for (int y = 0; y < h; y++)
        {
            const uint8_t *from = pixels.data() + (size_t)(h - 1 - y) * w * 4;
            auto to = reinterpret_cast<uint32_t*>(out + (size_t)y * stride);
            for (int x = 0; x < w; x++, from += 4)
            {
                to[x] = ((uint32_t)from[3] << 24) | ((uint32_t)from[0] << 16) | ((uint32_t)from[1] << 8) | from[2];
            }
        }

        cairo_surface_mark_dirty(image);
        const char *run = getenv("XDG_RUNTIME_DIR");
        const std::string dir = std::string(run && *run ? run : "/tmp") + "/kite-taskview";
        mkdir(dir.c_str(), 0700);
        const std::string path = dir + "/desktop-" + std::to_string(o->get_id()) + "-" + std::to_string(n) + ".png";
        const std::string part = path + ".part";
        const bool ok = (cairo_surface_write_to_png(image, part.c_str()) == CAIRO_STATUS_SUCCESS) &&
            (std::rename(part.c_str(), path.c_str()) == 0);
        cairo_surface_destroy(image);
        return ok ? path : std::string();
    }
};

void screen_t::handle_pointer_enter(wf::pointf_t at)
{
    wf::get_core().set_cursor("default");
    host->pointer_moved_to(*this, at);
}

void screen_t::handle_pointer_leave()
{
    if (host->pointer_on == this)
    {
        host->pointer_on = nullptr;
        if (host->sideways.active() && !host->three && !host->touch_busy())
        {
            host->end_sideways(clock_now(), false); // two fingers' end would not come here any more
        }

        host->look_under();
    }
}

void screen_t::handle_pointer_motion(wf::pointf_t at, uint32_t)
{
    host->pointer_moved_to(*this, at);
}

void screen_t::handle_pointer_button(const wlr_pointer_button_event& ev)
{
    host->button(*this, ev.button, ev.state == WL_POINTER_BUTTON_STATE_PRESSED);
}

void screen_t::handle_pointer_axis(const wlr_pointer_axis_event& ev)
{
    host->axis(*this, ev);
}
}
}

DECLARE_WAYFIRE_PLUGIN(kite::overview::overview_t);
