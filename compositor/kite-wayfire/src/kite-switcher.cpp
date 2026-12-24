// kite-switcher: KiteOS's Alt+Tab, in place of Wayfire's `switcher`.
//
// As Windows 11 (and KiteOS's X11 switcher before it): one light card in the
// middle of the screen with a row of live window previews, each with its app
// icon and title above it, wrapping to more rows and then shrinking when
// there are many; the chosen one has a 2 px accent frame. Nothing moves but
// the frame; the card fades in and out in 100 ms. When a title does not fit
// above its picture, a line along the bottom of the card shows the chosen
// window's whole title (Windows 11 has no way to read it). Minimised windows
// come last, so a quick Alt+Tab never brings back what was just minimised.
// However many windows there are, the card stays inside the work area: with
// more than even the smallest previews can hold, the least recently used
// windows are left out.
//
//   Alt+Tab           opens it on the previous window (last-used order);
//                     more Tab moves on, Shift+Tab back, arrow keys move
//   release Alt       goes to the chosen window (restoring it if minimised)
//   Escape            closes it and stays where you were
//   Enter, Space      go to the chosen window now
//   Delete            closes the chosen window (as Windows 11)
//   a click           goes to the window clicked; a click off the card closes it
//   a tap of the pen  the same (Wayfire gives a pen to apps only: kite-pen.hpp)
//   a finger's tap    the same, on the lift
//
// A quick Alt+Tab, let go before `show_delay` (150 ms), switches to the
// previous window without showing the card.
//
// IPC (for the shell's three-finger swipe; each returns the state below):
//   kite-switcher/next, kite-switcher/prev   open it, or move the selection
//   kite-switcher/commit, kite-switcher/cancel
//   kite-switcher/state   {"open", "shown", "selected": id|null, "views": [ids]}
//
// Dark mode (0.5.9): card_color, text_color (and accent_color) are written by
// the shell's theme engine and apply live; the card's line, the pictures'
// hairlines and the shadow follow the card colour (white lines on a dark
// card, a stronger shadow). Minimised pictures fade towards the card colour.
//
// Cost: nothing at all while closed (no hook, no signal but the two key
// bindings). While open, a window's picture is drawn again only after that
// window reported damage, and only its rectangle is repainted; moving the
// selection repaints the two frames.
#include "kite-finger.hpp"
#include "kite-pen.hpp"
#include "kite-preview.hpp"

#include <wayfire/core.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/output.hpp>
#include <wayfire/per-output-plugin.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/input-grab.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/common/util.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/scene-input.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/util.hpp>
#include <wayfire/window-manager.hpp>
#include <wayfire/workarea.hpp>
#include <wayfire/workspace-set.hpp>

#include <linux/input-event-codes.h>

#include <algorithm>
#include <memory>
#include <vector>

namespace kite
{
namespace
{
constexpr int CARD_PAD  = 12;  // card edge to the items
constexpr int ITEM_PAD  = 8;   // item edge (the frame) to its contents
constexpr int ITEM_GAP  = 4;   // between items
constexpr int TITLE_H   = 20;  // the icon and title row
constexpr int TITLE_GAP = 8;   // title row to the picture
constexpr int ICON      = 16;
constexpr int SHADOW    = preview::CARD_SHADOW_ROOM; // room around the card for its shadow
constexpr int MARGIN    = 32;  // the card keeps this far from the work area's edges
constexpr int CARD_RADIUS  = 12;
constexpr int FRAME_RADIUS = 8;
constexpr int PIC_RADIUS   = 4;
constexpr int FADE_MS = 100;
constexpr float MINIMISED_VEIL = 0.55f; // a minimised window's picture, faded towards the card
constexpr int FOOT_H = 28;        // the line with the chosen window's whole title
constexpr int FOOT_MIN_W = 480;   // the card is at least this wide when it has one
}

class switcher_output_t : public wf::keyboard_interaction_t, public wf::pointer_interaction_t,
    public wf::touch_interaction_t
{
  public:
    explicit switcher_output_t(wf::output_t *output) : output(output)
    {
        grab = std::make_unique<wf::input_grab_t>("kite-switcher", output, this, this, this);
        grab_interface.cancel = [this] () { finish(false); };
        output->add_key(next_key, &on_next);
        output->add_key(prev_key, &on_prev);
        accent.set_callback([this] ()
        {
            frame_dirty = true;
            damage_all();
        });
        // Dark or light (the shell's theme engine writes these): the card is
        // drawn again once, at the next frame, if it is open; else when it
        // next opens.
        auto restyle = [this] ()
        {
            base_dirty = true;
            foot_dirty = true;
            damage_all();
        };
        pen.land = [this] (const wf::scene::node_ptr& node, uint32_t)
        {
            // Under the tip is the grab, which covers this screen while the
            // card is up (the on-screen keyboard is over it), so not an app.
            auto over = node ? dynamic_cast<wf::scene::grab_node_t*>(node.get()) : nullptr;
            pen_on    = target_at_cursor();
            return (state == OPEN) && over &&
                   (&over->pointer_interaction() == static_cast<wf::pointer_interaction_t*>(this));
        };
        pen.move = [] (uint32_t) {};
        pen.lift = [this] (uint32_t, bool lost)
        {
            // On the lift, so that the window that comes up is not there under
            // a pressed pen; and only on what it was pressed on.
            if (!lost && (state == OPEN) && (pen_on == target_at_cursor()))
            {
                go_to(pen_on);
            }
        };
        card_color.set_callback(restyle);
        text_color.set_callback(restyle);
        font.set_callback(restyle);
    }

    ~switcher_output_t()
    {
        if (state != CLOSED)
        {
            finish(false);
        }

        drop_card();
        output->rem_binding(&on_next);
        output->rem_binding(&on_prev);
    }

    // ------------------------------------------------------------ actions --

    // Opens the card (or moves along it): DIR +1 forward, -1 back.
    bool step_or_open(int dir, bool by_ipc)
    {
        if ((state == PENDING) || (state == OPEN))
        {
            move(dir);
            return true;
        }

        if (!output->activate_plugin(&grab_interface))
        {
            return false;
        }

        on_unmapped.disconnect();
        drop_card();
        state = CLOSED;
        collect();
        if (items.empty())
        {
            output->deactivate_plugin(&grab_interface);
            return false;
        }

        const int n = items.size();
        selected = (n == 1) ? 0 : ((dir > 0) ? 1 : n - 1);
        grab->grab_input(wf::scene::layer::OVERLAY);
        if (!by_ipc)
        {
            mods = held_mods & wf::get_core().seat->get_keyboard_modifiers();
        } else
        {
            mods = 0;
        }

        wf::get_core().connect(&on_unmapped);
        pen.listen();
        state = PENDING;
        // Shown only if still open after the delay: a quick tap just switches.
        show_timer.set_timeout(std::max(0, (int)show_delay), [this] ()
        {
            if (state == PENDING)
            {
                show_card();
            }
        });
        return true;
    }

    void move(int d)
    {
        if (items.empty())
        {
            return;
        }

        damage_frame();
        const int n = items.size();
        selected = ((selected + d) % n + n) % n;
        damage_frame();
    }

    void commit()
    {
        if ((state == PENDING) || (state == OPEN))
        {
            finish(true);
        }
    }

    void cancel()
    {
        if ((state == PENDING) || (state == OPEN))
        {
            finish(false);
        }
    }

    nlohmann::json state_json() const
    {
        nlohmann::json j;
        j["open"]  = (state == PENDING) || (state == OPEN);
        j["shown"] = (state == OPEN);
        j["selected"] = nullptr;
        j["views"]    = nlohmann::json::array();
        for (size_t i = 0; i < items.size(); i++)
        {
            j["views"].push_back(items[i]->preview->view->get_id());
            if ((int)i == selected)
            {
                j["selected"] = items[i]->preview->view->get_id();
            }
        }

        return j;
    }

  private:
    enum state_t { CLOSED, PENDING, OPEN, CLOSING };

    wf::output_t *output;
    wf::option_wrapper_t<wf::keybinding_t> next_key{"kite-switcher/next"};
    wf::option_wrapper_t<wf::keybinding_t> prev_key{"kite-switcher/prev"};
    wf::option_wrapper_t<wf::color_t> accent{"kite-switcher/accent_color"};
    wf::option_wrapper_t<wf::color_t> card_color{"kite-switcher/card_color"};
    wf::option_wrapper_t<wf::color_t> text_color{"kite-switcher/text_color"};
    wf::option_wrapper_t<std::string> font{"kite-switcher/font"};
    wf::option_wrapper_t<int> max_w{"kite-switcher/preview_max_width"};
    wf::option_wrapper_t<int> max_h{"kite-switcher/preview_max_height"};
    wf::option_wrapper_t<int> show_delay{"kite-switcher/show_delay"};

    wf::plugin_activation_data_t grab_interface = {
        .name = "kite-switcher",
        .capabilities = wf::CAPABILITY_MANAGE_COMPOSITOR,
    };
    std::unique_ptr<wf::input_grab_t> grab;
    state_t state = CLOSED;
    uint32_t mods = 0;
    uint32_t held_mods = 0;
    wf::wl_timer<false> show_timer;

    struct item_t
    {
        std::unique_ptr<preview::view_preview_t> preview;
        wf::geometry_t slot{0, 0, 0, 0};  // the whole item: the frame goes round it
        wf::geometry_t space{0, 0, 0, 0}; // the room for the picture
        wf::geometry_t pic{0, 0, 0, 0};   // the picture, fitted to the window's shape
        wf::signal::connection_t<wf::view_title_changed_signal> on_title;
        wf::signal::connection_t<wf::view_geometry_changed_signal> on_geometry;
    };
    std::vector<std::unique_ptr<item_t>> items;
    int selected = 0;

    // The card.
    std::shared_ptr<preview::card_node_t> node;
    preview::fade_t fade;
    wf::geometry_t card{0, 0, 0, 0};   // the card itself
    wf::geometry_t box{0, 0, 0, 0};    // the card with room for its shadow
    wf::dimensions_t slot_size{0, 0};
    wf::simple_texture_t base_tex, overlay_tex, frame_tex, foot_tex;
    bool base_dirty = true, frame_dirty = true, foot_dirty = true;
    wf::geometry_t foot{0, 0, 0, 0}; // the whole-title line (empty: none)
    float drawn_scale = 0;

    // --------------------------------------------------------- the windows --

    void collect()
    {
        items.clear();
        auto views = output->wset()->get_views(wf::WSET_CURRENT_WORKSPACE | wf::WSET_MAPPED_ONLY);
        std::vector<wayfire_toplevel_view> list;
        for (auto& v : views)
        {
            if (v->parent || (v->role != wf::VIEW_ROLE_TOPLEVEL) || !v->is_mapped())
            {
                continue;
            }

            list.push_back(v);
        }

        // Last used first; minimised windows after all the others (as Windows
        // 11), so Alt+Tab goes to a window on screen, not one just put away.
        std::stable_sort(list.begin(), list.end(), [] (auto& a, auto& b)
        {
            if (a->minimized != b->minimized)
            {
                return !a->minimized;
            }

            return wf::get_focus_timestamp(a) > wf::get_focus_timestamp(b);
        });
        for (auto& v : list)
        {
            auto it = std::make_unique<item_t>();
            auto raw = it.get();
            it->preview = std::make_unique<preview::view_preview_t>(v, [this, raw] ()
            {
                if (node && (state == OPEN))
                {
                    node->damage(raw->pic);
                }
            });
            it->on_title = [this] (auto)
            {
                base_dirty = true;
                foot_dirty = true;
                damage_all();
            };
            it->on_geometry = [this, raw] (auto)
            {
                auto old = raw->pic;
                raw->pic = preview::fit_rect(raw->preview->window_size(), raw->space);
                if (old != raw->pic)
                {
                    base_dirty = true;
                    damage_all();
                }
            };
            v->connect(&it->on_title);
            v->connect(&it->on_geometry);
            items.push_back(std::move(it));
        }
    }

    wf::signal::connection_t<wf::view_unmapped_signal> on_unmapped = [this] (wf::view_unmapped_signal *ev)
    {
        auto it = std::find_if(items.begin(), items.end(),
            [&] (auto& item) { return item->preview->view.get() == ev->view.get(); });
        if (it == items.end())
        {
            return;
        }

        const int index = it - items.begin();
        damage_all();
        items.erase(it);
        if (items.empty())
        {
            if ((state == PENDING) || (state == OPEN))
            {
                finish(false);
            } else
            {
                drop_card();
            }

            return;
        }

        if (selected > index || selected >= (int)items.size())
        {
            selected = std::max(0, selected - 1);
        }

        layout();
        damage_all();
    };

    // ---------------------------------------------------------- the card --

    void layout()
    {
        const auto wa = output->workarea->get_workarea();
        const int avail_w = wa.width - 2 * MARGIN - 2 * CARD_PAD;
        // Room is kept for the whole-title line; it is dropped again below
        // when every title fits.
        const int avail_h = wa.height - 2 * MARGIN - 2 * CARD_PAD - FOOT_H;
        int n  = items.size();
        int pw = 0, ph = 0, cols = 1, rows = 1, iw = 0, ih = 0;
        // Full size in one row; else more rows; else smaller previews.
        for (double s = 1.0; s > 0.2; s -= 0.05)
        {
            pw   = std::max(40, (int)(std::max(80, (int)max_w) * s));
            ph   = std::max(30, (int)(std::max(60, (int)max_h) * s));
            iw   = pw + 2 * ITEM_PAD;
            ih   = ITEM_PAD + TITLE_H + TITLE_GAP + ph + ITEM_PAD;
            cols = std::max(1, std::min(n, (avail_w + ITEM_GAP) / (iw + ITEM_GAP)));
            rows = (n + cols - 1) / cols;
            if (rows * ih + (rows - 1) * ITEM_GAP <= avail_h)
            {
                break;
            }
        }

        // Even the smallest previews do not fit: keep the most recently used
        // windows that do (the list is in last-used order).
        const int max_rows = std::max(1, (avail_h + ITEM_GAP) / (ih + ITEM_GAP));
        if (rows > max_rows)
        {
            n = cols * max_rows;
            items.resize(n);
            selected = std::min(selected, n - 1);
            rows = max_rows;
        }

        slot_size = {iw, ih};
        const int inner_w = cols * iw + (cols - 1) * ITEM_GAP;
        const int inner_h = rows * ih + (rows - 1) * ITEM_GAP;
        const bool with_foot = any_title_cut(iw - 2 * ITEM_PAD);
        card.width  = inner_w + 2 * CARD_PAD;
        if (with_foot)
        {
            card.width = std::max(card.width, std::min(FOOT_MIN_W, avail_w + 2 * CARD_PAD));
        }

        card.height = inner_h + 2 * CARD_PAD + (with_foot ? FOOT_H : 0);
        card.x = wa.x + (wa.width - card.width) / 2;
        card.y = wa.y + (wa.height - card.height) / 2;
        box    = {card.x - SHADOW, card.y - SHADOW, card.width + 2 * SHADOW, card.height + 2 * SHADOW};
        foot   = with_foot ?
            wf::geometry_t{card.x + CARD_PAD, card.y + CARD_PAD + inner_h, card.width - 2 * CARD_PAD, FOOT_H} :
            wf::geometry_t{0, 0, 0, 0};

        const int grid_x = card.x + (card.width - inner_w) / 2;
        for (int i = 0; i < n; i++)
        {
            const int r = i / cols, c = i % cols;
            const int in_row = std::min(cols, n - r * cols);
            // A short last row is centred under the full ones.
            const int row_x = grid_x + (inner_w - (in_row * iw + (in_row - 1) * ITEM_GAP)) / 2;
            auto& it = *items[i];
            it.slot  = {row_x + c * (iw + ITEM_GAP), card.y + CARD_PAD + r * (ih + ITEM_GAP), iw, ih};
            it.space = {it.slot.x + ITEM_PAD, it.slot.y + ITEM_PAD + TITLE_H + TITLE_GAP, pw, ph};
            it.pic   = preview::fit_rect(it.preview->window_size(), it.space);
        }

        base_dirty  = true;
        frame_dirty = true;
        foot_dirty  = true;
    }

    // Whether any title is wider than the room above its picture (ROOM, less
    // the icon's place), so the whole-title line is needed.
    bool any_title_cut(int room)
    {
        auto surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 1, 1);
        auto cr = cairo_create(surface);
        bool cut = false;
        for (auto& it : items)
        {
            auto layout = preview::text_layout(cr, font, it->preview->view->get_title(), room - (ICON + 8));
            cut = pango_layout_is_ellipsized(layout);
            g_object_unref(layout);
            if (cut)
            {
                break;
            }
        }

        cairo_destroy(cr);
        cairo_surface_destroy(surface);
        return cut;
    }

    void show_card()
    {
        layout();
        node = std::make_shared<preview::card_node_t>();
        node->bbox  = [this] () { return box; };
        node->paint = [this] (const wf::render_target_t& t, const wf::region_t& d) { paint(t, d); };
        wf::scene::add_front(output->node_for_layer(wf::scene::layer::OVERLAY), node);
        state = OPEN;
        fade.set(0.0, 0);
        fade.set(1.0, FADE_MS);
        start_fade_hook();
        damage_all();
    }

    void drop_card()
    {
        stop_fade_hook();
        if (node)
        {
            damage_all();
            wf::scene::remove_child(node);
            node = nullptr;
        }

        base_tex.release();
        overlay_tex.release();
        frame_tex.release();
        foot_tex.release();
        drawn_scale = 0;
        if (state == CLOSING)
        {
            state = CLOSED;
            items.clear();
        }
    }

    // Ends a switch: ACTIVATE goes to the chosen window.
    void finish(bool activate)
    {
        show_timer.disconnect();
        pen.stop();
        finger = -1;
        wayfire_toplevel_view target = nullptr;
        if (activate && (selected >= 0) && (selected < (int)items.size()))
        {
            target = items[selected]->preview->view;
        }

        if (target)
        {
            wf::get_core().default_wm->focus_raise_view(target, true);
        }

        if (grab->is_grabbed())
        {
            // With a pen near core would keep the grab's node as the pointer's
            // focus, and use it after this screen or this plug-in has gone.
            wf::get_core().transfer_grab(kite::pen::idle_node());
            grab->ungrab_input();
        }

        output->deactivate_plugin(&grab_interface);
        on_unmapped.disconnect();
        if (node && (state == OPEN))
        {
            // Fade out; the pictures stay still meanwhile.
            state = CLOSING;
            for (auto& it : items)
            {
                it->on_title.disconnect();
                it->on_geometry.disconnect();
            }

            wf::get_core().connect(&on_unmapped);
            fade.set(0.0, FADE_MS);
            start_fade_hook();
        } else
        {
            state = CLOSED;
            items.clear();
            drop_card();
        }
    }

    wf::effect_hook_t fade_hook = [this] ()
    {
        damage_all();
        if (!fade.running())
        {
            stop_fade_hook();
            if (state == CLOSING)
            {
                // Not inside the hook itself.
                idle_drop.run_once([this] ()
                {
                    if (state == CLOSING)
                    {
                        on_unmapped.disconnect();
                        drop_card();
                    }
                });
            }
        }
    };
    bool hook_on = false;
    wf::wl_idle_call idle_drop;

    void start_fade_hook()
    {
        if (!hook_on)
        {
            output->render->add_effect(&fade_hook, wf::OUTPUT_EFFECT_PRE);
            hook_on = true;
        }

        output->render->schedule_redraw();
    }

    void stop_fade_hook()
    {
        if (hook_on)
        {
            output->render->rem_effect(&fade_hook);
            hook_on = false;
        }
    }

    void damage_all()
    {
        if (node)
        {
            node->damage(box);
        }
    }

    void damage_frame()
    {
        if (node && (selected >= 0) && (selected < (int)items.size()))
        {
            node->damage(items[selected]->slot);
        }

        foot_dirty = true;
        if (node && (foot.width > 0))
        {
            node->damage(foot);
        }
    }

    // ------------------------------------------------------------ drawing --

    void draw_base(float scale)
    {
        preview::canvas_t cv(box.width, box.height, scale);
        auto cr = cv.cr;
        cairo_translate(cr, -box.x, -box.y);
        const wf::color_t surface = card_color;
        preview::card_shadow(cr, card.x, card.y, card.width, card.height, CARD_RADIUS, scale,
            preview::is_dark(surface));
        // Clear the shadow from under the card: the card is see-through.
        cairo_set_operator(cr, CAIRO_OPERATOR_CLEAR);
        preview::rounded_rect(cr, card.x, card.y, card.width, card.height, CARD_RADIUS);
        cairo_fill(cr);
        cairo_set_operator(cr, CAIRO_OPERATOR_OVER);
        preview::set_source(cr, surface);
        preview::rounded_rect(cr, card.x, card.y, card.width, card.height, CARD_RADIUS);
        cairo_fill(cr);
        preview::set_ink(cr, surface, 0.10, 0.08); // the card's line
        cairo_set_line_width(cr, 1.0);
        preview::rounded_rect(cr, card.x + 0.5, card.y + 0.5, card.width - 1, card.height - 1,
            CARD_RADIUS - 0.5);
        cairo_stroke(cr);

        for (auto& it : items)
        {
            auto view = it->preview->view;
            double x  = it->slot.x + ITEM_PAD;
            const double cy = it->slot.y + ITEM_PAD + TITLE_H / 2.0;
            if (preview::draw_icon(cr, view->get_app_id(), x, cy - ICON / 2.0, ICON, scale))
            {
                x += ICON + 8;
            }

            const int max_text = it->slot.x + it->slot.width - ITEM_PAD - (int)x;
            preview::draw_text(cr, font, view->get_title(), x, cy, max_text, text_color);
        }

        cv.upload(base_tex);
    }

    // Rounds the pictures' corners (card-coloured corners over them) and
    // gives them a hairline edge, so a white window on the light card (or a
    // dark one on the dark card) still has a shape.
    void draw_overlay(float scale)
    {
        preview::canvas_t cv(box.width, box.height, scale);
        auto cr = cv.cr;
        cairo_translate(cr, -box.x, -box.y);
        for (auto& it : items)
        {
            const auto& p = it->pic;
            if ((p.width <= 0) || (p.height <= 0))
            {
                continue;
            }

            cairo_set_fill_rule(cr, CAIRO_FILL_RULE_EVEN_ODD);
            cairo_rectangle(cr, p.x, p.y, p.width, p.height);
            preview::rounded_rect(cr, p.x, p.y, p.width, p.height, PIC_RADIUS);
            const wf::color_t c = card_color;
            cairo_set_source_rgba(cr, c.r, c.g, c.b, 1.0);
            cairo_fill(cr);
            cairo_set_fill_rule(cr, CAIRO_FILL_RULE_WINDING);
            preview::set_ink(cr, c, 0.08, 0.10); // a dark window on the dark card keeps its shape
            cairo_set_line_width(cr, 1.0);
            preview::rounded_rect(cr, p.x + 0.5, p.y + 0.5, p.width - 1, p.height - 1, PIC_RADIUS - 0.5);
            cairo_stroke(cr);
        }

        cv.upload(overlay_tex);
    }

    // The chosen window's whole title, centred along the bottom of the card,
    // cut in the middle only if it is wider than the card.
    void draw_foot(float scale)
    {
        preview::canvas_t cv(foot.width, foot.height, scale);
        auto cr = cv.cr;
        if ((selected >= 0) && (selected < (int)items.size()))
        {
            auto layout = preview::text_layout(cr, font, items[selected]->preview->view->get_title(),
                foot.width - 2 * ITEM_PAD);
            int tw, th;
            pango_layout_get_pixel_size(layout, &tw, &th);
            preview::set_source(cr, text_color);
            cairo_move_to(cr, (foot.width - tw) / 2.0, (foot.height - th) / 2.0 + 2);
            pango_cairo_show_layout(cr, layout);
            g_object_unref(layout);
        }

        cv.upload(foot_tex);
    }

    void draw_frame(float scale)
    {
        preview::canvas_t cv(slot_size.width, slot_size.height, scale);
        auto cr = cv.cr;
        preview::set_source(cr, accent);
        cairo_set_line_width(cr, 2.0);
        preview::rounded_rect(cr, 1, 1, slot_size.width - 2, slot_size.height - 2, FRAME_RADIUS - 1);
        cairo_stroke(cr);
        cv.upload(frame_tex);
    }

    void paint(const wf::render_target_t& target, const wf::region_t& damage)
    {
        const float alpha = fade.value();
        if (alpha <= 0.0f)
        {
            return;
        }

        if (drawn_scale != target.scale)
        {
            base_dirty  = true;
            frame_dirty = true;
            foot_dirty  = true;
            drawn_scale = target.scale;
        }

        if (foot_dirty && (foot.width > 0))
        {
            draw_foot(target.scale);
            foot_dirty = false;
        }

        if (base_dirty)
        {
            draw_base(target.scale);
            draw_overlay(target.scale);
            base_dirty = false;
        }

        if (frame_dirty)
        {
            draw_frame(target.scale);
            frame_dirty = false;
        }

        preview::draw_texture(base_tex, target, box, damage, alpha);
        for (auto& it : items)
        {
            wf::region_t d = damage & it->pic;
            if (!d.empty())
            {
                it->preview->draw(target, it->pic, d, alpha);
                if (it->preview->view->minimized)
                {
                    preview::veil(target, it->pic, d, card_color, alpha * MINIMISED_VEIL);
                }
            }
        }

        preview::draw_texture(overlay_tex, target, box, damage, alpha);
        if (foot.width > 0)
        {
            preview::draw_texture(foot_tex, target, foot, damage, alpha);
        }

        if ((selected >= 0) && (selected < (int)items.size()))
        {
            preview::draw_texture(frame_tex, target, items[selected]->slot, damage, alpha);
        }
    }

    // ------------------------------------------------------------- input --

    wf::key_callback on_next = [this] (const wf::keybinding_t& kb)
    {
        held_mods = kb.get_modifiers();
        return step_or_open(1, false);
    };

    wf::key_callback on_prev = [this] (const wf::keybinding_t& kb)
    {
        held_mods = kb.get_modifiers();
        return step_or_open(-1, false);
    };

    int cols() const
    {
        int c = 0;
        for (auto& it : items)
        {
            if (it->slot.y == items.front()->slot.y)
            {
                c++;
            }
        }

        return std::max(1, c);
    }

    void handle_keyboard_key(wf::seat_t*, wlr_keyboard_key_event ev) override
    {
        if ((state != PENDING) && (state != OPEN))
        {
            return;
        }

        if (ev.state == WL_KEYBOARD_KEY_STATE_RELEASED)
        {
            const uint32_t mod = wf::get_core().seat->modifier_from_keycode(ev.keycode);
            if (mods && (mod & mods))
            {
                commit();
            }

            return;
        }

        switch (ev.keycode)
        {
          case KEY_ESC:
            cancel();
            break;

          case KEY_ENTER:
          case KEY_KPENTER:
          case KEY_SPACE:
            commit();
            break;

          case KEY_RIGHT:
            move(1);
            break;

          case KEY_LEFT:
            move(-1);
            break;

          case KEY_DOWN:
            move_row(1);
            break;

          case KEY_UP:
            move_row(-1);
            break;

          case KEY_DELETE:
            if ((selected >= 0) && (selected < (int)items.size()))
            {
                items[selected]->preview->view->close();
            }

            break;

          default:
            break;
        }
    }

    void move_row(int d)
    {
        const int n = items.size(), c = cols();
        if (n <= c)
        {
            return;
        }

        int next = selected + d * c;
        if ((next >= 0) && (next < n))
        {
            damage_frame();
            selected = next;
            damage_frame();
        }
    }

    void handle_pointer_button(const wlr_pointer_button_event& ev) override
    {
        if ((ev.state != WL_POINTER_BUTTON_STATE_PRESSED) || (ev.button != BTN_LEFT))
        {
            return;
        }

        go_to(target_at_cursor());
    }

    // What a click or a tap at the cursor is for: a window's id, OFF_CARD, or
    // ON_CARD (the card between the windows: nothing).
    enum : int64_t { ON_CARD = -1, OFF_CARD = -2 };

    int64_t target_at_cursor() const
    {
        return target_at(wf::get_core().get_cursor_position());
    }

    int64_t target_at(wf::pointf_t at) const
    {
        auto og = output->get_layout_geometry();
        wf::point_t p{(int)at.x - og.x, (int)at.y - og.y};
        for (auto& it : items)
        {
            if (it->slot & p)
            {
                return it->preview->view->get_id();
            }
        }

        return (card & p) ? ON_CARD : OFF_CARD;
    }

    void go_to(int64_t target)
    {
        if (state != OPEN)
        {
            return;
        }

        if (target == OFF_CARD)
        {
            cancel();
            return;
        }

        for (size_t i = 0; i < items.size(); i++)
        {
            if ((int64_t)items[i]->preview->view->get_id() == target)
            {
                selected = i;
                commit();
                return;
            }
        }
    }

    // A finger (its places are the layout's: the grab's node lies in the scene
    // itself). Not one that was down before the card came, nor a second one.
    int finger = -1;
    int64_t finger_on = ON_CARD;
    wf::pointf_t finger_at{0, 0};

    void handle_touch_down(uint32_t, int id, wf::pointf_t at) override
    {
        if (!kite::finger::on_screen(finger) && (state == OPEN))
        {
            finger    = id;
            finger_at = at;
            finger_on = target_at(at);
        }
    }

    void handle_touch_motion(uint32_t, int id, wf::pointf_t at) override
    {
        if (id == finger)
        {
            finger_at = at;
        }
    }

    void handle_touch_up(uint32_t, int id, wf::pointf_t) override
    {
        if (id != finger)
        {
            return;
        }

        finger = -1;
        if (!kite::finger::on_screen(id) && (finger_on == target_at(finger_at)))
        {
            go_to(finger_on);
        }
    }

    kite::pen::pen_t pen; // listens while the card is up or about to be
    int64_t pen_on = ON_CARD;
};

class kite_switcher_t : public wf::plugin_interface_t, public wf::per_output_tracker_mixin_t<>
{
  public:
    void init() override
    {
        init_output_tracking();
        ipc->register_method("kite-switcher/next", [this] (auto) { return call(1); });
        ipc->register_method("kite-switcher/prev", [this] (auto) { return call(-1); });
        ipc->register_method("kite-switcher/commit", [this] (auto)
        {
            if (auto s = active())
            {
                s->commit();
                return s->state_json();
            }

            return wf::ipc::json_error("no output");
        });
        ipc->register_method("kite-switcher/cancel", [this] (auto)
        {
            if (auto s = active())
            {
                s->cancel();
                return s->state_json();
            }

            return wf::ipc::json_error("no output");
        });
        ipc->register_method("kite-switcher/state", [this] (auto)
        {
            if (auto s = active())
            {
                return s->state_json();
            }

            return wf::ipc::json_error("no output");
        });
    }

    void fini() override
    {
        for (auto m : {"next", "prev", "commit", "cancel", "state"})
        {
            ipc->unregister_method(std::string("kite-switcher/") + m);
        }

        fini_output_tracking();
        outputs.clear();
    }

    void handle_new_output(wf::output_t *output) override
    {
        outputs[output] = std::make_unique<switcher_output_t>(output);
    }

    void handle_output_removed(wf::output_t *output) override
    {
        outputs.erase(output);
    }

  private:
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::map<wf::output_t*, std::unique_ptr<switcher_output_t>> outputs;

    switcher_output_t *active()
    {
        auto it = outputs.find(wf::get_core().seat->get_active_output());
        return it == outputs.end() ? nullptr : it->second.get();
    }

    nlohmann::json call(int dir)
    {
        auto s = active();
        if (!s)
        {
            return wf::ipc::json_error("no output");
        }

        s->step_or_open(dir, true);
        return s->state_json();
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_switcher_t);
