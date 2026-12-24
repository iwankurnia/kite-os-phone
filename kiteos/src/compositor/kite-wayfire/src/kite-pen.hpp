// A pen on what the compositor draws itself, for the plug-ins that draw it:
// kite-decor's title bars, kite-switcher's card, kite-peek's previews
// (2026-12-23). Wayfire 0.9 hands a pen's tip to apps only (tablet.cpp,
// handle_tip: nothing happens without a surface under it that takes tablets),
// and takes the pointer's focus away while a pen is near, so there only the
// dot showed and a tap did nothing.
//
// Each plug-in owns a pen_t and answers for its own nodes: LAND is asked what
// lies under a tip that came down, and only the plug-in whose node that is
// says yes. The topmost node is one plug-in's or an app's, never two's:
//
// - An app's surface is nobody's here, so apps get what they always got. The
//   events are only listened to, after Wayfire has handled them (then the
//   cursor is where the pen is, which is where the move and resize plug-ins
//   and the cards read it); none is changed or held back.
// - Task view takes the pen itself (kite-overview), and its node is over all
//   of these while it is open. The lock screen is a surface over all of them.
//
// A puck or a lens on a drawing tablet counts as a mouse and is not for here.
//
// An app that draws its own title bar gets the tip and asks for the move or
// the resize itself (kite-decor.cpp, "an app's own title bar"): then the app is
// told that the tip lifted (end_for_app), as it hears nothing more of it.
//
// drag_t moves or resizes a window with the pen: Wayfire's move and resize
// plug-ins take the pointer's input for themselves (input_grab_t), but with a
// pen near the pointer gets none, so theirs is handed to them here.
//
// Battery: nothing without a pen. With one, a comparison per event while the
// tip is not on something of the plug-in's (kite-switcher and kite-peek listen
// only while their card is there); one look at what lies under the tip when
// it lands, and one per movement over the previews' card. No timer.
#pragma once

#include "kite-pen-rules.hpp"
#include "kite-touch-mark.hpp"

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/scene-input.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>

#include <linux/input-event-codes.h>

#include <cmath>
#include <functional>
#include <memory>

namespace kite
{
namespace pen
{
inline bool is_pen(const wlr_tablet_tool *tool)
{
    return tool && (tool->type != WLR_TABLET_TOOL_TYPE_MOUSE) && (tool->type != WLR_TABLET_TOOL_TYPE_LENS) &&
           (tool->type != WLR_TABLET_TOOL_TYPE_TOTEM);
}

/** What lies under the pen (null: nothing). */
inline wf::scene::node_ptr node_under()
{
    auto hit = kite::touch::find_node_under(wf::get_core().get_cursor_position());
    return (hit && hit->node) ? hit->node->shared_from_this() : nullptr;
}

/** A node of core's own that does nothing with input (one of the scene's
 *  layers), to hand to core (transfer_grab) in place of a plug-in's that must
 *  not stay the pointer's focus while a pen has the pointer switched off. */
inline wf::scene::node_ptr idle_node()
{
    return wf::get_core().scene()->layers[(int)wf::scene::layer::DWIDGET];
}

/** AT (the layout's coordinates) in NODE's own. */
inline wf::pointf_t local_to(wf::scene::node_t *node, wf::pointf_t at)
{
    return node->to_local(node->parent() ? local_to(node->parent(), at) : at);
}

/** The left button, for a pointer_interaction_t. */
inline wlr_pointer_button_event left_button(bool down, uint32_t ms)
{
    wlr_pointer_button_event ev{};
    ev.time_msec = ms;
    ev.button    = BTN_LEFT;
    ev.state     = down ? WL_POINTER_BUTTON_STATE_PRESSED : WL_POINTER_BUTTON_STATE_RELEASED;
    return ev;
}

/** The pen's tip, for one plug-in. The cursor is where the pen is in every
 *  call but LIFT with LOST, which may come later. */
class pen_t
{
  public:
    /** A tip landed on NODE (may be null): true when that is ours. */
    std::function<bool(const wf::scene::node_ptr& node, uint32_t ms)> land;
    /** Our tip moved. */
    std::function<void(uint32_t ms)> move;
    /** Our tip is up again; LOST: not lifted, nothing may be pressed by it. */
    std::function<void(uint32_t ms, bool lost)> lift;
    /** Every pen event with the tip up or down while listening, and the pen
     *  going out of reach (AWAY); may be left empty. */
    std::function<void(uint32_t ms, bool away)> hover;

    void listen()
    {
        if (!listening)
        {
            listening = true;
            wf::get_core().connect(&on_tip);
            wf::get_core().connect(&on_axis);
            wf::get_core().connect(&on_proximity);
        }
    }

    /** No more events; a tip that is down is forgotten without a word. */
    void stop()
    {
        listening = false;
        on_tip.disconnect();
        on_axis.disconnect();
        on_proximity.disconnect();
        hold.drop();
    }

    /** The tip is ours no longer (what it was on is gone). */
    void forget()
    {
        hold.drop();
    }

    bool holding() const
    {
        return hold.holding();
    }

    /** The app under the tip hears that it lifted; it stays ours. Through
     *  Wayfire, so that its state and wlroots' are those of a lifted tip:
     *  taking the surface away alone leaves wlroots thinking the tip is down
     *  (proximity_out), and the next tap would not reach any app. */
    void end_for_app()
    {
        if (!hold.holding())
        {
            return;
        }

        wlr_tablet_tool_tip_event ev{};
        ev.tablet    = tablet;
        ev.tool      = tool;
        ev.time_msec = wf::get_current_time();
        ev.x     = NAN; // where the cursor is (wlr_cursor_warp_absolute)
        ev.y     = NAN;
        ev.state = WLR_TABLET_TOOL_TIP_UP;
        ending   = true;
        wl_signal_emit_mutable(&wf::get_core().get_wlr_cursor()->events.tablet_tool_tip, &ev);
        ending = false;
    }

  private:
    hold_t hold;
    bool listening = false;
    bool ending    = false;         // end_for_app's own event is going round
    wlr_tablet *tablet    = nullptr; // of the tip that is ours, while it is
    wlr_tablet_tool *tool = nullptr;

    wf::signal::connection_t<wf::post_input_event_signal<wlr_tablet_tool_tip_event>> on_tip =
        [this] (wf::post_input_event_signal<wlr_tablet_tool_tip_event> *ev)
    {
        if (ending || !ev->event || !is_pen(ev->event->tool))
        {
            return;
        }

        const uint32_t ms = ev->event->time_msec;
        if (ev->event->state == WLR_TABLET_TOOL_TIP_UP)
        {
            if (hold.lifts(ev->event->tool) == hold_t::end_t::LIFT)
            {
                lift(ms, false);
            }

            return;
        }

        if (hold.lands() == hold_t::end_t::LOST)
        {
            lift(ms, true);
        }

        const auto at = wf::get_core().get_cursor_position();
        if (land(node_under(), ms))
        {
            tablet = ev->event->tablet;
            tool   = ev->event->tool;
            hold.take(tool, at.x, at.y);
        }
    };

    wf::signal::connection_t<wf::post_input_event_signal<wlr_tablet_tool_axis_event>> on_axis =
        [this] (wf::post_input_event_signal<wlr_tablet_tool_axis_event> *ev)
    {
        if ((!hold.holding() && !hover) || !ev->event || !is_pen(ev->event->tool))
        {
            return;
        }

        const uint32_t ms = ev->event->time_msec;
        if (hover)
        {
            hover(ms, false);
        }

        const auto at = wf::get_core().get_cursor_position();
        if (hold.moves(ev->event->tool, at.x, at.y))
        {
            move(ms);
        }
    };

    // Before Wayfire handles it: it gives the pointer its focus back then, and
    // whatever the pen had hold of must have let go.
    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_proximity_event>> on_proximity =
        [this] (wf::input_event_signal<wlr_tablet_tool_proximity_event> *ev)
    {
        if (!ev->event || !is_pen(ev->event->tool) || (ev->event->state != WLR_TABLET_TOOL_PROXIMITY_OUT))
        {
            return;
        }

        const uint32_t ms = ev->event->time_msec;
        if (hold.leaves(ev->event->tool) == hold_t::end_t::LOST)
        {
            lift(ms, true);
        }

        if (hover)
        {
            hover(ms, true);
        }
    };
};

/**
 * A move or a resize by the pen, done by Wayfire's own plug-ins.
 *
 * They put a node of theirs over the screen and hand it to core
 * (transfer_grab), which makes it the pointer's focus even while a pen has the
 * pointer switched off. It must not stay that: with the pointer off Wayfire
 * does not take the focus away again when the plug-in is done, and goes on
 * telling the node about movements, so the resize plug-in went on resizing
 * after the lift, and crashed the session once the window had closed
 * (resize.cpp, input_motion has no check). So the node is remembered here and
 * told what the pen does, only while it is in the scene, and core is given an
 * idle node in its place at once.
 */
class drag_t
{
  public:
    /** Has START begin a move or a resize; whether one did. */
    bool begin(const std::function<void()>& start)
    {
        auto& core = wf::get_core();
        end(wf::get_current_time());
        core.transfer_grab(idle_node());
        start();
        adopt(idle_node());
        if (!running())
        {
            // The keyboard goes back to the window it was with.
            wf::scene::update(core.scene(), wf::scene::update_flag::REFOCUS);
        }

        return running();
    }

    bool running() const
    {
        return target && target->parent();
    }

    /** The pen moved (the cursor is there already). */
    void motion(uint32_t ms)
    {
        if (!running())
        {
            target = nullptr;
            return;
        }

        const auto before = wf::get_core().get_cursor_focus();
        const auto node   = target;
        node->pointer_interaction().handle_pointer_motion(wf::get_core().get_cursor_position(), ms);
        adopt(before); // on to another screen: that screen's node now
    }

    /** The pen lifted, or is lost: the window stays where it is. */
    void end(uint32_t ms)
    {
        const auto node = std::move(target);
        target = nullptr;
        if (node && node->parent())
        {
            node->pointer_interaction().handle_pointer_button(left_button(false, ms));
        }
    }

  private:
    wf::scene::node_ptr target; // the move or resize plug-in's node

    /** The node core got since the pointer's focus was BEFORE, if it is new. */
    void adopt(const wf::scene::node_ptr& before)
    {
        auto now = wf::get_core().get_cursor_focus();
        if (now && (now != before) && (now != idle_node()))
        {
            target = now;
            wf::get_core().transfer_grab(idle_node());
        }
    }
};
}
}
