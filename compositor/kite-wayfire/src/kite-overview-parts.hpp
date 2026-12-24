// The pieces of Task view (kite-overview) that hold something but decide
// nothing: a window's picture on a card, a desktop, the scene node that shows
// it all on one screen, and the small cairo drawings (icons, titles, the
// close button).
#pragma once

#include "kite-overview-layout.hpp"
#include "kite-overview-picture.hpp"
#include "kite-overview-rules.hpp"
#include "kite-preview.hpp"

#include <wayfire/config/config-manager.hpp>
#include <wayfire/config/types.hpp>
#include <wayfire/core.hpp>
#include <wayfire/plugins/common/simple-texture.hpp>
#include <wayfire/scene-input.hpp>
#include <wayfire/scene.hpp>

#include <map>
#include <memory>
#include <string>
#include <vector>

namespace kite
{
namespace overview
{
/** An option's value, or FALLBACK. Works too when the plug-in was put into a
 *  running compositor that never read its metadata: the value is then plain
 *  text there (kite-update brings this plug-in to a session under way). */
template<class T>
T option(const std::string& name, const T& fallback)
{
    auto base = wf::get_core().config.get_option(name);
    if (!base)
    {
        return fallback;
    }

    if (auto typed = std::dynamic_pointer_cast<wf::config::option_t<T>>(base))
    {
        return typed->get_value();
    }

    auto parsed = wf::option_type::from_string<T>(base->get_value_str());
    return parsed ? *parsed : fallback;
}

/** A texture with the size it is meant to be shown at. */
struct stamp_t
{
    wf::simple_texture_t tex;
    double w = 0, h = 0;
};

/** One desktop. A desktop that has gone stays here, LEAVING, until its place
 *  has closed. SHARE: how much of its place it has (0 to 1). */
struct desk_t
{
    std::string name; // "" unless it was given one ("Desktop 2" is not kept)
    glide_t share;
    glide_t hover, name_hover; // the pointer is on its thumbnail, on its name
    bool leaving = false;
    stamp_t label;     // the name, drawn,
    std::string drawn; // as it was then ("": to be drawn)

    desk_t()
    {
        share.jump(1);
    }
};

using desk_ptr = std::shared_ptr<desk_t>;

/** One window with its dialogs, as shown on one desktop's card. */
struct item_t
{
    struct part_t
    {
        std::shared_ptr<window_picture_t> picture;
        rect_t at; // the window itself, from the corner of the whole
    };

    wayfire_toplevel_view view = nullptr;      // stays valid: KEEP holds it
    std::shared_ptr<wf::view_interface_t> keep;
    std::vector<part_t> parts; // bottom first
    desk_ptr desk;
    bool minimised = false;
    bool hidden    = false; // the search left it out
    bool gone = false;      // closed: fading out
    bool full = true;       // its picture is as sharp as the window (else enough for the card)

    rect_t real;            // where the window is on its own desktop
    rect_t from, slot;      // its place on the card: on the way from one to the other
    glide_t settle, alpha, pop, hover;
    rect_t dropped;         // let go over a thumbnail here (the screen's own place):
    glide_t landing;        // on its way from there into the thumbnail
    double icon = 64;

    wf::simple_texture_t title;
    double title_w = 0, title_h = 0, title_room = 0;
    float title_scale = 0;

    item_t()
    {
        settle.jump(1);
        alpha.jump(1);
        pop.jump(1);
        hover.jump(0);
        landing.jump(1);
    }

    rect_t tile(int64_t now) const
    {
        return lerp(from, slot, settle.at(now));
    }

    /** On its way to PLACE from wherever it is NOW. */
    void settle_at(const rect_t& place, int64_t now, int ms, curve_t curve = OUT_QUAD)
    {
        if (place == slot)
        {
            return;
        }

        from = tile(now);
        slot = place;
        settle.jump(ms > 0 ? 0 : 1);
        settle.go(1, now, ms, curve);
    }

    void put(const rect_t& place)
    {
        from = slot = place;
        settle.jump(1);
    }

    bool moving(int64_t now) const
    {
        return settle.running(now) || alpha.running(now) || pop.running(now) || landing.running(now);
    }
};

using item_ptr = std::shared_ptr<item_t>;

/** The node that shows Task view on one screen: opaque, over the windows and
 *  under the taskbar. */
class picture_node_t : public wf::scene::node_t
{
  public:
    std::function<wf::geometry_t()> bbox;
    std::function<void(const wf::render_target_t&, const wf::region_t&)> paint;
    std::function<bool()> opaque;
    std::function<bool()> wants_keyboard;
    wf::pointer_interaction_t *pointer   = nullptr;
    wf::keyboard_interaction_t *keyboard = nullptr;
    wf::output_t *output = nullptr;

    picture_node_t() : node_t(false)
    {}

    std::string stringify() const override
    {
        return "kite-overview " + stringify_flags();
    }

    wf::geometry_t get_bounding_box() override
    {
        return bbox ? bbox() : wf::geometry_t{0, 0, 0, 0};
    }

    std::optional<wf::scene::input_node_t> find_node_at(const wf::pointf_t& at) override
    {
        if (get_bounding_box() & at)
        {
            wf::scene::input_node_t result;
            result.node = this;
            result.local_coords = at;
            return result;
        }

        return {};
    }

    /** The windows under it never have the keyboard while it is up; the
     *  shell's search field takes it from here (an exclusive layer surface). */
    wf::keyboard_focus_node_t keyboard_refocus(wf::output_t *out) override
    {
        if ((out != output) || !keyboard || (wants_keyboard && !wants_keyboard()))
        {
            return {};
        }

        wf::keyboard_focus_node_t focus;
        focus.node = this;
        focus.importance = wf::focus_importance::REGULAR;
        focus.allow_focus_below = false;
        return focus;
    }

    wf::pointer_interaction_t& pointer_interaction() override
    {
        return pointer ? *pointer : node_t::pointer_interaction();
    }

    wf::keyboard_interaction_t& keyboard_interaction() override
    {
        return keyboard ? *keyboard : node_t::keyboard_interaction();
    }

    void damage(const wf::region_t& region)
    {
        wf::scene::node_damage_signal ev;
        ev.region = region;
        this->emit(&ev);
    }

    void gen_render_instances(std::vector<wf::scene::render_instance_uptr>& instances,
        wf::scene::damage_callback push_damage, wf::output_t*) override
    {
        instances.push_back(std::make_unique<instance_t>(this, push_damage));
    }

  private:
    class instance_t : public wf::scene::render_instance_t
    {
        std::shared_ptr<picture_node_t> self;
        wf::scene::damage_callback push;
        wf::signal::connection_t<wf::scene::node_damage_signal> on_damage =
            [this] (wf::scene::node_damage_signal *ev) { push(ev->region); };

      public:
        instance_t(picture_node_t *node, wf::scene::damage_callback push) : push(std::move(push))
        {
            self = std::dynamic_pointer_cast<picture_node_t>(node->shared_from_this());
            node->connect(&on_damage);
        }

        void schedule_instructions(std::vector<wf::scene::render_instruction_t>& instructions,
            const wf::render_target_t& target, wf::region_t& damage) override
        {
            const auto box = self->get_bounding_box();
            wf::region_t ours = damage & box;
            if (ours.empty())
            {
                return;
            }

            instructions.push_back(wf::scene::render_instruction_t{
                .instance = this,
                .target   = target,
                .damage   = std::move(ours),
            });
            if (!self->opaque || self->opaque())
            {
                damage ^= box; // nothing under it is drawn
            }
        }

        void render(const wf::render_target_t& target, const wf::region_t& region) override
        {
            if (self->paint)
            {
                self->paint(target, region);
            }
        }

        void compute_visibility(wf::output_t*, wf::region_t& visible) override
        {
            if (!self->opaque || self->opaque())
            {
                visible ^= self->get_bounding_box(); // the windows under it rest
            }
        }
    };
};

// ------------------------------------------------------------ small drawings --

constexpr int ICON_ROOM   = 6;  // round an icon, for its shadow
constexpr int PILL_X      = 14; // a title's pill: beside the words,
constexpr int PILL_Y      = 5;  // over and under them,
constexpr int PILL_ROOM   = 10; // and round it, for its shadow
constexpr int CLOSE_SIZE  = 30; // the close button, a circle,
constexpr int CLOSE_ROOM  = 6;  // with its shadow
constexpr int TITLE_LEAST = 280; // a title may be this wide on a small picture too

struct look_t
{
    wf::color_t backdrop{0.92, 0.92, 0.93, 1};
    wf::color_t pill{1, 1, 1, 1}, text{0.106, 0.106, 0.106, 1};
    wf::color_t accent{0x1A / 255.0, 0x73 / 255.0, 0xE8 / 255.0, 1};
    std::string font = "Inter 10";
    bool still = false; // Reduce motion

    bool dark() const
    {
        return preview::is_dark(backdrop);
    }

    static look_t read()
    {
        look_t l;
        l.backdrop = option<wf::color_t>("kite-overview/backdrop_color", l.backdrop);
        l.pill     = option<wf::color_t>("kite-overview/pill_color", l.pill);
        l.text     = option<wf::color_t>("kite-overview/text_color", l.text);
        l.accent   = option<wf::color_t>("kite-switcher/accent_color", l.accent);
        l.font     = option<std::string>("kite-overview/font", l.font);
        l.still    = option<bool>("kite-animate/reduce_motion", false);
        l.backdrop.a = 1;
        return l;
    }
};

/** Cairo's drawing as a texture; the picture is freed with it. */
inline void to_texture(preview::canvas_t& canvas, wf::simple_texture_t& tex)
{
    const int w = cairo_image_surface_get_width(canvas.surface), h = cairo_image_surface_get_height(canvas.surface);
    canvas.upload(tex);
    tex.width  = w;
    tex.height = h;
}

/** The app's icon SIZE px with its soft shadow; no texture when it has none. */
inline void draw_app_icon(stamp_t& out, const std::string& app_id, double size, float scale)
{
    const double all = size + 2 * ICON_ROOM;
    out.w = out.h = all;
    // The shadow: the icon's own shape, black, blurred.
    const int px   = std::max(1, (int)std::ceil(all * scale));
    auto icon      = preview::app_icon(app_id, std::max(1, (int)std::round(size * scale)));
    if (!icon)
    {
        return;
    }

    const double is = std::max(cairo_image_surface_get_width(icon), cairo_image_surface_get_height(icon));
    auto mask = cairo_image_surface_create(CAIRO_FORMAT_A8, px, px);
    auto mc   = cairo_create(mask);
    const double corner = std::round(ICON_ROOM * scale);
    cairo_translate(mc, corner, corner);
    cairo_scale(mc, size * scale / is, size * scale / is);
    cairo_set_source_surface(mc, icon, 0, 0);
    cairo_paint(mc);
    cairo_destroy(mc);
    preview::blur_a8(mask, std::max(1, (int)std::round(1.5 * scale)));
    preview::canvas_t canvas(px, px, 1.0f);
    auto cr = canvas.cr;
    cairo_set_source_rgba(cr, 0, 0, 0, 0.32);
    cairo_mask_surface(cr, mask, 0, std::round(1.5 * scale));
    cairo_translate(cr, corner, corner);
    cairo_scale(cr, size * scale / is, size * scale / is);
    cairo_set_source_surface(cr, icon, 0, 0);
    cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_GOOD);
    cairo_paint(cr);
    to_texture(canvas, out.tex);
    cairo_surface_destroy(mask);
}

/** How wide TEXT is in FONT, in px. */
inline int text_width(const std::string& font, const std::string& text)
{
    preview::canvas_t probe(1, 1, 1.0f);
    auto layout = preview::text_layout(probe.cr, font, text, 4000);
    int w = 0, h = 0;
    pango_layout_get_pixel_size(layout, &w, &h);
    g_object_unref(layout);
    return w;
}

/** TEXT in a pill (its shadow round it), at most ROOM px wide; W and H are
 *  the drawing's whole size. PLAIN: the words alone, no pill, and cut at the
 *  end (a name's start is what tells it from another). */
inline void draw_label(wf::simple_texture_t& tex, double& w, double& h, const look_t& look, const std::string& text,
    int room, float scale, bool plain = false)
{
    const auto cut = plain ? PANGO_ELLIPSIZE_END : PANGO_ELLIPSIZE_MIDDLE;
    auto probe = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 1, 1);
    auto pc    = cairo_create(probe);
    auto layout = preview::text_layout(pc, look.font, text, std::max(24, room - 2 * PILL_X), cut);
    int tw = 0, th = 0;
    pango_layout_get_pixel_size(layout, &tw, &th);
    g_object_unref(layout);
    cairo_destroy(pc);
    cairo_surface_destroy(probe);

    w = tw + 2 * PILL_X + 2 * PILL_ROOM;
    h = th + 2 * PILL_Y + 2 * PILL_ROOM;
    preview::canvas_t canvas((int)w, (int)h, scale);
    auto cr = canvas.cr;
    const double pw = w - 2 * PILL_ROOM, ph = h - 2 * PILL_ROOM;
    if (!plain)
    {
        preview::box_shadow(cr, PILL_ROOM, PILL_ROOM, pw, ph, ph / 2, 2, 8,
            0.20 * preview::shadow_strength(preview::is_dark(look.pill)), scale);
        preview::set_source(cr, look.pill);
        preview::rounded_rect(cr, PILL_ROOM, PILL_ROOM, pw, ph, ph / 2);
        cairo_fill(cr);
        preview::set_ink(cr, look.pill, 0.06, 0.10);
        cairo_set_line_width(cr, 1.0);
        preview::rounded_rect(cr, PILL_ROOM + 0.5, PILL_ROOM + 0.5, pw - 1, ph - 1, ph / 2 - 0.5);
        cairo_stroke(cr);
    }

    layout = preview::text_layout(cr, look.font, text, std::max(24, room - 2 * PILL_X), cut);
    wf::color_t ink = look.text;
    if (plain)
    {
        ink.a *= 0.85;
    }

    preview::set_source(cr, ink);
    cairo_move_to(cr, (w - tw) / 2.0, (h - th) / 2.0);
    pango_cairo_show_layout(cr, layout);
    g_object_unref(layout);
    to_texture(canvas, tex);
}

enum close_look_t
{
    CLOSE_REST,
    CLOSE_HOT,
    CLOSE_PRESSED,
};

/** The close button: a circle SIZE px wide in the pill's colours, red under
 *  the pointer (the title bar's close). */
inline void draw_close(stamp_t& out, const look_t& look, close_look_t state, float scale, int size = CLOSE_SIZE)
{
    out.w = out.h = size + 2 * CLOSE_ROOM;
    preview::canvas_t canvas((int)out.w, (int)out.h, scale);
    auto cr = canvas.cr;
    const double r = size / 2.0, c = CLOSE_ROOM + r;
    const bool dark = preview::is_dark(look.pill);
    preview::box_shadow(cr, CLOSE_ROOM, CLOSE_ROOM, size, size, r, 1.5, 5,
        0.24 * preview::shadow_strength(dark), scale);
    if (state != CLOSE_REST)
    {
        preview::set_close_red(cr, state == CLOSE_PRESSED);
    } else if (dark)
    {
        cairo_set_source_rgba(cr, 0x3a / 255.0, 0x3a / 255.0, 0x3a / 255.0, 1);
    } else
    {
        cairo_set_source_rgba(cr, 0xf3 / 255.0, 0xf3 / 255.0, 0xf3 / 255.0, 1);
    }

    cairo_arc(cr, c, c, r, 0, 2 * M_PI);
    cairo_fill(cr);
    if (state == CLOSE_REST)
    {
        preview::set_ink(cr, look.pill, 0.10, 0.12);
        cairo_set_line_width(cr, 1.0);
        cairo_arc(cr, c, c, r - 0.5, 0, 2 * M_PI);
        cairo_stroke(cr);
        preview::set_source(cr, look.text);
    } else
    {
        cairo_set_source_rgba(cr, 1, 1, 1, 1);
    }

    const double a = size / 6.0; // half the cross
    cairo_set_line_width(cr, 1.25);
    cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
    cairo_move_to(cr, c - a, c - a);
    cairo_line_to(cr, c + a, c + a);
    cairo_move_to(cr, c + a, c - a);
    cairo_line_to(cr, c - a, c + a);
    cairo_stroke(cr);
    to_texture(canvas, out.tex);
}
}
}
