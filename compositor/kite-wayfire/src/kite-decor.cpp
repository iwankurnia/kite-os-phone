// kite-decor: KiteOS's title bar for windows that do not draw their own
// (foot, some Qt and SDL apps, X11 apps that ask for a frame), in place of
// Wayfire 0.9's `decoration`. It looks like KiteOS's GTK title bars and
// Windows 11:
//
//   a light bar (title_height, 32 px) in the theme's window colour, rounded
//   8 px at the top while the window floats; the title in Inter 10 pt, semi-
//   bold, in the middle (0.5.35; left until then), ellipsised; Windows 11 caption buttons on the right
//   (minimise, maximise/restore, close; 46 px by the bar's height, 1 px
//   glyphs drawn here, a square hover fill, close red with a white glyph); a
//   1 px frame of #000 at 10 %. Drag the bar to move, double click it to
//   maximise; the frame and an invisible margin just outside it resize.
//   No frame on an edge the window is maximised or snapped to (0.5.34): the
//   line is see-through, so the window behind showed through it there.
//
// A floating window also gets a soft shadow, the same as GTK's own windows
// with the Fluent theme (larger while focused, small behind), so every
// window looks the same whoever draws its title bar. None when maximised,
// tiled or full screen.
//
// Dark and mixed mode (0.5.9): the shell's theme engine writes dark colours
// into the options (bar #202020 / #2B2B2B, title #FFFFFF / #9A9A9A, frame
// white at 8 %); a dark bar then gets white hover fills (6 %, pressed 9 %)
// and a stronger shadow. The options apply live: the bars are redrawn once,
// at the next frame.
//
// Not responding (0.5.12): while kite-hang marks a window (its program did
// not answer a ping) the title reads "Title (Not responding)" and the close
// button asks kite-hang for the shell's dialog instead of closing
// (kite-hang-mark.hpp). kite-hang sends a title-changed signal on the view
// when the mark comes or goes, so the bar is drawn again once.
//
// Apps that leave the choice to the desktop (0.5.35): Qt asks for no mode of
// its own (xdg-decoration unset_mode), and Wayfire then answers with
// core/preferred_decoration_mode, "client" in KiteOS, so every Qt app drew
// Qt's own small bar and squeezed it into dialogs of a fixed size. Such a
// window is told "server" and gets this bar (undecided_t). An app that asks
// for a mode keeps it, and GTK apps, which do not use that protocol, go on
// drawing their own.
//
// A pen (2026-12-23): Wayfire gives a pen's tip to apps only, so the bar takes
// it itself (kite-pen.hpp): the same presses as a finger's, and a move or a
// resize that follows the pen. An app that draws its own bar asks for the move
// or the resize, but Wayfire takes such a request only for a press of the mouse
// or a finger; with the pen's tip down on that app it is answered here.
//
// Battery: the bar is drawn into a texture with cairo only when the title,
// the focus, the size, the tiling or the hovered/pressed button change; then
// only the bar is damaged. The shadow is two small textures (focused and
// not), made once for every window and drawn in nine pieces round the frame,
// so a resize costs no new blur. Nothing runs per frame; where the window
// area is repainted anyway, the shadow adds a few textured quads (as a GTK
// window's own shadow does).
#include "kite-phone-back.hpp"
#include "kite-hang-mark.hpp"
#include "kite-pen.hpp"
#include "kite-preview.hpp"
#include "kite-touch-mark.hpp"

#include <wayfire/core.hpp>
#include <wayfire/matcher.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/output.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/cairo-util.hpp>
#include <wayfire/plugins/common/move-drag-interface.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/common/simple-texture.hpp>
#include <wayfire/scene-input.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/toplevel.hpp>
#include <wayfire/txn/transaction-manager.hpp>
#include <wayfire/window-manager.hpp>
#include <wayfire/workarea.hpp>

#include <cairo.h>
#include <wlr/types/wlr_output_layout.h>
#include <wlr/types/wlr_touch.h>
#include <wlr/util/edges.h>
#include <linux/input-event-codes.h>
#include <pango/pangocairo.h>

#include <algorithm>
#include <cmath>
#include <memory>
#include <optional>
#include <string>
#include <unordered_map>
#include <utility>

namespace kite
{
namespace
{
constexpr int BORDER        = 1;   // the visible frame
constexpr int RESIZE_OUTSIDE = 6;  // the invisible resize margin outside it
constexpr int RESIZE_TOP    = 3;   // the top of the bar resizes too
constexpr int CORNER_GRAB   = 14;  // how far a corner grab reaches along an edge
constexpr int BUTTON_WIDTH  = 46;
constexpr int TITLE_MARGIN  = 12;
constexpr double RADIUS     = 8.0;
constexpr uint32_t DOUBLE_CLICK_MS = 400;
constexpr int DRAG_THRESHOLD = 3;

// The shadow: how far it reaches outside the frame, and its nine-piece
// picture. The picture is the shadow of a SHADOW_K px square; each corner
// piece is SHADOW_Q px, which holds the rounded corner and all of the blur
// beside it, so the 1 px middle row and column are the same all along an
// edge and can be stretched.
constexpr int SHADOW_ROOM = 40;
constexpr int SHADOW_BLUR_REACH = 40;
constexpr int SHADOW_Q   = SHADOW_ROOM + (int)RADIUS + SHADOW_BLUR_REACH;
constexpr int SHADOW_K   = 2 * ((int)RADIUS + SHADOW_BLUR_REACH) + 2;
constexpr int SHADOW_IMG = SHADOW_K + 2 * SHADOW_ROOM;

// The frame's width on one edge (WLR_EDGE_*) of a window tiled to TILED_EDGES
// (none, some or all of them): nothing where it meets the screen's edge.
constexpr int border_on(uint32_t tiled_edges, uint32_t edge)
{
    return (tiled_edges & edge) ? 0 : BORDER;
}

struct shadow_layer_t
{
    double dy, blur, alpha;
};

// GTK's Fluent theme, `decoration` and `decoration:backdrop` (its 1 px ring
// is the frame's own line here).
constexpr shadow_layer_t ACTIVE_SHADOW[] = {{1, 3, 0.10}, {16, 18, 0.15}, {11, 23, 0.13}};
constexpr shadow_layer_t INACTIVE_SHADOW[] = {{1, 2, 0.10}, {3, 4, 0.14}, {1, 6, 0.12}};

// A rectangle with its top corners rounded (the frame's shape when it floats).
void top_rounded_rect(cairo_t *cr, double x, double y, double w, double h, double r)
{
    cairo_new_sub_path(cr);
    cairo_arc(cr, x + w - r, y + r, r, -M_PI / 2, 0);
    cairo_line_to(cr, x + w, y + h);
    cairo_line_to(cr, x, y + h);
    cairo_arc(cr, x + r, y + r, r, M_PI, 3 * M_PI / 2);
    cairo_close_path(cr);
}

enum class button_t
{
    NONE,
    MINIMIZE,
    MAXIMIZE,
    CLOSE,
    BACK,     // a KiteOS Phone window's Android Back, at the left (kite-phone-back.hpp)
    FIT,      // a KiteOS Phone window's fit switch, left of full screen (kite-phone-back.hpp)
    KEYS,     // a KiteOS Phone window's mapped keys menu, left of the fit switch
    QUALITY,  // a KiteOS Phone window's picture quality menu, left of the keys button
    FULLSCREEN, // a KiteOS Phone window's full screen, left of minimise (F11 leaves it)
};

enum class part_t
{
    NONE,
    TITLE,
    BUTTON,
    RESIZE,
};

struct hit_t
{
    part_t part      = part_t::NONE;
    button_t button  = button_t::NONE;
    uint32_t edges   = 0;
};

void set_source(cairo_t *cr, const wf::color_t& c, double alpha_scale = 1.0)
{
    cairo_set_source_rgba(cr, c.r, c.g, c.b, c.a * alpha_scale);
}

const char *resize_cursor(uint32_t edges)
{
    const bool t = edges & WLR_EDGE_TOP, b = edges & WLR_EDGE_BOTTOM;
    const bool l = edges & WLR_EDGE_LEFT, r = edges & WLR_EDGE_RIGHT;
    if (t && l)
    {
        return "nw-resize";
    }

    if (t && r)
    {
        return "ne-resize";
    }

    if (b && l)
    {
        return "sw-resize";
    }

    if (b && r)
    {
        return "se-resize";
    }

    if (t)
    {
        return "n-resize";
    }

    if (b)
    {
        return "s-resize";
    }

    if (l)
    {
        return "w-resize";
    }

    if (r)
    {
        return "e-resize";
    }

    return "default";
}
}

// The options, shared by every frame (read when a bar is drawn).
struct theme_t
{
    kite::pen::near_t tools_near; // pens and pucks within reach of the tablets

    wf::option_wrapper_t<std::string> font{"kite-decor/font"};
    wf::option_wrapper_t<int> title_height{"kite-decor/title_height"};
    wf::option_wrapper_t<wf::color_t> active_color{"kite-decor/active_color"};
    wf::option_wrapper_t<wf::color_t> inactive_color{"kite-decor/inactive_color"};
    wf::option_wrapper_t<wf::color_t> text_color{"kite-decor/text_color"};
    wf::option_wrapper_t<wf::color_t> inactive_text_color{"kite-decor/inactive_text_color"};
    wf::option_wrapper_t<wf::color_t> border_color{"kite-decor/border_color"};

    int bar_height() const
    {
        return std::clamp((int)title_height, 24, 64);
    }

    // The two shadow pictures (0: behind, 1: focused), made once per output
    // scale and shared by every window.
    wf::simple_texture_t shadow[2];
    float shadow_scale = 0;
    bool shadow_dark   = false;

    // Dark title bars (the shell's dark or mixed mode wrote dark colours):
    // white hover fills and a stronger shadow.
    bool dark() const
    {
        return kite::preview::is_dark(active_color);
    }

    void ensure_shadows(float scale)
    {
        const bool want_dark = dark();
        if ((shadow_scale == scale) && (shadow_dark == want_dark) && (shadow[0].tex != (GLuint)-1))
        {
            return;
        }

        const double k = kite::preview::shadow_strength(want_dark);
        for (int active = 0; active < 2; active++)
        {
            kite::preview::canvas_t cv(SHADOW_IMG, SHADOW_IMG, scale);
            for (const auto& l : (active ? ACTIVE_SHADOW : INACTIVE_SHADOW))
            {
                kite::preview::box_shadow(cv.cr, SHADOW_ROOM, SHADOW_ROOM, SHADOW_K, SHADOW_K, RADIUS,
                    l.dy, l.blur, std::min(1.0, l.alpha * k), scale);
            }

            // Nothing under the window itself (a see-through window must
            // not show its own shadow through it).
            cairo_set_operator(cv.cr, CAIRO_OPERATOR_CLEAR);
            top_rounded_rect(cv.cr, SHADOW_ROOM, SHADOW_ROOM, SHADOW_K, SHADOW_K, RADIUS);
            cairo_fill(cv.cr);
            cv.upload(shadow[active]);
        }

        shadow_scale = scale;
        shadow_dark  = want_dark;
    }
};

// The frame around one view: a scene node behind the view's surfaces, in the
// surfaces' coordinates (the client area starts at 0, 0).
class frame_node_t : public wf::scene::node_t, public wf::pointer_interaction_t,
    public wf::touch_interaction_t
{
  public:
    frame_node_t(wayfire_toplevel_view view, std::shared_ptr<theme_t> theme) :
        node_t(false), theme(std::move(theme))
    {
        this->view = view->weak_from_this();
        with_minimize = (view->parent == nullptr);
        with_back = kite::is_phone_view(view);
        with_fit  = with_back && !kite::is_phone_screen(view->get_app_id());
        with_keys = with_fit;
        with_quality = with_fit;
        phone_size = with_back && kite::kept_phone_size(view->get_app_id());
        view->connect(&on_title);
        view->connect(&on_app_id);
        view->connect(&on_activated);
        view->connect(&on_tiled);
        update_size_state();
    }

    ~frame_node_t() override
    {
        texture.release();
    }

    frame_node_t(const frame_node_t&) = delete;
    frame_node_t& operator =(const frame_node_t&) = delete;

    // The frame's size (the view's geometry, which includes the frame).
    void resize(wf::dimensions_t dims)
    {
        damage_all();
        size = dims;
        update_size_state();
        mark_dirty();
        damage_all();
    }

    // Full screen: no frame at all. Maximised or snapped: none on those edges
    // (the state the window is shown in, as its margins; not the pending one).
    void update_size_state()
    {
        auto v = view.lock();
        hidden = !v || v->toplevel()->current().fullscreen;
        tiled  = v ? v->toplevel()->current().tiled_edges : 0;
    }

    int top() const
    {
        return hidden ? 0 : theme->bar_height();
    }

    int left() const
    {
        return hidden ? 0 : border_on(tiled, WLR_EDGE_LEFT);
    }

    int right() const
    {
        return hidden ? 0 : border_on(tiled, WLR_EDGE_RIGHT);
    }

    int bottom() const
    {
        return hidden ? 0 : border_on(tiled, WLR_EDGE_BOTTOM);
    }

    wf::point_t offset() const
    {
        return {-left(), -top()};
    }

    wf::geometry_t get_bounding_box() override
    {
        if (hidden)
        {
            return {0, 0, 0, 0};
        }

        auto box = wf::construct_box(offset(), size);
        return shadowed() ? grown(box) : box;
    }

    // The frame's box with room for the shadow round it.
    static wf::geometry_t grown(wf::geometry_t box)
    {
        return {box.x - SHADOW_ROOM, box.y - SHADOW_ROOM, box.width + 2 * SHADOW_ROOM,
            box.height + 2 * SHADOW_ROOM};
    }

    // A floating window with its frame shows the shadow.
    bool shadowed() const
    {
        return !hidden && !is_tiled() && (size.width > 0) && (size.height > 0);
    }

    std::string stringify() const override
    {
        return "kite-decor frame";
    }

    // Input: the bar, the frame and the invisible margin outside it (the
    // client's own surfaces are in front and take the inside).
    std::optional<wf::scene::input_node_t> find_node_at(const wf::pointf_t& at) override
    {
        auto v = view.lock();
        if (!v || hidden || !v->is_mapped())
        {
            return {};
        }

        const wf::pointf_t local = at - wf::pointf_t{offset()};
        if (hit_test(local).part == part_t::NONE)
        {
            return {};
        }

        return wf::scene::input_node_t{.node = this, .local_coords = local};
    }

    wf::pointer_interaction_t& pointer_interaction() override
    {
        return *this;
    }

    wf::touch_interaction_t& touch_interaction() override
    {
        return *this;
    }

    void gen_render_instances(std::vector<wf::scene::render_instance_uptr>& instances,
        wf::scene::damage_callback push_damage, wf::output_t* = nullptr) override
    {
        instances.push_back(std::make_unique<instance_t>(this, push_damage));
    }

    // Pointer input (coordinates relative to the frame's top-left corner).
    // Nothing of the mouse's counts while a finger is on the frame: with the
    // mouse resting here, kite-touch takes the pointer away as soon as the
    // finger has landed (no hover from a finger), and that leave undid the
    // finger's press, so its first pull or tap did nothing.
    void handle_pointer_enter(wf::pointf_t at) override
    {
        if (fingered())
        {
            return;
        }

        pointer = at - wf::pointf_t{offset()};
        update_hover();
    }

    void handle_pointer_leave() override
    {
        if (!fingered())
        {
            forget_pointer();
        }
    }

    void handle_pointer_motion(wf::pointf_t at, uint32_t) override
    {
        if (!fingered())
        {
            point_at(at);
        }
    }

    // Whether a finger is on the frame. Its lift says so (handle_touch_up, which
    // also comes when the touch is cancelled or something takes it over); should
    // that ever stay out, a finger that has left the screen does not count.
    bool fingered()
    {
        if ((finger >= 0) && std::isnan(wf::get_core().get_touch_position(finger).x))
        {
            finger = -1;
            on_finger_moved.disconnect();
            forget_pointer();
        }

        return finger >= 0;
    }

    // Another plug-in has taken the finger over: a swipe in from the screen's
    // edge (kite-edge), which can begin on a maximised window's close button.
    // Its movements then go past Wayfire and this frame, so it seemed to lift
    // where it had landed, and the window closed. Seen by Wayfire's place for
    // the finger staying behind; listens only while one is on the frame.
    wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_motion_event>> on_finger_moved =
        [this] (wf::post_input_event_signal<wlr_touch_motion_event> *ev)
    {
        if (!ev->event || !ev->event->touch || (ev->event->touch_id != finger))
        {
            return;
        }

        double x = 0, y = 0;
        wlr_cursor_absolute_to_layout_coords(wf::get_core().get_wlr_cursor(), &ev->event->touch->base,
            ev->event->x, ev->event->y, &x, &y);
        const auto known = wf::get_core().get_touch_position(finger);
        if ((std::abs(x - known.x) > 1.0) || (std::abs(y - known.y) > 1.0))
        {
            give_up_press();
        }
    };

    // The mouse, or the finger that is on the frame, has gone.
    void forget_pointer()
    {
        pointer.reset();
        pressed = button_t::NONE;
        dragging_from.reset();
        update_hover();
    }

    void point_at(wf::pointf_t at)
    {
        pointer = at - wf::pointf_t{offset()};
        if (pulled())
        {
            dragging_from.reset();
            if (auto v = view.lock())
            {
                wf::get_core().default_wm->move_request(v);
            }

            return;
        }

        update_hover();
    }

    void handle_pointer_button(const wlr_pointer_button_event& ev) override
    {
        if ((ev.button != BTN_LEFT) || fingered())
        {
            return; // Wayfire has no window menu
        }

        const bool down = ev.state == WL_POINTER_BUTTON_STATE_PRESSED;
        if (!down && covered())
        {
            give_up_press();
            return;
        }

        press(down, ev.time_msec);
    }

    void handle_touch_down(uint32_t time_ms, int id, wf::pointf_t at) override
    {
        if (fingered())
        {
            return; // the first finger has the frame
        }

        finger = id;
        wf::get_core().connect(&on_finger_moved);
        pointer = at - wf::pointf_t{offset()};
        update_hover();
        if (theme->tools_near.any() && (hit_test(*pointer).part == part_t::RESIZE))
        {
            // With a pen near Debian's Wayfire never ended the resize: after
            // the finger's lift the window went on following the pen, down to a
            // few pixels, and one that closed took the session with it
            // (patches/wayfire 04 and 06 mend it in kite-wayfire).
            return;
        }

        press(true, time_ms);
    }

    void handle_touch_motion(uint32_t, int id, wf::pointf_t at) override
    {
        if (id == finger)
        {
            point_at(at);
        }
    }

    // (Also when something takes the finger away, the move plug-in for one.)
    void handle_touch_up(uint32_t time_ms, int id, wf::pointf_t) override
    {
        if (id != finger)
        {
            return;
        }

        on_finger_moved.disconnect();
        press(false, time_ms);
        forget_pointer();
        finger = -1;
    }

    // The pen (kite_decor_t's `pen`), at AT in the surfaces' coordinates. What
    // starts a move or a resize is told instead of asked of Wayfire here: with a
    // pen those need a hand (kite::pen::drag_t).

    /** The tip landed: the edges to resize by, 0 for anything else. */
    uint32_t pen_down(uint32_t time_ms, wf::pointf_t at)
    {
        pointer = at - wf::pointf_t{offset()};
        const hit_t hit = hit_test(*pointer);
        if (hit.part == part_t::RESIZE)
        {
            forget_pointer();
            return hit.edges;
        }

        update_hover();
        press(true, time_ms);
        return 0;
    }

    /** Whether the bar is pulled now: the window is to move. */
    bool pen_motion(wf::pointf_t at)
    {
        pointer = at - wf::pointf_t{offset()};
        if (pulled())
        {
            forget_pointer();
            return true;
        }

        update_hover();
        return false;
    }

    /** The tip lifted; LOST: gone without a lift, so no button is pressed. */
    void pen_up(uint32_t time_ms, bool lost)
    {
        if (lost || covered())
        {
            give_up_press();
        } else
        {
            press(false, time_ms);
        }

        forget_pointer();
    }

    wayfire_toplevel_view get_view() const
    {
        auto v = view.lock();
        return v ? wayfire_toplevel_view{v.get()} : nullptr;
    }

    void mark_dirty()
    {
        dirty = true;
    }

    void damage_bar()
    {
        // The bar itself: the bounding box starts at the shadow's outer edge
        // on a floating window, so its top strip would miss most of the bar
        // (a hover fill then stayed half drawn).
        if (hidden)
        {
            return;
        }

        const wf::point_t o = offset();
        wf::scene::damage_node(shared_from_this(), wf::geometry_t{o.x, o.y, size.width, top()});
    }

    void damage_all()
    {
        // With the shadow's room even when there is none now: it may just
        // have gone (maximised, full screen).
        wf::scene::damage_node(shared_from_this(), grown(wf::construct_box(offset(), size)));
    }

  private:
    std::weak_ptr<wf::toplevel_view_interface_t> view;
    std::shared_ptr<theme_t> theme;
    wf::dimensions_t size{0, 0};
    bool hidden = false;
    uint32_t tiled = 0;         // the edges it is maximised or snapped to (update_size_state)
    bool with_minimize = true;
    bool with_back = false;     // a KiteOS Phone window: Back at the bar's left, the fit switch
    bool phone_size = false;    // ... and the app kept at the phone's size (else it follows the window)
    bool with_fit = false;      // ... and the fit switch (not on the phone's own screen, mirrored)
    bool with_keys = false;     // ... and the mapped keys button (apps, as the fit switch)
    bool with_quality = false;  // ... and the picture quality button (apps, as the fit switch)

    int finger = -1; // the one on the frame: POINTER is its place then, not the mouse's
    std::optional<wf::pointf_t> pointer;
    button_t hovered = button_t::NONE;
    button_t pressed = button_t::NONE;
    std::optional<wf::pointf_t> dragging_from;
    uint32_t last_title_press = 0;
    bool have_last_press = false;

    // The bar as drawn last, and whether it must be drawn again.
    wf::simple_texture_t texture;
    bool dirty = true;
    float drawn_scale = 0;

    // Whether something else lies under the cursor now: the lock screen or Task
    // view came over a pressed button, which must not act any more.
    bool covered() const
    {
        return kite::pen::node_under().get() != this;
    }

    void give_up_press()
    {
        dragging_from.reset();
        if (std::exchange(pressed, button_t::NONE) != button_t::NONE)
        {
            mark_dirty();
            damage_bar();
        }
    }

    // Pressed on the bar and far enough from there: a drag.
    bool pulled() const
    {
        return pointer && dragging_from && (std::abs(pointer->x - dragging_from->x) +
            std::abs(pointer->y - dragging_from->y) >= DRAG_THRESHOLD);
    }

    bool is_active() const
    {
        auto v = view.lock();
        return v && v->activated;
    }

    bool is_tiled() const
    {
        auto v = view.lock();
        return v && (v->pending_tiled_edges() != 0);
    }

    int button_count() const
    {
        return (with_minimize ? 3 : 2) + (with_back ? 1 : 0) + (with_fit ? 1 : 0) + (with_keys ? 1 : 0) +
               (with_quality ? 1 : 0);
    }

    // The button at index i from the right (0 = close; a phone window's full
    // screen comes left of minimise, then its fit switch, its keys button, its
    // quality button last).
    button_t button_at_index(int i) const
    {
        if (i == 0)
        {
            return button_t::CLOSE;
        }

        if (i == 1)
        {
            return button_t::MAXIMIZE;
        }

        const int base = with_minimize ? 3 : 2;
        if (i < base)
        {
            return button_t::MINIMIZE;
        }

        if (i == base)
        {
            return button_t::FULLSCREEN;
        }

        if (i == base + 1)
        {
            return button_t::FIT;
        }

        return (i == base + 2) ? button_t::KEYS : button_t::QUALITY;
    }

    // As in Windows 11, the cells run edge to edge, from the window's top
    // edge to the bar's foot, and the last one to the window's right edge
    // (over the frame's line; the close button's red follows the rounded
    // corner).
    wf::geometry_t button_box(int i) const
    {
        return {size.width - (i + 1) * BUTTON_WIDTH, 0, BUTTON_WIDTH, top()};
    }

    // A phone window's Back, at the bar's left edge.
    wf::geometry_t back_box() const
    {
        return {0, 0, BUTTON_WIDTH, top()};
    }

    // Whether p (inside the window) is on a caption button: they reach the
    // edges, so there the button wins over the resize edge (which stays
    // just outside the window).
    bool on_buttons(wf::pointf_t p) const
    {
        return (p.y >= 0) && (p.y < top()) && (p.x < size.width) &&
               (p.x >= button_box(button_count() - 1).x);
    }

    hit_t hit_test(wf::pointf_t p) const
    {
        const double w = size.width, h = size.height;
        if ((p.x < -RESIZE_OUTSIDE) || (p.y < -RESIZE_OUTSIDE) ||
            (p.x >= w + RESIZE_OUTSIDE) || (p.y >= h + RESIZE_OUTSIDE))
        {
            return {};
        }

        const bool floating = !is_tiled();
        uint32_t edges = 0;
        if (floating && !on_buttons(p))
        {
            const bool near_left = p.x < BORDER, near_right = p.x >= w - BORDER;
            const bool near_top  = p.y < RESIZE_TOP, near_bottom = p.y >= h - BORDER;
            const bool on_side   = near_left || near_right, on_end = near_top || near_bottom;
            // On the frame (or just outside it); near a corner, both edges.
            if (near_left || (on_end && (p.x < CORNER_GRAB)))
            {
                edges |= WLR_EDGE_LEFT;
            }

            if (near_right || (on_end && (p.x >= w - CORNER_GRAB)))
            {
                edges |= WLR_EDGE_RIGHT;
            }

            if (near_top || (on_side && (p.y < CORNER_GRAB)))
            {
                edges |= WLR_EDGE_TOP;
            }

            if (near_bottom || (on_side && (p.y >= h - CORNER_GRAB)))
            {
                edges |= WLR_EDGE_BOTTOM;
            }
        }

        if (edges)
        {
            return {part_t::RESIZE, button_t::NONE, edges};
        }

        if ((p.x < 0) || (p.y < 0) || (p.x >= w) || (p.y >= h))
        {
            return {}; // outside, on a tiled window
        }

        if (p.y < top())
        {
            if (with_back && (p.x < BUTTON_WIDTH))
            {
                return {part_t::BUTTON, button_t::BACK, 0};
            }

            for (int i = 0; i < button_count(); i++)
            {
                auto b = button_box(i);
                if ((p.x >= b.x) && (p.x < b.x + b.width))
                {
                    return {part_t::BUTTON, button_at_index(i), 0};
                }
            }

            return {part_t::TITLE, button_t::NONE, 0};
        }

        // What is left of a tiled window's side and bottom frame: nothing to do there.
        if ((p.x < left()) || (p.x >= w - right()) || (p.y >= h - bottom()))
        {
            return {part_t::TITLE, button_t::NONE, 0};
        }

        return {};
    }

    void update_hover()
    {
        hit_t hit;
        if (pointer)
        {
            hit = hit_test(*pointer);
        }

        const button_t now = (hit.part == part_t::BUTTON) ? hit.button : button_t::NONE;
        if (now != hovered)
        {
            hovered = now;
            mark_dirty();
            damage_bar();
        }

        wf::get_core().set_cursor(hit.part == part_t::RESIZE ? resize_cursor(hit.edges) : "default");
    }

    void press(bool down, uint32_t time_ms)
    {
        auto v = view.lock();
        if (!v || !pointer)
        {
            return;
        }

        const hit_t hit = hit_test(*pointer);
        if (down)
        {
            switch (hit.part)
            {
              case part_t::RESIZE:
                wf::get_core().default_wm->resize_request(v, hit.edges);
                return;

              case part_t::BUTTON:
                pressed = hit.button;
                mark_dirty();
                damage_bar();
                return;

              case part_t::TITLE:
                if (have_last_press && (time_ms - last_title_press < DOUBLE_CLICK_MS))
                {
                    have_last_press = false;
                    dragging_from.reset();
                    toggle_maximize(v);
                    return;
                }

                have_last_press  = true;
                last_title_press = time_ms;
                dragging_from    = pointer;
                return;

              case part_t::NONE:
                return;
            }

            return;
        }

        dragging_from.reset();
        const button_t was = pressed;
        if (was == button_t::NONE)
        {
            return;
        }

        pressed = button_t::NONE;
        mark_dirty();
        damage_bar();
        if ((hit.part != part_t::BUTTON) || (hit.button != was))
        {
            return; // released elsewhere: cancelled
        }

        switch (was)
        {
          case button_t::CLOSE:
            // A program that does not respond (kite-hang's mark): the
            // shell's "Close the program?" dialog instead of a request
            // it would read only when it wakes up.
            kite::hang::close_or_ask(v->self());
            break;

          case button_t::MAXIMIZE:
            toggle_maximize(v);
            break;

          case button_t::MINIMIZE:
            wf::get_core().default_wm->minimize_request(v, true);
            break;

          case button_t::BACK:
          {
            kite::phone_back_signal sig{v};
            wf::get_core().emit(&sig);
            break;
          }

          case button_t::FULLSCREEN:
            // the whole screen (owner, 2026-12-08); F11 (KiteOS's
            // toggle_fullscreen) brings the window back. A phone app that
            // follows its window lays itself out for the screen.
            if (v->get_output())
            {
                wf::get_core().default_wm->fullscreen_request(v, v->get_output(), true);
            }

            break;

          case button_t::FIT:
          {
            // kite-phone reopens the app the other way
            const std::string app_id = v->get_app_id();
            if (kite::plain_app_id(app_id))
            {
                wf::get_core().run("phonectl fit " + app_id);
            }

            break;
          }

          case button_t::KEYS:
          {
            // the window's own menu (KiteOS Phone's own window)
            const std::string app_id = v->get_app_id();
            if (kite::plain_app_id(app_id))
            {
                wf::get_core().run("phonectl keys " + app_id);
            }

            break;
          }

          case button_t::QUALITY:
          {
            // the window's own menu of quality steps (KiteOS Phone's own
            // window): the phone draws fewer pixels, for this window only
            const std::string app_id = v->get_app_id();
            if (kite::plain_app_id(app_id))
            {
                wf::get_core().run("phonectl quality " + app_id);
            }

            break;
          }

          case button_t::NONE:
            break;
        }
    }

    static void toggle_maximize(wayfire_toplevel_view v)
    {
        wf::get_core().default_wm->tile_request(v,
            v->pending_tiled_edges() ? 0 : wf::TILED_EDGES_ALL);
    }

    // Drawing the bar (only when dirty, at the output's scale).
    void draw_bar(float scale)
    {
        const int w = size.width, h = top();
        if ((w <= 0) || (h <= 0))
        {
            return;
        }

        auto surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32,
            std::max(1, (int)std::ceil(w * scale)), std::max(1, (int)std::ceil(h * scale)));
        auto cr = cairo_create(surface);
        cairo_scale(cr, scale, scale);

        const bool active   = is_active();
        const bool rounded  = !is_tiled();
        const double radius = rounded ? RADIUS : 0.0;
        const wf::color_t bg   = active ? (wf::color_t)theme->active_color : (wf::color_t)theme->inactive_color;
        const wf::color_t fg   = active ? (wf::color_t)theme->text_color : (wf::color_t)theme->inactive_text_color;
        const wf::color_t line = theme->border_color;

        // The bar's shape: rounded at the top while the window floats.
        auto shape = [&] (double inset)
        {
            cairo_new_path(cr);
            const double x0 = inset, y0 = inset, x1 = w - inset;
            const double r = std::max(0.0, radius - inset);
            cairo_move_to(cr, x0, h);
            cairo_line_to(cr, x0, y0 + r);
            if (r > 0)
            {
                cairo_arc(cr, x0 + r, y0 + r, r, M_PI, 1.5 * M_PI);
            }

            cairo_line_to(cr, x1 - r, y0);
            if (r > 0)
            {
                cairo_arc(cr, x1 - r, y0 + r, r, 1.5 * M_PI, 2 * M_PI);
            }

            cairo_line_to(cr, x1, h);
            cairo_close_path(cr);
        };

        shape(0);
        set_source(cr, bg);
        cairo_fill_preserve(cr);
        cairo_clip(cr);

        // Caption buttons.
        for (int i = 0; i < button_count(); i++)
        {
            const button_t b  = button_at_index(i);
            const auto box    = button_box(i);
            const bool is_hov = (b == hovered), is_pr = (b == pressed);
            wf::color_t glyph = fg;
            if (b == button_t::CLOSE && (is_hov || is_pr))
            {
                // Close red in both themes, white glyph.
                const double k = is_pr ? 0.9 : 1.0;
                cairo_set_source_rgba(cr, 0xc4 / 255.0 * k, 0x2b / 255.0 * k, 0x1c / 255.0 * k, 1.0);
                cairo_rectangle(cr, box.x, box.y, box.width, box.height);
                cairo_fill(cr);
                glyph = {1.0, 1.0, 1.0, 1.0};
            } else if (is_hov || is_pr)
            {
                // Black on a light bar, white on a dark one: 6 %, pressed 9 %.
                kite::preview::set_ink(cr, bg, is_pr ? 0.09 : 0.06, is_pr ? 0.09 : 0.06);
                cairo_rectangle(cr, box.x, box.y, box.width, box.height);
                cairo_fill(cr);
            }

            draw_glyph(cr, b, box, glyph);
        }

        if (with_back)
        {
            const auto box = back_box();
            const bool is_hov = (hovered == button_t::BACK), is_pr = (pressed == button_t::BACK);
            if (is_hov || is_pr)
            {
                kite::preview::set_ink(cr, bg, is_pr ? 0.09 : 0.06, is_pr ? 0.09 : 0.06);
                cairo_rectangle(cr, box.x, box.y, box.width, box.height);
                cairo_fill(cr);
            }

            draw_glyph(cr, button_t::BACK, box, fg);
        }

        // Title, semi-bold in the middle of the bar as KiteOS's and GTK's own
        // (owner, 2026-12-17); a long one moves left to stay clear of the
        // buttons, then is ellipsised.
        if (auto v = view.lock())
        {
            const int text_left  = with_back ? (BUTTON_WIDTH + 2) : TITLE_MARGIN;
            const int text_right = button_box(button_count() - 1).x - 8;
            if (text_right > text_left)
            {
                auto layout = pango_cairo_create_layout(cr);
                auto desc   = pango_font_description_from_string(((std::string)theme->font).c_str());
                pango_font_description_set_weight(desc, PANGO_WEIGHT_SEMIBOLD);
                pango_layout_set_font_description(layout, desc);
                // " (Not responding)" while kite-hang marks the window, cut
                // in the middle then, so the words stay in sight.
                const bool hung = kite::hang::is_marked(v.get());
                const std::string title = v->get_title() + (hung ? kite::hang::TITLE_SUFFIX : std::string());
                pango_layout_set_text(layout, title.c_str(), -1);
                pango_layout_set_ellipsize(layout, hung ? PANGO_ELLIPSIZE_MIDDLE : PANGO_ELLIPSIZE_END);
                pango_layout_set_single_paragraph_mode(layout, TRUE);
                pango_layout_set_width(layout, (text_right - text_left) * PANGO_SCALE);
                int tw, th;
                pango_layout_get_pixel_size(layout, &tw, &th);
                set_source(cr, fg);
                const int middle = std::clamp((w - tw) / 2, text_left, std::max(text_left, text_right - tw));
                cairo_move_to(cr, middle, std::round((h - th) / 2.0));
                pango_cairo_show_layout(cr, layout);
                pango_font_description_free(desc);
                g_object_unref(layout);
            }
        }

        // The frame's line along the top and the sides of the bar, except
        // over a lit button: its fill runs to the window's edge.
        cairo_reset_clip(cr);
        cairo_rectangle(cr, 0, 0, w, h);
        for (int i = 0; i < button_count(); i++)
        {
            const button_t b = button_at_index(i);
            if ((b == hovered) || (b == pressed))
            {
                const auto box = button_box(i);
                cairo_rectangle(cr, box.x, box.y, box.width, box.height);
            }
        }

        if (with_back && ((hovered == button_t::BACK) || (pressed == button_t::BACK)))
        {
            const auto box = back_box();
            cairo_rectangle(cr, box.x, box.y, box.width, box.height);
        }

        cairo_set_fill_rule(cr, CAIRO_FILL_RULE_EVEN_ODD);
        cairo_clip(cr);
        set_source(cr, line);
        if (rounded)
        {
            shape(0.5);
            cairo_set_line_width(cr, 1.0);
            cairo_stroke(cr);
        } else
        {
            // Square: only along the edges the frame still has.
            const int up = border_on(tiled, WLR_EDGE_TOP);
            cairo_new_path(cr);
            cairo_rectangle(cr, 0, 0, w, up);
            cairo_rectangle(cr, 0, up, left(), h - up);
            cairo_rectangle(cr, w - right(), up, right(), h - up);
            cairo_fill(cr);
        }

        cairo_destroy(cr);
        cairo_surface_flush(surface);
        cairo_surface_upload_to_texture(surface, texture);
        cairo_surface_destroy(surface);
        drawn_scale = scale;
        dirty = false;
    }

    // Windows 11's caption glyphs: 10 px, 1 px lines.
    void draw_glyph(cairo_t *cr, button_t b, const wf::geometry_t& box, const wf::color_t& c) const
    {
        const double cx = box.x + box.width / 2.0, cy = box.y + box.height / 2.0;
        const double s  = 5.0;
        // Pixel-aligned centres for crisp 1 px lines.
        const double x0 = std::floor(cx - s) + 0.5, x1 = x0 + 2 * s - 1;
        const double y0 = std::floor(cy - s) + 0.5, y1 = y0 + 2 * s - 1;
        cairo_save(cr);
        cairo_set_line_width(cr, 1.0);
        set_source(cr, c);
        switch (b)
        {
          case button_t::MINIMIZE:
            cairo_move_to(cr, x0 - 0.5, std::floor(cy) + 0.5);
            cairo_line_to(cr, x1 + 0.5, std::floor(cy) + 0.5);
            cairo_stroke(cr);
            break;

          case button_t::MAXIMIZE:
            if (is_tiled())
            {
                // Restore: two overlapping squares.
                cairo_rectangle(cr, x0, y0 + 2, 2 * s - 3, 2 * s - 3);
                cairo_stroke(cr);
                cairo_move_to(cr, x0 + 2, y0 + 2);
                cairo_line_to(cr, x0 + 2, y0);
                cairo_line_to(cr, x1, y0);
                cairo_line_to(cr, x1, y1 - 2);
                cairo_line_to(cr, x1 - 2, y1 - 2);
                cairo_stroke(cr);
            } else
            {
                cairo_rectangle(cr, x0, y0, 2 * s - 1, 2 * s - 1);
                cairo_stroke(cr);
            }

            break;

          case button_t::CLOSE:
            cairo_set_antialias(cr, CAIRO_ANTIALIAS_DEFAULT);
            cairo_move_to(cr, x0 - 0.5, y0 - 0.5);
            cairo_line_to(cr, x1 + 0.5, y1 + 0.5);
            cairo_move_to(cr, x1 + 0.5, y0 - 0.5);
            cairo_line_to(cr, x0 - 0.5, y1 + 0.5);
            cairo_stroke(cr);
            break;

          case button_t::BACK:
            // ←: a shaft and a chevron, 10 px wide like the other glyphs
            cairo_set_antialias(cr, CAIRO_ANTIALIAS_DEFAULT);
            cairo_move_to(cr, x1 + 0.5, cy);
            cairo_line_to(cr, x0 - 0.5, cy);
            cairo_move_to(cr, x0 + s - 0.5, y0 - 0.5);
            cairo_line_to(cr, x0 - 0.5, cy);
            cairo_line_to(cr, x0 + s - 0.5, y1 + 0.5);
            cairo_stroke(cr);
            break;

          case button_t::FULLSCREEN:
            // four corners, as in the full-screen symbol of video players
            cairo_set_antialias(cr, CAIRO_ANTIALIAS_NONE);
            cairo_move_to(cr, x0, y0 + 3);
            cairo_line_to(cr, x0, y0);
            cairo_line_to(cr, x0 + 3, y0);
            cairo_move_to(cr, x1 - 3, y0);
            cairo_line_to(cr, x1, y0);
            cairo_line_to(cr, x1, y0 + 3);
            cairo_move_to(cr, x1, y1 - 3);
            cairo_line_to(cr, x1, y1);
            cairo_line_to(cr, x1 - 3, y1);
            cairo_move_to(cr, x0 + 3, y1);
            cairo_line_to(cr, x0, y1);
            cairo_line_to(cr, x0, y1 - 3);
            cairo_stroke(cr);
            break;

          case button_t::FIT:
            cairo_set_antialias(cr, CAIRO_ANTIALIAS_DEFAULT);
            if (phone_size)
            {
                // follows the window: two corners pulled apart (to the
                // top right and the bottom left), as a window being widened
                cairo_move_to(cr, x1 - 3.5, y0 - 0.5);
                cairo_line_to(cr, x1 + 0.5, y0 - 0.5);
                cairo_line_to(cr, x1 + 0.5, y0 + 3.5);
                cairo_move_to(cr, x1 + 0.5, y0 - 0.5);
                cairo_line_to(cr, cx + 1, cy - 1);
                cairo_move_to(cr, x0 + 3.5, y1 + 0.5);
                cairo_line_to(cr, x0 - 0.5, y1 + 0.5);
                cairo_line_to(cr, x0 - 0.5, y1 - 3.5);
                cairo_move_to(cr, x0 - 0.5, y1 + 0.5);
                cairo_line_to(cr, cx - 1, cy + 1);
                cairo_stroke(cr);
            } else
            {
                // the phone's own size: a phone, 6 by 10, and its speaker
                cairo_set_antialias(cr, CAIRO_ANTIALIAS_NONE);
                cairo_rectangle(cr, std::floor(cx - 3) + 0.5, y0, 6, 2 * s - 1);
                cairo_stroke(cr);
                cairo_move_to(cr, std::floor(cx - 1), y0 + 2);
                cairo_line_to(cr, std::floor(cx + 1) + 1, y0 + 2);
                cairo_stroke(cr);
            }

            break;

          case button_t::KEYS:
            // a keyboard: its outline, two rows of keys and a space bar
            cairo_set_antialias(cr, CAIRO_ANTIALIAS_NONE);
            cairo_rectangle(cr, x0 - 1, y0 + 1, 2 * s + 1, 2 * s - 3);
            cairo_stroke(cr);
            for (int k = 0; k < 4; k++)
            {
                cairo_rectangle(cr, std::floor(x0 + 1 + 2 * k), std::floor(y0 + 3), 1, 1);
                cairo_rectangle(cr, std::floor(x0 + 2 + 2 * k), std::floor(y0 + 5), 1, 1);
            }

            cairo_fill(cr);
            cairo_move_to(cr, x0 + 2, std::floor(y0 + 7) + 0.5);
            cairo_line_to(cr, x1 - 2, std::floor(y0 + 7) + 0.5);
            cairo_stroke(cr);
            break;

          case button_t::QUALITY:
            // a gauge: a half dial on its base line and the needle from its
            // hub, as a meter of how much the picture carries
            cairo_set_antialias(cr, CAIRO_ANTIALIAS_DEFAULT);
            cairo_new_sub_path(cr);
            cairo_arc(cr, cx, y1 - 1, s, M_PI, 2 * M_PI);
            cairo_close_path(cr);
            cairo_stroke(cr);
            cairo_move_to(cr, cx, y1 - 1);
            cairo_line_to(cr, cx + 2.5, y1 - 4.5);
            cairo_stroke(cr);
            break;

          case button_t::NONE:
            break;
        }

        cairo_restore(cr);
    }

    // The shadow in nine pieces round the frame: the corners as they are,
    // the edges and the middle stretched (the middle is cleared, so it draws
    // nothing).
    void render_shadow(const wf::render_target_t& target)
    {
        auto& tex = theme->shadow[is_active() ? 1 : 0];
        if (tex.tex == (GLuint)-1)
        {
            return;
        }

        const auto box = grown(wf::construct_box(offset(), size));
        // Corner pieces never larger than half the box (tiny windows).
        const int qx = std::min(SHADOW_Q, box.width / 2), qy = std::min(SHADOW_Q, box.height / 2);
        const int xs[4]  = {box.x, box.x + qx, box.x + box.width - qx, box.x + box.width};
        const int ys[4]  = {box.y, box.y + qy, box.y + box.height - qy, box.y + box.height};
        const double n   = SHADOW_IMG;
        const double us[4] = {0, qx / n, (SHADOW_IMG - qx) / n, 1};
        const double vs[4] = {0, qy / n, (SHADOW_IMG - qy) / n, 1};
        for (int j = 0; j < 3; j++)
        {
            for (int i = 0; i < 3; i++)
            {
                if ((i == 1) && (j == 1))
                {
                    continue; // under the window: empty
                }

                const wf::geometry_t piece{xs[i], ys[j], xs[i + 1] - xs[i], ys[j + 1] - ys[j]};
                if ((piece.width <= 0) || (piece.height <= 0))
                {
                    continue;
                }

                wf::texture_t t{tex.tex};
                t.has_viewport = true;
                t.viewport_box = {(float)us[i], (float)vs[j], (float)us[i + 1], (float)vs[j + 1]};
                OpenGL::render_texture(t, target, piece, glm::vec4(1.0f), OpenGL::TEXTURE_TRANSFORM_INVERT_Y);
            }
        }
    }

    void render_box(const wf::render_target_t& target, const wlr_box& scissor)
    {
        if (dirty || (drawn_scale != target.scale))
        {
            OpenGL::render_begin();
            draw_bar(target.scale);
            OpenGL::render_end();
        }

        const bool with_shadow = shadowed();
        if (with_shadow)
        {
            theme->ensure_shadows(target.scale);
        }

        const wf::point_t o = offset();
        OpenGL::render_begin(target);
        target.logic_scissor(scissor);
        if (with_shadow)
        {
            render_shadow(target);
        }

        if (texture.tex != (GLuint)-1)
        {
            OpenGL::render_texture(wf::texture_t{texture.tex}, target,
                wf::geometry_t{o.x, o.y, size.width, top()}, glm::vec4(1.0f),
                OpenGL::TEXTURE_TRANSFORM_INVERT_Y);
        }

        // The frame's line along the sides and the bottom, below the bar.
        const wf::color_t line = theme->border_color;
        const wf::color_t premultiplied{line.r * line.a, line.g * line.a, line.b * line.a, line.a};
        const auto proj = target.get_orthographic_projection();
        const int below = size.height - top();
        auto draw_line = [&] (wf::geometry_t box)
        {
            if ((box.width > 0) && (box.height > 0))
            {
                OpenGL::render_rectangle(box, premultiplied, proj);
            }
        };

        draw_line({o.x, o.y + top(), left(), below});
        draw_line({o.x + size.width - right(), o.y + top(), right(), below});
        if (below > 0)
        {
            draw_line({o.x + left(), o.y + size.height - bottom(), size.width - left() - right(), bottom()});
        }

        OpenGL::render_end();
    }

    wf::region_t drawn_region()
    {
        if (hidden)
        {
            return {};
        }

        const wf::point_t o = offset();
        wf::region_t r;
        if (shadowed())
        {
            const auto frame = wf::construct_box(o, size);
            r |= grown(frame);
            r ^= frame; // the shadow ring (the inside is the window's)
        }

        r |= wf::geometry_t{o.x, o.y, size.width, top()};
        auto add_line = [&] (wf::geometry_t box)
        {
            if ((box.width > 0) && (box.height > 0))
            {
                r |= box;
            }
        };

        add_line({o.x, o.y, left(), size.height});
        add_line({o.x + size.width - right(), o.y, right(), size.height});
        add_line({o.x, o.y + size.height - bottom(), size.width, bottom()});
        return r;
    }

    class instance_t : public wf::scene::render_instance_t
    {
        std::shared_ptr<frame_node_t> self;
        wf::scene::damage_callback push_damage;
        wf::signal::connection_t<wf::scene::node_damage_signal> on_damage =
            [this] (wf::scene::node_damage_signal *ev) { push_damage(ev->region); };

      public:
        instance_t(frame_node_t *self, wf::scene::damage_callback push_damage)
        {
            this->self = std::dynamic_pointer_cast<frame_node_t>(self->shared_from_this());
            this->push_damage = push_damage;
            self->connect(&on_damage);
        }

        void schedule_instructions(std::vector<wf::scene::render_instruction_t>& instructions,
            const wf::render_target_t& target, wf::region_t& damage) override
        {
            wf::region_t ours = damage & self->drawn_region();
            if (!ours.empty())
            {
                instructions.push_back(wf::scene::render_instruction_t{
                    .instance = this,
                    .target   = target,
                    .damage   = std::move(ours),
                });
            }
        }

        void render(const wf::render_target_t& target, const wf::region_t& region) override
        {
            for (const auto& box : region)
            {
                self->render_box(target, wlr_box_from_pixman_box(box));
            }
        }
    };

    wf::signal::connection_t<wf::view_title_changed_signal> on_title = [this] (auto)
    {
        mark_dirty();
        damage_bar();
    };

    // The app id can come after the frame is made (found on the Fujitsu,
    // 2026-12-08: a phone window had no Back), so Back is decided again.
    wf::signal::connection_t<wf::view_app_id_changed_signal> on_app_id = [this] (auto)
    {
        auto v = view.lock();
        const bool phone = v && kite::is_phone_view(v.get());
        const bool kept  = phone && kite::kept_phone_size(v->get_app_id());
        const bool fit   = phone && !kite::is_phone_screen(v->get_app_id());
        if ((phone != with_back) || (kept != phone_size) || (fit != with_fit) || (fit != with_keys) ||
            (fit != with_quality))
        {
            with_back  = phone;
            phone_size = kept;
            with_fit   = fit;
            with_keys  = fit;
            with_quality = fit;
            mark_dirty();
            damage_bar();
        }
    };

    wf::signal::connection_t<wf::view_activated_state_signal> on_activated = [this] (auto)
    {
        mark_dirty();
        damage_all();
    };

    wf::signal::connection_t<wf::view_tiled_signal> on_tiled = [this] (auto)
    {
        damage_all();
        update_size_state(); // the frame's edges (its size may stay the same)
        mark_dirty();
        damage_all();
    };
};

// Attached to a toplevel: owns the frame node and keeps it sized.
class decorator_t : public wf::custom_data_t
{
  public:
    decorator_t(wayfire_toplevel_view view, std::shared_ptr<theme_t> theme) : view(view)
    {
        frame = std::make_shared<frame_node_t>(view, theme);
        frame->resize(wf::dimensions(view->get_pending_geometry()));
        wf::scene::add_back(view->get_surface_root_node(), frame);
        view->connect(&on_geometry);
        view->connect(&on_fullscreen);
    }

    ~decorator_t() override
    {
        wf::scene::remove_child(frame);
    }

    decorator_t(const decorator_t&) = delete;
    decorator_t& operator =(const decorator_t&) = delete;

    // An option changed: draw the bar again.
    void restyle()
    {
        frame->mark_dirty();
        frame->damage_all();
    }

    wf::decoration_margins_t margins(const wf::toplevel_state_t& state, int bar) const
    {
        if (state.fullscreen)
        {
            return {0, 0, 0, 0};
        }

        return {
            .left   = border_on(state.tiled_edges, WLR_EDGE_LEFT),
            .right  = border_on(state.tiled_edges, WLR_EDGE_RIGHT),
            .bottom = border_on(state.tiled_edges, WLR_EDGE_BOTTOM),
            .top    = bar,
        };
    }

  private:
    wayfire_toplevel_view view;
    std::shared_ptr<frame_node_t> frame;

    wf::signal::connection_t<wf::view_geometry_changed_signal> on_geometry = [this] (auto)
    {
        frame->resize(wf::dimensions(view->get_geometry()));
    };

    wf::signal::connection_t<wf::view_fullscreen_signal> on_fullscreen = [this] (auto)
    {
        frame->update_size_state();
        frame->resize(wf::dimensions(view->get_geometry()));
    };
};

// Answers the windows that leave the title bar to the desktop (see above)
class undecided_t
{
  public:
    undecided_t()
    {
        auto *manager = wf::get_core().protocols.xdg_decorator;
        if (!manager)
        {
            return;
        }

        on_new.set_callback([this] (void *data)
        {
            auto *deco = static_cast<wlr_xdg_toplevel_decoration_v1*>(data);
            auto& one  = known[deco];
            one = std::make_unique<listeners_t>();
            // Wayfire's own listeners were connected first, so this answer
            // is the later one and counts
            one->on_request.set_callback([deco] (void*) { answer(deco); });
            // Not before the window's first commit: see answer()
            one->on_commit.set_callback([deco] (void*)
            {
                if (deco->toplevel->base->initial_commit)
                {
                    answer(deco);
                }
            });
            one->on_commit.connect(&deco->toplevel->base->surface->events.commit);
            one->on_destroy.set_callback([this, deco] (void*) { known.erase(deco); });
            one->on_request.connect(&deco->events.request_mode);
            one->on_destroy.connect(&deco->events.destroy);
            answer(deco);
        });
        on_new.connect(&manager->events.new_toplevel_decoration);
    }

  private:
    struct listeners_t
    {
        wf::wl_listener_wrapper on_request, on_commit, on_destroy;
    };

    static void answer(wlr_xdg_toplevel_decoration_v1 *deco)
    {
        // A configure for a window that has not begun would let its program show it before it has, which wlroots
        // takes for impossible: an assertion, and the session is gone.
        if (deco->toplevel->base->initialized &&
            (deco->requested_mode == WLR_XDG_TOPLEVEL_DECORATION_V1_MODE_NONE))
        {
            wlr_xdg_toplevel_decoration_v1_set_mode(deco, WLR_XDG_TOPLEVEL_DECORATION_V1_MODE_SERVER_SIDE);
        }
    }

    wf::wl_listener_wrapper on_new;
    std::unordered_map<wlr_xdg_toplevel_decoration_v1*, std::unique_ptr<listeners_t>> known;
};

class kite_decor_t : public wf::plugin_interface_t
{
    wf::view_matcher_t ignore_views{"kite-decor/ignore_views"};
    std::shared_ptr<theme_t> theme;

    // Redraw every bar when an option changes.
    std::function<void()> restyle = [this] ()
    {
        for (auto& v : wf::get_core().get_all_views())
        {
            if (auto toplevel = wf::toplevel_cast(v))
            {
                if (auto deco = toplevel->toplevel()->get_data<decorator_t>())
                {
                    deco->restyle();
                    update_view(toplevel); // margins follow title_height
                }
            }
        }
    };

  public:
    void init() override
    {
        theme = std::make_shared<theme_t>();
        for (auto *opt : {&theme->active_color, &theme->inactive_color, &theme->text_color,
            &theme->inactive_text_color, &theme->border_color})
        {
            opt->set_callback(restyle);
        }

        theme->font.set_callback(restyle);
        theme->title_height.set_callback(restyle);

        wf::get_core().connect(&on_decoration_state);
        wf::get_core().tx_manager->connect(&on_new_tx);
        wf::get_core().connect(&on_view_tiled);
        wf::get_core().connect(&on_raw_touch_down);
        pen.land = [this] (const wf::scene::node_ptr& node, uint32_t ms) { return pen_lands(node, ms); };
        pen.move = [this] (uint32_t ms) { pen_moves(ms); };
        pen.lift = [this] (uint32_t ms, bool lost) { pen_lifts(ms, lost); };
        pen.listen();
        wf::get_core().connect(&on_tip_before);
        wf::get_core().connect(&on_reach);
        on_app_move.set_callback([this] (void *data)
        {
            auto ev = static_cast<wlr_xdg_toplevel_move_event*>(data);
            app_asks(ev->seat, ev->serial, 0);
        });
        on_app_resize.set_callback([this] (void *data)
        {
            auto ev = static_cast<wlr_xdg_toplevel_resize_event*>(data);
            if (ev->edges)
            {
                app_asks(ev->seat, ev->serial, ev->edges);
            }
        });
        on_app_gone.set_callback([this] (void*) { leave_app(); });
        for (auto& view : wf::get_core().get_all_views())
        {
            update_view(view);
        }
    }

    void fini() override
    {
        if (pen.holding())
        {
            pen_lifts(wf::get_current_time(), true);
        }

        pen.stop();
        leave_app();
        for (auto& view : wf::get_core().get_all_views())
        {
            if (auto toplevel = wf::toplevel_cast(view))
            {
                remove(toplevel);
                wf::get_core().tx_manager->schedule_object(toplevel->toplevel());
            }
        }
    }

  private:
    undecided_t undecided;

    // ---------------------------------------------------------------- pen --

    kite::pen::pen_t pen;
    kite::pen::drag_t pen_drag;               // a window moved or resized by it
    std::weak_ptr<frame_node_t> pen_frame;    // what its tip is on
    wf::pointf_t pen_landed{0, 0};            // where, in the layout
    bool pen_moving = false;                  // pen_drag is a move
    wf::shared_data::ref_ptr_t<wf::move_drag::core_drag_t> drag_helper;

    bool pen_lands(const wf::scene::node_ptr& node, uint32_t ms)
    {
        auto frame = std::dynamic_pointer_cast<frame_node_t>(node);
        if (!frame)
        {
            return node && lands_on_app(node);
        }

        auto view = frame->get_view();
        // With a finger on the screen a move would follow the finger (move.cpp,
        // get_global_input_coords): the first one there has it.
        if (!view || finger_down())
        {
            return false;
        }

        // To the front, as a click does and as Wayfire does for a pen on an app.
        wf::get_core().default_wm->focus_raise_view(view);
        pen_landed = wf::get_core().get_cursor_position();
        pen_frame  = frame;
        pen_moving = false;
        const uint32_t edges = frame->pen_down(ms, kite::pen::local_to(frame.get(), pen_landed));
        if (edges)
        {
            pen_begins([=] () { resize_by_pen(view, edges); });
        }

        return true;
    }

    // ---- an app's own title bar ----
    //
    // GTK's, and any other that draws its own. The tip is the app's, as always;
    // once it sees a pull it asks to be moved or resized (xdg_toplevel), naming
    // the serial of the press. Wayfire 0.9 knows only the last serial of a mouse
    // button or a finger (xdg-toplevel-view.cpp, last_press_release_serial), so
    // with a pen nothing happened. Here the request counts only while the pen's
    // tip is down on that very window (the listeners are there no longer), only
    // for a serial its client was given for this tip, and once per tip.

    wf::wl_listener_wrapper on_app_move, on_app_resize, on_app_gone;
    wayfire_toplevel_view pen_app = nullptr; // the window; null unless the tip is on one
    uint32_t serial_before_tip = 0;
    kite::pen::serials_t tip_serials;        // given out for the tip on pen_app

    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_tip_event>> on_tip_before =
        [this] (wf::input_event_signal<wlr_tablet_tool_tip_event>*)
    {
        serial_before_tip = wl_display_get_serial(wf::get_core().display);
    };

    bool lands_on_app(const wf::scene::node_ptr& node)
    {
        auto view     = wf::toplevel_cast(wf::node_to_view(node));
        auto surface  = view ? view->get_wlr_surface() : nullptr;
        auto toplevel = surface ? wlr_xdg_toplevel_try_from_wlr_surface(surface) : nullptr;
        if (!toplevel)
        {
            return false;
        }

        tip_serials = {serial_before_tip, wl_display_get_serial(wf::get_core().display)};
        pen_landed = wf::get_core().get_cursor_position();
        pen_frame.reset();
        pen_app = view;
        on_app_move.connect(&toplevel->events.request_move);
        on_app_resize.connect(&toplevel->events.request_resize);
        on_app_gone.connect(&toplevel->events.destroy);
        return true;
    }

    void leave_app()
    {
        on_app_move.disconnect();
        on_app_resize.disconnect();
        on_app_gone.disconnect();
        pen_app = nullptr;
    }

    /** The app under the tip asks to be moved, or resized by EDGES. */
    void app_asks(wlr_seat_client *client, uint32_t serial, uint32_t edges)
    {
        auto view = pen_app;
        if (!view || !pen.holding() || !client || !tip_serials.has(serial) ||
            !wlr_seat_client_validate_event_serial(client, serial) || finger_down() ||
            !view->is_mapped() || (edges ? !can_resize(view) : !can_move(view)))
        {
            return;
        }

        leave_app();
        pen.end_for_app();
        pen_begins([=] () { edges ? resize_by_pen(view, edges) : move_by_pen(view); });
    }

    bool can_move(wayfire_toplevel_view view)
    {
        return !drag_helper->view && view->is_mapped() && view->get_output() &&
               (view->get_allowed_actions() & wf::VIEW_ALLOW_MOVE);
    }

    static bool can_resize(wayfire_toplevel_view view)
    {
        return view->get_output() && !view->pending_fullscreen() &&
               (view->get_allowed_actions() & wf::VIEW_ALLOW_RESIZE);
    }

    static void resize_by_pen(wayfire_toplevel_view view, uint32_t edges)
    {
        // (Else the pointer's input is not handed to the resize plug-in.)
        wf::get_core().seat->focus_output(view->get_output());
        wf::get_core().default_wm->resize_request(view, edges);
    }

    // Any tool near, a puck too, keeps the pointer switched off. One whose
    // tablet is unplugged may go without a word, so its end is listened for.
    std::unordered_map<wlr_tablet_tool*, std::unique_ptr<wf::wl_listener_wrapper>> tool_ends;
    wf::signal::connection_t<wf::input_event_signal<wlr_tablet_tool_proximity_event>> on_reach =
        [this] (wf::input_event_signal<wlr_tablet_tool_proximity_event> *ev)
    {
        auto tool = ev->event ? ev->event->tool : nullptr;
        if (!tool)
        {
            return;
        }

        if (ev->event->state == WLR_TABLET_TOOL_PROXIMITY_OUT)
        {
            theme->tools_near.goes(tool);
            tool_ends.erase(tool);
            return;
        }

        theme->tools_near.comes(tool);
        auto& end = tool_ends[tool];
        end = std::make_unique<wf::wl_listener_wrapper>();
        end->set_callback([this, tool] (void*)
        {
            const auto gone = tool;
            theme->tools_near.goes(gone);
            tool_ends.erase(gone); // this very listener: nothing after it
        });
        end->connect(&tool->events.destroy);
    };

    // (get_touch_state() cannot be read here: wayfire-dev lacks its header.)
    static bool finger_down()
    {
        for (int id = 0; id < 10; id++)
        {
            if (!std::isnan(wf::get_core().get_touch_position(id).x))
            {
                return true;
            }
        }

        return false;
    }

    void pen_begins(const std::function<void()>& start)
    {
        pen_frame.reset();
        if (pen_drag.begin(start))
        {
            wf::get_core().connect(&on_finger);
        }
    }

    void pen_moves(uint32_t ms)
    {
        if (pen_drag.running())
        {
            pen_drag.motion(ms);
            return;
        }

        auto frame = pen_frame.lock();
        auto view  = frame ? frame->get_view() : nullptr;
        if (!view || !frame->parent())
        {
            return; // closed, or without a bar now
        }

        if (frame->pen_motion(kite::pen::local_to(frame.get(), wf::get_core().get_cursor_position())))
        {
            if (finger_down())
            {
                // One landed since: the move plug-in would go by the finger.
                pen.forget();
                pen_lifts(ms, true);
                return;
            }

            pen_begins([=] () { move_by_pen(view); });
        }
    }

    // As move.cpp's initiate(), which takes the place of the last mouse press
    // or touch for where the window is held (on_raw_pointer_button): the window
    // would jump there. Wayfire's drag helper is shared, and the move plug-in
    // joins any drag that comes to its screen (as for Task view's), with its
    // snapping to the edges and its drop.
    void move_by_pen(wayfire_toplevel_view view)
    {
        if (!can_move(view))
        {
            return;
        }

        auto& config = wf::get_core().config;
        auto snap_off  = config.get_option<bool>("move/enable_snap_off");
        auto threshold = config.get_option<int>("move/snap_off_threshold");
        auto join      = config.get_option<bool>("move/join_views");
        wf::move_drag::drag_options_t opts;
        opts.enable_snap_off = snap_off && snap_off->get_value() &&
            (view->pending_fullscreen() || view->pending_tiled_edges());
        opts.snap_off_threshold = threshold ? threshold->get_value() : 0;
        opts.join_views = join && join->get_value();

        const auto now = wf::get_core().get_cursor_position();
        const auto was = wf::get_core().get_cursor_focus();
        drag_helper->set_pending_drag(pen_landed);
        drag_helper->start_drag(view, opts);
        // First where it landed: a maximised window pulled down quickly passes
        // the snap-off distance in its first movement, and the helper tells
        // nobody of that before it has a screen, so the window stayed maximised.
        drag_helper->handle_motion({(int)pen_landed.x, (int)pen_landed.y});
        drag_helper->handle_motion({(int)now.x, (int)now.y});
        pen_moving = true;
        if ((wf::get_core().get_cursor_focus() == was) && drag_helper->current_output)
        {
            // The helper still had this screen from an earlier drag (a finger's
            // with a pen near) and told nobody that there is a new one.
            wf::move_drag::drag_focus_output_signal ev;
            ev.previous_focus_output = nullptr;
            ev.focus_output = drag_helper->current_output;
            drag_helper->emit(&ev);
        }

        if (wf::get_core().get_cursor_focus() == was)
        {
            stop_moving(); // no move plug-in, or it may not now (another plug-in has the screen)
        }
    }

    void stop_moving()
    {
        if (std::exchange(pen_moving, false) && drag_helper->view)
        {
            drag_helper->handle_input_released();
        }
    }

    void pen_lifts(uint32_t ms, bool lost)
    {
        on_finger.disconnect();
        leave_app();
        const bool dragging = pen_drag.running();
        pen_drag.end(ms);
        if (dragging)
        {
            stop_moving(); // when something else came over the move plug-in's node
        }

        pen_moving = false;
        if (auto frame = std::exchange(pen_frame, {}).lock())
        {
            frame->pen_up(ms, lost);
        }
    }

    // A finger lands while the pen drags a window: the move plug-in would go by
    // the finger from now on, so the window is let go where it is.
    wf::signal::connection_t<wf::input_event_signal<wlr_touch_down_event>> on_finger =
        [this] (wf::input_event_signal<wlr_touch_down_event>*)
    {
        pen.forget();
        pen_lifts(wf::get_current_time(), true);
    };

    bool wants_frame(wayfire_toplevel_view view)
    {
        return view->should_be_decorated() && !ignore_views.matches(view);
    }

    void add(wayfire_toplevel_view view)
    {
        auto toplevel = view->toplevel();
        if (!toplevel->has_data<decorator_t>())
        {
            toplevel->store_data(std::make_unique<decorator_t>(view, theme));
        }

        auto deco     = toplevel->get_data<decorator_t>();
        auto& pending = toplevel->pending();
        const auto old_margins = pending.margins;
        pending.margins = deco->margins(pending, theme->bar_height());
        if (!pending.fullscreen && !pending.tiled_edges)
        {
            pending.geometry = wf::shrink_geometry_by_margins(pending.geometry, old_margins);
            pending.geometry = wf::expand_geometry_by_margins(pending.geometry, pending.margins);
            if (view->get_output())
            {
                pending.geometry = wf::clamp(pending.geometry, view->get_output()->workarea->get_workarea());
            }
        }
    }

    void remove(wayfire_toplevel_view view)
    {
        auto toplevel = view->toplevel();
        if (!toplevel->has_data<decorator_t>())
        {
            return;
        }

        toplevel->erase_data<decorator_t>();
        auto& pending = toplevel->pending();
        if (!pending.fullscreen && !pending.tiled_edges)
        {
            pending.geometry = wf::shrink_geometry_by_margins(pending.geometry, pending.margins);
        }

        pending.margins = {0, 0, 0, 0};
    }

    void update_view(wayfire_view v)
    {
        if (auto view = wf::toplevel_cast(v))
        {
            if (wants_frame(view))
            {
                add(view);
            } else
            {
                remove(view);
            }

            wf::get_core().tx_manager->schedule_object(view->toplevel());
        }
    }

    // Puts the hidden cursor under the first finger before Wayfire's move
    // plugin reads it. move.cpp (on_raw_touch_down) records the grab point of a
    // title-bar drag (move_request) in this very signal, but through
    // get_global_input_coords(), which falls back to the cursor because
    // touch.cpp emits the raw signal before it registers the finger. With a
    // touch screen that was wherever the mouse pointer last was, so the window
    // jumped there. Signals run in connection order and the plugin list puts
    // kite-decor before move (a per-output plugin also connects only when its
    // output exists), so this runs first. warp_cursor sends no pointer events.
    // Once Wayfire has handled the touch the cursor goes back where it was
    // (on_raw_touch_down_done): the move plugin has its grab point by then
    // and follows the finger itself (move.cpp, get_global_input_coords), so
    // the mouse pointer is never left under the finger, where its focus
    // would make the tapped widget hover (kite-touch). That listener is
    // connected here, while the touch-down is handled, so it comes last in
    // the post-event signal, after kite-touch's: kite-touch's shield holds
    // the pointer before the cursor goes back, and the surface under the
    // resting mouse gets no enter (and no leave just after) from each tap.
    // It disconnects itself once it has run.
    std::optional<wf::pointf_t> warped_from;

    wf::signal::connection_t<wf::input_event_signal<wlr_touch_down_event>> on_raw_touch_down =
        [this] (wf::input_event_signal<wlr_touch_down_event> *ev)
    {
        if (!ev->event || (ev->event->touch_id != 0) || !ev->event->touch)
        {
            return;
        }

        // In Touchpad mode (kite-touchpad) the finger moves the pointer
        // relatively and no touch reaches a title bar: leave the cursor alone.
        auto mode = wf::get_core().config.get_option<std::string>("kite-touchpad/mode");
        if (mode && (mode->get_value() == "touchpad"))
        {
            return;
        }

        const wf::pointf_t was = wf::get_core().get_cursor_position();
        if (!warped_from && !std::isnan(was.x) && !std::isnan(was.y))
        {
            warped_from = was;
        }

        wf::get_core().warp_cursor(kite::touch::point(ev->event->touch, ev->event->x, ev->event->y));
        if (warped_from && !restore_connected)
        {
            restore_connected = true;
            wf::get_core().connect(&on_raw_touch_down_done);
        }
    };

    bool restore_connected = false; // on_raw_touch_down_done is waiting for the post-event signal

    wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_down_event>> on_raw_touch_down_done =
        [this] (wf::post_input_event_signal<wlr_touch_down_event>*)
    {
        on_raw_touch_down_done.disconnect();
        restore_connected = false;
        if (warped_from)
        {
            const wf::pointf_t back = *warped_from;
            warped_from.reset();
            wf::get_core().warp_cursor(back);
        }
    };

    wf::signal::connection_t<wf::txn::new_transaction_signal> on_new_tx =
        [this] (wf::txn::new_transaction_signal *ev)
    {
        for (const auto& obj : ev->tx->get_objects())
        {
            auto toplevel = std::dynamic_pointer_cast<wf::toplevel_t>(obj);
            if (!toplevel)
            {
                continue;
            }

            if (auto deco = toplevel->get_data<decorator_t>())
            {
                toplevel->pending().margins = deco->margins(toplevel->pending(), theme->bar_height());
                continue;
            }

            // Only a transaction that maps the toplevel gives it a frame here.
            if (toplevel->current().mapped || !toplevel->pending().mapped)
            {
                continue;
            }

            auto view = wf::find_view_for_toplevel(toplevel);
            if (view && wants_frame(view))
            {
                add(view);
            }
        }
    };

    wf::signal::connection_t<wf::view_decoration_state_updated_signal> on_decoration_state =
        [this] (wf::view_decoration_state_updated_signal *ev) { update_view(ev->view); };

    wf::signal::connection_t<wf::view_tiled_signal> on_view_tiled =
        [this] (wf::view_tiled_signal *ev) { update_view(ev->view); };
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_decor_t);
