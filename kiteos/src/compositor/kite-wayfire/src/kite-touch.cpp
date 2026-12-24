// kite-touch: a finger leaves no hover behind (owner, 2026-12-07: "make sure
// there is no hover thing when I use the touchscreen"). The rules, and why
// the mouse pointer's focus was the trouble, are in kite-touch-shield.hpp
// (checked by tests/touch-shield.cpp).
//
// How, in Wayfire 0.9:
//
// - Touches: wf::input_event_signal<wlr_touch_down_event> fires before
//   Wayfire handles a finger (touch.cpp: emit_device_event_signal, then
//   handle_touch_down, which finds the surface under the finger with
//   find_node_at) and wf::post_input_event_signal after it. In between the
//   shield stands aside where that finger is (kite-decor has put the cursor
//   there for the move plugin) and goes up after.
// - Plug-in order (kite-shell-config's OWN_ADDONS lists kite-touch right
//   after ipc): signals run in connection order, so these listeners run
//   after kite-decor's (it puts the cursor under the finger first) and
//   before kite-hang's, which looks up what a touch or a click lands on.
//   kite-hang also asks with the shield standing aside
//   (kite-touch-mark.hpp, find_node_under), so the order is a second guard.
//   kite-decor's post-event listener, which puts the cursor back where the
//   mouse left it, is connected while it handles the touch-down, so it runs
//   after this plug-in's: the shield is up before the cursor goes back, and
//   the surface under the resting mouse never gets an enter from a tap.
// - The shield is a scene node with no picture, at the front of the root's
//   DWIDGET layer (global coordinates, above the lock screen and every
//   output's layers), whose find_node_at answers only for the cursor's exact
//   position. Wayfire's pointer (pointer.cpp, update_cursor_position) asks
//   with exactly that position, so the shield becomes the pointer focus: the
//   surface that had it gets wl_pointer.leave (GTK drops :hover, tooltips and
//   the taskbar's preview timers stop; X11 apps get LeaveNotify; kite-decor's
//   and kite-peek's own hover goes). After adding or removing the node the
//   root is updated with INPUT_STATE, which makes the pointer look again.
// - Pointer and pen input (motion, button, axis, the touchpad's swipe, pinch
//   and hold, a pen's tip, axis, button, proximity) takes the shield down in
//   the pre-event signal, so the event, and the enter just before it, reach
//   what is under the cursor as before. These listeners are connected once,
//   in init, so they keep their place before kite-hang's; with the shield
//   down each costs one comparison.
// - While the shield is up a flag on core says so and a signal tells when it
//   changes (kite-touch-mark.hpp): kite-overview shows no hover from the
//   hidden cursor's position then.
// - The cursor picture: Wayfire already hides it while touch is used and
//   shows it at the first pointer or pen event (cursor.cpp,
//   set_touchscreen_mode). kite-decor and kite-touchpad put the hidden cursor
//   back where it was after using it under the finger, so the mouse pointer
//   comes back where the mouse left it.
//
// A drag by touch (owner, 2026-12-07: after dropping a folder on Files'
// sidebar, a tap on a file opened the sidebar row beside it): when an app
// starts a drag from a finger, wlroots' drag takes that finger over (its
// touch grab), and the app never gets the finger's lift. GTK 3 then keeps a
// touch that never ends: a GDK touch grab for the finger's slot, which every
// later finger reuses (wl_touch ids are slots), and since GDK ends the
// oldest grab of a slot first, each tap from then on went to the widget the
// tap before it landed on (the first went to where the drag began, the next
// to that sidebar row, and so on). An app cannot end GDK's grab itself. So
// when a touch drag ends, the app that started it is remembered, and just
// before the next finger comes down it is sent wl_touch.cancel
// (wlr_seat_touch_send_cancel: GDK cancels only touches it still holds, so
// the finger's stale touch goes and nothing else). Then, not at the drop:
// by the next touch the app has long finished the drop and its drag, so the
// cancel can disturb neither.
//
// Touchpad mode (kite-touchpad turns the screen into a touchpad, its virtual
// pointer is the pointer): touches are left alone, nothing is shielded.
//
// Battery: no timer, no polling. Per touch-down and lift a few comparisons
// and, after the down, one scene update (Wayfire looks once at what is under
// the cursor); the first pointer event after touch takes the node out (one
// more look), every other pointer event costs one comparison. A drag adds
// one listener while it lasts, and at most one cancel at the next touch.
// Nothing else on a computer without a touch screen.
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include <wayfire/config/config-manager.hpp>
#include <wayfire/core.hpp>
#include <wayfire/config-backend.hpp>
#include <wayfire/input-device.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/scene-input.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/util.hpp>

#include <libinput.h>
#include <linux/input.h>
#include <wlr/backend/libinput.h>
#include <wlr/types/wlr_output_layout.h>
#include <wlr/types/wlr_touch.h>

#include "kite-touch-map.hpp"
#include "kite-touch-mark.hpp"
#include "kite-touch-shield.hpp"

namespace kite
{
/** Input only: it is what lies under the cursor while the shield is up. */
class shield_node_t : public wf::scene::node_t
{
  public:
    explicit shield_node_t(const touch_shield_t& rules) : node_t(false), rules(rules)
    {}

    std::string stringify() const override
    {
        return "kite-touch shield";
    }

    std::optional<wf::scene::input_node_t> find_node_at(const wf::pointf_t& at) override
    {
        const auto c = wf::get_core().get_cursor_position();
        if (touch::standing_aside() || !rules.hits({at.x, at.y}, {c.x, c.y}))
        {
            return {};
        }

        wf::scene::input_node_t result;
        result.node = this;
        result.local_coords = {0, 0};
        return result;
    }

    // The pointer's enter, motion and leave go to the default no-op
    // interaction; buttons never arrive (the shield comes down first).

    wf::geometry_t get_bounding_box() override
    {
        return {0, 0, 0, 0};
    }

    void gen_render_instances(std::vector<wf::scene::render_instance_uptr>&,
        wf::scene::damage_callback, wf::output_t*) override
    {}

  private:
    const touch_shield_t& rules;
};

class touch_plugin_t : public wf::plugin_interface_t
{
    touch_shield_t rules;
    std::shared_ptr<shield_node_t> node;
    // A touch drag's finger (see "A drag by touch" above): the drag under
    // way, and the app whose finger a finished one took (null: none).
    wf::wl_listener_wrapper on_start_drag, on_drag_destroy, on_owner_gone;
    wlr_drag *drag = nullptr;
    wlr_seat_client *stale_owner = nullptr;

    // Which screen a touch screen or a pen is on: this plug-in alone says so
    // (the rules: kite-touch-map.hpp). Without it wlroots spreads the device
    // over the whole layout, so with a second screen every finger landed
    // somewhere else (2026-12-24), and a turned screen did not turn its touch
    // (owner, 2026-12-09): wlroots turns positions by the transform of the
    // output a device is MAPPED to. Wayfire 0.9 itself maps only by the
    // `[input-device:NAME] output` setting, and only when a device or an
    // output is added (input-manager.cpp, refresh_device_mappings). Here it
    // is worked out anew when the output layout changes (a screen plugged in,
    // off, a copy, turned), a device comes or the config is reloaded, and
    // once after start. Nothing runs between those events.
    wf::wl_idle_call map_later;

    static std::vector<touch::map_screen_t> screens()
    {
        std::vector<touch::map_screen_t> found;
        for (auto& [output, state] : wf::get_core().output_layout->get_current_configuration())
        {
            touch::map_screen_t screen;
            screen.name = output->name;
            screen.lit  = (state.source == wf::OUTPUT_IMAGE_SOURCE_SELF) ||
                (state.source == wf::OUTPUT_IMAGE_SOURCE_DPMS);
            if (state.source == wf::OUTPUT_IMAGE_SOURCE_MIRROR)
            {
                screen.copy_of = state.mirror_from;
            }

            screen.w_mm = output->phys_width;
            screen.h_mm = output->phys_height;
            found.push_back(screen);
        }

        return found;
    }

    /** The first line of a file in /sys; "" when it is not there. */
    static std::string first_line(const std::filesystem::path& path)
    {
        std::ifstream file(path);
        std::string line;
        std::getline(file, line);
        return line;
    }

    /** What the kernel says about the device: is it touched on a screen, how
     *  is it connected, how large is it. */
    static touch::map_device_t describe(wlr_input_device *handle)
    {
        touch::map_device_t device;
        device.pen    = (handle->type == WLR_INPUT_DEVICE_TABLET);
        device.direct = !device.pen;
        if (!wlr_input_device_is_libinput(handle))
        {
            // the test session's (stipc): the built-in screen's when one is named
            device.direct = device.direct && !override_name().empty();
            return device;
        }

        auto *lib = wlr_libinput_get_device_handle(handle);
        double w = 0, h = 0;
        if (libinput_device_get_size(lib, &w, &h) == 0)
        {
            device.w_mm = w;
            device.h_mm = h;
        }

        std::error_code none;
        const auto dir = std::filesystem::canonical(
            std::filesystem::path("/sys/class/input") / libinput_device_get_sysname(lib) / "device", none);
        if (none)
        {
            return device;
        }

        // INPUT_PROP_DIRECT is bit 1 of the last word.
        const auto props = first_line(dir / "properties");
        const auto word  = props.substr(props.find_last_of(' ') + 1);
        device.direct = device.direct || (std::strtoul(word.c_str(), nullptr, 16) & 2);
        const auto bus = std::strtoul(first_line(dir / "id" / "bustype").c_str(), nullptr, 16);
        device.bus = (bus == BUS_USB) || (bus == BUS_BLUETOOTH) ? touch::map_device_t::PLUGGED :
            (bus == 0) || (bus == BUS_VIRTUAL) ? touch::map_device_t::MADE_UP : touch::map_device_t::INSIDE;

        // All the way up: a touch monitor's own hub calls the port of its
        // touch screen "fixed", and is itself on a "removable" one.
        for (auto up = dir; (bus == BUS_USB) && up.has_relative_path(); up = up.parent_path())
        {
            const auto port = first_line(up / "removable");
            if (port == "removable")
            {
                device.port = touch::map_device_t::REMOVABLE;
                break;
            }

            if (port == "fixed")
            {
                device.port = touch::map_device_t::FIXED;
            }
        }

        return device;
    }

    /** A test session names its "built-in" screens (as kiteshell/lid.py). */
    static std::string override_name()
    {
        const char *name = std::getenv("KITE_LID_INTERNAL");
        return name ? name : "";
    }

    void map_direct_inputs()
    {
        auto& core = wf::get_core();
        auto *cursor = core.get_wlr_cursor();
        if (!cursor || !core.config_backend)
        {
            return;
        }

        const auto all = screens();
        for (auto& dev : core.get_input_devices())
        {
            wlr_input_device *handle = dev->get_wlr_handle();
            if (!handle || ((handle->type != WLR_INPUT_DEVICE_TOUCH) &&
                            (handle->type != WLR_INPUT_DEVICE_TABLET)))
            {
                continue;
            }

            auto device  = describe(handle);
            auto section = core.config_backend->get_input_device_section(handle);
            auto option  = section ? section->get_option_or("output") : nullptr;
            device.wanted = option ? option->get_value_str() : "";
            if (device.wanted.empty() && (handle->type == WLR_INPUT_DEVICE_TOUCH))
            {
                auto *touch = wlr_touch_from_input_device(handle);
                device.wanted = (touch && touch->output_name) ? touch->output_name : "";
            }

            const auto name = touch::screen_for(device, all, override_name());
            auto *output    = name.empty() ? nullptr : core.output_layout->find_output(name);
            wlr_cursor_map_input_to_output(cursor, handle, output ? output->handle : nullptr);
        }
    }

    /** A screen goes: let go of it at once. wlroots keeps the pointer to a
     *  device's screen and reads its transform at the next touch, without
     *  noticing that it is gone (wlr_cursor.c, get_mapped_output). */
    wf::signal::connection_t<wf::output_pre_remove_signal> on_screen_goes =
        [this] (wf::output_pre_remove_signal*)
    {
        let_go();
        map_soon();
    };

    void let_go()
    {
        auto& core = wf::get_core();
        for (auto& dev : core.get_input_devices())
        {
            auto *handle = dev->get_wlr_handle();
            if (handle && core.get_wlr_cursor() && ((handle->type == WLR_INPUT_DEVICE_TOUCH) ||
                                                    (handle->type == WLR_INPUT_DEVICE_TABLET)))
            {
                wlr_cursor_map_input_to_output(core.get_wlr_cursor(), handle, nullptr);
            }
        }
    }

    void map_soon()
    {
        map_later.run_once([this] { map_direct_inputs(); });
    }

    wf::signal::connection_t<wf::reload_config_signal> on_reload =
        [this] (wf::reload_config_signal*) { map_soon(); };
    wf::signal::connection_t<wf::input_device_added_signal> on_device_added =
        [this] (wf::input_device_added_signal*) { map_soon(); };
    wf::signal::connection_t<wf::output_layout_configuration_changed_signal> on_layout_changed =
        [this] (wf::output_layout_configuration_changed_signal*) { map_soon(); };

  public:
    void init() override
    {
        node = std::make_shared<shield_node_t>(rules);
        auto& core = wf::get_core();
        core.connect(&on_reload);
        core.connect(&on_device_added);
        core.output_layout->connect(&on_layout_changed);
        core.output_layout->connect(&on_screen_goes);
        map_soon();
        core.connect(&on_down);
        core.connect(&on_down_done);
        core.connect(&on_up);
        core.connect(&on_up_done);
        core.connect(&on_motion);
        core.connect(&on_motion_absolute);
        core.connect(&on_button);
        core.connect(&on_axis);
        core.connect(&on_swipe);
        core.connect(&on_pinch);
        core.connect(&on_hold);
        core.connect(&on_tip);
        core.connect(&on_tool_axis);
        core.connect(&on_tool_button);
        core.connect(&on_proximity);
        on_start_drag.set_callback([=] (void *data) { drag_started(static_cast<wlr_drag*>(data)); });
        on_start_drag.connect(&core.get_current_seat()->events.start_drag);
    }

    void fini() override
    {
        on_reload.disconnect();
        on_device_added.disconnect();
        on_layout_changed.disconnect();
        on_screen_goes.disconnect();
        map_later.disconnect();
        let_go();
        on_down.disconnect();
        on_down_done.disconnect();
        on_up.disconnect();
        on_up_done.disconnect();
        on_motion.disconnect();
        on_motion_absolute.disconnect();
        on_button.disconnect();
        on_axis.disconnect();
        on_swipe.disconnect();
        on_pinch.disconnect();
        on_hold.disconnect();
        on_tip.disconnect();
        on_tool_axis.disconnect();
        on_tool_button.disconnect();
        on_proximity.disconnect();
        on_start_drag.disconnect();
        on_drag_destroy.disconnect();
        forget_owner();
        drag = nullptr;
        rules.reset();
        sync();
    }

    bool is_unloadable() override
    {
        return true;
    }

  private:
    static bool touchpad_mode()
    {
        auto mode = wf::get_core().config.get_option<std::string>("kite-touchpad/mode");
        return mode && (mode->get_value() == "touchpad");
    }

    /** The scene and the flag on core follow the rules; then the pointer
     *  looks again at what is under the cursor. */
    void sync()
    {
        auto& core = wf::get_core();
        const bool up = rules.is_raised();
        const bool was = core.has_data(touch::SHIELD_UP);
        if (up && !node->parent())
        {
            wf::scene::add_front(core.scene()->layers[(int)wf::scene::layer::DWIDGET], node);
        } else if (!up && node->parent())
        {
            wf::scene::remove_child(node);
        }

        if (up && !was)
        {
            core.store_data(std::make_unique<touch::flag_t>(), touch::SHIELD_UP);
        } else if (!up && was)
        {
            core.erase_data(touch::SHIELD_UP);
        }

        wf::scene::update(wf::get_core().scene(), wf::scene::update_flag::INPUT_STATE);
        if (up != was)
        {
            touch::shield_signal ev;
            ev.up = up;
            core.emit(&ev);
        }
    }

    /** Where a finger came down, in the output layout (Wayfire has not
     *  registered the finger yet). */
    static std::optional<touch_shield_t::point_t> touch_point(wlr_touch_down_event *e)
    {
        if (!e->touch)
        {
            return {};
        }

        const auto at = touch::point(e->touch, e->x, e->y);
        return touch_shield_t::point_t{at.x, at.y};
    }

    void drag_started(wlr_drag *d)
    {
        on_drag_destroy.disconnect();
        drag = d;
        if (!d)
        {
            return;
        }

        on_drag_destroy.set_callback([=] (void*) { drag_ended(); });
        on_drag_destroy.connect(&d->events.destroy);
    }

    /** A drag ended: if a finger made it, its app keeps a touch that will
     *  never get its lift. */
    void drag_ended()
    {
        on_drag_destroy.disconnect();
        auto d = drag;
        drag = nullptr;
        if (!d || (d->grab_type != WLR_DRAG_GRAB_KEYBOARD_TOUCH) || !d->seat_client)
        {
            return;
        }

        forget_owner();
        stale_owner = d->seat_client;
        on_owner_gone.set_callback([=] (void*) { forget_owner(); });
        on_owner_gone.connect(&stale_owner->events.destroy);
    }

    void forget_owner()
    {
        on_owner_gone.disconnect();
        stale_owner = nullptr;
    }

    /** Before the next finger comes down: the app a touch drag took a
     *  finger from is told that touch is cancelled. */
    void cancel_stale_touch()
    {
        if (!stale_owner)
        {
            return;
        }

        auto owner = stale_owner;
        forget_owner();
        if (auto seat = wf::get_core().get_current_seat())
        {
            wlr_seat_touch_send_cancel(seat, owner);
        }
    }

    /** A mouse, touchpad or pen event, or kite-touchpad's right click. */
    void pointer_input()
    {
        if (rules.pointer_input())
        {
            sync();
        }
    }

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_down_event>> on_down =
        [this] (wf::input_event_signal<wlr_touch_down_event> *ev)
    {
        cancel_stale_touch(); // first, whoever this finger is for
        if (!ev->event || (ev->mode == wf::input_event_processing_mode_t::IGNORE) || touchpad_mode())
        {
            return;
        }

        if (auto at = touch_point(ev->event))
        {
            rules.finger_down(ev->event->touch_id, *at);
        } else
        {
            rules.finger_down(ev->event->touch_id);
        }
    };

    wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_down_event>> on_down_done =
        [this] (wf::post_input_event_signal<wlr_touch_down_event>*)
    {
        if (rules.down_done())
        {
            sync();
        }
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_up_event>> on_up =
        [this] (wf::input_event_signal<wlr_touch_up_event> *ev)
    {
        if (ev->event)
        {
            rules.finger_up(ev->event->touch_id);
        }
    };

    wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_up_event>> on_up_done =
        [this] (wf::post_input_event_signal<wlr_touch_up_event>*)
    {
        if (rules.up_done())
        {
            sync();
        }
    };

    // Connected once, in init: a comparison per event while the shield is down.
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
    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_tip_event>> on_tip =
        [this] (auto) { pointer_input(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_axis_event>> on_tool_axis =
        [this] (auto) { pointer_input(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_button_event>> on_tool_button =
        [this] (auto) { pointer_input(); };
    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_proximity_event>> on_proximity =
        [this] (auto) { pointer_input(); };
};
}

DECLARE_WAYFIRE_PLUGIN(kite::touch_plugin_t);
