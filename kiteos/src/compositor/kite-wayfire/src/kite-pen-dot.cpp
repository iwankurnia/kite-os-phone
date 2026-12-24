// kite-pen-dot: while a pen is in use the pointer is a small dot, everywhere
// (owner, 2026-12-19: "make pen cursor become dot instead of mouse cursor ...
// I mean everywhere"). The pen's eraser end shows a ring. The first mouse or
// touchpad event brings the normal cursor back; fingers change nothing. The
// rules and the picture are in kite-pen-dot-state.hpp (checked by
// tests/pen-dot.cpp).
//
// How, in Wayfire 0.9:
//
// - Every tablet event goes through cursor.cpp, which first ends touch mode
//   (set_touchscreen_mode(false)), then emits wf::input_event_signal, then
//   hands the event to tablet.cpp (the cursor moves to the pen, the surface
//   under it is found, the pen's proximity takes the pointer's focus away),
//   then emits wf::post_input_event_signal. Pointer events go the same way
//   through pointer.cpp.
// - Pre-event, for a pen: a hiding reference is taken (core.hide_cursor()).
//   From then on Wayfire refuses every cursor picture (cursor.cpp checks
//   hide_ref_counter in both set_cursor()s): an app's wl_pointer.set_cursor,
//   the tablet protocol's set_cursor (tablet.cpp passes it on as a pointer
//   request), core.set_cursor("crosshair") at proximity in, a plug-in's
//   resize arrow. Post-event the dot is put on the cursor with
//   wlr_cursor_set_buffer, sized for the scale of the screen the pen is on;
//   on later pen events that is one comparison in wlroots. Wayfire's own
//   hiding for touch (another reference) takes the dot off; the next pen
//   event puts it back.
// - Pre-event, for a mouse, a touchpad, a tablet puck (or kite-touchpad's
//   virtual pointer): the dot is taken off and the reference given back;
//   Wayfire then shows its default cursor and the app under it sets its own
//   (see the shield).
// - The shield (kite-pen-dot-state.hpp): an input-only node at the front of
//   the root's DWIDGET layer, there after the pen left. It answers
//   find_node_at only for the cursor's exact position, never while a
//   finger's touch-down is dispatched, and not during kite-touch's
//   find_node_under() lookups. It is put up in the proximity-out pre-event,
//   before Wayfire gives the pointer its focus back; it comes down in the
//   pointer pre-event with a look (INPUT_STATE), or after a pen event
//   without one.
// - Plug-in order: kite-shell-config lists kite-pen-dot after kite-touch
//   (and kite-edge) and before kite-hang, so kite-hang's lookup of a click
//   or a touch never meets a shield that is about to come down or stand
//   aside. After kite-touch: a mouse event takes kite-touch's shield down
//   first, then this one, and Wayfire's last look finds the app.
//
// [kite-pen-dot] enabled (default true) turns it off and on at once.
//
// Battery: no timer, no polling, nothing drawn by the compositor: the dot is
// the cursor's own picture (the hardware cursor plane where there is one).
// A pen event costs a few comparisons and a lookup of the screen under the
// pen; a pointer event one comparison. The picture is made once per screen
// scale (a few hundred pixels). Nothing at all without a pen.
#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/scene-input.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/signal-definitions.hpp>

// wlroots' headers are C without extern "C" (wlroots-full.hpp wraps the ones
// it includes; this one it does not).
extern "C"
{
#include <wlr/interfaces/wlr_buffer.h>
}

#include "kite-pen-dot-state.hpp"
#include "kite-touch-mark.hpp"

#ifndef DRM_FORMAT_ARGB8888
#define DRM_FORMAT_ARGB8888 0x34325241 // fourcc 'AR24', as drm_fourcc.h has it
#endif

namespace kite
{
/** A picture in memory that wlroots may read (never write). */
struct dot_buffer_t
{
    wlr_buffer base; // first: the wlr_buffer* is this struct's address
    uint32_t *pixels;
    size_t stride;

    static const wlr_buffer_impl *impl()
    {
        static wlr_buffer_impl i = [] ()
        {
            wlr_buffer_impl v{};
            v.destroy = [] (wlr_buffer *b)
            {
                auto *self = reinterpret_cast<dot_buffer_t*>(b);
                delete[] self->pixels;
                delete self;
            };
            v.begin_data_ptr_access = [] (wlr_buffer *b, uint32_t flags, void **data, uint32_t *format,
                                          size_t *stride) -> bool
            {
                if (flags & WLR_BUFFER_DATA_PTR_ACCESS_WRITE)
                {
                    return false;
                }

                auto *self = reinterpret_cast<dot_buffer_t*>(b);
                *data   = self->pixels;
                *format = DRM_FORMAT_ARGB8888;
                *stride = self->stride;
                return true;
            };
            v.end_data_ptr_access = [] (wlr_buffer*) {};
            return v;
        }();
        return &i;
    }

    static wlr_buffer *make(const std::vector<uint32_t>& px, int size)
    {
        auto *self = new dot_buffer_t;
        self->pixels = new uint32_t[px.size()];
        std::copy(px.begin(), px.end(), self->pixels);
        self->stride = (size_t)size * 4;
        wlr_buffer_init(&self->base, impl(), size, size);
        return &self->base;
    }
};

/** Input only: what lies under the resting cursor after the pen left. */
class pen_shield_node_t : public wf::scene::node_t
{
  public:
    explicit pen_shield_node_t(const pen_dot::state_t& state) : node_t(false), state(state)
    {}

    std::string stringify() const override
    {
        return "kite-pen-dot shield";
    }

    std::optional<wf::scene::input_node_t> find_node_at(const wf::pointf_t& at) override
    {
        const auto c = wf::get_core().get_cursor_position();
        if (!state.shield_answers() || touch::standing_aside() || (at.x != c.x) || (at.y != c.y))
        {
            return {};
        }

        wf::scene::input_node_t result;
        result.node = this;
        result.local_coords = {0, 0};
        return result;
    }

    wf::geometry_t get_bounding_box() override
    {
        return {0, 0, 0, 0};
    }

    void gen_render_instances(std::vector<wf::scene::render_instance_uptr>&,
        wf::scene::damage_callback, wf::output_t*) override
    {}

  private:
    const pen_dot::state_t& state;
};

class pen_dot_plugin_t : public wf::plugin_interface_t
{
    pen_dot::state_t state;
    std::shared_ptr<pen_shield_node_t> node;
    // One picture per tool and screen scale (in thousandths), made when first needed.
    std::map<std::pair<int, int>, std::pair<wlr_buffer*, pen_dot::geometry_t>> pictures;

  public:
    void init() override
    {
        node = std::make_shared<pen_shield_node_t>(state);
        state.set_enabled(enabled_option());
        auto& core = wf::get_core();
        core.connect(&on_reload);
        core.connect(&on_proximity);
        core.connect(&on_proximity_done);
        core.connect(&on_tool_axis);
        core.connect(&on_tool_axis_done);
        core.connect(&on_tip);
        core.connect(&on_tip_done);
        core.connect(&on_tool_button);
        core.connect(&on_tool_button_done);
        core.connect(&on_motion);
        core.connect(&on_motion_absolute);
        core.connect(&on_button);
        core.connect(&on_axis);
        core.connect(&on_swipe);
        core.connect(&on_pinch);
        core.connect(&on_hold);
        core.connect(&on_touch_down);
        core.connect(&on_touch_down_done);
    }

    void fini() override
    {
        on_reload.disconnect();
        on_proximity.disconnect();
        on_proximity_done.disconnect();
        on_tool_axis.disconnect();
        on_tool_axis_done.disconnect();
        on_tip.disconnect();
        on_tip_done.disconnect();
        on_tool_button.disconnect();
        on_tool_button_done.disconnect();
        on_motion.disconnect();
        on_motion_absolute.disconnect();
        on_button.disconnect();
        on_axis.disconnect();
        on_swipe.disconnect();
        on_pinch.disconnect();
        on_hold.disconnect();
        on_touch_down.disconnect();
        on_touch_down_done.disconnect();
        apply(state.reset());
        // The cursor no longer holds any of them (apply took the dot off),
        // so they are freed now, while this library is still loaded.
        for (auto& [_, picture] : pictures)
        {
            wlr_buffer_drop(picture.first);
        }

        pictures.clear();
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    /** [kite-pen-dot] enabled. Looked up, not an option_wrapper_t: see kite-drag-raise.cpp. */
    static bool enabled_option()
    {
        auto o = wf::get_core().config.get_option<bool>("kite-pen-dot/enabled");
        return o ? o->get_value() : true;
    }

    static bool is_pen(wlr_tablet_tool *tool)
    {
        // A puck or a lens on a drawing tablet is a mouse.
        return tool && (tool->type != WLR_TABLET_TOOL_TYPE_MOUSE) && (tool->type != WLR_TABLET_TOOL_TYPE_LENS) &&
               (tool->type != WLR_TABLET_TOOL_TYPE_TOTEM);
    }

    static pen_dot::tool_t kind_of(wlr_tablet_tool *tool)
    {
        return (tool->type == WLR_TABLET_TOOL_TYPE_ERASER) ? pen_dot::tool_t::eraser : pen_dot::tool_t::pen;
    }

    /** The scene follows the state; LOOK: Wayfire looks again under the cursor. */
    void sync_scene(bool look)
    {
        auto& core = wf::get_core();
        const bool want = state.shield_up();
        bool changed = false;
        if (want && !node->parent())
        {
            wf::scene::add_front(core.scene()->layers[(int)wf::scene::layer::DWIDGET], node);
            changed = true;
        } else if (!want && node->parent())
        {
            wf::scene::remove_child(node);
            changed = true;
        }

        if (changed && look)
        {
            wf::scene::update(core.scene(), wf::scene::update_flag::INPUT_STATE);
        }
    }

    /** Everything but showing the dot, which waits for the cursor to move. */
    void apply(const pen_dot::actions_t& a)
    {
        auto& core = wf::get_core();
        if (a.hide)
        {
            core.hide_cursor();
        }

        if (a.clear)
        {
            if (auto *cursor = core.get_wlr_cursor())
            {
                wlr_cursor_set_buffer(cursor, nullptr, 0, 0, 1.0f);
            }
        }

        if (a.unhide)
        {
            core.unhide_cursor();
        }

        if (a.shield && (a.look || state.shield_up()))
        {
            sync_scene(a.look);
        }
    }

    /** The dot, for the tool in use and the screen under the cursor. */
    void show_dot()
    {
        auto& core = wf::get_core();
        auto *cursor = core.get_wlr_cursor();
        if (!cursor)
        {
            return;
        }

        float scale = 1.0f;
        const auto c = core.get_cursor_position();
        if (auto *output = core.output_layout->get_output_at((int)c.x, (int)c.y))
        {
            if (output->handle && (output->handle->scale > 0))
            {
                scale = output->handle->scale;
            }
        }

        const auto key = std::make_pair((int)state.tool(), (int)std::lround(scale * 1000));
        auto it = pictures.find(key);
        if (it == pictures.end())
        {
            const auto g = pen_dot::geometry(pen_dot::diameter(state.tool()), scale);
            auto *buffer = dot_buffer_t::make(pen_dot::paint(g, scale, state.tool()), g.size);
            it = pictures.emplace(key, std::make_pair(buffer, g)).first;
        }

        const auto& g = it->second.second;
        wlr_cursor_set_buffer(cursor, it->second.first, g.hotspot, g.hotspot, scale);
    }

    /** Before Wayfire handles a pen event. */
    void pen_input(wlr_tablet_tool *tool)
    {
        if (!is_pen(tool))
        {
            pointer_input();
            return;
        }

        // The shield, if up, stops answering now; it leaves the scene after
        // the event (pen_done), when Wayfire has taken the pointer's focus
        // away and no look can give anything an enter.
        apply_without_scene(state.pen_event(kind_of(tool)));
    }

    /** After Wayfire handled a pen event: the cursor is where the pen is. */
    void pen_done()
    {
        if (state.dot_shown())
        {
            show_dot();
        }

        sync_scene(false);
    }

    void apply_without_scene(pen_dot::actions_t a)
    {
        a.shield = false;
        apply(a);
    }

    void pointer_input()
    {
        apply(state.pointer_event());
    }

    wf::signal::connection_t<wf::reload_config_signal> on_reload = [this] (wf::reload_config_signal*)
    {
        const bool on = enabled_option();
        if (on != state.is_enabled())
        {
            apply(state.set_enabled(on));
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_proximity_event>> on_proximity =
        [this] (wf::input_event_signal<wlr_tablet_tool_proximity_event> *ev)
    {
        if (!ev->event)
        {
            return;
        }

        if (ev->event->state == WLR_TABLET_TOOL_PROXIMITY_OUT)
        {
            if (is_pen(ev->event->tool))
            {
                // The shield goes up now, before Wayfire gives the pointer its focus back.
                apply(state.pen_out());
            }
        } else
        {
            pen_input(ev->event->tool);
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_axis_event>> on_tool_axis =
        [this] (wf::input_event_signal<wlr_tablet_tool_axis_event> *ev)
    {
        if (ev->event)
        {
            pen_input(ev->event->tool);
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_tip_event>> on_tip =
        [this] (wf::input_event_signal<wlr_tablet_tool_tip_event> *ev)
    {
        if (ev->event)
        {
            pen_input(ev->event->tool);
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_button_event>> on_tool_button =
        [this] (wf::input_event_signal<wlr_tablet_tool_button_event> *ev)
    {
        if (ev->event)
        {
            pen_input(ev->event->tool);
        }
    };

    wf::signal::connection_t<wf::post_input_event_signal<wlr_tablet_tool_proximity_event>> on_proximity_done =
        [this] (auto) { pen_done(); };
    wf::signal::connection_t<wf::post_input_event_signal<wlr_tablet_tool_axis_event>> on_tool_axis_done =
        [this] (auto) { pen_done(); };
    wf::signal::connection_t<wf::post_input_event_signal<wlr_tablet_tool_tip_event>> on_tip_done =
        [this] (auto) { pen_done(); };
    wf::signal::connection_t<wf::post_input_event_signal<wlr_tablet_tool_button_event>> on_tool_button_done =
        [this] (auto) { pen_done(); };

    // A mouse or a touchpad: one comparison per event while no pen is in use.
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_motion_event>> on_motion =
        [this] (auto) { pointer_input(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_motion_absolute_event>> on_motion_absolute =
        [this] (auto) { pointer_input(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_button_event>> on_button =
        [this] (auto) { pointer_input(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_axis_event>> on_axis =
        [this] (auto) { pointer_input(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_swipe_begin_event>> on_swipe =
        [this] (auto) { pointer_input(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_pinch_begin_event>> on_pinch =
        [this] (auto) { pointer_input(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_hold_begin_event>> on_hold =
        [this] (auto) { pointer_input(); };

    // A finger never lands on the shield (kite-decor puts the cursor under it).
    wf::signal::connection_t<wf::input_event_signal<wlr_touch_down_event>> on_touch_down =
        [this] (auto) { state.touch_dispatch(true); };
    wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_down_event>> on_touch_down_done =
        [this] (auto) { state.touch_dispatch(false); };
};
}

DECLARE_WAYFIRE_PLUGIN(kite::pen_dot_plugin_t);
