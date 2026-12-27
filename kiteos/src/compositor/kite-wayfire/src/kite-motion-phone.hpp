// The phone's screen as kite-mobile-motion sees it: what is in front, what is
// on its way, what the finger has in hand. (kite-mobile-motion.cpp is the
// plug-in around it.)
//
// "The compositor moves, apps draw": while anything moves, everything on the
// screen is painted by one node (kite-motion-stage.hpp) from pictures the
// windows have drawn already (kite-motion-picture.hpp). What the screen WILL
// be is true from the moment a finger lets go: the window in front, the
// keyboard's focus and where a touch goes change at once, and the movement
// only catches up. So nobody waits for an animation, and every one of them
// can be taken up by the next finger where it is.
//
// Lifetimes. Windows go away at any moment, also in the middle of all this:
// - a window is kept as a weak pointer and asked for each time;
// - before it unmaps its picture is copied (live_t::freeze), and from then on
//   the task is only that picture until nothing shows it any more;
// - cards, the finger and the front name a task by number, never by address;
// - the scene and the hooks are changed from an idle call or from an event,
//   never while a frame is painted;
// - when the output goes, all of this goes with it, and is made anew for the
//   next one from the windows there are.
//
// Battery: nothing runs while nothing moves: no frame, no timer but the one
// for a wait that has an end (an app that starts, an answer that is due).
#pragma once

#include "kite-motion-parts.hpp"
#include "kite-motion-pops.hpp"
#include "kite-motion-rehearsal.hpp"
#include "kite-motion-stage.hpp"
#include "kite-motion-trace.hpp"
#include "kite-sandbox.hpp"
#include "kite-touch-cancel.hpp"
#include "kite-touch-mark.hpp"
#include "kite-thaw.hpp"
#include "kite-view-pid.hpp"

#include <linux/input-event-codes.h>

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view-helpers.hpp>
#include <wayfire/window-manager.hpp>

#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <set>
#include <sstream>
#include <utility>

namespace kite
{
namespace motion
{
enum class base_t
{
    HOME,
    APP,
    TASKS,
};

enum class layer_t
{
    STILL, // the app in front fills the screen (or there is none)
    HELD,  // under a finger
    LOOSE, // let go, going back or on to its neighbour
    CARDS, // everything is where its card is
};

enum class hold_t
{
    NOTHING,
    APP,          // the card, from the bottom edge
    TASKS,        // Task view, from the bottom edge
    START_PULL,   // Start coming up
    START_RISE,   // Start pushed away upwards
    PANEL_DOWN,   // a shade coming down
    PANEL_UP,     // a shade pushed up again
    PANEL_FOLLOW, // the panel's own surface asked for it
    SHEET,
    KEYBOARD,     // dragged down
    CARD,         // a notification, a sheet of the shell's
    BACK,
};

class phone_t
{
    wf::output_t *output;
    motion_protocol_t& protocol;
    painter_t painter;
    std::shared_ptr<stage_t> stage;
    std::shared_ptr<page_node_t> backing;
    std::unique_ptr<pops_t> pops;
    std::unique_ptr<rehearsal_t> rehearsal; // while nothing has moved yet
    std::vector<std::weak_ptr<wf::view_interface_t>> cards_up; // role card, the topmost last
    std::function<void(const json_t&)> tell;

    std::vector<std::unique_ptr<task_t>> tasks; // the oldest first
    uint64_t front = 0;                         // 0: none
    base_t base    = base_t::HOME;
    layer_t layer  = layer_t::STILL;
    std::vector<card_t> cards; // the lowest first
    panel_t start, shade_left, shade_right, chrome;
    std::shared_ptr<live_t> home;
    bool switched = false; // came here along the bottom: the order stays until the app is used

    // The app layer under and after a finger.
    spring_t lift, shift;
    card_spring_t jump; // what the card was off its place when it was taken
    bool armed = false; // Task view, when the finger lets go
    spring_t reveal{1, 1.0 / 300}; // Home: 0 behind an app, 1 in front
    spring_t tasks_in{0, 1.0 / 300};
    spring_t foot_in{0, 1.0 / 300}; // there are more cards than fit: they run out under the words at the foot
    spring_t scroll;

    // The finger.
    finger_t finger;
    hold_t hold = hold_t::NOTHING;
    double hold_lift = 0, hold_shift = 0, hold_in = 0;
    bool woke_before = false, woke_after = false; // the app beside, by this finger
    panel_t *hold_panel = nullptr;
    uint64_t hold_sheet = 0;
    std::weak_ptr<wf::view_interface_t> hold_card;
    uint64_t behind = 0; // it came while its person was elsewhere: Wayfire asks at once to have it in front
    bool ticked = false;
    std::set<int> swallowed; // fingers whose touch nobody else has heard of
    back_t back;
    tap_t tap;
    int outside = -1; // a finger on the dimmed part around a sheet
    bool outside_card = false; // one of the shell's
    uint64_t outside_of = 0; // that sheet
    point_t outside_from;
    double moved_at = 0; // the finger that has something in hand
    double typed_at = -1e9; // a finger came down on the keyboard
    pinch_t pinch;
    std::map<int, point_t> landed; // where each finger that is down came down
    keyboard_t keyboard;
    typing_t typing;

    std::shared_ptr<buffer_t> blurred, melted;
    uint64_t blurred_id = next_id(), melted_id = next_id(), blurred_of = 0;
    tween_t melt; // reduced motion: from the screen as it was
    bool changing = false;
    std::shared_ptr<drawn_t> bubble;
    std::map<std::string, rect_t> icons; // where Home shows what
    std::vector<std::weak_ptr<wf::view_interface_t>> bars;
    bool bars_off = false;
    std::set<uint64_t> in_use; // pictures of the frame being put together

    // Time.
    frame_clock_t frames;
    double virtual_now = -1; // a test's own clock
    double refresh = 1000 / 60.0;
    double now = 0;
    bool on = false, running = false, hooked = false, broken = false;
    bool saver = false;
    trace_t trace;
    wf::wl_idle_call later, on_lock, refuse, adopt, question_gone, crowd, raise;
    std::vector<std::weak_ptr<wf::view_interface_t>> refused, tucked; // menus: to be closed, and out of sight
    std::vector<std::weak_ptr<wf::view_interface_t>> escaped; // X11: Back was asked for there, and it stays
    wf::wl_timer<false> alarm, strays, laggards;
    wf::wl_listener_wrapper on_present, on_keyboard_commit;

    wf::option_wrapper_t<bool> reduce_motion{"kite-mobile-motion/reduce_motion"};
    wf::option_wrapper_t<std::string> bar_names{"kite-mobile-motion/bars"};
    wf::option_wrapper_t<std::string> keyboard_name{"kite-mobile-motion/keyboard"};
    wf::option_wrapper_t<std::string> font{"kite-mobile-motion/font"};
    wf::option_wrapper_t<double> text_scale{"kite-mobile-motion/text_scale"};
    wf::option_wrapper_t<wf::color_t> nothing_colour{"kite-mobile-motion/nothing_color"};
    wf::option_wrapper_t<wf::color_t> bubble_colour{"kite-mobile-motion/bubble_color"};
    wf::option_wrapper_t<wf::color_t> bubble_ink{"kite-mobile-motion/bubble_ink"};

  public:
    phone_t(wf::output_t *output, motion_protocol_t& protocol,
        std::function<void(const json_t&)> tell) :
        output(output), protocol(protocol), tell(std::move(tell))
    {
        // KITE_MOTION_PLAIN=1: nothing is drawn by the plug-in, as with a
        // graphics driver that refuses its shaders. Every gesture still works.
        const char *plain = getenv("KITE_MOTION_PLAIN");
        broken = (plain && (std::string(plain) == "1")) || !painter.prepare();
        stage  = std::make_shared<stage_t>(output, &painter);
        wf::scene::add_back(output->node_for_layer(wf::scene::layer::OVERLAY), stage);
        backing = std::make_shared<page_node_t>(output);
        wf::scene::add_front(output->node_for_layer(wf::scene::layer::BOTTOM), backing);
        pops = std::make_unique<pops_t>(output, &painter, [this] () { return time(); }, [this] ()
        {
            return (bool)reduce_motion;
        });
        home = std::make_shared<live_t>(output, [output] ()
        {
            std::vector<wf::scene::node_ptr> list;
            for (auto& v : wf::collect_views_from_output(output,
                {wf::scene::layer::BOTTOM, wf::scene::layer::BACKGROUND}))
            {
                list.push_back(v->get_surface_root_node());
            }

            return list;
        }, [this] () { redraw(); });
        later.set_callback([this] () { settle(); });
        question_gone.set_callback([this] () { focus_behind(); });
        raise.set_callback([this] ()
        {
            if (keyboard.up)
            {
                keyboard_on_top();
            }
        });
        wf::get_core().connect(&on_focus);
        on_lock.set_callback([this] ()
        {
            if (locked())
            {
                let_go();
                this->output->render->damage_whole();
            }
        });
        refuse.set_callback([this] () { close_refused(); });
        adopt.set_callback([this] () { adopt_strays(); });
        crowd.set_callback([this] () { thin_out(); });
        wf::get_core().scene()->connect(&on_scene);
        on_present.set_callback([this] (void *data)
        {
            auto ev = static_cast<wlr_output_event_present*>(data);
            if (ev->refresh > 0)
            {
                refresh = ev->refresh / 1e6;
            }

            if (ev->presented && ev->when && trace.running())
            {
                trace.shown(ev->when->tv_sec * 1000.0 + ev->when->tv_nsec / 1e6, refresh);
            }
        });
        on_present.connect(&output->handle->events.present);
        output->connect(&on_tile);
        output->connect(&on_fullscreen);
        output->connect(&on_minimize);
        output->connect(&on_config);

        // What is there already (the plug-in came late, or the screen is new).
        for (auto& v : wf::get_core().get_all_views())
        {
            if (v->is_mapped() && (v->get_output() == output))
            {
                mapped(v);
            }
        }

        adopt_strays(); // a dialog may have been looked at before its window
        finish_all();
        settle();
        if (!broken)
        {
            rehearsal = std::make_unique<rehearsal_t>(output, &painter, [this] ()
            {
                task_t any;
                any.app_id = "kite-settings";
                any.title  = any.chip = "Aa";
                make_label(any, 158);
            });
        }
    }

    phone_t(const phone_t&) = delete;
    phone_t& operator =(const phone_t&) = delete;

    ~phone_t()
    {
        on_scene.disconnect();
        on_lock.disconnect();
        later.disconnect();
        refuse.disconnect();
        adopt.disconnect();
        crowd.disconnect();
        question_gone.disconnect();
        raise.disconnect();
        on_focus.disconnect();
        alarm.disconnect();
        strays.disconnect();
        laggards.disconnect();
        on_present.disconnect();
        on_keyboard_commit.disconnect();
        on_tile.disconnect();
        on_fullscreen.disconnect();
        on_minimize.disconnect();
        on_config.disconnect();
        unhook();
        rehearsal.reset();
        pops.reset();
        bring_back_menus();
        show_bars(true);
        for (auto p : all_panels())
        {
            unpark(*p);
        }

        park_keyboard(false);
        if (auto v = keyboard.view.lock())
        {
            drop_slide(v.get());
        }

        for (auto& t : tasks)
        {
            auto v = t->view.lock();
            if (v && t->shrink)
            {
                v->get_transformed_node()->rem_transformer(t->shrink);
            }

            for (auto& s : t->sheets)
            {
                switch_sheet(*s, true);
            }
        }

        wf::scene::remove_child(stage);
        wf::scene::remove_child(backing);
        stage->close();
        backing->close();
        painter.release();
    }

    // ================================================== the clock and frames ==

    void use_clock(double ms)
    {
        virtual_now = ms;
        if (!on && (ms >= 0))
        {
            now = ms; // no alarm rings on a test's clock
            deadlines();
        }
    }

    json_t report(bool clear)
    {
        json_t out;
        out["refresh_ms"]   = refresh;
        out["total_frames"] = trace.total_frames;
        out["total_late"]   = trace.total_late;
        out["moving"] = running;
        out["stage"]  = on;
        out["painted"] = stage->paint_area;
        if (rehearsal)
        {
            out["rehearsal"] = rehearsal->report();
        }

        out["runs"]    = json_t::array();
        for (const auto& r : trace.runs)
        {
            json_t one;
            one["name"]     = r.name;
            one["frames"]   = r.frames;
            one["late"]     = r.late;
            one["worst_ms"] = r.worst_ms;
            one["paint_ms"] = r.frames ? r.paint_ms / r.frames : 0.0;
            one["worst_paint_ms"] = r.worst_paint_ms;
            out["runs"].push_back(one);
        }

        if (clear)
        {
            trace.clear();
        }

        return out;
    }

  private:
    std::vector<panel_t*> all_panels()
    {
        return {&start, &shade_left, &shade_right, &chrome};
    }

    std::vector<panel_t*> pulled_panels()
    {
        return {&start, &shade_left, &shade_right};
    }

    double time() const
    {
        return virtual_now >= 0 ? virtual_now : clock_ms();
    }

    screen_t screen() const
    {
        const auto g = output->get_relative_geometry();
        return {(double)g.width, (double)g.height};
    }

    double scale() const
    {
        return output->handle->scale;
    }

    void redraw()
    {
        if (on)
        {
            output->render->schedule_redraw();
        }
    }

    /** Something begins to move: NAME is for the count of late frames. */
    void go(const char *name)
    {
        now = time();
        if (broken)
        {
            finish_all();
            later.run_once();
            return;
        }

        if (!on)
        {
            on = true;
            if (rehearsal)
            {
                rehearsal->pause();
            }

            show_bars(true);
            wf::scene::set_node_enabled(stage, true);
            hook();
        }

        if (!running)
        {
            running = true;
            frames.restart();
            std::ifstream f("/run/kite/power");
            std::string mode;
            saver = f && (f >> mode) && (mode == "saving");
        }

        trace.begin(name, now);
        redraw();
    }

    void hook()
    {
        if (!hooked)
        {
            hooked = true;
            output->render->add_effect(&on_frame, wf::OUTPUT_EFFECT_PRE);
        }
    }

    void unhook()
    {
        if (hooked)
        {
            hooked = false;
            output->render->rem_effect(&on_frame);
        }
    }

    std::vector<spring_t*> springs()
    {
        return {&lift, &shift, &reveal, &tasks_in, &foot_in, &scroll, &start.in, &start.rise, &shade_left.in, &shade_right.in,
            &back.in, &keyboard.in, &jump.cx, &jump.cy, &jump.w, &jump.h};
    }

    bool moving()
    {
        for (auto s : springs())
        {
            if (!s->resting())
            {
                return true;
            }
        }

        for (const auto& c : cards)
        {
            if (!c.s.resting())
            {
                return true;
            }
        }

        for (auto p : pulled_panels())
        {
            if (p->page.kind >= 0)
            {
                return true;
            }
        }

        for (const auto& t : tasks)
        {
            if (t->first.running() || (t->page.kind >= 0) || t->cover_off.running())
            {
                return true;
            }

            for (const auto& s : t->sheets)
            {
                if (!s->in.resting())
                {
                    return true;
                }
            }
        }

        // A finger that slows down in the right place opens Task view, also
        // when it has stopped and says nothing more.
        const bool watching = (hold == hold_t::APP) && !armed && (lift.value > tuning::TASKS_AT * screen().h);
        // Start has not laid itself out for the keyboard yet (with reduced motion that is there at once).
        const bool answers = typing.before && !typing.fresh;
        return watching || answers || melt.running() || keyboard.fade.running() || waiting_ring();
    }

    /** An app that takes long to start shows that it works. */
    bool waiting_ring() const
    {
        auto t = find(front);
        return t && (t->started > 0) && !t->seen && (base == base_t::APP) &&
               (now - t->started >= tuning::SPINNER_AFTER_MS);
    }

    /** Before each frame while the stage is on. */
    wf::effect_hook_t on_frame = [this] ()
    {
        if (!on)
        {
            return;
        }

        const double began = clock_ms();
        now = time();
        const bool was = running;
        if (running)
        {
            // After a long stop a movement goes on from where it was.
            step(std::min(50.0, frames.next(now, refresh)) / 1000.0);
        }

        deadlines();
        frame_t next;
        compose(next);
        const auto parts = repaint(stage->frame.items, next.items, screen());
        for (auto& i : next.items)
        {
            i.changed.clear();
        }

        stage->frame = std::move(next);
        stage->damage(parts);
        if (moving())
        {
            if (!running)
            {
                running = true;
                frames.restart();
            }

            output->render->schedule_redraw();
        } else
        {
            running = false;
            set_alarm();
            if (was)
            {
                later.run_once();
            }
        }

        trace.painted(clock_ms() - began + stage->paint_ms); // the paint of the frame before
        stage->paint_ms = 0;
    };

    void step(double dt)
    {
        for (auto s : springs())
        {
            s->step(dt);
        }

        for (auto& c : cards)
        {
            c.s.step(dt);
        }

        for (auto& t : tasks)
        {
            for (auto& s : t->sheets)
            {
                s->in.step(dt);
            }
        }

        follow_typing();
        if (keyboard.before && !keyboard.fresh && keyboard.up && !keyboard.before_short && (keyboard.caret_y < 0))
        {
            if (auto t = find(keyboard.before_of))
            {
                look_for_caret(*t);
            }
        }

        if (hold == hold_t::APP)
        {
            check_arm();
        } else if (layer == layer_t::LOOSE)
        {
            reveal.hold(home_seen(lift.value));
        }

        slide_keyboard();
    }

    /** Everything at its end, now. */
    void finish_all()
    {
        for (auto s : springs())
        {
            s->finish();
        }

        for (auto& c : cards)
        {
            c.s.finish();
        }

        for (auto& t : tasks)
        {
            t->first.stop();
            end_page(*t);
            for (auto& s : t->sheets)
            {
                s->in.finish();
            }
        }

        for (auto p : pulled_panels())
        {
            end_page(*p);
        }

        typing = {};
        keyboard.fade.stop();
        slide_keyboard();
    }

    /** Waits that have come to their end. */
    void deadlines()
    {
        bool failed = false;
        for (auto p : pulled_panels())
        {
            if ((p->page.kind >= 0) && p->page.time.over(now))
            {
                end_page(*p);
            }
        }

        for (auto& t : tasks)
        {
            if (t->first.running() && t->first.over(now))
            {
                t->last.reset();
                t->first.stop();
            }

            if ((t->page.kind >= 0) && t->page.time.over(now))
            {
                end_page(*t);
            }

            if (t->announced && (now >= t->announced_until))
            {
                t->announced.reset(); // announced, and never drawn
                if (t->motion && t->motion->page_waits)
                {
                    t->motion->page_waits = false;
                    t->motion->send_page_done(t->motion->page_serial);
                }
            }

            if (t->covered && !t->cover_off.running() && (now >= t->cover_until) && (t->page.kind < 0))
            {
                t->cover_off.start(now, tuning::BACK_ANSWER_MS); // no answer: as it is
            }

            if (t->cover_off.running() && t->cover_off.over(now))
            {
                t->cover_off.stop();
                t->covered = false;
                t->cover.reset();
            }

            if ((t->started > 0) && !t->seen && !t->gone && (now - t->started >= tuning::LAUNCH_LIMIT_MS))
            {
                t->started = 0;
                t->gone    = true;
                failed     = failed || ((t->id == front) && (base == base_t::APP));
                json_t j;
                j["event"]  = "mobile";
                j["what"]   = "launch-failed";
                j["app_id"] = t->app_id;
                j["task"]   = t->id;
                tell(j);
            }
        }

        for (auto& t : tasks)
        {
            for (auto& s : t->sheets)
            {
                if (s->leaving && !s->gone && (now >= s->leave_until))
                {
                    stay_sheet(*t, *s);
                }
            }
        }

        if (failed && (hold == hold_t::NOTHING))
        {
            go_home();
        }

        if (keyboard.fade.running() && keyboard.fade.over(now))
        {
            keyboard.fade.stop();
        }

        if (keyboard.before && !keyboard.fresh && ((now >= keyboard.until) || app_has_answered()))
        {
            keyboard_answered(); // or it does not answer: as it is
        }

        if (melt.running() && melt.over(now))
        {
            melt.stop();
            melted.reset();
        }
    }

    /** Nothing moves, but something may still be waited for. */
    void set_alarm()
    {
        double next = 0;
        auto by = [&] (double ms) { next = next > 0 ? std::min(next, ms) : ms; };
        for (const auto& t : tasks)
        {
            if ((t->started > 0) && !t->seen && !t->gone)
            {
                by((now - t->started < tuning::SPINNER_AFTER_MS) ? t->started + tuning::SPINNER_AFTER_MS :
                    t->started + tuning::LAUNCH_LIMIT_MS);
            }

            if (t->covered)
            {
                by(t->cover_until);
            }

            if (t->announced)
            {
                by(t->announced_until);
            }

            for (const auto& s : t->sheets)
            {
                if (s->leaving && !s->gone)
                {
                    by(s->leave_until);
                }
            }
        }

        if (keyboard.before && !keyboard.fresh)
        {
            by(keyboard.until);
        }

        alarm.disconnect();
        if ((next > 0) && (virtual_now < 0))
        {
            alarm.set_timeout(std::max(1.0, next - now + 1), [this] ()
            {
                if (on)
                {
                    redraw();
                } else
                {
                    now = time();
                    deadlines();
                    set_alarm();
                }
            });
        }
    }

    /** From an idle call, after the last frame of a movement: the scene as it
     *  is now takes over from the pictures of it. */
    void settle()
    {
        behind = 0;
        if (moving() && !broken)
        {
            return;
        }

        if (hold == hold_t::NOTHING)
        {
            if ((layer == layer_t::CARDS) && (base != base_t::TASKS))
            {
                cards.clear();
                layer = layer_t::STILL;
                if (base == base_t::APP)
                {
                    commit_order();
                }
            } else if (layer == layer_t::LOOSE)
            {
                layer = layer_t::STILL;
            }

            cards.erase(std::remove_if(cards.begin(), cards.end(), [this] (const card_t& c)
            {
                return !find(c.task) || (c.use == card_t::LEAVING) || (base != base_t::TASKS);
            }), cards.end());
            for (auto p : all_panels())
            {
                settle_panel(*p);
            }

            if (back.in.value <= 0)
            {
                back.on = false;
            }

            put_away_others();
            forget_far_pages();
            if (auto t = find(front); t && !tucked.empty() && (base == base_t::APP) && hides_fields(*t) &&
                !start.open && !shade_left.open && !shade_right.open)
            {
                bring_back_menus(kite::pid_of(t->window()));
            }

            tell_home(base == base_t::HOME ? KITE_MOTION_SURFACE_V1_VISIBILITY_SHOWN :
                KITE_MOTION_SURFACE_V1_VISIBILITY_PARKED);
            settle_keyboard();
        }

        for (auto& t : tasks)
        {
            t->sheets.erase(std::remove_if(t->sheets.begin(), t->sheets.end(), [] (const std::unique_ptr<sheet_t>& s)
            {
                return s->gone && (s->in.value <= 0);
            }), t->sheets.end());
        }

        reap();
        show_backing();
        if (needs_stage())
        {
            redraw(); // what was tidied away may leave a frame to paint
        } else
        {
            stage_off();
        }

        set_alarm();
    }

    bool needs_stage()
    {
        if (broken)
        {
            return false;
        }

        if ((hold != hold_t::NOTHING) || (base == base_t::TASKS) || (layer != layer_t::STILL) || back.on ||
            keyboard.picture || keyboard.before || melt.running())
        {
            return true;
        }

        for (auto p : pulled_panels())
        {
            if (p->visible())
            {
                return true;
            }
        }

        if (auto t = find(front))
        {
            return (base == base_t::APP) && (!t->seen || !t->sheets.empty() || t->covered || t->announced);
        }

        return false;
    }

    void stage_off()
    {
        trace.end();
        running = false;
        if (on)
        {
            on = false;
            unhook();
            stage->frame = {};
            wf::scene::set_node_enabled(stage, false);
            in_use.clear();
            rest_unused();
            if (rehearsal)
            {
                rehearsal->go_on();
            }
        }

        show_bars(!front_is_fullscreen());
    }

    // ================================================================= tasks ==

    task_t *find(uint64_t id) const
    {
        for (auto& t : tasks)
        {
            if (id && (t->id == id))
            {
                return t.get();
            }
        }

        return nullptr;
    }

    task_t *task_of(wayfire_view view) const
    {
        auto top = wf::find_topmost_parent(view);
        for (auto& t : tasks)
        {
            auto v = t->view.lock();
            if (v && top && (static_cast<wf::view_interface_t*>(v.get()) == top.get()))
            {
                return t.get();
            }
        }

        return nullptr;
    }

    /** The task whose own window V is (not that of its parent). */
    task_t *task_with(wayfire_view view) const
    {
        for (auto& t : tasks)
        {
            auto v = t->view.lock();
            if (v && view && (static_cast<wf::view_interface_t*>(v.get()) == view.get()))
            {
                return t.get();
            }
        }

        return nullptr;
    }

    int place_of(uint64_t id) const
    {
        for (size_t i = 0; i < tasks.size(); i++)
        {
            if (tasks[i]->id == id)
            {
                return i;
            }
        }

        return -1;
    }

    /** The app before (-1) or after (1) the one in front. */
    task_t *neighbour(int way) const
    {
        int i = place_of(front);
        if (i < 0)
        {
            return nullptr;
        }

        for (i += way; (i >= 0) && (i < (int)tasks.size()); i += way)
        {
            if (!tasks[i]->gone && tasks[i]->seen)
            {
                return tasks[i].get();
            }
        }

        return nullptr;
    }

    /** The app in front is the one used last from now on. */
    void commit_order()
    {
        const int i = place_of(front);
        if ((i >= 0) && !switched)
        {
            std::rotate(tasks.begin() + i, tasks.begin() + i + 1, tasks.end());
        }
    }

    /** Tasks whose window has closed, once nothing shows them. */
    void reap()
    {
        tasks.erase(std::remove_if(tasks.begin(), tasks.end(), [this] (const std::unique_ptr<task_t>& t)
        {
            return t->gone && !((t->id == front) && (base == base_t::APP)) &&
                   std::none_of(cards.begin(), cards.end(), [&] (const card_t& c) { return c.task == t->id; });
        }), tasks.end());
        if (!find(front))
        {
            front = 0;
        }
    }

    /** An app that opens and closes windows without a pause keeps everything
     *  moving, and settle() waits for ever. The last picture of a window is up
     *  to ten million bytes: only the newest few go out with a movement. */
    void thin_out()
    {
        int ghosts = 0;
        for (size_t i = tasks.size(); i-- > 0;)
        {
            auto& sheets = tasks[i]->sheets;
            for (size_t n = sheets.size(); n-- > 0;)
            {
                if (sheets[n]->gone && ((sheets[n]->in.value <= 0) || (++ghosts > tuning::MOST_GHOSTS)))
                {
                    sheets.erase(sheets.begin() + n);
                }
            }
        }

        ghosts = 0;
        for (size_t n = cards.size(); n-- > 0;)
        {
            auto t = find(cards[n].task);
            if (t && t->gone && (cards[n].s.resting() || (++ghosts > tuning::MOST_GHOSTS)))
            {
                cards.erase(cards.begin() + n);
            }
        }

        reap();
        redraw();
    }

    bool front_is_fullscreen() const
    {
        auto t = find(front);
        auto v = t ? t->window() : nullptr;
        return (base == base_t::APP) && (layer == layer_t::STILL) && v && v->pending_fullscreen();
    }

    /** Only the window in front is on: the others get no turns to draw and
     *  cost nothing, however many there are. */
    void put_away_others()
    {
        for (auto& t : tasks)
        {
            auto v = t->window();
            const bool wanted = (base == base_t::APP) && (t->id == front);
            if (v && !v->parent && !wanted && !v->minimized)
            {
                v->set_minimized(true);
            }
        }
    }

    /** An app that is away is paused after a while (kitelife): stopped, it draws
     *  nothing and hears nothing. Whatever may bring it back, or asks something
     *  of it, lets it go on first, a few microseconds. Until its first new frame
     *  its last picture stands in for it. */
    static void wake(task_t& t)
    {
        if (auto v = t.window())
        {
            kite::thaw(kite::pid_of(v));
        }
    }

    void focus(task_t& t)
    {
        auto v = t.window();
        if (!v || locked())
        {
            return;
        }

        wake(t);

        if (v->minimized)
        {
            v->set_minimized(false);
        }

        wf::view_bring_to_front(v);
        wf::get_core().seat->focus_output(output);
        wayfire_view who = v;
        for (auto& s : t.sheets)
        {
            auto sv = s->view.lock();
            if (sv && sv->is_mapped() && !s->leaving)
            {
                who = wayfire_view{sv.get()};
            }
        }

        // An app that opens behind a question does not take the words from it.
        if (auto asking = question_view(); asking && asking->get_keyboard_focus_surface())
        {
            who = asking;
        }

        wf::get_core().seat->focus_view(who);
    }

    // -------------------------------------------------- where windows belong --

    double keyboard_height() const
    {
        return keyboard.up && keyboard.for_app ? keyboard.height : 0;
    }

    /** Whose words the keyboard is for: only then the app has to make room. */
    bool app_types() const
    {
        auto t = find(front);
        if (!t || (base != base_t::APP) || start.open || shade_left.open || shade_right.open)
        {
            return false;
        }

        auto who = wf::get_core().seat->get_active_view();
        // A pop-up of the app's (the handle under GTK's text cursor) may have it.
        return !who || (who->role == wf::VIEW_ROLE_UNMANAGED) || (task_of(who) == t);
    }

    /** An X11 program says nothing of its text fields, so the keyboard cannot
     *  open by itself there: the shell shows a button for it instead. */
    static bool hides_fields(const task_t& t)
    {
        return is_x11(t.window());
    }

    static bool is_x11(wayfire_view v)
    {
#if WF_HAS_XWAYLAND
        auto s = v ? v->get_wlr_surface() : nullptr;
        return s && wlr_xwayland_surface_try_from_wlr_surface(s);
#else
        return false;
#endif
    }

    /** The part of the screen T's window should fill. */
    wf::geometry_t room_for(const task_t& t) const
    {
        const auto s = screen();
        auto v = t.window();
        const double k = (t.id == front) ? keyboard_height() : 0;
        if ((v && v->pending_fullscreen()) || t.motion)
        {
            return {0, 0, (int)s.w, (int)(s.h - k)};
        }

        // It knows nothing of the bars: it stays between them.
        return {0, 36, (int)s.w, (int)(s.h - 36 - std::max(24.0, k))};
    }

    void place(task_t& t)
    {
        auto v = t.window();
        if (!v)
        {
            return;
        }

        const auto room = room_for(t);
        auto g = room;
        const double least = std::min<double>(tuning::WIDEST,
            std::max<double>(t.least, v->toplevel()->get_min_size().width));
        double fit = 1;
        if (least > room.width)
        {
            fit      = room.width / least;
            g.width  = std::ceil(least);
            g.height = std::round(room.height / fit);
            g.x = room.x + (room.width - g.width) / 2;
            g.y = room.y + (room.height - g.height) / 2;
        }

        if (t.place != g)
        {
            t.reminded = t.waited = 0;
        }

        t.place = g;
        if (!pinch.on)
        {
            t.zoom = (fit < 1) && t.actual ? 1 : fit;
            if (!t.actual)
            {
                t.pan_x = t.pan_y = 0;
            }
        }

        clamp_pan(t);
        apply_fit(t, fit < 1);
        v->toplevel()->pending().tiled_edges = wf::TILED_EDGES_ALL;
        v->set_geometry(g);
    }

    double least_zoom(const task_t& t) const
    {
        return t.place.width > 0 ? std::min(1.0, screen().w / t.place.width) : 1;
    }

    void clamp_pan(task_t& t)
    {
        const auto room = room_for(t);
        const double ox = std::max(0.0, (t.place.width * t.zoom - room.width) / 2);
        const double oy = std::max(0.0, (t.place.height * t.zoom - room.height) / 2);
        t.pan_x = std::clamp(t.pan_x, -ox, ox);
        t.pan_y = std::clamp(t.pan_y, -oy, oy);
    }

    /** Wayfire's own transformer: touches and menus come out right by it. */
    void apply_fit(task_t& t, bool wanted)
    {
        auto v = t.window();
        if (!v)
        {
            return;
        }

        auto node = v->get_transformed_node();
        if (!wanted)
        {
            if (t.shrink)
            {
                node->rem_transformer(t.shrink);
                t.shrink.reset();
            }

            return;
        }

        if (!t.shrink)
        {
            t.shrink = std::make_shared<wf::scene::view_2d_transformer_t>(v);
            node->add_transformer(t.shrink, wf::TRANSFORMER_2D, "kite-mobile-motion");
        }

        node->begin_transform_update();
        t.shrink->scale_x = t.shrink->scale_y = t.zoom;
        t.shrink->translation_x = t.pan_x;
        t.shrink->translation_y = t.pan_y;
        node->end_transform_update();
        redraw();
    }

    /** Where a part of T's window is on the screen, made smaller or not. */
    rect_t on_screen(const task_t& t, const rect_t& r) const
    {
        if (!t.shrink)
        {
            return r;
        }

        // About the middle of the window where it is now: Wayfire's transformer
        // does the same, also before a new place has been taken.
        auto v = t.window();
        const auto p = rect_of(v ? v->get_geometry() : t.place);
        return {p.cx() + (r.x - p.cx()) * t.zoom + t.pan_x, p.cy() + (r.y - p.cy()) * t.zoom + t.pan_y,
            r.w * t.zoom, r.h * t.zoom};
    }

    /** A plain page under an app that stays between the bars. */
    void show_backing()
    {
        auto t = find(front);
        const bool wanted = t && (base == base_t::APP) && !t->motion && t->window();
        if (wanted)
        {
            backing->colour(t->colour);
        }

        if (wanted != backing->is_enabled())
        {
            wf::scene::set_node_enabled(backing, wanted);
        }
    }

    void show_bars(bool show)
    {
        if (show == !bars_off)
        {
            return;
        }

        bars_off = !show;
        for (auto& b : bars)
        {
            if (auto v = b.lock())
            {
                wf::scene::set_node_enabled(v->get_root_node(), show);
            }
        }
    }

    insets_t insets_for(motion_surface_t *s) const
    {
        for (auto& t : tasks)
        {
            if (t->motion == s)
            {
                auto v = t->window();
                if (v && v->pending_fullscreen())
                {
                    return {0, 0, 0, 0};
                }

                return {36, 0, (t->id == front) && (keyboard_height() > 0) ? 0 : 24, 0};
            }

            for (auto& d : t->sheets)
            {
                if (d->motion == s)
                {
                    // One as tall as the screen is a page, under the status bar.
                    const bool page = d->height >= screen().h - keyboard_height() - 1;
                    return {page ? 36 : 0, 0, keyboard_height() > 0 ? 0 : 24, 0};
                }
            }
        }

        // The shell's own surfaces keep their size; they are told how much of
        // them the keyboard covers, as it begins to move.
        const int covered = std::max(24.0, keyboard.up ? keyboard.height : 0.0);
        switch (s->role)
        {
          case KITE_MOTION_SURFACE_V1_ROLE_START:
          case KITE_MOTION_SURFACE_V1_ROLE_SHADE_LEFT:
          case KITE_MOTION_SURFACE_V1_ROLE_SHADE_RIGHT:
          case KITE_MOTION_SURFACE_V1_ROLE_CARD:
            return {36, 0, covered, 0};

          case KITE_MOTION_SURFACE_V1_ROLE_SHEET: // the shell's: it stands on the keyboard
            return {0, 0, keyboard.up ? 0 : 24, 0};

          default:
            return {36, 0, 24, 0};
        }
    }

    void send_insets()
    {
        for (auto s : protocol.surfaces())
        {
            if (s->surface)
            {
                s->send_insets(insets_for(s));
            }
        }
    }

    void tell_home(uint32_t where)
    {
        for (auto s : protocol.surfaces())
        {
            if (s->surface && (s->role == KITE_MOTION_SURFACE_V1_ROLE_HOME))
            {
                s->send_visibility(where);
            }
        }
    }

    // ==================================================== from one to another ==

    /** Where the app in front is drawn now. */
    card_pose_t front_pose() const
    {
        if ((layer == layer_t::HELD) || (layer == layer_t::LOOSE))
        {
            auto p = card_under_finger(std::max(0.0, lift.value), shift.value, screen());
            p.at.w += jump.w.value;
            p.at.h += jump.h.value;
            p.at.x += jump.cx.value - jump.w.value / 2;
            p.at.y += jump.cy.value - jump.h.value / 2;
            return p;
        }

        if (back.on && (back.kind == back_t::LEAVE))
        {
            return back_preview(back.in.value, back.left, screen());
        }

        return {screen().whole(), 0};
    }

    card_t *card_of(uint64_t task)
    {
        for (auto& c : cards)
        {
            if (c.task == task)
            {
                return &c;
            }
        }

        return nullptr;
    }

    void drop_card(uint64_t task)
    {
        cards.erase(std::remove_if(cards.begin(), cards.end(), [&] (const card_t& c) { return c.task == task; }),
            cards.end());
    }

    /** The app in front, and what stands beside it, as cards that move on with
     *  the speed the finger gave them. */
    void to_cards(point_t speed)
    {
        const auto s = screen();
        if (layer == layer_t::CARDS)
        {
            return;
        }

        auto t = find(front);
        if (t && (base == base_t::APP))
        {
            const auto pose = front_pose();
            const bool held = (layer == layer_t::HELD) || (layer == layer_t::LOOSE);
            const double dt = 0.001;
            const auto from = held ? card_under_finger(std::max(0.0, lift.value), shift.value, s) : pose;
            const auto next = held ?
                card_under_finger(std::max(0.0, lift.value - speed.y * dt), shift.value + speed.x * dt, s) : pose;
            if (held)
            {
                for (int n : {-1, 1})
                {
                    auto b = neighbour(n);
                    const auto p = card_beside(pose, n);
                    if (b && !card_of(b->id) && p.at.meets(s.whole()))
                    {
                        card_t c;
                        c.task = b->id;
                        c.s.set(p.at);
                        c.s.push(card_beside(from, n).at, card_beside(next, n).at, dt);
                        cards.push_back(c);
                    }
                }
            }

            card_t c;
            c.task = t->id;
            c.s.set(pose.at);
            c.s.push(from.at, next.at, dt);
            drop_card(t->id);
            cards.push_back(c);
        }

        layer = layer_t::CARDS;
        lift.set(0);
        shift.set(0);
        jump.set({}, 1);
        bubble_goes();
    }

    static void leave(card_t& c, const rect_t& to)
    {
        c.use = card_t::LEAVING;
        c.s.to(to, tuning::MOVE, 0);
    }

    /** Home: at once for everything that listens, then the pictures follow. */
    void go_home(point_t speed = {})
    {
        const auto s = screen();
        begin_change();
        close_menus();
        const uint64_t was  = front;
        const bool from_app = base == base_t::APP;
        to_cards(speed);
        bake_scroll();
        if (from_app)
        {
            switched = false;
            commit_order();
            leave_keyboard();
        }

        base = base_t::HOME;
        for (auto& c : cards)
        {
            auto t = find(c.task);
            if (from_app && (c.task == was) && t)
            {
                const auto icon = icon_of(*t);
                c.use      = card_t::LEAVING;
                c.has_icon = icon.has_value();
                if (icon)
                {
                    c.icon = *icon;
                    c.s.to(*icon, tuning::MOVE, 1);
                } else
                {
                    // Its icon is not in sight: smaller, to the middle, and away.
                    const double k = 0.24;
                    c.s.to({s.w * (1 - k) / 2, s.h * 0.44 - s.h * k / 2, s.w * k, s.h * k}, tuning::MOVE, 0);
                }
            } else if (c.use != card_t::LEAVING)
            {
                leave(c, c.s.at().scaled(0.9).moved(0, 24));
            }
        }

        reveal.to(1, tuning::MOVE);
        tasks_in.to(0, tuning::FADE);
        put_away_others();
        if (!locked())
        {
            focus_nobody();
        }

        close_chrome();
        tell_home(KITE_MOTION_SURFACE_V1_VISIBILITY_ARRIVING);
        end_change("home");
    }

    std::optional<rect_t> icon_of(const task_t& t) const
    {
        if (!icons.empty())
        {
            auto it = icons.find(t.app_id);
            return it == icons.end() ? std::optional<rect_t>{} : it->second;
        }

        // Home has not said where its icons are: back to where it came from.
        return t.icon.empty() ? std::optional<rect_t>{} : t.icon;
    }

    /** T to the front, out of FROM (or its card, or the middle). */
    void open(task_t& t, std::optional<rect_t> from = {})
    {
        const auto s = screen();
        if ((base == base_t::APP) && (front == t.id))
        {
            if ((layer == layer_t::STILL) && (hold == hold_t::NOTHING))
            {
                focus(t);
                close_panels(KITE_MOTION_SURFACE_V1_REASON_OTHER);
                go("panel-out");
            }

            return; // or it is on its way already
        }

        begin_change();
        close_menus();
        drop_hold();
        bake_scroll();
        const bool from_tasks = base == base_t::TASKS;
        if (base == base_t::APP)
        {
            to_cards({});
            if (auto c = card_of(front))
            {
                c->use = card_t::UNDER;
                c->s.to(s.whole(), tuning::MOVE, 1);
            }
        }

        leave_keyboard(); // the app's before, or that of Start's search

        layer = layer_t::CARDS;
        bool rises = false;
        card_t c;
        if (auto old = card_of(t.id))
        {
            c = *old;
            drop_card(t.id);
        } else if (from)
        {
            c.s.set(*from);
            c.icon     = *from;
            c.has_icon = true;
        } else
        {
            // Nobody touched an icon: a call, a link in another app, a notification. It comes up from the foot of the
            // screen as Start does, as wide as that, over what is there. (It grew in the middle, from nine tenths of its
            // size, and the app before was seen all round it.)
            c.s.set(s.whole().moved(0, s.h));
            rises = true;
        }

        c.task = t.id;
        c.use  = card_t::ARRIVING;
        c.s.to(s.whole(), rises ? tuning::SHEET : tuning::MOVE, 1);
        for (auto& o : cards)
        {
            if (o.use == card_t::PLACED)
            {
                leave(o, from_tasks ? o.s.at().scaled(0.94) : o.s.at());
            }
        }

        cards.push_back(c);
        base     = base_t::APP;
        front    = t.id;
        switched = false;
        close_chrome();
        // Start stays under the card that grows out of it, and is gone when
        // that covers it.
        if (start.open)
        {
            start.above = false;
            start.open  = false;
            park_input(start);
            tell_dismissed(start, KITE_MOTION_SURFACE_V1_REASON_OTHER);
        }

        close_panels(KITE_MOTION_SURFACE_V1_REASON_OTHER);
        place(t);
        if (t.window())
        {
            t.kept = false;
            focus(t);
        } else if (!locked())
        {
            focus_nobody(); // what is typed now is for nobody
        }

        reveal.to(0, tuning::MOVE);
        tasks_in.to(0, tuning::FADE);
        send_insets();
        end_change("open");
    }

    void open_tasks(point_t speed = {})
    {
        if (broken)
        {
            go_home(speed); // nobody could draw the cards
            return;
        }

        begin_change();
        const bool from_app = base == base_t::APP;
        const uint64_t was  = front;
        to_cards(speed);
        if (from_app)
        {
            switched = false;
            commit_order();
            leave_keyboard();
        }

        close_panels(KITE_MOTION_SURFACE_V1_REASON_OTHER);
        base = base_t::TASKS;
        scroll.set(0);
        for (auto& t : tasks)
        {
            t->asked_to_close = false;
        }

        lay_out_tasks(from_app ? was : 0);
        tasks_in.to(1, tuning::FADE);
        reveal.to(1, tuning::MOVE);
        put_away_others();
        if (!locked())
        {
            focus_nobody();
        }

        open_chrome();
        end_change("tasks");
    }

    /** The latest first. */
    std::vector<task_t*> shown_in_tasks() const
    {
        std::vector<task_t*> list;
        for (size_t i = tasks.size(); i-- > 0;)
        {
            if (!tasks[i]->gone && !tasks[i]->asked_to_close)
            {
                list.push_back(tasks[i].get());
            }
        }

        return list;
    }

    /** Sends every card to its place in Task view. FIRST lies on top. */
    void lay_out_tasks(uint64_t first)
    {
        const auto list   = shown_in_tasks();
        const auto places = tasks_layout(list.size(), screen());
        for (size_t i = 0; i < list.size(); i++)
        {
            auto c = card_of(list[i]->id);
            if (!c)
            {
                card_t fresh;
                fresh.task = list[i]->id;
                fresh.s.set(places.cards[i].scaled(0.9).moved(0, 24), 0);
                cards.insert(cards.begin(), fresh);
                c = &cards.front();
            }

            c->use      = card_t::PLACED;
            c->has_icon = false;
            c->label    = places.cards[i].w;
            c->s.to(places.cards[i], tuning::MOVE, 1);
        }

        if (scroll.value > places.full)
        {
            scroll.to(places.full, tuning::SHEET);
        }

        foot_in.to(places.full > 0 ? 1 : 0, tuning::FADE);
        std::stable_partition(cards.begin(), cards.end(), [&] (const card_t& c) { return c.task != first; });
    }

    /** The cards' own places take over what Task view was scrolled by. */
    void bake_scroll()
    {
        for (auto& c : cards)
        {
            if (c.use == card_t::PLACED)
            {
                c.s.cy.value  -= scroll.value;
                c.s.cy.target -= scroll.value;
            }
        }

        scroll.set(0);
    }

    /** With reduced motion a change is one short fade from the screen as it
     *  was; else nothing happens here. */
    void begin_change()
    {
        if (!reduce_motion || broken || changing)
        {
            return;
        }

        changing = true;
        go("fade");
        frame_t f;
        compose(f);
        const auto s  = screen();
        auto picture  = std::make_shared<buffer_t>();
        picture->allocate(s.w * scale(), s.h * scale());
        picture->fb.geometry = output->get_relative_geometry();
        picture->fb.scale    = scale();
        picture->fb.wl_transform = WL_OUTPUT_TRANSFORM_NORMAL;
        picture->fb.transform    = glm::mat4(1.0);
        painter.paint(picture->fb, picture->fb.geometry, f.items, [&] (const item_t& i) { return f.texture(i); });
        melted    = picture;
        melted_id = next_id();
    }

    void end_change(const char *name)
    {
        go(name);
        if (changing)
        {
            changing = false;
            finish_all();
            melt.start(now, tuning::PAGE_SWAP_MS);
        }

        tell_state();
    }

    // ================================================================ panels ==

    panel_t *panel_for(int role)
    {
        switch (role)
        {
          case KITE_MOTION_SURFACE_V1_ROLE_START:
            return &start;

          case KITE_MOTION_SURFACE_V1_ROLE_SHADE_LEFT:
            return &shade_left;

          case KITE_MOTION_SURFACE_V1_ROLE_SHADE_RIGHT:
            return &shade_right;

          case KITE_MOTION_SURFACE_V1_ROLE_TASK_VIEW:
            return &chrome;

          default:
            return nullptr;
        }
    }

    panel_t *panel_of(motion_surface_t *s)
    {
        for (auto p : all_panels())
        {
            if (s && (p->motion == s))
            {
                return p;
            }
        }

        return nullptr;
    }

    /** No input any more: a touch goes to what is below, from now on. */
    void park_input(panel_t& p)
    {
        auto v = p.view.lock();
        if (v && !p.parked)
        {
            p.parked = true;
            wf::scene::set_node_enabled(v->get_root_node(), false);
            if (wf::get_core().seat->get_active_view() == wayfire_view{v.get()})
            {
                focus_front();
            }
        }
    }

    void focus_front()
    {
        auto t = find(front);
        if (t && (base == base_t::APP) && t->window())
        {
            focus(*t);
        } else if (!locked())
        {
            focus_nobody();
        }
    }

    void unpark(panel_t& p)
    {
        auto v = p.view.lock();
        if (v && p.parked)
        {
            p.parked = false;
            wf::scene::set_node_enabled(v->get_root_node(), true);
        }
    }

    void arriving(panel_t& p)
    {
        if (p.motion)
        {
            p.motion->send_visibility(KITE_MOTION_SURFACE_V1_VISIBILITY_ARRIVING);
        }
    }

    void tell_dismissed(panel_t& p, int reason)
    {
        if (p.motion)
        {
            p.motion->send_visibility(KITE_MOTION_SURFACE_V1_VISIBILITY_LEAVING);
            p.motion->send_dismissed(reason);
        }
    }

    void settle_panel(panel_t& p)
    {
        if (!p.there())
        {
            return;
        }

        if (p.open)
        {
            if (p.motion)
            {
                p.motion->send_visibility(KITE_MOTION_SURFACE_V1_VISIBILITY_SHOWN);
            }

            return;
        }

        p.in.set(0);
        p.rise.set(0);
        p.above = true;
        park_input(p);
        if (p.motion)
        {
            p.motion->send_visibility(KITE_MOTION_SURFACE_V1_VISIBILITY_PARKED);
        }
    }

    void open_panel(panel_t& p, double speed = 0)
    {
        if (!p.there())
        {
            return;
        }

        begin_change();
        for (auto o : pulled_panels())
        {
            if ((o != &p) && o->open)
            {
                shut(*o, KITE_MOTION_SURFACE_V1_REASON_OTHER, 0);
            }
        }

        if (!p.open)
        {
            leave_keyboard();
            close_menus(); // an app's would lie over it
        }

        p.open  = true;
        p.above = true;
        arriving(p);
        unpark(p);
        p.rise.to(0, tuning::SHEET);
        p.in.to(screen().h, tuning::SHEET, speed);
        auto v = p.view.lock();
        if (v && v->get_keyboard_focus_surface() && !locked())
        {
            wf::get_core().seat->focus_view(wayfire_view{v.get()});
        }

        end_change("panel-in");
    }

    void shut(panel_t& p, int reason, double speed)
    {
        const bool was = p.open;
        p.open = false;
        if (was && keyboard.up && !keyboard.for_app)
        {
            leave_keyboard(); // it typed in this
        }

        park_input(p);
        p.in.to(0, tuning::SHEET, speed);
        if (was)
        {
            tell_dismissed(p, reason);
        } else if (p.motion && (p.in.value > 0))
        {
            p.motion->send_visibility(KITE_MOTION_SURFACE_V1_VISIBILITY_LEAVING); // pulled a little, and let go
        }
    }

    void close_panel(panel_t& p, int reason, double speed = 0)
    {
        if (!p.there() || (!p.open && (p.in.value <= 0)))
        {
            return;
        }

        begin_change();
        shut(p, reason, speed);
        end_change("panel-out");
    }

    void close_panels(int reason)
    {
        for (auto p : pulled_panels())
        {
            if (p->open)
            {
                shut(*p, reason, 0);
            }
        }
    }

    panel_t *open_shade()
    {
        for (auto p : {&shade_left, &shade_right})
        {
            if (p->open || (p->in.value > 0))
            {
                return p;
            }
        }

        return nullptr;
    }

    void open_chrome()
    {
        if (chrome.there())
        {
            chrome.open = true;
            arriving(chrome);
            unpark(chrome);
        }
    }

    void close_chrome()
    {
        if (chrome.open && chrome.motion)
        {
            chrome.motion->send_visibility(KITE_MOTION_SURFACE_V1_VISIBILITY_LEAVING); // the bar's ink is Home's from now on
        }

        chrome.open = false;
        park_input(chrome);
    }

    // ================================================================ sheets ==

    double sheet_top(const sheet_t& s) const
    {
        return screen().h - keyboard.in.value - s.in.value;
    }

    sheet_t *top_sheet(task_t& t) const
    {
        for (size_t i = t.sheets.size(); i-- > 0;)
        {
            if (!t.sheets[i]->leaving && !t.sheets[i]->gone)
            {
                return t.sheets[i].get();
            }
        }

        return nullptr;
    }

    sheet_t *find_sheet(uint64_t id) const
    {
        for (auto& t : tasks)
        {
            for (auto& s : t->sheets)
            {
                if (s->id == id)
                {
                    return s.get();
                }
            }
        }

        return nullptr;
    }

    sheet_t *sheet_of(wayfire_view v) const
    {
        for (auto& t : tasks)
        {
            for (auto& s : t->sheets)
            {
                auto w = s->view.lock();
                if (w && v && (static_cast<wf::view_interface_t*>(w.get()) == v.get()))
                {
                    return s.get();
                }
            }
        }

        return nullptr;
    }

    void place_sheet(sheet_t& s)
    {
        auto v = s.view.lock();
        if (!v || !v->is_mapped())
        {
            return;
        }

        const auto scr = screen();
        const auto g   = v->get_pending_geometry();
        if (g.height != s.height)
        {
            s.wish = g.height; // its own doing, not ours
        }

        const int h = std::min<int>(s.wish, scr.h - keyboard_height());
        const wf::geometry_t want{0, (int)(scr.h - keyboard_height()) - h, (int)scr.w, h};
        s.height = h;
        if (want != g)
        {
            // A sheet of the kit's says itself how high it is, also later: GTK
            // keeps a tiled window at the size it was given. A plain dialog is
            // tiled, so that it draws no shadow and no round corners of its own.
            const bool own = s.motion && (s.motion->role == KITE_MOTION_SURFACE_V1_ROLE_SHEET);
            v->toplevel()->pending().tiled_edges = own ? 0 : wf::TILED_EDGES_ALL;
            v->set_geometry(want);
        }
    }

    /** The person put it away: its picture goes now, its window when the app
     *  has heard of it. */
    void dismiss_sheet(sheet_t& s, int reason, double speed = 0)
    {
        if (s.leaving)
        {
            return;
        }

        begin_change();
        s.leaving = true;
        s.leave_until = now + tuning::SHEET_LIMIT_MS;
        switch_sheet(s, false);
        s.in.to(0, tuning::SHEET, speed);
        if (s.motion)
        {
            s.motion->send_dismissed(reason);
        } else if (auto v = s.view.lock())
        {
            v->close();
        }

        focus_front();
        end_change("sheet-out");
    }

    /** On its way out it is a picture only: a touch is for what is behind it. */
    void switch_sheet(sheet_t& s, bool to)
    {
        auto v = s.view.lock();
        if (v && (s.off == to))
        {
            s.off = !to;
            wf::scene::set_node_enabled(v->get_root_node(), to);
        }
    }

    /** It was put away and its window has not closed: the app has something to
     *  say, or did not hear it. It stands there again: unseen, it would keep
     *  the app from being used. */
    void stay_sheet(task_t& t, sheet_t& s)
    {
        s.leaving = false;
        switch_sheet(s, true);
        place_sheet(s);
        s.in.to(s.height, tuning::SHEET);
        if ((t.id != front) || (base != base_t::APP) || reduce_motion)
        {
            s.in.finish();
        } else if (hold == hold_t::NOTHING)
        {
            focus(t);
        }

        go("sheet-in");
    }

    // ============================================================== keyboard ==

    void drop_slide(wf::view_interface_t *v)
    {
        if (keyboard.slide)
        {
            v->get_transformed_node()->rem_transformer(keyboard.slide);
            keyboard.slide.reset();
        }
    }

    /** The keyboard's own surface goes with its spring. */
    void slide_keyboard()
    {
        if (pops)
        {
            pops->stand_on(keyboard.in.value);
        }

        if (keyboard.up && keyboard_covered())
        {
            raise.run_once();
        }

        auto v = keyboard.view.lock();
        if (!v)
        {
            return;
        }

        const double down = keyboard.height - keyboard.in.value;
        if (down <= 0)
        {
            drop_slide(v.get());
            return;
        }

        auto node = v->get_transformed_node();
        if (!keyboard.slide)
        {
            keyboard.slide = std::make_shared<wf::scene::view_2d_transformer_t>(wayfire_view{v.get()});
            node->add_transformer(keyboard.slide, wf::TRANSFORMER_2D, "kite-mobile-motion");
        }

        if (keyboard.slide->translation_y != (float)down)
        {
            node->begin_transform_update();
            keyboard.slide->translation_y = down;
            node->end_transform_update();
        }
    }

    /** Ready in memory, off the screen, no turns to draw. */
    void park_keyboard(bool parked)
    {
        auto v = keyboard.view.lock();
        if (v && (parked != keyboard.parked))
        {
            keyboard.parked = parked;
            wf::scene::set_node_enabled(v->get_root_node(), !parked);
        }
    }

    /** Another one has come in its place, and it is still there: out of sight. */
    static void retire(const std::weak_ptr<wf::view_interface_t>& old, wayfire_view v, bool parked)
    {
        auto o = old.lock();
        if (o && (o.get() != v.get()) && !parked)
        {
            wf::scene::set_node_enabled(o->get_root_node(), false);
        }
    }

    /** Something the shell asks lies over it, with the field it is there for. */
    bool keyboard_covered() const
    {
        auto k = keyboard.view.lock();
        for (auto& n : output->node_for_layer(wf::scene::layer::OVERLAY)->get_children())
        {
            auto v = wf::node_to_view(n);
            if (v && k && (v.get() == k.get()))
            {
                return false;
            }

            if (v && one_of(cards_up, v))
            {
                return true;
            }
        }

        return false;
    }

    void keyboard_on_top()
    {
        if (auto v = keyboard.view.lock())
        {
            wf::scene::readd_front(output->node_for_layer(wf::scene::layer::OVERLAY), v->get_root_node());
        }
    }

    void keyboard_mapped(wayfire_view v, motion_surface_t *m)
    {
        if (auto old = keyboard.view.lock(); old && (old.get() != v.get()))
        {
            drop_slide(old.get());
            retire(keyboard.view, v, keyboard.parked);
        }

        keyboard.view   = v->weak_from_this();
        keyboard.motion = m;
        keyboard.parked = false;
        keyboard.picture.reset();
        measure_keyboard();
        on_keyboard_commit.set_callback([this] (void*)
        {
            // Another layout, higher or lower, while it is up.
            const double was = keyboard.height;
            measure_keyboard();
            if ((keyboard.height != was) && keyboard.up && (hold != hold_t::KEYBOARD))
            {
                keyboard.in.to(keyboard.height, tuning::SHEET);
                if (auto t = find(front); t && (base == base_t::APP))
                {
                    place(*t);
                }

                send_insets();
                go("keyboard");
            }
        });
        on_keyboard_commit.disconnect();
        on_keyboard_commit.connect(&v->get_wlr_surface()->events.commit);
        if (m)
        {
            // It stays mapped, and says when it is wanted (show, hide).
            keyboard.in.set(0);
            slide_keyboard();
            settle_keyboard();
        } else
        {
            keyboard_moves(true);
        }
    }

    /** From the surface itself: its node hears of its size a moment later. */
    void measure_keyboard()
    {
        auto v = keyboard.view.lock();
        if (auto s = v ? v->get_wlr_surface() : nullptr)
        {
            keyboard.height = s->current.height;
        }
    }

    /** The place of the text cursor on the screen, when the app says it. */
    std::optional<rect_t> caret(const task_t& t) const
    {
        auto r = caret_in(t.window());
        return r ? std::optional<rect_t>{on_screen(t, *r)} : r;
    }

    std::optional<rect_t> caret_in(wayfire_view v) const
    {
        if (auto m = v ? protocol.find(v->get_wlr_surface()) : nullptr; m && (m->field[3] > 0))
        {
            const auto o = v->get_surface_root_node()->to_global({0.0, 0.0});
            return rect_t{o.x + m->field[0], o.y + m->field[1], std::max(1.0, (double)m->field[2]), (double)m->field[3]};
        }

        auto manager = wf::get_core().protocols.text_input;
        if (!v || !manager)
        {
            return {};
        }

        wlr_text_input_v3 *i;
        wl_list_for_each(i, &manager->text_inputs, link)
        {
            if (i->current_enabled && i->focused_surface && (i->focused_surface == v->get_wlr_surface()))
            {
                const auto r = i->current.cursor_rectangle;
                if (r.height <= 0)
                {
                    return {};
                }

                const auto o = v->get_surface_root_node()->to_global({0.0, 0.0});
                return rect_t{o.x + r.x, o.y + r.y, std::max(1.0, (double)r.width), (double)r.height};
            }
        }

        return {};
    }

    /** How far the page has to go up, by where its field is. GTK says that a frame or two after it has asked for the
     *  keyboard: the page then sets out from there. */
    void look_for_caret(const task_t& t)
    {
        if (auto c = caret(t))
        {
            keyboard.caret_y = c->y;
            keyboard.gone    = keyboard.went();
            keyboard.from    = keyboard.part();
            keyboard.room    = std::clamp(c->bottom() + 16 - (screen().h - keyboard.height), 0.0, keyboard.height);
        }
    }

    /** Start, when it has the words and its search stands at the foot. */
    void begin_typing(bool up)
    {
        auto v = start.open && !broken && start.there() && (start.in.value >= screen().h) ? start.view.lock() : nullptr;
        auto c = v ? caret_in(wayfire_view{v.get()}) : std::nullopt;
        typing = {};
        if (v)
        {
            typing.of     = start.view;
            typing.before = start.picture->still(scale());
            typing.up     = up;
            typing.was    = c ? c->cy() : -1;
            typing.until  = now + tuning::KEYBOARD_LIMIT_MS;
        }
    }

    /** Whether it has laid itself out for the keyboard: its cursor stands elsewhere. */
    void follow_typing()
    {
        auto v = typing.before && !typing.fresh ? typing.of.lock() : nullptr;
        if (!v)
        {
            return;
        }

        if (auto c = caret_in(wayfire_view{v.get()}))
        {
            if (typing.was < 0)
            {
                typing.was = c->cy();
            } else if (typing.up ? (c->cy() < typing.was - 8) : (c->cy() > typing.was + 8))
            {
                typing.is    = c->cy();
                typing.from  = keyboard.part();
                typing.fresh = true;
            }
        }

        if (!typing.fresh && (now >= typing.until))
        {
            typing = {}; // as it is
        }
    }

    /** Up or down, together with the page: that moves by what its field needs,
     *  and is asked for its new size once. */
    void keyboard_moves(bool up, double speed = 0)
    {
        now = time();
        if ((keyboard.up == up) && (hold != hold_t::KEYBOARD))
        {
            if (keyboard.in.target != (up ? keyboard.height : 0))
            {
                keyboard.in.to(up ? keyboard.height : 0, tuning::SHEET, speed);
                go("keyboard");
            }

            return; // from field to field nothing moves
        }

        const bool same = keyboard.up == up; // dragged down a little, and back
        auto t = find(front);
        if (up && !same)
        {
            keyboard.for_app = app_types();
        }

        const bool app = t && (base == base_t::APP) && t->window() && keyboard.for_app;
        if (!same && app && t->picture && (layer == layer_t::STILL) && !broken)
        {
            const bool is_short = keyboard.up && !(keyboard.before && !keyboard.fresh);
            if (up)
            {
                keyboard.up      = true;
                keyboard.room    = keyboard.gone = 0;
                keyboard.caret_y = -1;
                keyboard.from    = 0;
                look_for_caret(*t);
            } else if (is_short)
            {
                const auto c = caret(*t);
                keyboard.caret_y = c ? c->y : -1;
            }

            auto m = protocol.find(t->window()->get_wlr_surface());
            keyboard.head = m ? std::min(m->head, screen().h / 2) : 0;

            keyboard.before       = t->picture->still(scale());
            keyboard.before_of    = t->id;
            keyboard.before_short = is_short;
            keyboard.fresh        = false;
            keyboard.fade.stop();
            keyboard.until = now + tuning::KEYBOARD_LIMIT_MS;
        }

        if (!same && !keyboard.for_app)
        {
            begin_typing(up);
        }

        keyboard.up = up;
        if (up)
        {
            park_keyboard(false);
            keyboard_on_top(); // of the question it types into
        }

        if (keyboard.motion)
        {
            keyboard.motion->send_visibility(up ? KITE_MOTION_SURFACE_V1_VISIBILITY_ARRIVING :
                KITE_MOTION_SURFACE_V1_VISIBILITY_LEAVING);
        }

        keyboard.in.to(up ? keyboard.height : 0, tuning::SHEET, speed);
        if (reduce_motion)
        {
            keyboard.in.finish();
        }

        slide_keyboard();
        if (app && !same)
        {
            place(*t);
            for (auto& s : t->sheets)
            {
                place_sheet(*s);
                if (!s->leaving && (hold_sheet != s->id))
                {
                    s->in.to(s->height, tuning::SHEET);     // a tall one is shorter now, or its old self again
                }
            }

            ask_laggards(!up);  // (a second and a half from now: has it the whole screen again?)
        }

        send_insets();
        go(up ? "keyboard-in" : "keyboard-out");
    }

    /** By the picture it has drawn. (Wayfire gives a window its new place after
     *  a tenth of a second also when the app has not drawn for it yet.) */
    bool app_has_answered() const
    {
        auto t = find(keyboard.before_of);
        auto v = t ? t->window() : nullptr;
        auto s = v ? v->get_wlr_surface() : nullptr;
        return s && (std::abs(s->current.height - t->place.height) < 2);
    }

    /** The app has drawn itself in the size it was asked for. */
    void keyboard_answered()
    {
        keyboard.fresh = true;
        keyboard.fade.start(now, tuning::PAGE_SWAP_MS);
        auto t = find(keyboard.before_of);
        auto c = t && (keyboard.caret_y >= 0) ? caret(*t) : std::nullopt;
        if (keyboard.up && c && (c->bottom() <= screen().h - keyboard.height) && (c->y <= keyboard.caret_y))
        {
            // It says where its field is now: the page goes there with the keyboard, and stands exactly.
            keyboard.gone = keyboard.went();
            keyboard.from = keyboard.part();
            keyboard.room = std::min(keyboard.caret_y - c->y, keyboard.height);
        } else if (!keyboard.up && keyboard.before_short)
        {
            keyboard.from = keyboard.part();
            keyboard.room = c ? std::clamp(c->y - keyboard.caret_y, 0.0, keyboard.height) : keyboard.room;
        }
    }

    /** Away with it: by Back, a drag, or because the app is left. */
    void hide_keyboard(int reason, double speed = 0)
    {
        if (keyboard.up && keyboard.motion)
        {
            keyboard_moves(false, speed);
            keyboard.motion->send_dismissed(reason);
        }
    }

    void leave_keyboard()
    {
        if (keyboard.up && !keyboard.for_app && question())
        {
            return; // it types into the question, not into what goes or comes behind it
        }

        hide_keyboard(KITE_MOTION_SURFACE_V1_REASON_OTHER);
        keyboard.before.reset(); // the app is on its way: no page to move
    }

    void settle_keyboard()
    {
        if (!keyboard.up)
        {
            keyboard.picture.reset();
            if (keyboard.motion && !keyboard.view.expired())
            {
                park_keyboard(true);
                keyboard.motion->send_visibility(KITE_MOTION_SURFACE_V1_VISIBILITY_PARKED);
            }
        } else if (keyboard.motion)
        {
            keyboard.motion->send_visibility(KITE_MOTION_SURFACE_V1_VISIBILITY_SHOWN);
        }

        if (keyboard.fresh || !find(keyboard.before_of))
        {
            keyboard.before.reset();
        }

        typing = {};
    }

    // ================================================================= pages ==

    std::shared_ptr<still_t> smaller(const std::shared_ptr<still_t>& s)
    {
        if (!s || (s->pixels < scale() - 0.01))
        {
            return s;
        }

        auto half = std::make_shared<still_t>();
        half->box    = s->box;
        half->opaque = s->opaque;
        half->pixels = s->pixels / 2;
        const auto g = around(s->box);
        half->buffer.allocate(std::ceil(g.width * half->pixels), std::ceil(g.height * half->pixels));
        half->buffer.fb.geometry = g;
        half->buffer.fb.scale    = half->pixels;
        half->buffer.fb.wl_transform = WL_OUTPUT_TRANSFORM_NORMAL;
        half->buffer.fb.transform    = glm::mat4(1.0);
        item_t i;
        i.kind   = item_t::PICTURE;
        i.key    = s->id;
        i.dst    = i.clip = rect_of(g);
        i.opaque = true; // copied as it is, holes included
        i.turn   = 2;
        painter.paint(half->buffer.fb, wf::region_t{g}, {i}, [&] (const item_t&)
        {
            return wf::texture_t{s->buffer.fb.tex};
        });
        return half;
    }

    /** One page at its full size, two at half, no more (9.6 + 2 x 2.4 MB here). */
    void trim_pages(task_t& t)
    {
        const size_t n = t.below.size();
        for (size_t i = 0; i < n; i++)
        {
            const size_t deep = n - 1 - i;
            if (deep > 2)
            {
                t.below[i].reset();
            } else if (deep > 0)
            {
                t.below[i] = smaller(t.below[i]);
            }
        }
    }

    /** Of the apps that are away: the two used last keep their pages, the next
     *  ones the nearest at half its size, the others none. Back shows a plain
     *  page there. (Twenty apps, each with a few pages, were 280 MB.) */
    void forget_far_pages()
    {
        int away = 0;
        for (size_t i = tasks.size(); i-- > 0;)
        {
            auto& t = *tasks[i];
            if (((t.id == front) && (base == base_t::APP)) || t.below.empty() || (++away <= 2))
            {
                continue;
            }

            for (size_t n = 0; n < t.below.size(); n++)
            {
                const bool nearest = n + 1 == t.below.size();
                t.below[n] = nearest && (away <= 6) ? smaller(t.below[n]) : nullptr;
            }
        }
    }

    void end_page(task_t& t)
    {
        if (t.page.kind < 0)
        {
            return;
        }

        const auto p = t.page;
        t.page = {};
        if (p.answer && t.motion)
        {
            t.motion->send_page_done(p.serial);
        }

        trim_pages(t);
    }

    void end_page(panel_t& p)
    {
        const auto was = p.page;
        p.page = {};
        if ((was.kind >= 0) && was.answer && p.motion)
        {
            p.motion->send_page_done(was.serial);
        }
    }

    /** What T shows now, as one picture: also in the middle of a page. */
    std::shared_ptr<still_t> as_it_is(task_t& t)
    {
        end_page(t);
        if (t.covered && t.cover)
        {
            return t.cover;
        }

        return t.picture ? t.picture->still(scale()) : nullptr;
    }

    void move_page(task_t& t, int kind, std::shared_ptr<still_t> from, int ms)
    {
        t.page.kind = kind;
        t.page.from = std::move(from);
        t.page.time.start(now, reduce_motion ? tuning::PAGE_SWAP_MS : ms);
        go(kind == KITE_MOTION_SURFACE_V1_PAGE_PUSH ? "page-in" : "page-out");
    }

    // ================================================================= menus ==

    /** The pop-ups that are open: menus, and what an X11 app opens like one. ALL:
     *  also those Back had no use for. */
    std::vector<std::shared_ptr<wf::view_interface_t>> menus(bool all = false) const
    {
        std::vector<std::shared_ptr<wf::view_interface_t>> list;
        for (auto& v : wf::get_core().get_all_views())
        {
            if (v->is_mapped() && (v->role == wf::VIEW_ROLE_UNMANAGED) && (v->get_output() == output) &&
                !one_of(tucked, v) && (all || !one_of(escaped, v)))
            {
                list.push_back(v->shared_from_this());
            }
        }

        return list;
    }

    /** A pop-up lies over everything, wherever its window is. So it comes only
     *  from the shell, and from who is in front and in use: not from an app
     *  that is away, not over a shade or a question that is not that app's. */
    bool may_pop_up(wayfire_view v)
    {
        auto client = v->get_client();
        for (auto& o : wf::get_core().get_all_views())
        {
            if (client && o->is_mapped() && (o->role == wf::VIEW_ROLE_DESKTOP_ENVIRONMENT) &&
                (o->get_client() == client))
            {
                return true;
            }
        }

        // (Also while the phone is locked: it would be there afterwards.)
        auto t = find(front);
        if (!t || (base != base_t::APP) || (hold == hold_t::APP) || start.open || shade_left.open || shade_right.open ||
            question_view())
        {
            return false;
        }

        auto sheet = top_sheet(*t);
        auto sv    = sheet ? sheet->view.lock() : nullptr;
        auto who   = sv ? wayfire_view{sv.get()} : wayfire_view{t->window()};
        return who ? who->get_client() == client : (t->started > 0); // (an X11 program's picture while it starts)
    }

    /** From an idle call: Wayfire is still busy with mapping it. */
    void close_refused()
    {
        const auto list = std::move(refused);
        refused.clear();
        for (auto& r : list)
        {
            auto v = r.lock();
            if (v && v->is_mapped())
            {
                const bool had = wf::get_core().seat->get_active_view() == wayfire_view{v.get()};
                v->close();
                if (had)
                {
                    focus_front();
                }
            }
        }
    }

    static bool one_of(const std::vector<std::weak_ptr<wf::view_interface_t>>& list, wayfire_view v)
    {
        return std::any_of(list.begin(), list.end(), [&] (const std::weak_ptr<wf::view_interface_t>& t)
        {
            return t.lock().get() == v.get();
        });
    }

    static bool strike(std::vector<std::weak_ptr<wf::view_interface_t>>& list, wayfire_view v)
    {
        const bool there = one_of(list, v);
        list.erase(std::remove_if(list.begin(), list.end(), [&] (const std::weak_ptr<wf::view_interface_t>& t)
        {
            return t.expired() || (t.lock().get() == v.get());
        }), list.end());
        return there;
    }

    /** An X11 program's menu is not closed from here: most know no such request,
     *  and Wayfire then ends the whole program, with all it had open. It is out of
     *  sight until its program is in front again. */
    void tuck_away(wayfire_view v)
    {
        if (!one_of(tucked, v))
        {
            tucked.push_back(v->weak_from_this());
            wf::scene::set_node_enabled(v->get_root_node(), false);
        }
    }

    /** Those of the program OF, or all (0). */
    void bring_back_menus(pid_t of = 0)
    {
        for (auto& t : std::exchange(tucked, {}))
        {
            auto v = t.lock();
            const pid_t pid = v ? kite::pid_of(wayfire_view{v.get()}) : 0;
            if (v && of && pid && (pid != of))
            {
                tucked.push_back(t);
            } else if (v)
            {
                wf::scene::set_node_enabled(v->get_root_node(), true);
            }
        }
    }

    void close_menu(wayfire_view v)
    {
        if (is_x11(v))
        {
            tuck_away(v);
        } else
        {
            v->close();
        }
    }

    /** They stand still while their app moves: they go. */
    void close_menus()
    {
        for (auto& v : menus(true))
        {
            close_menu(wayfire_view{v.get()});
        }
    }

    /** Back closes a menu. An X11 program does that itself, with Escape. */
    void leave_menus()
    {
        bool x11 = false;
        for (auto& v : menus())
        {
            if (is_x11(wayfire_view{v.get()}))
            {
                x11 = true;
                escaped.push_back(v); // a tool tip does not care: the next Back is for the program
            } else
            {
                v->close();
            }
        }

        if (auto t = x11 ? find(front) : nullptr)
        {
            send_key(*t, KEY_ESC);
        }
    }

    // ================================================================== Back ==

    /** What asks for an answer before anything else goes on: the topmost card
     *  that is as large as the screen (a password question, the power menu) or a sheet.
     *  Volume and a notification that pops up are smaller and stop nothing. */
    wayfire_view question_view()
    {
        const auto s = screen();
        for (auto it = cards_up.rbegin(); it != cards_up.rend(); ++it)
        {
            auto v = it->lock();
            auto w = v && v->is_mapped() ? v->get_wlr_surface() : nullptr;
            if (w && (pops->is_sheet(wayfire_view{v.get()}) || ((w->current.width >= s.w - 1) && (w->current.height >= s.h - 1))))
            {
                return wayfire_view{v.get()};
            }
        }

        return nullptr;
    }

    motion_surface_t *question()
    {
        auto v = question_view();
        return v ? protocol.find(v->get_wlr_surface()) : nullptr;
    }

    /** Home and Task view take no words. A question keeps them, whatever
     *  happens behind it. */
    void focus_nobody()
    {
        auto v = question_view();
        wf::get_core().seat->focus_view(v && v->get_keyboard_focus_surface() ? v : nullptr);
    }

    /** The question has gone: the words are for what was behind it. */
    void focus_behind()
    {
        if (locked() || question_view())
        {
            return;
        }

        for (auto p : {&shade_left, &shade_right, &start})
        {
            auto v = p->open ? p->view.lock() : nullptr;
            if (v && v->get_keyboard_focus_surface())
            {
                wf::get_core().seat->focus_view(wayfire_view{v.get()});
                return;
            }
        }

        focus_front();
    }

    /** The question goes, as if nobody had answered. */
    void drop_question(int reason)
    {
        auto m = question();
        if (m && may_dismiss(m, reason == KITE_MOTION_SURFACE_V1_REASON_BACK ? KITE_MOTION_SURFACE_V1_DISMISS_BACK :
            KITE_MOTION_SURFACE_V1_DISMISS_DRAG))
        {
            if (!keyboard.for_app)
            {
                hide_keyboard(KITE_MOTION_SURFACE_V1_REASON_OTHER); // it typed in this
            }

            m->send_dismissed(reason);
        }
    }

    back_t::kind_t back_would()
    {
        if (!menus().empty())
        {
            return back_t::MENU;
        }

        if (keyboard.up && keyboard.motion)
        {
            return back_t::KEYBOARD;
        }

        if (question())
        {
            return back_t::CARD;
        }

        if (start.open || shade_left.open || shade_right.open)
        {
            return back_t::PANEL;
        }

        if (base == base_t::TASKS)
        {
            return back_t::TASKS;
        }

        auto t = find(front);
        if (!t || (base != base_t::APP))
        {
            return back_t::QUIET;
        }

        if (top_sheet(*t))
        {
            return back_t::SHEET;
        }

        if (!t->window())
        {
            return back_t::LEAVE; // it is still starting
        }

        if (!t->motion)
        {
            return back_t::KEY;
        }

        switch (t->motion->back)
        {
          case KITE_MOTION_SURFACE_V1_BACK_PAGE:
            return back_t::PAGE;

          case KITE_MOTION_SURFACE_V1_BACK_QUIET:
            return back_t::QUIET;

          default:
            return back_t::LEAVE;
        }
    }

    bool back_possible()
    {
        return (base != base_t::HOME) || start.open || shade_left.open || shade_right.open || keyboard.up ||
               !menus().empty() || question();
    }

    /** Back is done: its bubble goes back into the edge, at once from wherever the finger was. */
    void bubble_goes()
    {
        if (back.on)
        {
            back.kind = back_t::QUIET;
            back.in.hold(std::min(back.in.value, tuning::BACK_COMMIT));
            back.in.to(0, tuning::SHEET, 0);
        }
    }

    void do_back()
    {
        auto t = find(front);
        const auto kind = back.kind;
        if ((kind != back_t::LEAVE) && (kind != back_t::PAGE))
        {
            bubble_goes(); // only the bubble was there
        }

        switch (kind)
        {
          case back_t::MENU:
            leave_menus();
            break;

          case back_t::KEYBOARD:
            hide_keyboard(KITE_MOTION_SURFACE_V1_REASON_BACK);
            break;

          case back_t::CARD:
            if (auto m = question(); m && (m->back != KITE_MOTION_SURFACE_V1_BACK_LEAVE))
            {
                m->send_back(); // a page inside it
            } else
            {
                drop_question(KITE_MOTION_SURFACE_V1_REASON_BACK);
            }

            break;

          case back_t::PANEL:
            for (auto p : {&shade_left, &shade_right, &start})
            {
                if (p->open && p->motion && (p->motion->back != KITE_MOTION_SURFACE_V1_BACK_LEAVE))
                {
                    p->motion->send_back(); // a page or a search inside it
                    break;
                } else if (p->open)
                {
                    close_panel(*p, KITE_MOTION_SURFACE_V1_REASON_BACK);
                    break;
                }
            }

            break;

          case back_t::TASKS:
            if (t && !t->gone && !t->asked_to_close)
            {
                open(*t);
            } else
            {
                go_home();
            }

            break;

          case back_t::SHEET:
            if (auto s = t ? top_sheet(*t) : nullptr)
            {
                if (may_dismiss(s->motion, KITE_MOTION_SURFACE_V1_DISMISS_BACK))
                {
                    dismiss_sheet(*s, KITE_MOTION_SURFACE_V1_REASON_BACK);
                }
            }

            break;

          case back_t::LEAVE:
            go_home();
            break;

          case back_t::PAGE:
            if (t)
            {
                page_back(*t);
            }

            break;

          case back_t::QUIET:
            if (t && t->motion)
            {
                t->motion->send_back();
            }

            break;

          case back_t::KEY:
            if (t)
            {
                back_key(*t);
            }

            break;
        }

        go("back");
    }

    static bool may_dismiss(const motion_surface_t *m, uint32_t way)
    {
        return !m || (m->dismiss & way);
    }

    /** The page below is on the screen as its kept picture; the app hears of it. */
    void page_back(task_t& t)
    {
        const auto pose = back.on ? back_preview(back.in.value, back.left, screen()) :
            card_pose_t{screen().whole(), 0};
        now = time();
        auto leaving = as_it_is(t);
        std::shared_ptr<still_t> below;
        if (!t.below.empty())
        {
            below = t.below.back();
            t.below.pop_back();
        }

        t.covered     = true;
        t.cover       = below;
        t.cover_until = now + tuning::BACK_LIMIT_MS;
        t.cover_off.stop();
        move_page(t, KITE_MOTION_SURFACE_V1_PAGE_POP, leaving, tuning::PAGE_OUT_MS);
        t.page.pose  = pose;
        t.page.posed = true;
        t.page.side  = back.left ? 1 : -1;
        if (back.on)
        {
            const double in = back.in.value;
            t.page.dim  = 0.12 * (1 - ramp(in, 0, screen().w * tuning::BACK_FULL));
            t.page.lift = 0.18 * ramp(in, 0, 30);
        }

        bubble_goes();
        if (t.motion)
        {
            t.motion->send_back();
        }
    }

    /** For an app that knows nothing of all this: the key a keyboard would
     *  send, and only while it really has the keyboard (kite-edge.cpp). */
    void back_key(task_t& t)
    {
        focus(t);
        send_key(t, KEY_BACK);
    }

    void send_key(task_t& t, uint32_t key)
    {
        auto seat = wf::get_core().get_current_seat();
        if (!t.window() || !seat || !seat->keyboard_state.focused_surface)
        {
            return;
        }

        auto root = wlr_surface_get_root_surface(seat->keyboard_state.focused_surface);
        auto has  = wf::wl_surface_to_wayfire_view(root ? root->resource : nullptr);
        if (!has || ((task_of(has) != &t) && !(is_x11(has) && hides_fields(t))))
        {
            return;
        }

        const uint32_t ms = wf::get_current_time();
        wlr_seat_keyboard_notify_key(seat, ms, key, WL_KEYBOARD_KEY_STATE_PRESSED);
        wlr_seat_keyboard_notify_key(seat, ms, key, WL_KEYBOARD_KEY_STATE_RELEASED);
    }

    // ============================================================ the finger ==

    void tick()
    {
        if (!ticked)
        {
            ticked = true;
            json_t j;
            j["event"] = "mobile";
            j["what"]  = "tick";
            tell(j);
        }
    }

    /** One tick each time the finger passes the point where it counts. */
    void pass(bool beyond)
    {
        if (beyond)
        {
            tick();
        } else
        {
            ticked = false;
        }
    }

    /** How much of Home shows behind a card that is LIFT up. */
    double home_seen(double lift) const
    {
        return 0.85 * ramp(lift, 0, 0.45 * screen().h);
    }

    /** The lock screen's first picture. Wayfire puts its surface up while it is
     *  still empty, and with enable_opaque_region_damage_optimizations what an
     *  empty surface draws next is not repainted: the app stayed on the screen
     *  until something else moved. */
    wf::signal::connection_t<wf::scene::root_node_update_signal> on_scene = [this] (wf::scene::root_node_update_signal *ev)
    {
        constexpr uint32_t some = wf::scene::update_flag::CHILDREN_LIST | wf::scene::update_flag::GEOMETRY;
        if ((ev->flags & some) && locked())
        {
            on_lock.run_once();
        }
    };

    /** Wayfire brings what gets the focus to the front of its layer: a question then lay over the keyboard it had asked for. */
    wf::signal::connection_t<wf::keyboard_focus_changed_signal> on_focus = [this] (wf::keyboard_focus_changed_signal*)
    {
        if (keyboard.up)
        {
            raise.run_once();
        }
    };

    /** The phone was locked under the finger: what it held goes back. */
    void let_go()
    {
        finger.reset(); // also one that has not said yet what it wants
        drop_tap();
        outside = -1;
        if (hold != hold_t::NOTHING)
        {
            end_hold(0, true);
        }
    }

    /** What a finger in Task view was at goes back to where it belongs. */
    void drop_tap()
    {
        const auto was = tap;
        tap = {};
        if (was.id < 0)
        {
            return;
        }

        if (was.scrolls)
        {
            scroll.to(std::clamp(scroll.value, 0.0, tasks_scrollable()), tuning::SHEET);
            go("tasks-scroll");
        } else if (auto c = was.swipe ? card_of(was.card) : nullptr)
        {
            c->s.to(c->s.target(), tuning::MOVE, 1);
            go("card");
        }
    }

    bool locked() const
    {
        for (auto& c : output->node_for_layer(wf::scene::layer::LOCK)->get_children())
        {
            if (c->is_enabled())
            {
                return true;
            }
        }

        return false;
    }

    edges_t edges()
    {
        edges_t e;
        e.sides = back_possible();
        e.top   = (shade_left.there() || shade_right.there()) && !shade_left.open && !shade_right.open && !question();
        return e;
    }

    bool hold_a_panel(hold_t how, panel_t& p, const char *name)
    {
        hold       = how;
        hold_panel = &p;
        hold_in    = p.in.value;
        p.in.hold(hold_in);
        go(name);
        return true;
    }

    /** What the finger that was just claimed has in hand; false: nothing. */
    bool take_hold()
    {
        const auto s = screen();
        now    = time();
        ticked = false;
        switch (finger.edge())
        {
          case edge_t::BOTTOM:
          {
            if (question())
            {
                drop_question(KITE_MOTION_SURFACE_V1_REASON_DRAG);
                if ((base == base_t::HOME) && !open_shade() && !start.open)
                {
                    return false; // Home is right behind it
                }
            }

            if (auto p = open_shade())
            {
                return hold_a_panel(hold_t::PANEL_UP, *p, "panel-hold");
            }

            if (start.open)
            {
                hold       = hold_t::START_RISE;
                hold_panel = &start;
                hold_in    = start.rise.value;
                start.in.to(s.h, tuning::SHEET);
                start.rise.hold(hold_in);
                go("start-hold");
                return true;
            }

            if (base == base_t::TASKS)
            {
                hold = hold_t::TASKS;
                go("tasks-hold");
                return true;
            }

            // An app that has only just begun to go Home is still in reach.
            if ((base == base_t::HOME) && (layer == layer_t::CARDS) && (start.in.value <= 0))
            {
                auto c = card_of(front);
                auto t = find(front);
                if (c && t && !t->gone && (c->s.w.value > 0.35 * s.w))
                {
                    base = base_t::APP;
                    place(*t);
                    focus(*t);
                    tell_state();
                }
            }

            if (base == base_t::APP)
            {
                hold_app();
                return true;
            }

            if (!start.there())
            {
                return false;
            }

            start.above = true;
            start.rise.set(0);
            arriving(start);
            return hold_a_panel(hold_t::START_PULL, start, "start-hold");
          }

          case edge_t::TOP:
          {
            const bool left = finger.from().x < s.w / 2;
            auto p = left ? &shade_left : &shade_right;
            if (!p->there())
            {
                p = left ? &shade_right : &shade_left;
            }

            if (!p->there())
            {
                return false;
            }

            close_menus();
            arriving(*p);
            return hold_a_panel(hold_t::PANEL_DOWN, *p, "panel-hold");
          }

          case edge_t::LEFT:
          case edge_t::RIGHT:
            if (layer == layer_t::LOOSE)
            {
                lift.finish();
                shift.finish();
                jump.finish();
                layer = layer_t::STILL;
            } else if ((layer == layer_t::CARDS) && (base == base_t::APP))
            {
                cards.clear(); // it arrives, and Back is about that
                reveal.finish();
                layer = layer_t::STILL;
            }

            hold      = hold_t::BACK;
            back.on   = true;
            back.left = finger.edge() == edge_t::LEFT;
            back.kind = back_would();
            back.y    = finger.from().y;
            if (auto t = (back.kind == back_t::TASKS) ? find(front) : nullptr)
            {
                wake(*t); // Back leads to it
            }

            back.in.hold(0);
            go("back-hold");
            return true;

          default:
            return false;
        }
    }

    void hold_app()
    {
        const auto s = screen();
        woke_before = woke_after = false;
        if (layer == layer_t::CARDS)
        {
            commit_order(); // still opening, but it is the last one used: the others lie beside it
        }

        auto pose = front_pose();
        if (layer == layer_t::CARDS)
        {
            if (auto c = card_of(front))
            {
                pose.at = c->s.at();
                drop_card(front);
            }

            for (auto& c : cards)
            {
                if (c.use == card_t::UNDER)
                {
                    leave(c, c.s.at().scaled(0.94));
                }
            }
        }

        leave_keyboard();
        close_menus();
        back.on = false;
        back.in.set(0);
        hold_lift  = std::max(0.0, s.h - pose.at.bottom());
        hold_shift = pose.at.cx() - s.w / 2;
        lift.hold(hold_lift);
        shift.hold(hold_shift);
        // What it is off the place a finger gives it (it was on its way
        // somewhere) goes away softly, while it follows 1:1.
        const auto want = card_under_finger(hold_lift, hold_shift, s).at;
        jump.set({}, 1);
        jump.cx.value = pose.at.cx() - want.cx();
        jump.cy.value = pose.at.cy() - want.cy();
        jump.w.value  = pose.at.w - want.w;
        jump.h.value  = pose.at.h - want.h;
        for (auto j : {&jump.cx, &jump.cy, &jump.w, &jump.h})
        {
            j->to(0, tuning::CATCH, 0);
        }

        armed = false;
        layer = layer_t::HELD;
        hold  = hold_t::APP;
        wake_beside(); // now, before the first frame of it is painted: the finger's next word waits behind that
        reveal.hold(home_seen(lift.value));
        tasks_in.to(0, tuning::FADE);
        tell_home(KITE_MOTION_SURFACE_V1_VISIBILITY_ARRIVING);
        go("app-hold");
    }

    /** Sideways means the app beside this one: it goes on while the finger is still on its way. */
    void wake_beside()
    {
        const auto d  = finger.moved();
        const int way = heads_aside(d.x, -d.y);
        auto& woke    = way < 0 ? woke_before : woke_after;
        if (auto beside = way && !woke ? neighbour(way) : nullptr)
        {
            woke = true;
            wake(*beside);
        }
    }

    /** Task view opens under a slow finger past a quarter of the screen; the
     *  app stays in the hand until that lets go. */
    void check_arm()
    {
        const auto s = screen();
        const auto v = finger.velocity((uint32_t)(int64_t)now);
        if (!armed && !broken && tasks_arm(lift.value, shift.value, v, s.w, s.h))
        {
            armed  = true;
            ticked = false;
            tick();
            const auto pose = front_pose();
            const auto before = neighbour(-1);
            tasks_in.to(1, tuning::FADE);
            if (chrome.there())
            {
                arriving(chrome); // it is seen already: its words are to be there
            }

            switched = false;
            commit_order();
            for (auto& t : tasks)
            {
                t->asked_to_close = false;
            }

            // The others come to their places.
            const auto list   = shown_in_tasks();
            const auto places = tasks_layout(list.size(), s);
            foot_in.to(places.full > 0 ? 1 : 0, tuning::FADE);
            for (size_t i = 0; i < list.size(); i++)
            {
                if (list[i]->id == front)
                {
                    continue;
                }

                auto c = card_of(list[i]->id);
                if (!c)
                {
                    card_t fresh;
                    fresh.task = list[i]->id;
                    const auto beside = card_beside(pose, -1);
                    if ((list[i] == before) && beside.at.meets(s.whole()))
                    {
                        fresh.s.set(beside.at);
                    } else
                    {
                        fresh.s.set(places.cards[i].scaled(0.9).moved(0, 24), 0);
                    }

                    cards.insert(cards.begin(), fresh);
                    c = &cards.front();
                }

                c->use      = card_t::PLACED;
                c->has_icon = false;
                c->label    = places.cards[i].w;
                c->s.to(places.cards[i], tuning::MOVE, 1);
            }

            go("tasks");
        } else if (armed && (lift.value < tuning::TASKS_LEAVE * s.h))
        {
            armed = false;
            tasks_in.to(0, tuning::FADE);
            for (auto& c : cards)
            {
                leave(c, c.s.at().scaled(0.94));
            }
        }
    }

    void move_hold()
    {
        const auto s = screen();
        const auto d = finger.moved();
        now = time();
        switch (hold)
        {
          case hold_t::APP:
          {
            lift.hold(std::max(0.0, hold_lift - d.y));
            double x = hold_shift + d.x;
            if (((x > 0) && !neighbour(-1)) || ((x < 0) && !neighbour(1)))
            {
                // Lifted it goes where the finger goes; along the bottom there
                // is nothing on that side.
                x = mix(rubber(x, s.w / 3), x, ramp(lift.value, 0, 0.2 * s.h));
            }

            wake_beside();
            shift.hold(x);
            reveal.hold(home_seen(lift.value));
            if (!armed)
            {
                pass(lift.value > tuning::HOME_RANGE * s.h / 2);
            }

            check_arm();
            break;
          }

          case hold_t::TASKS:
            tasks_in.hold(1 - 0.8 * ramp(-d.y, 0, 0.5 * s.h));
            pass(-d.y > tuning::HOME_RANGE * s.h / 2);
            break;

          case hold_t::START_PULL:
            start.in.hold(std::clamp(hold_in - d.y, 0.0, s.h));
            pass(start.in.value > tuning::SHEET_RANGE * s.h / 2);
            break;

          case hold_t::START_RISE:
            start.rise.hold(std::max(0.0, hold_in - d.y));
            pass(start.rise.value > tuning::HOME_RANGE * s.h / 2);
            break;

          case hold_t::PANEL_DOWN:
            hold_panel->in.hold(std::clamp(hold_in + d.y, 0.0, s.h));
            pass(hold_panel->in.value > tuning::SHEET_RANGE * s.h / 2);
            break;

          case hold_t::PANEL_UP:
          case hold_t::PANEL_FOLLOW:
          {
            const double away = (hold_panel == &start) ? d.y : -d.y;
            const bool may = (hold == hold_t::PANEL_UP) ||
                may_dismiss(hold_panel->motion, KITE_MOTION_SURFACE_V1_DISMISS_DRAG);
            hold_panel->in.hold(std::clamp(hold_in - (may ? away : rubber(std::max(0.0, away), 40)), 0.0, s.h));
            pass(may && (s.h - hold_panel->in.value > tuning::SHEET_RANGE * s.h / 2));
            break;
          }

          case hold_t::SHEET:
            if (auto sheet = find_sheet(hold_sheet))
            {
                const bool may = may_dismiss(sheet->motion, KITE_MOTION_SURFACE_V1_DISMISS_DRAG);
                sheet->in.hold(std::max(0.0, hold_in - ((d.y < 0) || !may ? rubber(d.y, 24) : d.y)));
                pass(may && (sheet->height - sheet->in.value > tuning::DISMISS_RANGE * sheet->height / 2));
            }

            break;

          case hold_t::KEYBOARD:
            keyboard.in.hold(std::clamp(hold_in - d.y, 0.0, keyboard.height));
            slide_keyboard();
            pass(keyboard.height - keyboard.in.value > tuning::DISMISS_RANGE * keyboard.height / 2);
            break;

          case hold_t::CARD:
            if (auto v = held_card())
            {
                auto m = protocol.find(v->get_wlr_surface());
                const bool may = may_dismiss(m, KITE_MOTION_SURFACE_V1_DISMISS_DRAG);
                if (pops->is_sheet(v))
                {
                    pops->pull(v, 0, (d.y < 0) || !may ? rubber(d.y, 24) : d.y);
                    pass(may && (d.y > tuning::DISMISS_RANGE * pops->height(v) / 2));
                } else
                {
                    const bool aside = std::abs(d.x) > std::abs(d.y);
                    pops->pull(v, aside && may ? d.x : 0, aside ? 0 : (d.y > 0) || !may ? rubber(d.y, 24) : d.y);
                    pass(may && ((aside ? std::abs(d.x) - s.w / 3 : -d.y - tuning::CARD_AWAY) > 0));
                }
            }

            break;

          case hold_t::BACK:
          {
            const double in = std::max(0.0, back.left ? d.x : -d.x);
            back.in.hold(in);
            if (back.kind == back_t::LEAVE)
            {
                reveal.hold(0.6 * ramp(in, 0, s.w * tuning::BACK_FULL));
            } else if (back.kind == back_t::KEYBOARD)
            {
                // It sinks a little: this is what goes.
                const double q = 1 - ramp(in, 0, s.w * tuning::BACK_FULL);
                keyboard.in.hold(keyboard.height - 0.15 * keyboard.height * (1 - q * q));
                slide_keyboard();
            }

            pass(in >= tuning::BACK_COMMIT);
            break;
          }

          case hold_t::NOTHING:
            break;
        }

        keep_going();
    }

    wayfire_view held_card()
    {
        auto v = hold_card.lock();
        return v && v->is_mapped() ? wayfire_view{v.get()} : nullptr;
    }

    void keep_going()
    {
        if (!running)
        {
            running = true;
            frames.restart();
        }

        redraw();
    }

    /** Let go (or taken away, when LOST: everything goes back). */
    void end_hold(uint32_t ms, bool lost = false)
    {
        const auto s = screen();
        const auto v = lost ? point_t{} : finger.velocity(ms);
        const auto v0   = v;
        const auto was  = hold;
        const auto held = hold_panel;
        const auto held_sheet = hold_sheet;
        now  = time();
        hold = hold_t::NOTHING;
        hold_panel = nullptr;
        hold_sheet = 0;
        switch (was)
        {
          case hold_t::APP:
            end_app(v, lost);
            break;

          case hold_t::TASKS:
            if (!lost && (projected(-finger.moved().y, -v.y) > tuning::HOME_RANGE * s.h / 2))
            {
                tick();
                go_home(v);
            } else
            {
                tasks_in.to(1, tuning::FADE);
                go("tasks");
            }

            break;

          case hold_t::START_PULL:
            if (!lost && sheet_opens(start.in.value, -v.y, s.h, false))
            {
                tick();
                open_panel(start, -v.y);
            } else
            {
                shut(start, KITE_MOTION_SURFACE_V1_REASON_DRAG, -v.y);
                go("panel-out");
            }

            break;

          case hold_t::START_RISE:
            if (!lost && (projected(start.rise.value, -v.y) > tuning::HOME_RANGE * s.h / 2))
            {
                tick();
                begin_change();
                start.open = false;
                park_input(start);
                tell_dismissed(start, KITE_MOTION_SURFACE_V1_REASON_DRAG);
                start.rise.to(s.h * 0.55, tuning::SHEET, std::max(0.0, -v.y));
                end_change("panel-out");
            } else
            {
                start.rise.to(0, tuning::SHEET, -v.y);
                go("panel-in");
            }

            break;

          case hold_t::PANEL_DOWN:
            if (!lost && sheet_opens(held->in.value, v.y, s.h, false))
            {
                tick();
                open_panel(*held, v.y);
            } else
            {
                shut(*held, KITE_MOTION_SURFACE_V1_REASON_DRAG, v.y);
                go("panel-out");
            }

            break;

          case hold_t::PANEL_UP:
          case hold_t::PANEL_FOLLOW:
          {
            const double speed = (held == &start) ? -v.y : v.y;
            const bool may = (was == hold_t::PANEL_UP) ||
                may_dismiss(held->motion, KITE_MOTION_SURFACE_V1_DISMISS_DRAG);
            if (lost || !may || sheet_opens(held->in.value, speed, s.h, true))
            {
                open_panel(*held, speed);
            } else
            {
                tick();
                close_panel(*held, KITE_MOTION_SURFACE_V1_REASON_DRAG, speed);
            }

            break;
          }

          case hold_t::SHEET:
            if (auto sheet = find_sheet(held_sheet))
            {
                const bool may = may_dismiss(sheet->motion, KITE_MOTION_SURFACE_V1_DISMISS_DRAG);
                if (!lost && may && !sheet_opens(sheet->in.value, -v.y, sheet->height, true, tuning::DISMISS_RANGE))
                {
                    tick();
                    dismiss_sheet(*sheet, KITE_MOTION_SURFACE_V1_REASON_DRAG, -v.y);
                } else
                {
                    sheet->in.to(sheet->height, tuning::SHEET, -v.y);
                    go("sheet-in");
                }
            }

            break;

          case hold_t::KEYBOARD:
            if (!lost && !sheet_opens(keyboard.in.value, -v.y, keyboard.height, true, tuning::DISMISS_RANGE))
            {
                tick();
                hide_keyboard(KITE_MOTION_SURFACE_V1_REASON_DRAG, -v.y);
            } else
            {
                keyboard.in.to(keyboard.height, tuning::SHEET, -v.y);
                go("keyboard-in");
            }

            break;

          case hold_t::CARD:
            if (auto v = held_card())
            {
                auto m = protocol.find(v->get_wlr_surface());
                const auto d = finger.moved();
                const bool sheet = pops->is_sheet(v), aside = !sheet && (std::abs(d.x) > std::abs(d.y));
                const bool away  = !lost && m && may_dismiss(m, KITE_MOTION_SURFACE_V1_DISMISS_DRAG) && (sheet ?
                    !sheet_opens(pops->height(v) - std::max(0.0, d.y), -v0.y, pops->height(v), true, tuning::DISMISS_RANGE) :
                    aside ? std::abs(projected(d.x, v0.x)) > s.w / 2 : projected(-d.y, -v0.y) > tuning::CARD_AWAY);
                pops->let_go(v, v0, away);
                if (away)
                {
                    tick();
                    m->send_dismissed(aside ? KITE_MOTION_SURFACE_V1_REASON_ASIDE : KITE_MOTION_SURFACE_V1_REASON_DRAG);
                }
            }

            hold_card.reset();
            break;

          case hold_t::BACK:
          {
            const double in = back.in.value, speed = back.left ? v.x : -v.x;
            if (!lost && back_goes(in, speed))
            {
                tick();
                do_back();
                break;
            }

            back.in.to(0, tuning::SHEET, speed);
            if (back.kind == back_t::LEAVE)
            {
                reveal.to(0, tuning::MOVE, 0);
            } else if (back.kind == back_t::KEYBOARD)
            {
                keyboard.in.to(keyboard.height, tuning::SHEET, 0);
            }

            go("back-off");
            break;
          }

          case hold_t::NOTHING:
            break;
        }

        later.run_once(); // should nothing be left to move
    }

    void end_app(point_t v, bool lost)
    {
        const auto s = screen();
        auto t   = find(front);
        auto end = lost ? bottom_end_t::BACK_TO_APP :
            bottom_end(lift.value, shift.value, -v.y, v.x, s.w, s.h, armed, neighbour(-1), neighbour(1));
        if (!t || t->gone)
        {
            end = bottom_end_t::HOME;
        }

        const bool was_armed = armed;
        armed = false;
        switch (end)
        {
          case bottom_end_t::HOME:
            tick();
            go_home(v);
            break;

          case bottom_end_t::TASKS:
            open_tasks(v);
            break;

          case bottom_end_t::BEFORE:
          case bottom_end_t::AFTER:
            tick();
            switch_app(end == bottom_end_t::BEFORE ? -1 : 1, v);
            break;

          case bottom_end_t::BACK_TO_APP:
            layer = layer_t::LOOSE;
            lift.to(0, tuning::MOVE, -v.y);
            shift.to(0, tuning::MOVE, v.x);
            tasks_in.to(0, tuning::FADE);
            if (was_armed)
            {
                for (auto& c : cards)
                {
                    leave(c, c.s.at().scaled(0.94));
                }
            }

            go("back-to-app");
            break;
        }
    }

    void switch_app(int way, point_t v)
    {
        auto t = neighbour(way);
        if (!t)
        {
            return;
        }

        const double step = card_scale(lift.value, screen()) * screen().w + tuning::CARD_GAP;
        begin_change();
        layer    = layer_t::LOOSE;
        front    = t->id;
        switched = true;
        shift.value += way * step;
        shift.to(0, tuning::MOVE, v.x);
        lift.to(0, tuning::MOVE, -v.y);
        tasks_in.to(0, tuning::FADE);
        place(*t);
        focus(*t);
        send_insets();
        end_change("switch");
    }

    /** Something else decided while a finger was at it (the shell opens an
     *  app): the finger has nothing in hand any more. */
    void drop_hold()
    {
        finger.reset();
        drop_tap();
        if (hold == hold_t::NOTHING)
        {
            return;
        }

        if ((hold == hold_t::TASKS) || armed)
        {
            tasks_in.to(base == base_t::TASKS ? 1 : 0, tuning::FADE);
        }

        if (armed)
        {
            for (auto& c : cards)
            {
                leave(c, c.s.at().scaled(0.94));
            }
        }

        if ((hold == hold_t::BACK) && (back.kind == back_t::LEAVE))
        {
            reveal.to(base == base_t::APP ? 0 : 1, tuning::MOVE);
        }

        if ((hold == hold_t::KEYBOARD) || ((hold == hold_t::BACK) && (back.kind == back_t::KEYBOARD)))
        {
            keyboard.in.to(keyboard.up ? keyboard.height : 0, tuning::SHEET, 0);
        }

        if ((hold == hold_t::SHEET) && find_sheet(hold_sheet))
        {
            auto s = find_sheet(hold_sheet);
            s->in.to(s->leaving ? 0 : s->height, tuning::SHEET, 0);
        }

        if (auto v = hold == hold_t::CARD ? held_card() : nullptr)
        {
            pops->let_go(v, {}, false);
        }

        if (hold_panel)
        {
            hold_panel->in.to(hold_panel->open ? screen().h : 0, tuning::SHEET, 0);
            hold_panel->rise.to(0, tuning::SHEET, 0);
        }

        if (layer == layer_t::HELD)
        {
            layer = layer_t::LOOSE;
            lift.to(0, tuning::MOVE, 0);
            shift.to(0, tuning::MOVE, 0);
        }

        hold  = hold_t::NOTHING;
        armed = false;
        back.in.to(0, tuning::SHEET, 0);
        hold_panel = nullptr;
        hold_sheet = 0;
    }

    // --------------------------------------------------- fingers in Task view --

    void tap_down(int id, uint32_t ms, point_t p)
    {
        tap = {};
        tap.id   = id;
        tap.from = tap.now = p;
        scroll.hold(scroll.value);
        tap.scroll_from = scroll.value;
        tap.speed.add(ms, p);
        for (auto& c : cards)
        {
            if ((c.use == card_t::PLACED) && c.s.target().moved(0, -scroll.value).grown(6).holds(p.x, p.y))
            {
                tap.card = c.task;
            }
        }

        // Tapped it comes to the front, thrown away it has to hear of it.
        if (auto t = find(tap.card))
        {
            wake(*t);
        }
    }

    double tasks_scrollable() const
    {
        return tasks_layout(shown_in_tasks().size(), screen()).full;
    }

    void tap_move(uint32_t ms, point_t p)
    {
        tap.now = p;
        tap.speed.add(ms, p);
        const double dx = p.x - tap.from.x, dy = p.y - tap.from.y;
        const double full = tasks_scrollable();
        if (!tap.swipe && !tap.scrolls)
        {
            if (std::hypot(dx, dy) <= 8)
            {
                return;
            }

            // Up closes a card. With more apps than fit, up and down scrolls,
            // and sideways closes.
            const bool sideways = std::abs(dx) > std::abs(dy);
            tap.swipe   = tap.card && (sideways || ((dy < 0) && (full <= 0)));
            tap.scrolls = !tap.swipe;
            go(tap.swipe ? "card-hold" : "tasks-scroll");
        }

        if (tap.scrolls)
        {
            double y = tap.scroll_from - dy;
            if (y < 0)
            {
                y = rubber(y, 80);
            } else if (y > full)
            {
                y = full + rubber(y - full, 80);
            }

            scroll.hold(y);
        } else if (auto c = card_of(tap.card))
        {
            const auto at = c->s.target();
            const bool sideways = std::abs(dx) > std::abs(dy);
            c->s.cx.hold(at.cx() + (sideways ? dx : 0));
            c->s.cy.hold(at.cy() + (sideways ? 0 : std::min(0.0, dy)));
            c->s.alpha.hold(1 - 0.6 * ramp(std::hypot(dx, dy), 0, 240));
            // Where it belongs is still where it goes when it is let go.
            c->s.cx.target = at.cx();
            c->s.cy.target = at.cy();
        }

        keep_going();
    }

    void tap_up(uint32_t ms)
    {
        const auto t = tap;
        tap = {};
        const auto v = t.speed.get(ms);
        const double dx = t.now.x - t.from.x, dy = t.now.y - t.from.y;
        if (t.scrolls)
        {
            scroll.to(std::clamp(scroll.value - v.y * 0.3, 0.0, tasks_scrollable()), {1.0, 0.40}, -v.y);
            go("tasks-scroll");
        } else if (t.swipe)
        {
            auto c = card_of(t.card);
            auto k = find(t.card);
            if (!c || !k)
            {
                return;
            }

            const bool sideways = std::abs(dx) > std::abs(dy);
            const double far = sideways ? projected(std::abs(dx), v.x * (dx < 0 ? -1 : 1)) : projected(-dy, -v.y);
            c->s.cx.velocity = sideways ? v.x : 0;
            c->s.cy.velocity = sideways ? 0 : v.y;
            if (far > 90)
            {
                json_t j;
                j["event"]  = "mobile";
                j["what"]   = "closing"; // a paused app has to be woken to hear it
                j["task"]   = k->id;
                j["app_id"] = k->app_id;
                tell(j);
                tick();
                leave(*c, c->s.target().moved(sideways ? std::copysign(screen().w, dx) : 0,
                    sideways ? 0 : -screen().h * 0.6));
                close_task(*k);
            } else
            {
                c->s.to(c->s.target(), tuning::MOVE, 1);
            }

            go("card");
        } else if (auto k = find(t.card))
        {
            if (k->kept && !k->window())
            {
                tell_kept(*k, "kept-open");
                wake_kept(*k);
            }

            open(*k);
        } else
        {
            go_home();
        }
    }

    void tell_kept(const task_t& t, const char *what)
    {
        json_t j;
        j["event"]  = "mobile";
        j["what"]   = what;
        j["task"]   = t.id;
        j["app_id"] = t.app_id;
        tell(j);
    }

    /** An app that is ended to save memory stays as a card: its last picture at
     *  a third of its size (1 MB here), ten of them at most. */
    json_t keep(const json_t& j)
    {
        const auto id = text_from(j, "app_id");
        if (id.empty())
        {
            return wf::ipc::json_error("kite-mobile/keep needs \"app_id\"");
        }

        auto t = asked_task(j);
        if (j.contains("remove") && (j["remove"] == true))
        {
            if (t && t->kept)
            {
                close_task(*t);
                later.run_once();
            }

            return wf::ipc::json_ok();
        }

        if (!t)
        {
            tasks.insert(tasks.begin(), std::make_unique<task_t>());
            t = tasks.front().get();
            t->app_id = id;
            t->title  = id;
        }

        if ((t->id == front) && (base == base_t::APP))
        {
            return wf::ipc::json_error("it is the app in front");
        }

        t->kept  = true;
        t->words = text_from(j, "words");
        t->note.reset();
        if (!text_from(j, "title").empty())
        {
            t->title = text_from(j, "title");
        }

        if (!text_from(j, "image").empty())
        {
            t->icon_file = text_from(j, "image");
            t->badge.reset();
        }

        if (t->picture && t->window())
        {
            t->last   = t->picture->still(scale(), 3);
            t->colour = t->page_colour();
        } else
        {
            t->seen = false;
        }

        int more = 0;
        for (size_t i = tasks.size(); i-- > 0;)
        {
            if (tasks[i]->kept && !tasks[i]->window() && (++more > 10))
            {
                tasks[i]->gone = true;
            }
        }

        later.run_once();
        redraw();
        tell_state();
        return wf::ipc::json_ok();
    }

    /** A kept app is wanted again: a page with its last picture, until the
     *  window the shell starts for it is there. */
    void wake_kept(task_t& t)
    {
        if (!t.window() && (t.started <= 0))
        {
            t.kept    = false;
            t.seen    = false;
            t.started = std::max(1.0, now);
        }
    }

    void close_task(task_t& t)
    {
        if (t.kept && !t.window())
        {
            tell_kept(t, "kept-closed");
        }

        t.asked_to_close = true;
        if (auto v = t.window())
        {
            wake(t);
            v->close();
        } else
        {
            t.gone    = true;
            t.started = 0;
        }

        if (base == base_t::TASKS)
        {
            // The others close the gap at once.
            if (shown_in_tasks().empty())
            {
                go_home();
            } else
            {
                lay_out_tasks(0);
            }
        }
    }

  public:
    /** A touch. True: it is not for the apps. */
    bool touch_down(int id, uint32_t ms, wf::pointf_t layout)
    {
        const auto o = output->get_layout_geometry();
        const point_t p{layout.x - o.x, layout.y - o.y};
        const auto s = screen();
        if (locked() || !s.whole().holds(p.x, p.y))
        {
            return false;
        }

        now = time();
        if (swallowed.count(id) && pinch.at.count(id))
        {
            // It is down already, and nobody but us has heard of that. Wayfire's
            // own test finger (stipc) asks it, and says "down" once more for
            // each step: this is a movement.
            touch_motion(id, ms, layout);
            return true;
        }

        pinch.at[id] = landed[id] = p;
        if ((hold != hold_t::NOTHING) && (now - moved_at < tuning::STUCK_MS))
        {
            swallowed.insert(id); // one finger at a time has something in hand
            return true;
        }

        if (hold != hold_t::NOTHING)
        {
            // The one that has it lies still: a hand on the edge, or a touch
            // screen that has lost it. It does not keep the phone from others.
            finger.reset();
            end_hold(ms, true);
        }

        if (keyboard.up && (p.y >= s.h - keyboard.in.value))
        {
            typed_at = now;
        }

        finger.down(id, ms, p, s.w, s.h, edges());
        if (auto q = question_view(); q && pops->is_sheet(q) && (p.y < pops->top(q)) &&
            !(keyboard.up && (p.y >= s.h - keyboard.in.value)))
        {
            if (!finger.owns(id))
            {
                outside      = id;
                outside_card = true;
                outside_from = p;
            }

            swallowed.insert(id); // it is beside the shell's sheet, and for nobody below it
            return true;
        }

        if ((base == base_t::TASKS) && !open_shade())
        {
            if (chrome.there() && !chrome.parked)
            {
                auto hit = kite::touch::find_node_under(layout);
                if (hit && hit->node && chrome.is(wf::node_to_view(hit->node.get())))
                {
                    return false; // the shell's own buttons
                }
            }

            if (tap.id < 0)
            {
                tap_down(id, ms, p);
            }

            swallowed.insert(id);
            return true;
        }

        auto t = find(front);
        if (t && (base == base_t::APP) && (layer == layer_t::STILL) && !open_shade() && !start.open)
        {
            if (switched && !finger.owns(id))
            {
                switched = false; // it is used: now it is the last one
                commit_order();
            }

            auto sheet = top_sheet(*t);
            if (sheet && (p.y < sheet_top(*sheet)) && !finger.owns(id))
            {
                outside      = id;
                outside_card = false;
                outside_of   = sheet->id;
                outside_from = p;
                swallowed.insert(id);
                return true;
            }

            if (sheet && !reaches(*sheet, layout))
            {
                swallowed.insert(id); // (a gesture from the edge may still come of it)
                return true;
            }

            begin_pinch(*t);
        }

        return false;
    }

    /** With a sheet up a touch is for that sheet, or for what lies over it.
     *  Never for what is under it, which nobody sees: an app could put a
     *  sheet with a hole over a question and have it answered. */
    bool reaches(const sheet_t& sheet, wf::pointf_t layout) const
    {
        auto hit = kite::touch::find_node_under(layout);
        auto v   = hit && hit->node ? wf::node_to_view(hit->node.get()) : nullptr;
        return !v || !wf::toplevel_cast(v) || (sheet_of(v) == &sheet);
    }

    /** The system took the touch back: nothing was let go. */
    void touch_lost(int id)
    {
        now = time();
        if (finger.up(id) && (hold != hold_t::NOTHING))
        {
            end_hold(0, true);
        }

        if (id == tap.id)
        {
            drop_tap();
        }

        if (id == outside)
        {
            outside = -1;
        }
    }

    bool touch_motion(int id, uint32_t ms, wf::pointf_t layout)
    {
        const auto o = output->get_layout_geometry();
        const point_t p{layout.x - o.x, layout.y - o.y};
        if (pinch.at.count(id))
        {
            pinch.at[id] = p;
        }

        const bool ours = swallowed.count(id);
        if (locked())
        {
            let_go();
            return ours;
        }

        if ((id == finger.which()) && ((std::abs(p.x - finger.at().x) > 0.5) || (std::abs(p.y - finger.at().y) > 0.5)))
        {
            moved_at = time();
        }

        if (move_pinch())
        {
            return true;
        }

        switch (finger.motion(id, ms, p))
        {
          case finger_t::CLAIMED:
            if (!take_hold())
            {
                finger.reset(); // nothing there to move: the app's touch after all
                return ours;
            }

            if (!ours)
            {
                kite::touch::cancel_client_touch(id);
            }

            tap     = {};
            outside = -1;
            move_hold();
            return true;

          case finger_t::MOVING:
            move_hold();
            return true;

          default:
            break;
        }

        if (id == tap.id)
        {
            tap_move(ms, p);
        }

        if ((id == outside) && (std::hypot(p.x - outside_from.x, p.y - outside_from.y) > 24))
        {
            outside = -1;
        }

        return ours;
    }

    bool touch_up(int id, uint32_t ms)
    {
        // Wayfire hears of the lift of every finger it has heard of the touch
        // of, whatever became of it in between.
        const bool ours = swallowed.erase(id);
        pinch.at.erase(id);
        landed.erase(id);
        if (pinch.at.size() < 2)
        {
            pinch.apart = 0;
            pinch.on    = false;
        }

        if (locked())
        {
            let_go();
            return ours;
        }

        if (finger.up(id) && (hold != hold_t::NOTHING))
        {
            end_hold(ms);
            return ours;
        }

        if (id == tap.id)
        {
            tap_up(ms);
        }

        if (id == outside)
        {
            outside = -1;
            if (outside_card)
            {
                if (auto m = question(); m && may_dismiss(m, KITE_MOTION_SURFACE_V1_DISMISS_OUTSIDE))
                {
                    m->send_dismissed(KITE_MOTION_SURFACE_V1_REASON_OUTSIDE);
                }

                return ours;
            }

            auto t = find(front);
            auto s = t ? top_sheet(*t) : nullptr;
            if (s && (s->id == outside_of) && may_dismiss(s->motion, KITE_MOTION_SURFACE_V1_DISMISS_OUTSIDE))
            {
                dismiss_sheet(*s, KITE_MOTION_SURFACE_V1_REASON_OUTSIDE);
            }
        }

        return ours;
    }

  private:
    // ---------------------------------- two fingers on a window made smaller --

    void begin_pinch(task_t& t)
    {
        if (!t.shrink || (pinch.at.size() != 2) || pinch.on)
        {
            return;
        }

        const auto a = pinch.at.begin()->second, b = std::next(pinch.at.begin())->second;
        pinch.apart  = std::hypot(a.x - b.x, a.y - b.y);
        pinch.mid    = {(a.x + b.x) / 2, (a.y + b.y) / 2};
        pinch.zoom   = t.zoom;
        pinch.pan_x  = t.pan_x;
        pinch.pan_y  = t.pan_y;
    }

    bool move_pinch()
    {
        auto t = find(front);
        if (!t || !t->shrink || (pinch.at.size() != 2) || (pinch.apart < 10) || (base != base_t::APP) ||
            (layer != layer_t::STILL) || (hold != hold_t::NOTHING))
        {
            return false;
        }

        const auto a = pinch.at.begin()->second, b = std::next(pinch.at.begin())->second;
        const double apart = std::hypot(a.x - b.x, a.y - b.y);
        const point_t mid{(a.x + b.x) / 2, (a.y + b.y) / 2};
        if (!pinch.on)
        {
            if ((std::abs(apart - pinch.apart) < 12) && (std::hypot(mid.x - pinch.mid.x, mid.y - pinch.mid.y) < 12))
            {
                return false;
            }

            pinch.on = true;
            finger.reset();
            for (auto& [id, _] : pinch.at)
            {
                kite::touch::cancel_client_touch(id);
            }
        }

        // The point between the fingers stays between them.
        const auto p = rect_of(t->place);
        const double zoom = std::clamp(pinch.zoom * apart / pinch.apart, least_zoom(*t), 1.5);
        const double k    = zoom / pinch.zoom;
        t->zoom   = zoom;
        t->actual = zoom > least_zoom(*t) + 0.02;
        t->pan_x  = mid.x - p.cx() - (pinch.mid.x - p.cx() - pinch.pan_x) * k;
        t->pan_y  = mid.y - p.cy() - (pinch.mid.y - p.cy() - pinch.pan_y) * k;
        clamp_pan(*t);
        apply_fit(*t, true);
        return true;
    }

    // =========================================================== the pictures ==

    // Keys: pictures have ids of their own (times 16, and which use of it);
    // the plain parts of the frame have small numbers.
    enum : uint64_t
    {
        K_NOTHING = 1,
        K_TINT,
    };

    static uint64_t key(uint64_t id, int use = 0)
    {
        return (id + 16) * 16 + use;
    }

    void use(const std::shared_ptr<live_t>& p)
    {
        if (p)
        {
            p->wake();
            p->update(scale());
            in_use.insert(p->id);
        }
    }

    using where_t = std::function<rect_t(const rect_t&)>;

    /** PIXELS: the picture's own for one logical one; WIDTH: its box's. */
    item_t& put(frame_t& f, uint64_t key, std::function<wf::texture_t()> source, const rect_t& dst, const rect_t& clip,
        double top, double bottom, double alpha, bool opaque, double pixels, double width)
    {
        item_t i;
        i.kind   = item_t::PICTURE;
        i.key    = key;
        i.dst    = dst;
        i.clip   = clip;
        i.top    = top;
        i.bottom = bottom;
        i.alpha  = alpha;
        i.opaque = opaque;
        i.turn   = (dst.w > 0) ? pixels * width / (dst.w * scale()) : 1;
        f.sources[key] = std::move(source);
        f.items.push_back(std::move(i));
        return f.items.back();
    }

    void fill(frame_t& f, uint64_t key, const rect_t& r, uint32_t rgb, double alpha, double top = 0, double bottom = 0)
    {
        if ((alpha <= 0.002) || r.empty())
        {
            return;
        }

        item_t i;
        i.kind = item_t::FILL;
        i.key  = key;
        i.dst  = i.clip = r;
        i.top  = top;
        i.bottom = bottom;
        i.alpha  = alpha;
        ink(i, rgb);
        f.items.push_back(i);
    }

    /** All that is there from the item FIRST on, darker by ALPHA: the same as
     *  black over it, without painting anything twice. */
    static void dim(frame_t& f, size_t first, double alpha)
    {
        for (size_t i = first; i < f.items.size(); i++)
        {
            f.items[i].shade *= 1 - std::clamp(alpha, 0.0, 1.0);
        }
    }

    void shadow(frame_t& f, uint64_t key, const rect_t& r, double radius, double reach, double alpha)
    {
        if (alpha <= 0.002)
        {
            return;
        }

        item_t i;
        i.kind   = item_t::SHADOW;
        i.key    = key;
        i.dst    = i.clip = r;
        i.top    = reach;
        i.bottom = radius;
        i.alpha  = alpha;
        f.items.push_back(i);
    }

    void put_live(frame_t& f, const std::shared_ptr<live_t>& p, const rect_t& clip, double top, double bottom,
        double alpha, const where_t& where, int use = 0)
    {
        if (!p || !p->ready() || p->box.empty() || clip.empty() || (alpha <= 0.002))
        {
            return;
        }

        auto& i = put(f, key(p->id, use), [p] () { return p->texture(); }, where(p->box), clip, top, bottom, alpha,
            p->opaque(), p->pixels(), p->box.w);
        i.version = p->version;
        if (use == 0)
        {
            for (const auto& c : p->changes)
            {
                i.changed.push_back(where(c).grown(1));
            }

            p->changes.clear();
        }
    }

    void put_still(frame_t& f, const std::shared_ptr<still_t>& p, int use, const rect_t& clip, double top,
        double bottom, double alpha, const where_t& where)
    {
        if (p && !p->buffer.empty() && !clip.empty() && (alpha > 0.002))
        {
            put(f, key(p->id, use), [p] () { return wf::texture_t{p->buffer.fb.tex}; }, where(p->box), clip, top,
                bottom, alpha, p->opaque, p->pixels, p->box.w);
        }
    }

    /** One app, all of the screen it has (its sheets and its pages too), in
     *  the card POSE. */
    void put_app(frame_t& f, task_t& t, const card_pose_t& pose, double alpha)
    {
        const auto s = screen();
        const double k = pose.at.w / s.w;
        const auto clip = pose.at;
        const double r  = pose.radius;
        const size_t first = f.items.size();
        auto in = [&] (const rect_t& q) { return into(q, pose.at, s); };
        fill(f, key(t.id, 0), clip, t.page_colour(), alpha, r, r);

        const double shown = !t.seen ? 0 : (t.first.running() ? t.first.eased(now) : 1);
        if (shown < 1)
        {
            put_starting(f, t, pose, alpha);
        }

        if (t.picture && (shown > 0))
        {
            use(t.picture);
            const double e  = t.page.kind >= 0 ? t.page.time.eased(now) : 1;
            const int kind  = t.page.kind;
            const bool main = t.id == front;
            const bool enters = kind == KITE_MOTION_SURFACE_V1_PAGE_PUSH;
            const bool typing = main && keyboard.before && (keyboard.before_of == t.id);
            const where_t still_there = [&] (const rect_t& q) { return in(on_screen(t, q)); };
            double x = 0, y = 0, a = 1;
            if (enters)
            {
                put_still(f, t.page.from, 1, clip, r, r, alpha, still_there);
                x = reduce_motion ? 0 : tuning::PAGE_SHIFT * s.w * (1 - e);
                a = reduce_motion ? e : ramp(e, 0, 0.8);
            }

            // The page and the keyboard as one: the picture drawn for all of
            // the screen goes up by what the field needs, the one drawn for
            // the room above the keyboard comes to its place with it.
            const double went = keyboard.went();
            const double fade = keyboard.fresh ? (keyboard.fade.running() ? keyboard.fade.eased(now) : 1) : 0;
            const where_t before_at = [&] (const rect_t& q)
            {
                return in(on_screen(t, q).moved(0, keyboard.before_short && !keyboard.up ? keyboard.room - went : -went));
            };
            // The title row stays; what is below it moves.
            const double head = typing && t.motion && (pose.at == s.whole()) ? std::min(t.motion->head, s.h / 2) : 0;
            const double was  = head > 0 ? keyboard.head : 0; // it may be lower now: a large title gets small
            auto from = [&] (double top) { return top > 0 ? rect_t{0, top, s.w, s.h - top} : clip; };
            if (typing && !keyboard.before_short)
            {
                put_still(f, keyboard.before, 1, from(std::min(head, was)), r, r, alpha, before_at);
                put_still(f, keyboard.before, 8, {0, 0, s.w, std::min(head, was)}, 0, 0, alpha, still_there);
                put_still(f, keyboard.before, 7, {0, head, s.w, was - head}, 0, 0, alpha * (1 - fade), still_there);
                y = keyboard.room - went;
                a = fade;
            } else if (typing)
            {
                y = -went;
                a = keyboard.fresh ? 1 : 0;
            }

            const where_t moved = [&] (const rect_t& q) { return in(on_screen(t, q).moved(x, y)); };
            if (!t.covered || t.cover_off.running())
            {
                // (lower down as long as it is on its way: its own title row is in this picture too)
                put_live(f, t.picture, from(head > 0 ? head + std::max(0.0, y) : 0), r, r, alpha * shown * a, moved);
                put_live(f, t.picture, {0, 0, s.w, head}, 0, 0, alpha * shown * a, still_there, 9);
            }

            if (typing && keyboard.before_short)
            {
                put_still(f, keyboard.before, 1, from(was > 0 ? was + keyboard.room - went : 0), r, r, alpha * (1 - fade), before_at);
                put_still(f, keyboard.before, 8, {0, 0, s.w, was}, 0, 0, alpha * (1 - fade), still_there);
            }

            if (t.covered)
            {
                // The page Back leads to, from the picture kept of it.
                const double c = t.cover_off.running() ? 1 - t.cover_off.eased(now) : 1;
                if (t.cover)
                {
                    put_still(f, t.cover, 2, clip, r, r, alpha * c, still_there);
                } else
                {
                    fill(f, key(t.id, 1), clip, t.page_colour(), alpha * c, r, r);
                }
            }

            if ((kind >= 0) && !enters && t.page.from)
            {
                const auto at = t.page.posed ? t.page.pose : card_pose_t{s.whole(), 0};
                const double out = reduce_motion || (kind == KITE_MOTION_SURFACE_V1_PAGE_REPLACE) ? 0 :
                    tuning::PAGE_SHIFT * s.w * e * t.page.side;
                const auto page = at.at.moved(out, 0);
                const double round = kind == KITE_MOTION_SURFACE_V1_PAGE_REPLACE ? at.radius :
                    std::max(at.radius, tuning::CARD_RADIUS * ramp(e, 0, 0.15));
                // The screen's edge cuts it by itself, and its corners stay round.
                const auto seen = pose.at == s.whole() ? page : in(page).cut(clip);
                if (t.page.posed)
                {
                    // What lay under it in the hand goes with it, not before it.
                    dim(f, first, t.page.dim * (1 - e));
                    shadow(f, key(t.id, 4), seen, round * k, 16, t.page.lift * (1 - e));
                }

                put_still(f, t.page.from, 3, seen, round * k, round * k, alpha * (1 - e),
                    [&] (const rect_t& q) { return in(into(on_screen(t, q), page, s)); });
            }

            if (main && back.on && (back.kind == back_t::PAGE) && (back.in.value > 0))
            {
                put_back_page(f, t);
            }
        }

        for (auto& d : t.sheets)
        {
            put_sheet(f, t, *d, pose, alpha, first);
        }
    }

    /** The page below, and the one in hand smaller over it. */
    void put_back_page(frame_t& f, task_t& t)
    {
        const auto s = screen();
        const auto p = back_preview(back.in.value, back.left, s);
        const size_t first = f.items.size();
        fill(f, key(t.id, 2), s.whole(), t.page_colour(), 1);
        if (!t.below.empty())
        {
            put_still(f, t.below.back(), 4, s.whole(), 0, 0, 1, [&] (const rect_t& q) { return on_screen(t, q); });
        }

        dim(f, first, 0.12 * (1 - ramp(back.in.value, 0, s.w * tuning::BACK_FULL)));
        shadow(f, key(t.id, 4), p.at, p.radius, 16, 0.18 * ramp(back.in.value, 0, 30));
        fill(f, key(t.id, 5), p.at, t.page_colour(), 1, p.radius, p.radius);
        put_live(f, t.picture, p.at, p.radius, p.radius, 1, [&] (const rect_t& q)
        {
            return into(on_screen(t, q), p.at, s);
        }, 5);
    }

    /** An app without a window yet: a plain page with its icon, at once. */
    void put_starting(frame_t& f, task_t& t, const card_pose_t& pose, double alpha)
    {
        const double grown = ramp(pose.at.w, 60, screen().w);
        const double size  = std::min(mix(0.68 * pose.at.w, 72, grown), 0.8 * std::min(pose.at.w, pose.at.h));
        const rect_t at{pose.at.cx() - size / 2, pose.at.cy() - size / 2, size, size};
        if (t.last)
        {
            const size_t from = f.items.size();
            put_still(f, t.last, 0, pose.at, pose.radius, pose.radius, alpha, [&] (const rect_t& q)
            {
                return into(q, pose.at, screen());
            });
            if (t.kept)
            {
                dim(f, from, 0.55 * std::clamp(tasks_in.value, 0.0, 1.0));
            }
        } else
        {
            put_badge(f, t, at, alpha, 0);
        }

        if (t.kept && !t.words.empty())
        {
            put_note(f, t, pose, alpha);
        }

        if (waiting_ring() && (t.id == front))
        {
            item_t i;
            i.kind = item_t::ARC;
            i.key  = key(t.id, 6);
            i.dst  = i.clip = {pose.at.cx() - 14, at.bottom() + 28, 28, 28};
            i.top  = i.bottom = 14;
            i.alpha = 0.6 * alpha;
            const uint32_t c   = t.page_colour();
            const double light = (0.3 * ((c >> 16) & 255) + 0.59 * ((c >> 8) & 255) + 0.11 * (c & 255)) / 255;
            ink(i, light > 0.5 ? 0x1b1b1b : 0xffffff);
            i.turn = std::fmod(now / 900.0, 1.0);
            f.items.push_back(i);
        }
    }

    /** What the shell has to say about an app that was ended. */
    void put_note(frame_t& f, task_t& t, const card_pose_t& pose, double alpha)
    {
        const double w = tasks_layout(2, screen()).cards[0].w - 24;
        if (!t.note)
        {
            t.note = std::make_shared<drawn_t>();
            const std::string how = (std::string)font + " Medium " + std::to_string(9.75 * chip_scale());
            kite::preview::canvas_t probe(1, 1, scale());
            auto text = kite::preview::text_layout(probe.cr, how, t.words, w);
            pango_layout_set_single_paragraph_mode(text, FALSE);
            pango_layout_set_wrap(text, PANGO_WRAP_WORD_CHAR);
            pango_layout_set_height(text, -6);
            pango_layout_set_ellipsize(text, PANGO_ELLIPSIZE_END);
            pango_layout_set_alignment(text, PANGO_ALIGN_CENTER);
            int tw, th;
            pango_layout_get_pixel_size(text, &tw, &th);
            kite::preview::canvas_t c(w, th + 2, scale());
            pango_cairo_update_layout(c.cr, text);
            kite::preview::set_source(c.cr, wf::color_t{1, 1, 1, 1});
            cairo_move_to(c.cr, 0, 1);
            pango_cairo_show_layout(c.cr, text);
            g_object_unref(text);
            c.upload(t.note->tex);
        }

        auto n = t.note;
        const double h = n->tex.height / scale();
        const rect_t at{pose.at.cx() - w / 2, pose.at.cy() - h / 2, n->tex.width / scale(), h};
        put(f, key(n->id), [n] () { return n->texture(); }, at, at, 0, 0,
            alpha * std::clamp(tasks_in.value, 0.0, 1.0), false, scale(), at.w);
    }

    /** Large text: names as large as it is set, what is in a chip up to 130 %. */
    double name_scale() const
    {
        return std::clamp((double)text_scale, 0.8, 1.6);
    }

    double chip_scale() const
    {
        return std::min(name_scale(), 1.3);
    }

    void put_badge(frame_t& f, task_t& t, const rect_t& at, double alpha, int use)
    {
        if (auto b = badge_of(t); b && (alpha > 0.002))
        {
            put(f, key(b->id, use), [b] () { return b->texture(); }, at, at, 0, 0, alpha, false, 1, b->tex.width);
        }
    }

    void put_sheet(frame_t& f, task_t& t, sheet_t& d, const card_pose_t& pose, double alpha, size_t first)
    {
        if ((d.height <= 0) || (d.in.value <= 0) || !d.picture)
        {
            return;
        }

        // Never a sheet on a sheet: the lower one fades while the upper comes.
        const auto s   = screen();
        const double k = pose.at.w / s.w;
        const auto& upper = *t.sheets.back();
        const double under = (&d != &upper) && (upper.height > 0) ?
            1 - std::clamp(upper.in.value / upper.height, 0.0, 1.0) : 1;
        auto in = [&] (const rect_t& q) { return into(q, pose.at, s); };
        const double part = std::clamp(d.in.value / d.height, 0.0, 1.0);
        dim(f, first, tuning::SHEET_DIM * part * under);
        use(d.picture);
        const double top = sheet_top(d), dy = top - d.picture->box.y;
        if (d.in.value > d.height)
        {
            // Pulled up further than it is high: its colour goes on below it.
            fill(f, key(d.id, 1), in({0, top + d.height - 1, s.w, d.in.value - d.height + 1}), d.motion ?
                d.motion->colour : t.page_colour(), alpha * under);
        }

        put_live(f, d.picture, in({0, top, s.w, s.h - top}).cut(pose.at), d.motion ? 0 : tuning::SHEET_RADIUS * k,
            pose.radius, alpha * under, [&] (const rect_t& q) { return in(q.moved(0, dy)); });
    }

    /** FIRST: the first item of all cards. */
    void put_card(frame_t& f, card_t& c, size_t first)
    {
        auto t = find(c.task);
        if (!t)
        {
            return;
        }

        const auto s = screen();
        rect_t at = c.s.at();
        if (c.use == card_t::PLACED)
        {
            at.y -= scroll.value;
        }

        if (!at.grown(20).meets(s.whole()))
        {
            return;
        }

        // How far it is from the whole screen: smaller, or on its way up from the foot.
        const bool rises  = (at.w > s.w - 0.5) && (at.y > 0);
        const double left = rises ? at.y : s.w - at.w;
        double radius = tuning::CARD_RADIUS * ramp(left, 0, 40);
        double alpha  = std::clamp(c.s.alpha.value, 0.0, 1.0), icon = 0;
        if (c.has_icon)
        {
            const double way = ramp(at.w, c.icon.w, s.w);
            radius = mix(tuning::ICON_RADIUS * c.icon.w, radius, ramp(way, 0, 0.3));
            icon   = 1 - ramp(way, 0.06, 0.34);
            alpha *= c.use == card_t::ARRIVING ? ramp(way, -0.03, 0.05) : ramp(way, 0, 0.10);
        }

        if (rises && (first < f.items.size()))
        {
            dim(f, first, tuning::HOME_DIM * (1 - ramp(at.y, 0, s.h))); // the app below it; Home sees to itself
        }

        if ((base != base_t::TASKS) && (tasks_in.value <= 0))
        {
            shadow(f, key(t->id, 8), at, radius, 24, 0.22 * alpha * ramp(left, 0, 60));
        }

        put_app(f, *t, {at, radius}, alpha);
        if ((icon > 0) && t->seen)
        {
            const double size = 0.68 * std::min(at.w, at.h);
            fill(f, key(t->id, 7), at, t->page_colour(), alpha * icon, radius, radius);
            put_badge(f, *t, {at.cx() - size / 2, at.cy() - size / 2, size, size}, alpha * icon, 1);
        }
    }

    void put_panel(frame_t& f, panel_t& p)
    {
        if (!p.there() || (p.in.value <= 0))
        {
            return;
        }

        const auto s = screen();
        use(p.picture);
        const double in    = std::min(p.in.value, s.h), off = s.h - in;
        const double round = tuning::SHEET_RADIUS * ramp(off, 0, 30);
        if (&p == &start)
        {
            const double rise = p.rise.value;
            const double a    = 1 - ramp(rise, 0, 0.5 * s.h);
            if (p.above)
            {
                dim(f, 0, tuning::HOME_DIM * in / s.h * a);
            }

            if (typing.before && (off <= 0) && (rise <= 0))
            {
                put_typing(f, p);
                return;
            }

            put_live(f, p.picture, rect_t{0, off, s.w, in}.moved(0, -rise), round, 0, a,
                [&] (const rect_t& q) { return q.moved(0, off - rise); });
            return;
        }

        // A shade is uncovered by its lower edge; what is on it comes along a
        // little, so that its first line is there from the start.
        const double along = saver || reduce_motion ? 0 : off * 0.12;
        const rect_t seen{0, 0, s.w, in};
        const double a = ramp(in, 8, 56);           // its first and last lines do not lie over the bar's signs
        dim(f, 0, tuning::SHEET_DIM * in / s.h);
        if ((p.page.kind < 0) || !p.page.from)
        {
            put_live(f, p.picture, seen, 0, round, a, [&] (const rect_t& q) { return q.moved(0, -along); });
            return;
        }

        // A page inside it, as in an app: the new one in from the right, the old one out to it.
        const double e     = p.page.time.eased(now);
        const bool enters  = p.page.kind == KITE_MOTION_SURFACE_V1_PAGE_PUSH;
        const bool stands  = reduce_motion || (p.page.kind == KITE_MOTION_SURFACE_V1_PAGE_REPLACE);
        const double shift = stands ? 0 : tuning::PAGE_SHIFT * s.w * (enters ? 1 - e : e);
        const auto still   = [&] (const rect_t& q) { return q.moved(0, -along); };
        const auto moved   = [&] (const rect_t& q) { return q.moved(shift, -along); };
        if (enters)
        {
            put_still(f, p.page.from, 1, seen, 0, round, 1, still);
            put_live(f, p.picture, seen, 0, round, stands ? e : ramp(e, 0, 0.8), moved);
        } else
        {
            put_live(f, p.picture, seen, 0, round, 1, still);
            put_still(f, p.page.from, 1, seen, 0, round, 1 - e, moved);
        }
    }

    /** Start with the keyboard on its way: see typing_t. */
    void put_typing(frame_t& f, panel_t& p)
    {
        const auto s = screen();
        const where_t still = [] (const rect_t& q) { return q; };
        // The field's line, from 32 above its middle down to the keyboard's place, in the picture that was laid out
        // above the keyboard (low: the one that was laid out without).
        constexpr double OVER = 32;
        if (!typing.fresh)
        {
            // Start has not answered yet: the keyboard pushes the line up as it is, it does not come over it.
            put_still(f, typing.before, 1, s.whole(), 0, 0, 1, still);
            const double line = typing.was - OVER, pushed = s.h - keyboard.in.value - 2 * OVER; // (28 of it are the field's lower half)
            typing.top = line;
            if (typing.up && (typing.was > 0) && (pushed < line))
            {
                typing.top = pushed;
                put_still(f, typing.before, 4, {0, pushed, s.w, 2 * OVER}, 0, 0, 1,
                    [&] (const rect_t& r) { return r.moved(0, pushed - line); });
            }

            return;
        }

        const double low  = std::max(typing.was, typing.is) - OVER, high = std::max(0.0, std::min(typing.was, typing.is) - OVER);
        const double band = std::max(0.0, s.h - keyboard.height - high);
        const double q    = typing.up ? 1 - ramp(keyboard.part(), typing.from, 1) : 1 - ramp(keyboard.part(), 0, std::max(0.01, typing.from));
        double top = high + ((typing.up && (typing.top > 0) ? typing.top : low) - high) * q; // where the line is now
        if (typing.up)
        {
            top = std::max(high, std::min(top, s.h - keyboard.in.value - 2 * OVER)); // the keyboard goes on pushing it
        }

        auto part = [&] (bool above, const rect_t& clip, double alpha, const where_t& where, int use)
        {
            if (above == typing.up)
            {
                put_live(f, p.picture, clip, 0, 0, alpha, where, use);
            } else
            {
                put_still(f, typing.before, use, clip, 0, 0, alpha, where);
            }
        };
        const rect_t foot{0, top + band, s.w, s.h - top - band};
        part(false, {0, 0, s.w, top}, 1, still, 1);
        part(true, foot, 1, still, 2);
        part(false, foot.cut({0, low + band, s.w, s.h - low - band}), ramp(q, 0.5, 1), still, 3);
        part(true, {0, top, s.w, band}, 1, [&] (const rect_t& r) { return r.moved(0, top - high); }, 4);
    }

    void compose(frame_t& f)
    {
        const auto s = screen();
        in_use.clear();
        fill(f, K_NOTHING, s.whole(), rgb_of(nothing_colour), 1);

        auto t = find(front);
        const bool covers = (base == base_t::APP) && t && (layer == layer_t::STILL) &&
            !(back.on && (back.kind == back_t::LEAVE) && (back.in.value > 0));
        if (!covers)
        {
            use(home);
            const double away = saver || reduce_motion ? 0 : std::clamp(1 - reveal.value, 0.0, 1.0);
            const double k    = 1 + (tuning::HOME_NEAR - 1) * away;
            put_live(f, home, s.whole(), 0, 0, 1, [&] (const rect_t& q)
            {
                return rect_t{s.w / 2 + (q.x - s.w / 2) * k, s.h / 2 + (q.y - s.h / 2) * k, q.w * k, q.h * k};
            });
            dim(f, 0, tuning::HOME_DIM * std::clamp(1 - reveal.value, 0.0, 1.0));
        }

        if (!start.above)
        {
            put_panel(f, start);
        }

        const double tv = std::clamp(tasks_in.value, 0.0, 1.0);
        if (tv > 0.002)
        {
            make_blur();
            if (blurred && !saver)
            {
                auto b = blurred;
                put(f, key(blurred_id), [b] () { return wf::texture_t{b->fb.tex}; }, s.whole(), s.whole(), 0, 0, tv,
                    true, 0, 1);
            } else
            {
                fill(f, K_TINT, s.whole(), 0x181c28, 0.88 * tv);
            }
        }

        // The count above the cards: a card on its way passes over it, one that is scrolled under it. The words and Close
        // all at the foot lie over the cards, always.
        const double foot = s.h - tasks_layout_t::BOTTOM;
        auto around = [&] (bool upper)
        {
            if (chrome.there() && (tv > 0.002))
            {
                use(chrome.picture);
                put_live(f, chrome.picture, upper ? rect_t{0, 0, s.w, s.h / 2} : rect_t{0, s.h / 2, s.w, s.h / 2}, 0, 0, tv,
                    [] (const rect_t& q) { return q; }, upper ? 0 : 1);
            }
        };
        const bool scrolled = scroll.value > 0.5;
        if (!scrolled)
        {
            around(true);
        }

        const size_t lowest = f.items.size();
        for (auto& c : cards)
        {
            put_card(f, c, lowest);
            if (tv > 0.002)
            {
                put_label(f, c, tv * (1 - ramp(c.s.at().y - (c.use == card_t::PLACED ? scroll.value : 0), foot - 20, foot + 12)));
            }
        }

        const double under = tv * std::clamp(foot_in.value, 0.0, 1.0);
        if (under > 0.002)
        {
            // Cards below run out softly: under the words and the button hardly more than a glimmer of them.
            // (From the foot down: a row ends there when nothing is scrolled, and is not to be touched.)
            constexpr int STEPS = 12;
            constexpr double SOFT = tasks_layout_t::GAP, MOST = 0.88;
            for (int i = 0; i <= STEPS; i++)
            {
                const rect_t strip = i < STEPS ? rect_t{0, foot + i * SOFT / STEPS, s.w, SOFT / STEPS} :
                    rect_t{0, foot + SOFT, s.w, s.h - foot - SOFT};
                const double alpha = under * MOST * (i < STEPS ? (i + 0.5) / STEPS : 1);
                if (blurred && !saver)
                {
                    auto b = blurred;
                    put(f, key(blurred_id, 1 + i), [b] () { return wf::texture_t{b->fb.tex}; }, s.whole(), strip, 0, 0, alpha, true, 0, 1);
                } else
                {
                    fill(f, key(blurred_id, 1 + i), strip, 0x181c28, alpha);
                }
            }
        }

        if (t && (base == base_t::APP) && (layer != layer_t::CARDS))
        {
            const auto pose = front_pose();
            if (layer != layer_t::STILL)
            {
                for (int n : {-1, 1})
                {
                    auto b = neighbour(n);
                    const auto p = card_beside(pose, n);
                    if (b && !card_of(b->id) && !armed && p.at.meets(s.whole()))
                    {
                        put_app(f, *b, p, 1);
                    }
                }
            }

            shadow(f, key(t->id, 8), pose.at, pose.radius, 24, 0.22 * ramp(s.w - pose.at.w, 0, 40));
            put_app(f, *t, pose, 1);
        }

        if (scrolled)
        {
            around(true);
        }

        around(false);
        if (start.above)
        {
            put_panel(f, start);
        }

        put_panel(f, shade_left);
        put_panel(f, shade_right);
        if (keyboard.picture && (keyboard.in.value > 0))
        {
            const double down = keyboard.height - keyboard.in.value;
            put_live(f, keyboard.picture, s.whole(), 0, 0, 1, [&] (const rect_t& q) { return q.moved(0, down); });
        }

        put_bubble(f);
        if (melt.running() && melted)
        {
            auto m = melted;
            put(f, key(melted_id), [m] () { return wf::texture_t{m->fb.tex}; }, s.whole(), s.whole(), 0, 0,
                1 - melt.eased(now), true, scale(), s.w);
        }

        rest_unused();
    }

    void rest_unused()
    {
        auto check = [&] (const std::shared_ptr<live_t>& p)
        {
            if (p && !in_use.count(p->id))
            {
                p->rest();
            }
        };
        check(home);
        for (auto p : all_panels())
        {
            check(p->picture);
        }

        for (auto& t : tasks)
        {
            check(t->picture);
            for (auto& s : t->sheets)
            {
                check(s->picture);
            }
        }
    }

    /** The wallpaper alone, when the shell has it as a surface of its own in the
     *  background layer; else Home with its icons, which the blur melts. */
    wf::texture_t wallpaper()
    {
        const auto views = wf::collect_views_from_output(output, {wf::scene::layer::BACKGROUND});
        if ((views.size() == 1) && !wf::collect_views_from_output(output, {wf::scene::layer::BOTTOM}).empty())
        {
            auto node = dynamic_cast<wf::scene::zero_copy_texturable_node_t*>(views[0]->get_surface_root_node().get());
            if (auto t = node ? node->to_texture() : std::nullopt)
            {
                return *t;
            }
        }

        return home->texture();
    }

    /** Home's wallpaper for behind Task view: once for each Home there is, not
     *  while anything moves. */
    void make_blur()
    {
        if (saver || !home->ready() || (blurred && ((blurred_of == home->version) || running)))
        {
            return;
        }

        const auto s = screen();
        auto b = std::make_shared<buffer_t>();
        painter.blur(wallpaper(), b->fb, std::ceil(s.w * scale() / tuning::BLUR_DOWN),
            std::ceil(s.h * scale() / tuning::BLUR_DOWN));
        // Its dark tint too: one picture, painted once.
        b->fb.geometry = output->get_relative_geometry();
        b->fb.scale    = b->fb.viewport_width / s.w;
        b->fb.wl_transform = WL_OUTPUT_TRANSFORM_NORMAL;
        b->fb.transform    = glm::mat4(1.0);
        frame_t tint;
        fill(tint, K_TINT, s.whole(), 0x181c28, tuning::TASKS_TINT);
        painter.paint(b->fb, wf::region_t{b->fb.geometry}, tint.items, [&] (const item_t& i) { return tint.texture(i); });
        blurred    = b;
        blurred_id = next_id();
        blurred_of = home->version;
    }

    void put_bubble(frame_t& f)
    {
        if (!back.on || (back.in.value <= 0))
        {
            return;
        }

        const double size = tuning::BUBBLE;
        if (!bubble)
        {
            bubble = std::make_shared<drawn_t>();
            kite::preview::canvas_t c(size, size, scale());
            kite::preview::set_source(c.cr, bubble_colour);
            cairo_arc(c.cr, size / 2, size / 2, size / 2 - 1, 0, 2 * M_PI);
            cairo_fill(c.cr);
            kite::preview::set_source(c.cr, bubble_ink);
            cairo_set_line_width(c.cr, 2.4);
            cairo_set_line_cap(c.cr, CAIRO_LINE_CAP_ROUND);
            cairo_set_line_join(c.cr, CAIRO_LINE_JOIN_ROUND);
            cairo_move_to(c.cr, size / 2 + 3.5, size / 2 - 7);
            cairo_line_to(c.cr, size / 2 - 3.5, size / 2);
            cairo_line_to(c.cr, size / 2 + 3.5, size / 2 + 7);
            cairo_stroke(c.cr);
            c.upload(bubble->tex);
        }

        const auto s     = screen();
        const double q   = ramp(back.in.value, 0, tuning::BACK_COMMIT);
        const double out = (size + 8) * (1 - (1 - q) * (1 - q));
        const double big = size * (0.7 + 0.3 * q);
        const double x   = back.left ? out - size / 2 : s.w - out + size / 2;
        const double y   = std::clamp(back.y, size, s.h - size);
        auto b = bubble;
        const rect_t at{x - big / 2, y - big / 2, big, big};
        shadow(f, key(b->id, 1), at.grown(-1), big / 2, 10, 0.25 * q);
        put(f, key(b->id), [b] () { return b->texture(); }, at, at, 0, 0, mix(0.55, 1.0, q), false, 1, b->tex.width);
    }

    std::shared_ptr<drawn_t> badge_of(task_t& t)
    {
        if (!t.badge)
        {
            const int px = std::round(72 * scale());
            auto icon    = t.icon_file.empty() ? nullptr : kite::preview::app_icon(t.icon_file, px);
            if (!icon)
            {
                const auto name = t.app_id.find('/') == std::string::npos ? t.app_id : "";
                icon = kite::preview::app_icon(name, px);
            }

            t.badge = std::make_shared<drawn_t>(); // also without an icon: it is looked for once
            if (icon)
            {
                kite::preview::canvas_t c(px, px, 1);
                cairo_set_source_surface(c.cr, icon, (px - cairo_image_surface_get_width(icon)) / 2.0,
                    (px - cairo_image_surface_get_height(icon)) / 2.0);
                cairo_paint(c.cr);
                c.upload(t.badge->tex);
            }
        }

        return t.badge->tex.width > 0 ? t.badge : nullptr;
    }

    /** Name and icon above a card, and what the app is up to. */
    void put_label(frame_t& f, const card_t& c, double tv)
    {
        auto t = find(c.task);
        if (!t || ((c.use != card_t::PLACED) && (c.use != card_t::LEAVING)))
        {
            return;
        }

        const auto at  = c.s.at();
        const double w = c.label;
        if (w > 0)
        {
            make_label(*t, w);
        }

        if (!t->label || (t->label->tex.width <= 0))
        {
            return;
        }

        auto l = t->label;
        const double px = 1 / scale();
        double x = at.cx() - w / 2;
        double y = at.y - tasks_layout_t::HEADER - (c.use == card_t::PLACED ? scroll.value : 0);
        if (c.s.resting())
        {
            x = std::round(x / px) * px; // whole pixels: sharp letters
            y = std::round(y / px) * px;
        }

        const rect_t place{x, y, l->tex.width * px, l->tex.height * px};
        put(f, key(l->id), [l] () { return l->texture(); }, place, place, 0, 0,
            tv * std::clamp(c.s.alpha.value, 0.0, 1.0) * ramp(y, 24, 44), false, scale(), place.w);     // not over the bar
    }

    void make_label(task_t& t, double width)
    {
        const std::string is = t.app_id + "\n" + t.title + "\n" + t.chip + "\n" + std::to_string((int)width) + "\n" +
            std::to_string(name_scale());
        if (t.label && (t.label_is == is))
        {
            return;
        }

        t.label_is = is;
        t.label    = std::make_shared<drawn_t>();
        const wf::color_t white{1, 1, 1, 1};
        kite::preview::canvas_t c(width, 28, scale());
        double x = 0, right = width;
        if (!t.chip.empty())
        {
            auto text = kite::preview::text_layout(c.cr, (std::string)font + " Medium " +
                std::to_string(9 * chip_scale()), t.chip, width / 2);
            int w, h;
            pango_layout_get_pixel_size(text, &w, &h);
            right -= w + 14;
            const double high = std::max(20.0, h + 2.0);
            kite::preview::rounded_rect(c.cr, right, 14 - high / 2, w + 14, high, high / 2);
            cairo_set_source_rgba(c.cr, 1, 1, 1, 0.16);
            cairo_fill(c.cr);
            kite::preview::set_source(c.cr, white);
            cairo_move_to(c.cr, right + 7, 14 - h / 2.0);
            pango_cairo_show_layout(c.cr, text);
            g_object_unref(text);
            right -= 7;
        }

        if (kite::preview::draw_icon(c.cr, icon_name(t), 0, 4, 20, scale()))
        {
            x = 28;
        }

        kite::preview::draw_text(c.cr, (std::string)font + " Medium " + std::to_string(9.75 * name_scale()), t.title, x, 14,
            std::max(1.0, right - x), white, PANGO_ELLIPSIZE_END);
        c.upload(t.label->tex);
    }

    // ==================================================== windows come and go ==

    std::shared_ptr<live_t> live_of(wf::scene::node_ptr node, bool listen = true)
    {
        return std::make_shared<live_t>(output, [node] ()
        {
            return std::vector<wf::scene::node_ptr>{node};
        }, listen ? std::function<void()>([this] () { redraw(); }) : nullptr);
    }

    void app_mapped(wayfire_toplevel_view v, motion_surface_t *m)
    {
        now = time();
        const auto name = v->get_app_id();
        task_t *t = nullptr;
        int waiting = 0;
        for (auto& o : tasks)
        {
            if ((o->started > 0) && !o->seen && !o->gone)
            {
                waiting++;
                if (o->app_id == name)
                {
                    t = o.get(); // the one that was started with an icon
                }
            }
        }

        if (!t && (waiting == 1) && !runs_already(v))
        {
            // A window by another name than its icon's: it is the one that is
            // waited for, when no other could be.
            auto f = find(front);
            if (f && (f->started > 0) && !f->seen && !f->gone)
            {
                t = f;
            }
        }

        if (!t)
        {
            tasks.push_back(std::make_unique<task_t>());
            t = tasks.back().get();
            t->app_id = name;
        }

        const bool left = (t->started > 0) && !((t->id == front) && (base == base_t::APP));
        t->view    = v->weak_from_this();
        t->motion  = m;
        t->picture = live_of(v->get_surface_root_node());
        t->started = 0;
        t->seen    = true;
        t->kept    = false;
        if (t->title.empty() || (t->title == t->app_id))
        {
            t->title = v->get_title().empty() ? t->app_id : v->get_title();
        }

        if ((t->id == front) && (base == base_t::APP))
        {
            t->first.start(now, tuning::FIRST_FRAME_MS);
            place(*t);
            focus(*t);
            go("first-frame");
        } else if ((hold == hold_t::NOTHING) && !left && !interrupts(v))
        {
            open(*t);
        } else
        {
            // The person has gone on to something else while it started, or a
            // finger is at work: it stays behind, and is there in Task view.
            place(*t);
            v->set_minimized(true);
            behind = t->id;
            later.run_once();
        }

        send_insets();
        tell_state();
    }

    /** V is another window of an app that has one here. */
    bool runs_already(wayfire_view v) const
    {
        return std::any_of(tasks.begin(), tasks.end(), [&] (const std::unique_ptr<task_t>& t)
        {
            auto w = t->window();
            return w && (w->get_client() == v->get_client()) && !hides_fields(*t);
        });
    }

    /** Somebody is typing, and V is of an app that has nothing to do with it:
     *  coming to the front it would take the next letters, of a password
     *  perhaps. It waits in Task view. What is no app (a call, an alarm: they are
     *  services) comes at any time, and so does what the app in front starts. */
    bool interrupts(wayfire_view v)
    {
        auto t = find(front);
        auto w = t ? t->window() : nullptr;
        if (!w || (base != base_t::APP) || !keyboard.up || !keyboard.for_app || (now - typed_at > tuning::TYPING_MS) ||
            (w->get_client() == v->get_client()))
        {
            return false;
        }

        const pid_t pid = kite::pid_of(v);
        const bool app  = !kite::freeze_file(kite::cgroup_of(pid)).empty() || kite::in_a_sandbox(pid);
        return app && !kite::descends(pid, kite::pid_of(w));
    }

    /** Windows that nobody here has: a dialog whose window has closed, one that
     *  came here from a screen that has gone, a window that was made the
     *  dialog of another one. Without a card or a sheet nobody could leave
     *  or close them. */
    void adopt_strays()
    {
        std::vector<std::shared_ptr<wf::view_interface_t>> list;
        for (auto& v : wf::get_core().get_all_views())
        {
            if (v->is_mapped() && (v->get_output() == output) && wf::toplevel_cast(v))
            {
                list.push_back(v->shared_from_this());
            }
        }

        // Windows first: a dialog needs its own to be there.
        for (bool dialogs : {false, true})
        {
            for (auto& v : list)
            {
                auto top  = v->is_mapped() ? wf::toplevel_cast(wayfire_view{v.get()}) : nullptr;
                auto mine = top ? task_with(top) : nullptr;
                if (!top || (dialogs != !!top->parent) || sheet_of(top) || (mine && !top->parent))
                {
                    continue;
                }

                auto over = top->parent ? task_of(top) : nullptr;
                if (top->parent && !over)
                {
                    continue; // its window is not here yet
                }

                if (mine && (mine != over))
                {
                    if ((mine->id == front) && (base == base_t::APP))
                    {
                        open(*over);
                    }

                    app_goes(*mine);
                }

                auto m = protocol.find(top->get_wlr_surface());
                over ? sheet_mapped(top, m) : app_mapped(top, m);
            }
        }
    }

    void app_goes(task_t& t)
    {
        crowd.run_once();
        now = time();
        if (t.picture)
        {
            t.picture->freeze(scale());
        }

        for (auto& s : t.sheets)
        {
            if (!s->gone)
            {
                sheet_goes(*s);
                look_for_strays(); // or it goes on without its window
            }
        }

        auto v = t.view.lock();
        if (v && t.shrink)
        {
            v->get_transformed_node()->rem_transformer(t.shrink);
        }

        if (t.kept && !((t.id == front) && (base == base_t::APP)))
        {
            // As it was asked to: the window goes, the card stays.
            t.view.reset();
            t.picture.reset();
            t.shrink.reset();
            t.below.clear();
            t.sheets.clear();
            t.announced.reset();
            end_page(t);
            t.motion = nullptr;
            t.seen   = false;
            redraw();
            later.run_once();
            tell_state();
            return;
        }

        t.kept = false;

        t.colour = t.page_colour();
        t.place  = v ? v->get_geometry() : t.place;
        t.view.reset();
        t.motion = nullptr;
        t.gone   = true;
        t.announced.reset();
        end_page(t);
        if (keyboard.before_of == t.id)
        {
            keyboard.before.reset();
        }

        if (tap.card == t.id)
        {
            tap.card = 0;
        }

        if ((base == base_t::APP) && (t.id == front))
        {
            if (hold != hold_t::APP) // else it goes Home when it is let go
            {
                drop_hold();
                go_home();
            }

            return;
        }

        if (base == base_t::TASKS)
        {
            if (auto c = card_of(t.id); c && (c->use != card_t::LEAVING))
            {
                leave(*c, c->s.at().scaled(0.9));
            }

            close_task(t);
            go("card");
        } else if (hold == hold_t::NOTHING)
        {
            drop_card(t.id);
        }

        later.run_once();
        tell_state();
    }

    void sheet_mapped(wayfire_toplevel_view v, motion_surface_t *m)
    {
        auto t = task_of(v);
        if (!t)
        {
            return;
        }

        now = time();
        for (auto& w : menus(true))
        {
            if (w->get_client() != v->get_client())
            {
                close_menu(wayfire_view{w.get()}); // the app's own must not lie over somebody else's question
            }
        }

        auto fresh = std::make_unique<sheet_t>();
        auto p     = fresh.get();
        p->view    = v->weak_from_this();
        p->motion  = m;
        p->picture = live_of(v->get_surface_root_node());
        t->sheets.push_back(std::move(fresh));
        if (t->asked_to_close && (base == base_t::TASKS))
        {
            // It does not close yet, it has a question: that has to be seen.
            t->asked_to_close = false;
            open(*t);
        }

        place_sheet(*p);
        p->in.to(p->height, tuning::SHEET);
        if ((t->id != front) || (base != base_t::APP) || reduce_motion)
        {
            p->in.finish();
        }

        if ((t->id == front) && (base == base_t::APP))
        {
            focus(*t);
            go("sheet-in");
        }

        send_insets();
    }

    void sheet_goes(sheet_t& s)
    {
        now = time();
        if (s.picture)
        {
            s.picture->freeze(scale());
        }

        switch_sheet(s, true); // Wayfire counts how often a node was switched off
        s.motion = nullptr;
        s.view.reset();
        s.gone = true;
        if ((hold == hold_t::SHEET) && (hold_sheet == s.id))
        {
            drop_hold();
        }

        if (!s.leaving)
        {
            s.leaving = true;
            s.in.to(0, tuning::SHEET);
            if (reduce_motion)
            {
                s.in.finish();
            }
        }

        go("sheet-out");
        later.run_once();
        crowd.run_once();
    }

    void keyboard_goes(wayfire_view v)
    {
        now = time();
        if (hold == hold_t::KEYBOARD)
        {
            drop_hold();
        }

        const bool seen = keyboard.up || (keyboard.in.value > 0);
        if (seen)
        {
            keyboard.picture = live_of(v->get_surface_root_node(), false);
            keyboard.picture->freeze(scale());
        }

        on_keyboard_commit.disconnect();
        park_keyboard(false); // Wayfire counts how often a node was switched off
        drop_slide(v.get());
        keyboard.view.reset();
        keyboard.motion = nullptr;
        if (keyboard.up)
        {
            keyboard_moves(false);
        }

        later.run_once();
    }

  public:
    void mapped(wayfire_view v)
    {
        if (v->get_output() != output)
        {
            return;
        }

        auto m = protocol.find(v->get_wlr_surface());
        if (auto top = wf::toplevel_cast(v))
        {
            if (top->parent)
            {
                sheet_mapped(top, m);
            } else
            {
                app_mapped(top, m);
            }

            return;
        }

        if (v->role == wf::VIEW_ROLE_UNMANAGED)
        {
            // Wayfire puts a menu right over the windows, which is under the
            // stage: one of a sheet or of Start would not be seen.
            wf::scene::readd_front(output->node_for_layer(wf::scene::layer::OVERLAY), v->get_root_node());
            if (may_pop_up(v))
            {
                return;
            }

            if (is_x11(v))
            {
                tuck_away(v);
            } else
            {
                wf::scene::set_node_enabled(v->get_root_node(), false);
                refused.push_back(v->weak_from_this());
                refuse.run_once();
            }

            return;
        }

        if (v->role != wf::VIEW_ROLE_DESKTOP_ENVIRONMENT)
        {
            return;
        }

        const auto name = v->get_app_id();
        const auto over = output->node_for_layer(wf::scene::layer::OVERLAY);
        std::istringstream names((std::string)bar_names);
        for (std::string n; names >> n;)
        {
            if (n == name)
            {
                bars.push_back(v->weak_from_this());
                wf::scene::readd_front(over, v->get_root_node());
                if (bars_off)
                {
                    wf::scene::set_node_enabled(v->get_root_node(), false);
                }
            }
        }

        const int role = m ? m->role : -1;
        if ((role == KITE_MOTION_SURFACE_V1_ROLE_KEYBOARD) || (!m && (name == (std::string)keyboard_name)))
        {
            wf::scene::readd_front(over, v->get_root_node());
            keyboard_mapped(v, m);
        } else if (auto p = panel_for(role))
        {
            if (hold_panel == p)
            {
                drop_hold();
            }

            retire(p->view, v, p->parked);
            *p         = {};
            p->view    = v->weak_from_this();
            p->motion  = m;
            p->picture = live_of(v->get_surface_root_node());
            // Under the stage, whatever layer the shell chose.
            wf::scene::readd_front(output->node_for_layer(wf::scene::layer::TOP), v->get_root_node());
            if ((p == &chrome) && (base == base_t::TASKS))
            {
                open_chrome();
                redraw();
            } else
            {
                settle_panel(*p);
            }
        } else if ((role == KITE_MOTION_SURFACE_V1_ROLE_CARD) || (role == KITE_MOTION_SURFACE_V1_ROLE_SHEET))
        {
            wf::scene::readd_front(over, v->get_root_node());
            pops->comes(v, role == KITE_MOTION_SURFACE_V1_ROLE_SHEET);
            for (auto& b : bars)
            {
                if (auto w = role == KITE_MOTION_SURFACE_V1_ROLE_SHEET ? b.lock() : nullptr)
                {
                    wf::scene::readd_front(over, w->get_root_node()); // as over an app's sheet
                }
            }

            if (keyboard.up)
            {
                keyboard_on_top();
            }

            cards_up.erase(std::remove_if(cards_up.begin(), cards_up.end(), [] (const std::weak_ptr<wf::view_interface_t>& c)
            {
                return c.expired();
            }), cards_up.end());
            cards_up.push_back(v->weak_from_this());
            if (question_view() == v)
            {
                close_menus(); // an app's would lie over the question
            }
        } else if (role == KITE_MOTION_SURFACE_V1_ROLE_HOME)
        {
            m->send_visibility(base == base_t::HOME ? KITE_MOTION_SURFACE_V1_VISIBILITY_SHOWN :
                KITE_MOTION_SURFACE_V1_VISIBILITY_PARKED);
        }
    }

    void pre_unmap(wayfire_view v)
    {
        if (v->role == wf::VIEW_ROLE_UNMANAGED)
        {
            strike(escaped, v);
            if (strike(tucked, v))
            {
                wf::scene::set_node_enabled(v->get_root_node(), true); // it may come again
            }

            return;
        }

        if (auto s = sheet_of(v))
        {
            sheet_goes(*s);
            return;
        }

        if (auto top = wf::toplevel_cast(v))
        {
            if (auto t = task_with(top))
            {
                app_goes(*t);
            }

            return;
        }

        if (auto k = keyboard.view.lock(); k && (k.get() == v.get()))
        {
            keyboard_goes(v);
            return;
        }

        // By what was seen as it came, not by what its program says of it now: that may have been taken back already (it
        // was ended, and its objects go in any order), and the surface would go with somebody still on its list.
        if (pops->holds(v))
        {
            const bool asked = question_view() == v;
            cards_up.erase(std::remove_if(cards_up.begin(), cards_up.end(), [&] (const std::weak_ptr<wf::view_interface_t>& c)
            {
                return c.lock().get() == v.get();
            }), cards_up.end());
            pops->goes(v, scale());
            if (asked)
            {
                question_gone.run_once();
            }

            return;
        }

        for (auto p : all_panels())
        {
            if (p->is(v))
            {
                if (hold_panel == p)
                {
                    drop_hold();
                }

                unpark(*p); // Wayfire counts how often a node was switched off
                *p = {};
                go("panel-out");
            }
        }

        bars.erase(std::remove_if(bars.begin(), bars.end(), [&] (const std::weak_ptr<wf::view_interface_t>& b)
        {
            auto w = b.lock();
            const bool it = w && (w.get() == v.get());
            if (it && bars_off)
            {
                wf::scene::set_node_enabled(v->get_root_node(), true);
            }

            return !w || it;
        }), bars.end());
    }

    static bool is_short(task_t& t)
    {
        auto w = t.window();
        return w && !t.shrink && (w->get_geometry().height != t.place.height);
    }

    /** Those that have not become as high as they should are asked once more after a pause, ever longer, five times at most. */
    void ask_laggards(bool sure = false)
    {
        int least = 5;
        for (auto& t : tasks)
        {
            least = is_short(*t) ? std::min(least, t->waited) : least;
        }

        if (laggards.is_connected() || ((least >= 5) && !sure))
        {
            return;
        }

        laggards.set_timeout(least >= 5 ? 1500 : 400 << least, [this] ()
        {
            now = time();
            for (auto& t : tasks)
            {
                if (is_short(*t) && (t->waited < 5))
                {
                    t->waited++;
                    place(*t);
                }
            }

            ask_laggards();
        });
    }

    void geometry_changed(wayfire_toplevel_view v, const wf::geometry_t& old)
    {
        now = time();
        const auto g = v->get_geometry();
        if (auto s = sheet_of(v))
        {
            place_sheet(*s); // Wayfire puts a dialog in the middle of its window after it has mapped
            if ((s->in.target != s->height) && !s->leaving)     // as much of it is up as there is now
            {
                if (hold_sheet != s->id)
                {
                    s->in.to(s->height, tuning::SHEET);
                }

                go("sheet-in");
            }

            send_insets();
            return;
        }

        auto t = task_of(v);
        auto w = t ? t->window() : nullptr;
        if (!w || (w != v))
        {
            return;
        }

        if ((g.width > t->place.width) && (g.width > t->least))
        {
            t->least = g.width; // it would not become as narrow as it was asked to
            place(*t);
        }

        if ((g.height != t->place.height) && !t->shrink && (t->reminded < 3))
        {
            // It drew its old size once more after the time for the new one was
            // up. Wayfire takes that for its wish; it is asked again. (Three
            // times: one that cannot be lower stays as it is.) Lower than its
            // place is the same: an app that was busy as the keyboard went stayed
            // as short as that had made it, with Home to be seen under it.
            t->reminded++;
            place(*t);
        } else if ((g.height != t->place.height) && !t->shrink)
        {
            // Wayfire answers a late draw of the old size with that size: the
            // wish of a program that is slower than a tenth of a second always
            // comes too late, and what it is told last is wrong. It is asked
            // once more when it has come to rest.
            ask_laggards();
        }

        if ((g.width != old.width) && (old.width > 0))
        {
            t->below.assign(t->below.size(), nullptr); // pictures of another width
        }

        redraw();
    }

    void focus_request(wf::view_focus_request_signal *ev)
    {
        auto top = wf::toplevel_cast(ev->view);
        if (!top && keyboard.up)
        {
            raise.run_once();
        }

        if (!top || ev->carried_out || (top->get_output() != output))
        {
            return;
        }

        ev->carried_out = true;
        auto t = task_of(ev->view);
        if (!t || (hold != hold_t::NOTHING) || (t->id == behind) || interrupts(ev->view))
        {
            return;
        }

        if ((t->id == front) && (base == base_t::APP))
        {
            focus(*t);
        } else
        {
            open(*t);
        }
    }

    /** In a moment: a dialog mostly goes with its window. */
    void look_for_strays()
    {
        strays.set_timeout(tuning::STRAY_MS, [this] () { adopt.run_once(); });
    }

    /** Wayfire brought a window to this screen, from one that has gone: it is
     *  one of ours, in the background. */
    void moved_here(wayfire_toplevel_view v)
    {
        look_for_strays(); // its dialogs came too
        if (!v->is_mapped() || v->parent || (v->get_output() != output) || task_of(v))
        {
            return;
        }

        tasks.insert(tasks.begin(), std::make_unique<task_t>());
        auto& t   = *tasks.front();
        t.app_id  = v->get_app_id();
        t.title   = v->get_title().empty() ? t.app_id : v->get_title();
        t.view    = v->weak_from_this();
        t.motion  = protocol.find(v->get_wlr_surface());
        t.picture = live_of(v->get_surface_root_node());
        t.seen    = true;
        place(t);
        later.run_once();
        tell_state();
    }

    void title_changed(wayfire_view v)
    {
        auto t = task_of(v);
        auto w = t ? t->window() : nullptr;
        if (w && (w.get() == wf::toplevel_cast(v).get()) && !v->get_title().empty())
        {
            t->title = v->get_title();
            redraw();
        }
    }

    // ==================================================== what a surface says ==

    void motion_gone(motion_surface_t *s)
    {
        for (auto& t : tasks)
        {
            if (t->motion == s)
            {
                t->motion = nullptr;
                t->announced.reset();
                end_page(*t);
                t->below.clear();
                redraw();
            }

            for (auto& d : t->sheets)
            {
                if (d->motion == s)
                {
                    d->motion = nullptr;
                }
            }
        }

        for (auto p : all_panels())
        {
            if (p->motion == s)
            {
                p->motion = nullptr;
            }
        }

        if (keyboard.motion == s)
        {
            keyboard.motion = nullptr;
        }
    }

    task_t *task_by(motion_surface_t *s) const
    {
        for (auto& t : tasks)
        {
            if (s && (t->motion == s))
            {
                return t.get();
            }
        }

        return nullptr;
    }

    void page_said(motion_surface_t *s)
    {
        now = time();
        auto t = task_by(s);
        if (auto p = panel_of(s); p && (p != &chrome) && (s->page_kind != KITE_MOTION_SURFACE_V1_PAGE_CUT) &&
            p->there() && (p->in.value > 0) && !broken)
        {
            end_page(*p);
            p->announced = p->picture->still(scale());
            return;
        }

        auto v = s->surface ? wf::wl_surface_to_wayfire_view(s->surface->resource) : nullptr;
        if (!t && v && (s->page_kind != KITE_MOTION_SURFACE_V1_PAGE_CUT) && !broken && pops->holds(v))
        {
            pops->changes(v, scale()); // a card has another face: a call that was answered
        }

        if (!t || (s->page_kind == KITE_MOTION_SURFACE_V1_PAGE_CUT))
        {
            s->page_waits = false; // nothing will move: go on at once
            s->send_page_done(s->page_serial);
            return;
        }

        t->announced = as_it_is(*t);
        t->announced_until = now + tuning::PAGE_LIMIT_MS;
        if (!on)
        {
            set_alarm();
        }
    }

    void new_frame(motion_surface_t *s)
    {
        now = time();
        auto t = task_by(s);
        if (s->answer_waits)
        {
            s->answer_waits = false;
            if (t && t->covered)
            {
                t->cover_off.start(now, tuning::BACK_ANSWER_MS);
                go("back-answer");
            }
        }

        if (!s->page_waits)
        {
            return;
        }

        s->page_waits = false;
        if (auto p = panel_of(s); p && p->announced)
        {
            const bool in = s->page_kind == KITE_MOTION_SURFACE_V1_PAGE_PUSH;
            const bool swap = reduce_motion || (s->page_kind == KITE_MOTION_SURFACE_V1_PAGE_REPLACE);
            p->page.kind   = s->page_kind;
            p->page.serial = s->page_serial;
            p->page.answer = true;
            p->page.from   = std::move(p->announced);
            p->page.time.start(now, swap ? tuning::PAGE_SWAP_MS : in ? tuning::PAGE_IN_MS : tuning::PAGE_OUT_MS);
            go(in ? "page-in" : "page-out");
            return;
        }

        if (!t)
        {
            s->send_page_done(s->page_serial);
            return;
        }

        const int kind = s->page_kind;
        auto from = std::move(t->announced);
        t->announced.reset();
        end_page(*t);
        t->covered = false;
        t->cover.reset();
        t->cover_off.stop();
        int ms = 0;
        switch (kind)
        {
          case KITE_MOTION_SURFACE_V1_PAGE_PUSH:
            t->below.push_back(from);
            for (int i = 1; i < s->page_levels; i++)
            {
                t->below.push_back(nullptr);
            }

            if (t->below.size() > (size_t)tuning::MOST_PAGES)
            {
                t->below.erase(t->below.begin(), t->below.end() - tuning::MOST_PAGES);
            }

            ms = tuning::PAGE_IN_MS;
            break;

          case KITE_MOTION_SURFACE_V1_PAGE_POP:
            if (!t->below.empty())
            {
                t->below.pop_back();
            }

            ms = tuning::PAGE_OUT_MS;
            break;

          case KITE_MOTION_SURFACE_V1_PAGE_RESET:
            t->below.clear();
            ms = tuning::PAGE_OUT_MS;
            break;

          case KITE_MOTION_SURFACE_V1_PAGE_REPLACE:
            ms = tuning::PAGE_SWAP_MS;
            break;

          default:
            break;
        }

        const bool seen = (t->id == front) && (base == base_t::APP) && from;
        if (!seen || !ms || broken)
        {
            trim_pages(*t);
            s->send_page_done(s->page_serial);
            return;
        }

        t->page.serial = s->page_serial;
        t->page.answer = true;
        move_page(*t, kind, from, ms);
    }

    void forget_pages(motion_surface_t *s)
    {
        if (auto t = task_by(s))
        {
            t->below.assign(t->below.size(), nullptr);
            redraw();
        }
    }

    /** The surface gives its finger to us: 1:1 from where it landed, less what makes a touch a drag. */
    void follow_finger(motion_surface_t *s)
    {
        if (!s->surface || (hold != hold_t::NOTHING) || locked())
        {
            return;
        }

        auto& core = wf::get_core();
        auto view  = wf::wl_surface_to_wayfire_view(s->surface->resource);
        int id = -1;
        for (auto& [f, _] : pinch.at)
        {
            auto node = core.get_touch_focus(f);
            if (node && view && (wf::node_to_view(node) == view))
            {
                id = f;
                break;
            }
        }

        auto panel   = panel_of(s);
        auto sheet   = view ? sheet_of(view) : nullptr;
        const bool k = keyboard.motion == s;
        const bool card = view && pops->holds(view);
        if ((id < 0) || (!(sheet && !sheet->leaving) && !(k && keyboard.up) && !card &&
            !(panel && panel->open && (panel != &chrome))))
        {
            return;
        }

        const auto o = output->get_layout_geometry();
        const auto l = core.get_touch_position(id);
        now    = moved_at = time();
        ticked = false;
        finger.reset();
        const point_t p{l.x - o.x, l.y - o.y};
        point_t from = p;
        if (auto it = landed.find(id); it != landed.end())
        {
            // The app needed a while to say so, and the finger went on meanwhile: that is part of the pull.
            from.y = it->second.y + std::clamp(p.y - it->second.y, -tuning::PULL_SLOP, tuning::PULL_SLOP);
            from.x = it->second.x + std::clamp(p.x - it->second.x, -tuning::PULL_SLOP, tuning::PULL_SLOP);
        }

        finger.take(id, (uint32_t)(int64_t)now, p, edge_t::TOP, from);
        kite::touch::cancel_client_touch(id);
        if (sheet)
        {
            hold       = hold_t::SHEET;
            hold_sheet = sheet->id;
            hold_in    = sheet->in.value;
            sheet->in.hold(hold_in);
            go("sheet-hold");
        } else if (k)
        {
            hold    = hold_t::KEYBOARD;
            hold_in = keyboard.in.value;
            keyboard.in.hold(hold_in);
            go("keyboard-hold");
        } else if (card)
        {
            hold      = hold_t::CARD;
            hold_card = view->weak_from_this();
            go("card-hold");
        } else
        {
            hold_a_panel(hold_t::PANEL_FOLLOW, *panel, "panel-hold");
        }

        move_hold();
    }

    void show(motion_surface_t *s, bool in)
    {
        now = time();
        if (keyboard.motion == s)
        {
            if (hold != hold_t::KEYBOARD)
            {
                keyboard_moves(in);
            }

            return;
        }

        if (auto p = panel_of(s))
        {
            if (p == &chrome)
            {
                return;
            }

            if (hold_panel == p)
            {
                drop_hold();
            }

            if (in && !locked())
            {
                open_panel(*p);
            } else if (!in)
            {
                close_panel(*p, KITE_MOTION_SURFACE_V1_REASON_CLIENT);
            }

            return;
        }

        for (auto& t : tasks)
        {
            for (auto& d : t->sheets)
            {
                if (!in && (d->motion == s))
                {
                    dismiss_sheet(*d, KITE_MOTION_SURFACE_V1_REASON_CLIENT);
                    return;
                }
            }
        }
    }

    // ========================================================= asked over IPC ==

    /** P is where a PIN or a password may be typed: the lock screen, the keyboard. */
    bool secret(wf::pointf_t p) const
    {
        const auto o = output->get_layout_geometry();
        return locked() || (p.y - o.y >= screen().h - keyboard.in.value);
    }

    /** In one word, for the log of touches. */
    std::string in_front() const
    {
        if (locked())
        {
            return "lock";
        }

        const std::string panel = start.open ? "/start" : (shade_left.open ? "/shade_left" : (shade_right.open ? "/shade_right" : ""));
        return (base == base_t::HOME ? "home" : (base == base_t::APP ? "app" : "tasks")) + panel;
    }

    json_t state() const
    {
        auto t = find(front);
        const bool app = t && (base == base_t::APP);
        json_t j;
        j["event"]  = "mobile";
        j["what"]   = "state";
        j["base"]   = base == base_t::HOME ? "home" : (base == base_t::APP ? "app" : "tasks");
        j["task"]   = app ? t->id : 0;
        j["app_id"] = app ? t->app_id : "";
        j["panel"]  = start.open ? "start" : (shade_left.open ? "shade_left" : (shade_right.open ? "shade_right" : ""));
        j["keyboard"]   = keyboard.up;
        j["keyboard_height"] = keyboard_height();       // what the app in front leaves free for it
        j["keyboard_button"] = app && hides_fields(*t);
        j["fullscreen"] = front_is_fullscreen();
        j["fitted"] = app && t->shrink;
        j["zoom"]   = app && t->shrink ? t->zoom : 1.0;
        j["actual"] = app && t->actual;
        j["tasks"]  = json_t::array();
        for (auto o : shown_in_tasks())
        {
            auto v = o->window();
            json_t one;
            one["task"]     = o->id;
            one["app_id"]   = o->app_id;
            one["title"]    = o->title;
            one["view"]     = v ? v->get_id() : 0;
            one["starting"] = o->started > 0;
            one["kept"]     = o->kept && !v;
            one["high"]     = o->place.height;      // as high as it was asked to be
            j["tasks"].push_back(one);
        }

        return j;
    }

    void tell_state()
    {
        tell(state());
    }

    json_t ask(const std::string& what, const json_t& j)
    {
        now = time();
        if (what == "launch")
        {
            return launch(j);
        } else if (what == "state")
        {
            return state();
        } else if (what == "keep")
        {
            return keep(j);
        } else if (what == "icons")
        {
            icons.clear();
            if (j.is_object() && j.contains("icons") && j["icons"].is_object())
            {
                for (auto it = j["icons"].begin(); it != j["icons"].end(); ++it)
                {
                    if (auto at = rect_from(it.value()))
                    {
                        icons[it.key()] = *at;
                    }
                }
            }
        } else if (what == "chips")
        {
            for (auto& t : tasks)
            {
                t->chip = j.is_object() && j.contains("chips") ? text_from(j["chips"], t->app_id.c_str()) : "";
            }

            redraw();
        } else if (what == "home")
        {
            drop_hold();
            drop_question(KITE_MOTION_SURFACE_V1_REASON_OTHER);
            close_panels(KITE_MOTION_SURFACE_V1_REASON_OTHER);
            if (base != base_t::HOME)
            {
                go_home();
            } else
            {
                go("panel-out");
            }
        } else if (what == "task-view")
        {
            drop_hold();
            if (base == base_t::TASKS)
            {
                back.kind = back_t::TASKS;
                do_back();
            } else
            {
                open_tasks();
            }
        } else if (what == "back")
        {
            if (back_possible() && (hold == hold_t::NOTHING))
            {
                back.on   = false;
                back.left = true;
                back.kind = back_would();
                do_back();
            }
        } else if (what == "zoom")
        {
            auto t = find(front);
            if (!t || !t->shrink)
            {
                return wf::ipc::json_error("this window is not made smaller");
            }

            t->actual = text_from(j, "mode") == "actual";
            place(*t);
            tell_state();
        } else
        {
            auto t = asked_task(j);
            if (!t)
            {
                return wf::ipc::json_error("no such app");
            }

            if (what == "open")
            {
                if (t->kept && !t->window())
                {
                    tell_kept(*t, "kept-open");
                    wake_kept(*t);
                }

                open(*t);
            } else if ((what == "close") || !t->seen)
            {
                close_task(*t);
                if (t->gone && (t->id == front) && (base == base_t::APP))
                {
                    drop_hold();
                    go_home();
                }
            }
        }

        return wf::ipc::json_ok();
    }

    static const std::vector<std::string>& methods()
    {
        static const std::vector<std::string> all{"launch", "launch-cancel", "keep", "state", "icons", "chips", "home",
            "task-view", "back", "open", "close", "zoom"};
        return all;
    }

  private:
    json_t launch(const json_t& j)
    {
        const auto id = text_from(j, "app_id");
        if (id.empty())
        {
            return wf::ipc::json_error("kite-mobile/launch needs \"app_id\"");
        }

        task_t *t = nullptr;
        for (auto& o : tasks)
        {
            if (!o->gone && (o->app_id == id))
            {
                t = o.get();
            }
        }

        if (!t)
        {
            tasks.push_back(std::make_unique<task_t>());
            t = tasks.back().get();
            t->app_id  = id;
            t->title   = id;
            t->started = std::max(1.0, now);
        }

        wake_kept(*t);
        if (j.contains("icon"))
        {
            t->icon = rect_from(j["icon"]).value_or(rect_t{});
        }

        t->colour = colour_from(j, "colour").value_or(t->colour);
        if (!text_from(j, "title").empty())
        {
            t->title = text_from(j, "title");
        }

        if (!text_from(j, "image").empty() && (text_from(j, "image") != t->icon_file))
        {
            t->icon_file = text_from(j, "image");
            t->badge.reset();
        }

        open(*t, t->icon.empty() ? std::optional<rect_t>{} : t->icon);
        auto r = wf::ipc::json_ok();
        r["task"]    = t->id;
        r["running"] = (bool)t->window();
        return r;
    }

    task_t *asked_task(const json_t& j) const
    {
        if (j.is_object() && j.contains("task") && j["task"].is_number_integer())
        {
            auto t = find(j["task"].get<uint64_t>());
            return t && !t->gone ? t : nullptr;
        }

        const auto id = text_from(j, "app_id");
        for (size_t i = tasks.size(); i-- > 0;)
        {
            if (!id.empty() && !tasks[i]->gone && (tasks[i]->app_id == id))
            {
                return tasks[i].get();
            }
        }

        return nullptr;
    }

    // ================================================= what windows ask Wayfire ==

    wf::signal::connection_t<wf::view_tile_request_signal> on_tile = [this] (wf::view_tile_request_signal *ev)
    {
        if (!ev->view->parent)
        {
            ev->carried_out = true; // an app fills the screen, whatever it asks for
            if (auto t = task_of(ev->view))
            {
                place(*t);
            }
        }
    };

    wf::signal::connection_t<wf::view_fullscreen_request_signal> on_fullscreen =
        [this] (wf::view_fullscreen_request_signal *ev)
    {
        auto t = ev->view->parent ? nullptr : task_of(ev->view);
        if (t)
        {
            ev->carried_out = true;
            place(*t);
            send_insets();
            show_backing();
            if (!on)
            {
                show_bars(!front_is_fullscreen());
            }

            tell_state();
        }
    };

    wf::signal::connection_t<wf::view_minimize_request_signal> on_minimize =
        [this] (wf::view_minimize_request_signal *ev)
    {
        auto t = task_of(ev->view);
        if (!t || ev->carried_out)
        {
            return;
        }

        ev->carried_out = true;
        if (hold != hold_t::NOTHING)
        {
            return;
        }

        if (!ev->state)
        {
            open(*t);
        } else if ((t->id == front) && (base == base_t::APP))
        {
            go_home();
        }
    };

    wf::signal::connection_t<wf::output_configuration_changed_signal> on_config =
        [this] (wf::output_configuration_changed_signal*)
    {
        // Another size, turned, another scale: everything to its end, every
        // picture of the old size away, the windows to their new places.
        drop_hold();
        blurred.reset();
        melted.reset();
        melt.stop();
        bubble.reset();
        keyboard.before.reset();
        for (auto& t : tasks)
        {
            t->below.assign(t->below.size(), nullptr);
            t->announced.reset();
            t->cover.reset();
            t->badge.reset();
            t->label.reset();
            place(*t);
            for (auto& s : t->sheets)
            {
                place_sheet(*s);
                s->in.set(s->leaving ? 0 : s->height);
            }
        }

        for (auto p : pulled_panels())
        {
            p->in.set(p->open ? screen().h : 0);
        }

        if (base == base_t::TASKS)
        {
            lay_out_tasks(0);
        } else
        {
            for (auto& c : cards)
            {
                if (c.use != card_t::LEAVING)
                {
                    c.s.to(screen().whole(), tuning::MOVE, 1);
                }
            }
        }

        finish_all();
        send_insets();
        if (on)
        {
            stage->frame = {}; // all of the next one is new
        }

        redraw();
        later.run_once();
    };
};
}
}
