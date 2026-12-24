// kite-screens: a screen that goes leaves its windows on the screens that are
// left, and gets them back when it returns (owner, 2026-12-24: "if you still
// find another bug, please fix it").
//
// It takes the place of Wayfire's preserve-output, which kept the windows of a
// real monitor that went on a workspace set of no screen at all, out of reach
// until the same monitor was back: pull the cable, or close the lid with a
// monitor connected, and every window there was gone. (That plug-in leaves
// simulated screens alone, so no test of ours had seen it.) Wayfire's own way
// without it brings them over, but squeezes the windows of every desktop onto
// the one in front.
//
// A screen goes (unplugged, switched off, made a copy, the lid closed):
// - output_pre_remove_signal comes while the screen and its windows are still
//   whole. Each window goes to the screen Wayfire will give the focus to: on
//   the same desktop, inside the work area, against the same edges, in the
//   same order; maximised, snapped and full-screen ones stay that. Dialogs go
//   with their windows. Wayfire then finds nothing left to move.
// - The last screen goes: its windows wait on Wayfire's stand-in (NOOP-1) and
//   go on from there to whichever screen comes.
//
// A screen comes back (known by maker, model and serial number, on any
// connector):
// - On the next idle, once kite-overview has given it the desktops, the
//   windows that were taken from it go back to where they were, on the desktop
//   they are on now (desktops may have been closed or added meanwhile).
// - Only those nobody touched: one that was moved, resized, snapped or taken
//   to another screen meanwhile stays where it is. What the windows do by
//   themselves right after a move (the app's answer, kite-place's corrections,
//   a taskbar that comes or goes) does not count: see settle().
// - A window that lost two screens in turn (a dock) remembers both.
//
// All of it is forgotten with the session. Battery: nothing runs between these
// signals but one timer for two seconds after a move.
#include <algorithm>
#include <memory>
#include <set>
#include <string>
#include <vector>

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/move-drag-interface.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/toplevel.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view-helpers.hpp>
#include <wayfire/window-manager.hpp>
#include <wayfire/workarea.hpp>
#include <wayfire/workspace-set.hpp>

#include "kite-screens-rules.hpp"

namespace kite
{
namespace screens
{
constexpr int SETTLE_MS = 2000; // the taskbar follows to another screen in this time

static rect_t rect(const wf::geometry_t& g)
{
    return {g.x, g.y, g.width, g.height};
}

/** How a window stands on its screen. */
struct state_t
{
    spot_t spot;
    rect_t workarea; // the screen's, then
    rect_t screen;   // its size, then
    uint32_t edges  = 0;
    bool fullscreen = false;
};

/** A screen a window was taken from, and how it stood there. */
struct home_t
{
    std::string screen;    // identity()
    std::string connector; // its name then
    state_t state;
};

/** On a window that was moved: its homes, the last one last, and how it
 *  stands now if nobody touched it. */
struct moved_t : public wf::custom_data_t
{
    std::vector<home_t> homes;
    state_t now;
    state_t from;         // what its place here was worked out from
    bool at_home = false; // back on a home of the same size: that place is exact
};

class kite_screens : public wf::plugin_interface_t
{
    wf::wl_idle_call later;
    wf::wl_timer<false> settled;
    wf::shared_data::ref_ptr_t<wf::move_drag::core_drag_t> drag_helper;
    bool moving   = false;           // this plug-in is moving windows
    bool settling = false;           // what they do now is still its doing
    std::set<std::string> twins;     // identities two screens had at once
    std::weak_ptr<wf::view_interface_t> had_focus;

    // --------------------------------------------------------- the screens --

    static bool stand_in(wf::output_t *output)
    {
        return output->handle->name && (std::string(output->handle->name).rfind("NOOP-", 0) == 0);
    }

    static std::string id_of(wf::output_t *output)
    {
        return identity(output->handle->make, output->handle->model, output->handle->serial, output->handle->name);
    }

    /** Where the windows of GOING go: the screen that has the focus, or gets it. */
    static wf::output_t *refuge(wf::output_t *going)
    {
        auto& core   = wf::get_core();
        auto *active = core.seat->get_active_output();
        if (active && (active != going))
        {
            return active;
        }

        auto *next = core.output_layout->get_next_output(going);
        if (next && (next != going) && !stand_in(next))
        {
            return next;
        }

        for (auto *output : core.output_layout->get_outputs())
        {
            if ((output != going) && !stand_in(output))
            {
                return output;
            }
        }

        return next == going ? nullptr : next;
    }

    /** TO has at least the desktops LIKE has. A screen that just came has one,
     *  and one that has none of its windows yet shows the same as LIKE. */
    static void same_desktops(wf::output_t *to, wf::output_t *like)
    {
        const auto want = like->wset()->get_workspace_grid_size();
        const auto have = to->wset()->get_workspace_grid_size();
        if (have.width >= want.width)
        {
            return;
        }

        to->wset()->set_workspace_grid_size({want.width, std::max(have.height, want.height)});
        if (to->wset()->get_views().empty())
        {
            to->wset()->set_workspace(like->wset()->get_current_workspace());
        }
    }

    // --------------------------------------------------------- the windows --

    static state_t state_of(wayfire_toplevel_view view)
    {
        auto *output = view->get_output();
        state_t state;
        state.spot = spot_of(rect(view->get_pending_geometry()), output->wset()->get_current_workspace().x,
            output->get_screen_size().width);
        state.workarea   = rect(output->workarea->get_workarea());
        state.screen     = rect(output->get_relative_geometry());
        state.edges      = view->pending_tiled_edges();
        state.fullscreen = view->pending_fullscreen();
        return state;
    }

    /** Does NOW stand as THEN did, whatever desktop it is on? Full screen,
     *  maximised and snapped are always somebody's doing; its PLACE only
     *  counts once it has settled, and such a window has none of its own. */
    static bool same(const state_t& now, const state_t& then, bool place)
    {
        return (now.fullscreen == then.fullscreen) && (now.edges == then.edges) &&
               (!place || now.fullscreen || now.edges || (now.spot.at == then.spot.at));
    }

    /** The place it had at HOME; the desktop, and whether it is maximised or
     *  full screen, as it is NOW. */
    static state_t as_at(const home_t& home, state_t now)
    {
        now.spot.at  = home.state.spot.at;
        now.workarea = home.state.workarea;
        now.screen   = home.state.screen;
        return now;
    }

    /** VIEW, on its screen already, where STATE says: at HOME, if that still
     *  has its size, to the pixel (the taskbar may not be there yet), else
     *  inside the work area. */
    static void place(wayfire_toplevel_view view, const state_t& state, bool home)
    {
        auto *output    = view->get_output();
        const auto wset = view->get_wset();
        const auto here = wset->get_current_workspace();
        const int count = wset->get_workspace_grid_size().width;
        const wf::point_t desktop{std::clamp(state.spot.desktop, 0, std::max(1, count) - 1), here.y};
        if (state.fullscreen)
        {
            wf::get_core().default_wm->fullscreen_request(view, output, true, desktop);
        } else if (state.edges)
        {
            wf::get_core().default_wm->tile_request(view, state.edges, desktop);
        } else
        {
            const auto wa = rect(output->workarea->get_workarea());
            spot_t spot   = state.spot;
            if ((!home || !(rect(output->get_relative_geometry()) == state.screen)) && !(wa == state.workarea))
            {
                const auto& margins = view->toplevel()->pending().margins;
                const auto smallest = view->toplevel()->get_min_size();
                spot.at = fit(spot.at, state.workarea, wa,
                    std::max(1, smallest.width) + margins.left + margins.right,
                    std::max(1, smallest.height) + margins.top + margins.bottom);
            }

            view->set_geometry({x_of(spot, here.x, count, output->get_screen_size().width),
                spot.at.y, spot.at.width, spot.at.height});
        }
    }

    using places_t = std::vector<std::pair<wayfire_toplevel_view, wf::geometry_t>>;

    /** VIEW (the first) and its dialogs, where they are. */
    static places_t places_of(wayfire_toplevel_view view)
    {
        places_t places{{view, view->get_pending_geometry()}};
        for (auto& dialog : view->enumerate_views())
        {
            if (dialog != view)
            {
                places.push_back({dialog, dialog->get_pending_geometry()});
            }
        }

        return places;
    }

    /** The dialogs keep the place over their window that BEFORE has. */
    static void follow(const places_t& before)
    {
        const auto was = before[0].second, is = before[0].first->get_pending_geometry();
        for (size_t i = 1; i < before.size(); i++)
        {
            const auto& [dialog, g] = before[i];
            dialog->move(g.x + is.x - was.x, g.y + is.y - was.y);
        }
    }

    /** VIEW to the screen TO, standing there as STATE says. */
    void move(wayfire_toplevel_view view, wf::output_t *to, const state_t& state, bool home = false)
    {
        const auto before = places_of(view); // kite-place corrects each as soon as it is there
        const auto from = view->get_wset();
        moving = true;
        wf::start_move_view_to_wset(view, to->wset());
        place(view, state, home);
        follow(before);
        wf::view_moved_to_wset_signal moved;
        moved.view     = view;
        moved.old_wset = from;
        moved.new_wset = to->wset();
        wf::get_core().emit(&moved);
        if (auto data = view->get_data<moved_t>())
        {
            data->now     = state_of(view);
            data->from    = state;
            data->at_home = home && (rect(to->get_relative_geometry()) == state.screen);
        }

        moving = false;
    }

    /** The windows of OUTPUT, the one at the back first (each goes on top of
     *  those before it). */
    static std::vector<wayfire_toplevel_view> windows(wf::output_t *output)
    {
        auto views = output->wset()->get_views(wf::WSET_SORT_STACKING);
        std::reverse(views.begin(), views.end());
        return views;
    }

    // ------------------------------------------------------- a screen goes --

    wf::signal::connection_t<wf::output_pre_remove_signal> on_going = [this] (wf::output_pre_remove_signal *ev)
    {
        auto& core = wf::get_core();
        auto *to   = refuge(ev->output);
        if ((core.get_current_state() != wf::compositor_state_t::RUNNING) || !to)
        {
            return;
        }

        remember_focus();
        look_at_all();
        const bool real = !stand_in(ev->output);
        const auto id   = id_of(ev->output);
        same_desktops(to, ev->output);
        for (auto& view : windows(ev->output))
        {
            auto state = state_of(view);
            auto moved = view->get_data_safe<moved_t>();
            if (real)
            {
                moved->homes.push_back({id, ev->output->handle->name, state});
            } else if (!moved->homes.empty())
            {
                state = as_at(moved->homes.back(), state); // the stand-in is small
            }

            move(view, to, state);
        }

        settle();
        later.run_once([this] { screens_changed(); });
    };

    // ------------------------------------------------------- a screen comes --

    wf::signal::connection_t<wf::output_added_signal> on_coming = [this] (wf::output_added_signal *ev)
    {
        for (auto *other : wf::get_core().output_layout->get_outputs())
        {
            if ((other != ev->output) && (id_of(other) == id_of(ev->output)))
            {
                twins.insert(id_of(other));
            }
        }

        ev->output->connect(&on_workarea);
        look_at_all();
        later.run_once([this] { screens_changed(); });
    };

    /** The first of HOMES that is connected (its place in the list), -1 for
     *  none. Two monitors that call themselves the same go by connector. */
    int home_here(const std::vector<home_t>& homes, wf::output_t **found) const
    {
        for (int i = 0; i < (int)homes.size(); i++)
        {
            for (auto *output : wf::get_core().output_layout->get_outputs())
            {
                if (!stand_in(output) && (id_of(output) == homes[i].screen) &&
                    (!twins.count(homes[i].screen) || (homes[i].connector == output->handle->name)))
                {
                    *found = output;
                    return i;
                }
            }
        }

        return -1;
    }

    void screens_changed()
    {
        remember_focus();
        look_at_all();
        for (auto *from : wf::get_core().output_layout->get_outputs())
        {
            for (auto& view : windows(from))
            {
                auto moved = view->get_data<moved_t>();
                wf::output_t *home = nullptr;
                const int which    = moved ? home_here(moved->homes, &home) : -1;
                if (which < 0)
                {
                    // A screen that nobody knew came in place of the last one.
                    auto *real = stand_in(from) ? refuge(from) : nullptr;
                    if (real && !stand_in(real))
                    {
                        const auto now = state_of(view);
                        same_desktops(real, from);
                        move(view, real, moved && !moved->homes.empty() ? as_at(moved->homes.back(), now) : now);
                        settle();
                    }

                    continue;
                }

                const auto state = as_at(moved->homes[which], state_of(view));
                moved->homes.resize(which);
                if (home != from)
                {
                    same_desktops(home, from);
                    move(view, home, state, true);
                }

                settle(); // which forgets the windows that have no other home
            }
        }

        give_focus_back();
    }

    /** Wayfire's session lock holds every screen, also one that just came. */
    static bool locked()
    {
        for (auto *output : wf::get_core().output_layout->get_outputs())
        {
            if (output->is_inhibited())
            {
                return true;
            }
        }

        return false;
    }

    void remember_focus()
    {
        auto active = wf::toplevel_cast(wf::get_core().seat->get_active_view());
        if (active && had_focus.expired() && !locked())
        {
            had_focus = active->weak_from_this();
        }
    }

    /** The window that had the keyboard has it again, wherever it went: not
     *  while the screen is locked, nor when an app was chosen meanwhile. */
    void give_focus_back()
    {
        auto& core = wf::get_core();
        auto view  = wf::toplevel_cast(had_focus.lock().get());
        had_focus.reset();
        if (view && view->is_mapped() && !view->minimized && view->get_output() && !stand_in(view->get_output()) &&
            !locked() && (!core.seat->get_active_view() || wf::toplevel_cast(core.seat->get_active_view())))
        {
            core.seat->focus_output(view->get_output());
            core.seat->focus_view(view);
        }
    }

    // ------------------------------------------------------- who moved it --

    /** For a moment after a move the windows find their place: then what they
     *  have come to is what "untouched" means. */
    void settle()
    {
        settling = true;
        settled.disconnect();
        settled.set_timeout(SETTLE_MS, [this] ()
        {
            look_at_all(); // snapped or made full screen meanwhile
            settling = false;
            each_moved([] (wayfire_toplevel_view view, moved_t& moved)
            {
                moved.now = state_of(view);
                if (moved.homes.empty())
                {
                    view->erase_data<moved_t>();
                }
            });
        });
    }

    template<class F>
    static void each_moved(F&& what)
    {
        for (auto& any : wf::get_core().get_all_views())
        {
            auto view  = wf::toplevel_cast(any);
            auto moved = view ? view->get_data<moved_t>() : nullptr;
            if (moved && view->get_output() && view->get_wset())
            {
                what(view, *moved);
            }
        }
    }

    /** Somebody may have touched VIEW: then it stays where it is from now on. */
    void look_at(wayfire_toplevel_view view)
    {
        auto moved = view && !moving ? view->get_data<moved_t>() : nullptr;
        if (moved && view->get_output() && view->get_wset() && !same(state_of(view), moved->now, !settling))
        {
            view->erase_data<moved_t>();
        }
    }

    void look_at_all()
    {
        each_moved([this] (wayfire_toplevel_view view, moved_t&) { look_at(view); });
    }

    /** Not at once: kite-place answers a new work area or scale before this
     *  plug-in hears of it, and that is nobody's doing. */
    wf::wl_idle_call judge;
    wf::signal::connection_t<wf::view_geometry_changed_signal> on_geometry =
        [this] (wf::view_geometry_changed_signal *ev)
    {
        if (!moving && !settling && ev->view && ev->view->get_data<moved_t>())
        {
            judge.run_once([this] { look_at_all(); });
        }
    };

    /** Taken to another screen by somebody else. */
    wf::signal::connection_t<wf::view_moved_to_wset_signal> on_taken = [this] (wf::view_moved_to_wset_signal *ev)
    {
        if (!moving && ev->view && (ev->old_wset != ev->new_wset))
        {
            ev->view->erase_data<moved_t>();
        }
    };

    /** A drag is always somebody's, also right after a move. */
    wf::signal::connection_t<wf::move_drag::drag_done_signal> on_dropped =
        [this] (wf::move_drag::drag_done_signal *ev)
    {
        for (auto& one : ev->all_views)
        {
            if (one.view)
            {
                one.view->erase_data<moved_t>();
            }
        }
    };

    /** A drag of the border or a corner, as well. */
    wf::signal::connection_t<wf::output_plugin_activated_changed_signal> on_plugin =
        [this] (wf::output_plugin_activated_changed_signal *ev)
    {
        auto view = wf::toplevel_cast(wf::get_core().seat->get_active_view());
        if (!ev->activated && (ev->plugin_name == "resize") && view)
        {
            view->erase_data<moved_t>();
        }
    };

    /** A taskbar came or went, a screen was turned or got another scale: what
     *  the windows do about it is not somebody's doing. Soon after a move it
     *  is the taskbar that follows: then they are made to fit anew, from how
     *  they stood at home. */
    wf::wl_idle_call refit; // on an idle: a screen that turns has not told its windows yet
    wf::signal::connection_t<wf::workarea_changed_signal> on_workarea = [this] (wf::workarea_changed_signal*)
    {
        if (settling && !moving)
        {
            refit.run_once([this] { fit_anew(); });
        }

        still_settling();
    };

    void fit_anew()
    {
        look_at_all();
        moving = true;
        each_moved([] (wayfire_toplevel_view view, moved_t& moved)
        {
            const auto now = state_of(view);
            if (!moved.at_home && !now.fullscreen && !now.edges)
            {
                auto state = moved.from;
                state.spot.desktop = now.spot.desktop;
                const auto before = places_of(view);
                place(view, state, false);
                follow(before);
                moved.now = state_of(view);
            }
        });
        moving = false;
    }

    wf::signal::connection_t<wf::output_layout_configuration_changed_signal> on_layout =
        [this] (wf::output_layout_configuration_changed_signal*) { still_settling(); };

    void still_settling()
    {
        bool any = false;
        each_moved([&any] (wayfire_toplevel_view, moved_t&) { any = true; });
        if (any)
        {
            settle();
        }
    }

  public:
    void init() override
    {
        auto& core = wf::get_core();
        core.output_layout->connect(&on_going);
        core.output_layout->connect(&on_coming);
        core.output_layout->connect(&on_layout);
        core.connect(&on_geometry);
        core.connect(&on_taken);
        core.connect(&on_plugin);
        drag_helper->connect(&on_dropped);
        for (auto *output : core.output_layout->get_outputs())
        {
            output->connect(&on_workarea);
        }
    }

    void fini() override
    {
        later.disconnect();
        judge.disconnect();
        refit.disconnect();
        settled.disconnect();
        for (auto& view : wf::get_core().get_all_views())
        {
            view->erase_data<moved_t>();
        }
    }
};
}
}

DECLARE_WAYFIRE_PLUGIN(kite::screens::kite_screens);
