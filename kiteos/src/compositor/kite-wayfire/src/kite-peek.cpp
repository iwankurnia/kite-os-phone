// kite-peek: the pop-up above a taskbar button, drawn by the compositor
// because a Wayland panel cannot get pictures of other windows.
//
// As Windows 11 (and KiteOS's X11 taskbar pop-up before it): a light grey
// card just above the button, centred on it and kept on the screen, with one
// tile per window: its app icon and title at the top, a live preview 120 px
// high and 160 to 264 px wide by the window's shape. A tile turns grey under
// the pointer and shows a close button; a click goes to that window (restoring
// it if minimised) and closes the pop-up; a middle click closes the window.
// Resting on a tile for 300 ms peeks: the window is shown at its place in
// front of the others, which fade away, and everything is put back when the
// pointer leaves without a click. Minimised windows are dimmed.
//
// Many windows: the previews shrink together down to S_MIN of their size;
// when even that does not fit across the screen, the card becomes a list of
// titles (icon, title, close button; resting on a row still peeks), in as many
// columns as the room above the button needs. It never leaves the screen: a
// list that would not fit even in narrow columns shows the first windows only.
//
// A pen points and taps here as a mouse does (kite-pen.hpp; 2026-12-23): near
// the card it keeps it open and shows a tile's close button, a tap goes to the
// window or closes it, and a tap anywhere else closes the pop-up.
//
// A finger's taps do the same (2026-12-24). It lights a tile only while it is
// on it, and does not peek. After closing a window with it the card stays a
// moment longer (FINGER_STAY_MS), as nothing points at it to keep it.
//
// Only the card itself takes the pointer, never its shadow (which reaches over
// the taskbar), so the buttons next to the one it belongs to stay clickable.
//
// The pop-up closes 300 ms after the pointer has left both the button (the
// shell says so with kite-peek/hide) and the card, at once on a click
// anywhere else, and when its last window closes.
//
// IPC (wayfire's ipc plug-in; coordinates are output-local, logical pixels):
//   kite-peek/show   {"view_ids": [ids], "anchor": {"x","y","width","height"},
//                     "output": name (optional, default the focused output),
//                     "labels": {"id": "Desktop 2", ...} (optional: drawn after
//                     that window's title in a muted colour, "Title · Desktop 2",
//                     for the taskbar's windows on another desktop)}
//                    shows or updates the pop-up; answers {"result": "ok",
//                    "view_ids": [ids shown]}. Calling it again cancels a hide
//                    that is waiting out its grace time.
//   kite-peek/hide   {"now": bool (optional)}: hides after the grace time (not
//                    while the pointer is on the card), or at once
//   kite-peek/watch  {}: this connection then receives the events
//                    {"event": "kite-peek/clicked", "view_id": id} and
//                    {"event": "kite-peek/closed"}
//   kite-peek/state  {"shown", "view_ids", "hovered", "peeking" (ids or null),
//                    "tiles": [{"view_id", "x", "y", "width", "height", "close": {...}}]}
//
// Dark mode (0.5.9): card_color and text_color are written by the shell's
// theme engine and apply live; the card's line, the hovered tile (lighter on
// a dark card), the pictures' hairlines, the muted desktop labels and the
// shadow follow the card colour. The close button stays red under the pointer.
//
// Cost: nothing while hidden (no hook, no signal). While shown, a preview is
// drawn again only after its window reported damage; a fade runs a
// pre-render hook only while it lasts.
#include "kite-finger.hpp"
#include "kite-pen.hpp"
#include "kite-preview.hpp"

#include <wayfire/core.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/scene-input.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/util.hpp>
#include <wayfire/view-helpers.hpp>
#include <wayfire/view-transform.hpp>
#include <wayfire/window-manager.hpp>
#include <wayfire/workspace-set.hpp>

#include <linux/input-event-codes.h>

#include <algorithm>
#include <cstdlib>
#include <map>
#include <memory>
#include <set>
#include <vector>

namespace kite
{
namespace
{
constexpr int CARD_PAD  = 6;   // card edge to the tiles
constexpr int TILE_PAD  = 8;   // tile edge to its contents
constexpr int TILE_GAP  = 2;
constexpr int TITLE_H   = 20;
constexpr int TITLE_GAP = 8;
constexpr int ICON      = 16;
constexpr int CLOSE     = 20;  // the close button, square
constexpr int SHADOW    = preview::CARD_SHADOW_ROOM;
constexpr int GAP       = 8;   // between the button and the card
constexpr int EDGE      = 8;   // the card keeps this far from the screen's edges
constexpr int CARD_RADIUS  = 8;
constexpr int TILE_RADIUS  = 6;
constexpr int CLOSE_RADIUS = 4;
constexpr int PIC_RADIUS   = 4;
constexpr int FADE_MS = 100;
constexpr int PEEK_FADE_MS = 150;
constexpr int FINGER_STAY_MS = 3000;
constexpr float MINIMISED_VEIL = 0.55f; // a minimised window's picture, faded towards the card
// The previews shrink to this share of their size, no further: below it the
// titles are a few letters each and the pictures too small to tell apart.
constexpr double S_MIN = 0.6;
// The list of titles: a row's height, a column's width and the narrowest a
// column may get when many columns are needed.
constexpr int ROW_H = TILE_PAD + TITLE_H + TILE_PAD;
constexpr int LIST_W     = 320;
constexpr int LIST_MIN_W = 200;
}

// The card, which takes a finger too (a class of its own: the plug-ins share
// card_node_t's code when they are loaded together, so it keeps its shape).
class peek_card_t : public preview::card_node_t
{
  public:
    wf::touch_interaction_t *touch = nullptr;

    wf::touch_interaction_t& touch_interaction() override
    {
        return touch ? *touch : node_t::touch_interaction();
    }
};

class kite_peek_t : public wf::plugin_interface_t, public wf::pointer_interaction_t,
    public wf::touch_interaction_t
{
  public:
    void init() override
    {
        ipc->register_method("kite-peek/show", on_show);
        ipc->register_method("kite-peek/hide", on_hide);
        ipc->register_method("kite-peek/watch", on_watch);
        ipc->register_method("kite-peek/state", [this] (auto) { return state_json(); });
        ipc->connect(&on_client_gone);
        wf::get_core().output_layout->connect(&on_output_removed);
        // Dark or light (the shell's theme engine writes these): the card is
        // drawn again once, at the next frame, if it is shown.
        auto restyle = [this] ()
        {
            base_dirty   = true;
            shadow_dirty = true; // stronger on a dark card
            if (node && !closing)
            {
                damage_all();
            }
        };
        pen.land  = [this] (const wf::scene::node_ptr& under, uint32_t ms) { return pen_lands(under, ms); };
        pen.move  = [] (uint32_t) {}; // pen_near() saw it
        pen.lift  = [this] (uint32_t ms, bool lost) { pen_lifts(ms, lost); };
        pen.hover = [this] (uint32_t ms, bool away) { pen_near(!away && on_card(kite::pen::node_under), ms); };
        card_color.set_callback(restyle);
        text_color.set_callback(restyle);
        font.set_callback(restyle);
    }

    void fini() override
    {
        hide(true, false);
        end_peek(false);
        drop_peek_layer();
        for (auto m : {"show", "hide", "watch", "state"})
        {
            ipc->unregister_method(std::string("kite-peek/") + m);
        }

        watchers.clear();
    }

  private:
    wf::option_wrapper_t<wf::color_t> card_color{"kite-peek/card_color"};
    wf::option_wrapper_t<wf::color_t> text_color{"kite-peek/text_color"};
    wf::option_wrapper_t<std::string> font{"kite-peek/font"};
    wf::option_wrapper_t<int> preview_height{"kite-peek/preview_height"};
    wf::option_wrapper_t<int> min_width{"kite-peek/preview_min_width"};
    wf::option_wrapper_t<int> max_width{"kite-peek/preview_max_width"};
    wf::option_wrapper_t<int> hide_delay{"kite-peek/hide_delay"};
    wf::option_wrapper_t<int> peek_delay{"kite-peek/peek_delay"};

    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> ipc;
    std::set<wf::ipc::client_interface_t*> watchers;

    struct tile_t
    {
        std::unique_ptr<preview::view_preview_t> preview;
        wf::geometry_t tile{0, 0, 0, 0};
        wf::geometry_t space{0, 0, 0, 0};
        wf::geometry_t pic{0, 0, 0, 0};
        wf::geometry_t close{0, 0, 0, 0};
        wf::signal::connection_t<wf::view_title_changed_signal> on_title;
        wf::signal::connection_t<wf::view_geometry_changed_signal> on_geometry;
    };

    wf::output_t *output = nullptr; // where the card is (or was last)
    std::vector<std::unique_ptr<tile_t>> tiles;
    std::vector<wayfire_toplevel_view> requested; // what the shell asked for
    std::map<uint32_t, std::string> labels;       // view id -> what follows its title
    bool list_mode = false;
    wf::geometry_t anchor{0, 0, 0, 0};
    std::shared_ptr<preview::card_node_t> node;
    bool closing = false;
    preview::fade_t fade;
    wf::geometry_t card{0, 0, 0, 0}, box{0, 0, 0, 0};
    wf::simple_texture_t shadow_tex, base_tex, overlay_tex;
    bool base_dirty = true, shadow_dirty = true;
    float drawn_scale = 0;

    int hovered = -1;
    bool close_hovered = false;
    int pressed = -1;
    bool pressed_close = false;
    bool inside = false;
    wf::wl_timer<false> hide_timer, peek_timer;
    wf::wl_idle_call idle;

    // ---------------------------------------------------------------- IPC --

    wf::ipc::method_callback on_show = [this] (nlohmann::json data)
    {
        WFJSON_EXPECT_FIELD(data, "view_ids", array);
        WFJSON_EXPECT_FIELD(data, "anchor", object);
        auto& a = data["anchor"];
        for (auto f : {"x", "y", "width", "height"})
        {
            if (!a.count(f) || !a[f].is_number())
            {
                return wf::ipc::json_error(std::string("anchor needs a number \"") + f + "\"");
            }
        }

        wf::output_t *out = wf::get_core().seat->get_active_output();
        if (data.count("output"))
        {
            out = nullptr;
            for (auto o : wf::get_core().output_layout->get_outputs())
            {
                if ((data["output"].is_string() && (o->to_string() == data["output"].get<std::string>())) ||
                    (data["output"].is_number() && ((int)o->get_id() == data["output"].get<int>())))
                {
                    out = o;
                }
            }
        }

        if (!out)
        {
            return wf::ipc::json_error("no such output");
        }

        std::vector<wayfire_toplevel_view> views;
        for (auto& id : data["view_ids"])
        {
            if (!id.is_number_integer())
            {
                continue;
            }

            for (auto& v : wf::get_core().get_all_views())
            {
                auto t = wf::toplevel_cast(v);
                if (t && (v->get_id() == id.get<uint32_t>()) && v->is_mapped() &&
                    (std::find(views.begin(), views.end(), t) == views.end()))
                {
                    views.push_back(t);
                }
            }
        }

        std::map<uint32_t, std::string> new_labels;
        if (data.count("labels") && data["labels"].is_object())
        {
            for (auto& [key, value] : data["labels"].items())
            {
                char *end = nullptr;
                const unsigned long id = std::strtoul(key.c_str(), &end, 10);
                if (value.is_string() && end && !*end && !value.get<std::string>().empty())
                {
                    new_labels[(uint32_t)id] = value.get<std::string>();
                }
            }
        }

        if (new_labels != labels)
        {
            labels = std::move(new_labels);
            base_dirty = true;
            if (node && !closing)
            {
                damage_all();
            }
        }

        wf::geometry_t anc{(int)a["x"].get<double>(), (int)a["y"].get<double>(),
            std::max(1, (int)a["width"].get<double>()), std::max(1, (int)a["height"].get<double>())};
        show(out, views, anc);
        auto r = wf::ipc::json_ok();
        r["view_ids"] = nlohmann::json::array();
        for (auto& t : tiles)
        {
            r["view_ids"].push_back(t->preview->view->get_id());
        }

        return r;
    };

    wf::ipc::method_callback on_hide = [this] (nlohmann::json data)
    {
        const bool now = data.count("now") && data["now"].is_boolean() && data["now"].get<bool>();
        if (now)
        {
            hide(true, true);
        } else if (!inside)
        {
            schedule_hide();
        }

        return wf::ipc::json_ok();
    };

    wf::ipc::method_callback_full on_watch = [this] (nlohmann::json, wf::ipc::client_interface_t *client)
    {
        if (client)
        {
            watchers.insert(client);
        }

        return wf::ipc::json_ok();
    };

    wf::signal::connection_t<wf::ipc::client_disconnected_signal> on_client_gone =
        [this] (wf::ipc::client_disconnected_signal *ev) { watchers.erase(ev->client); };

    void emit(nlohmann::json event)
    {
        for (auto c : watchers)
        {
            c->send_json(event);
        }
    }

    nlohmann::json state_json() const
    {
        nlohmann::json j;
        j["shown"]    = node && !closing;
        j["view_ids"] = nlohmann::json::array();
        if (node && !closing)
        {
            for (auto& t : tiles)
            {
                j["view_ids"].push_back(t->preview->view->get_id());
            }
        }

        j["hovered"] = (node && !closing && (hovered >= 0) && (hovered < (int)tiles.size())) ?
            nlohmann::json(tiles[hovered]->preview->view->get_id()) : nlohmann::json(nullptr);
        j["peeking"] = peek_target ? nlohmann::json(peek_target->get_id()) : nlohmann::json(nullptr);
        // Where each tile and its close button are (output-local), for tests.
        j["tiles"] = nlohmann::json::array();
        if (node && !closing)
        {
            for (auto& t : tiles)
            {
                j["tiles"].push_back({{"view_id", t->preview->view->get_id()},
                    {"x", t->tile.x}, {"y", t->tile.y}, {"width", t->tile.width}, {"height", t->tile.height},
                    {"close", {{"x", t->close.x}, {"y", t->close.y}, {"width", t->close.width},
                        {"height", t->close.height}}}});
            }
        }

        return j;
    }

    // ----------------------------------------------------------- the card --

    void show(wf::output_t *out, const std::vector<wayfire_toplevel_view>& views, wf::geometry_t anc)
    {
        hide_timer.disconnect();
        if (views.empty())
        {
            hide(true, true);
            return;
        }

        bool same = node && !closing && (out == output) && (views == requested);

        if (same && (anc == anchor))
        {
            return;
        }

        if (node && (out != output))
        {
            hide(true, false);
        }

        if (!same)
        {
            end_peek(true);
            peek_timer.disconnect();
            hovered = -1;
            pressed = -1;
            tiles.clear();
            requested = views;
            for (auto& v : views)
            {
                add_tile(v);
            }
        }

        if (node)
        {
            damage_all();
        }

        output = out;
        anchor = anc;
        layout();
        if (!node || closing)
        {
            if (!node)
            {
                auto made   = std::make_shared<peek_card_t>();
                made->touch = this;
                node = made;
                node->bbox    = [this] () { return box; };
                node->paint   = [this] (const wf::render_target_t& t, const wf::region_t& d) { paint(t, d); };
                node->pointer = this;
                // The card only: its shadow reaches over the taskbar, whose
                // buttons must keep working while the card is up.
                node->accepts = [this] (wf::pointf_t p) { return card & p; };
                wf::scene::add_front(output->node_for_layer(wf::scene::layer::OVERLAY), node);
                fade.set(0.0, 0);
            }

            closing = false;
            fade.set(1.0, FADE_MS);
            start_hook();
            wf::get_core().connect(&on_unmapped);
            wf::get_core().connect(&on_any_button);
            wf::get_core().connect(&on_any_finger);
            pen.listen();
        }

        damage_all();
    }

    void add_tile(wayfire_toplevel_view v)
    {
        auto t   = std::make_unique<tile_t>();
        auto raw = t.get();
        t->preview = std::make_unique<preview::view_preview_t>(v, [this, raw] ()
        {
            if (node && !closing)
            {
                node->damage(raw->pic);
            }
        });
        t->on_title = [this] (auto)
        {
            base_dirty = true;
            damage_all();
        };
        t->on_geometry = [this] (auto)
        {
            if (node && !closing)
            {
                damage_all();
                layout();
                damage_all();
            }
        };
        v->connect(&t->on_title);
        v->connect(&t->on_geometry);
        tiles.push_back(std::move(t));
    }

    // Starts closing; NOW skips the fade, EMIT_CLOSED tells the watchers.
    void hide(bool now, bool emit_closed)
    {
        hide_timer.disconnect();
        peek_timer.disconnect();
        if (!node)
        {
            return;
        }

        const bool was_open = !closing;
        end_peek(!now);
        on_any_button.disconnect();
        on_any_finger.disconnect();
        finger = -1;
        pen.stop();
        hovered = -1;
        pressed = -1;
        inside  = false;
        if (now)
        {
            drop_card();
        } else if (!closing)
        {
            closing = true;
            fade.set(0.0, FADE_MS);
            start_hook();
        }

        if (was_open && emit_closed)
        {
            emit({{"event", "kite-peek/closed"}});
        }
    }

    void schedule_hide(int at_least = 0)
    {
        if (!node || closing)
        {
            return;
        }

        hide_timer.set_timeout(std::max(at_least, (int)hide_delay), [this] ()
        {
            if (!inside)
            {
                hide(false, true);
            }
        });
    }

    void drop_card()
    {
        if (node)
        {
            damage_all();
            wf::scene::remove_child(node);
            node = nullptr;
        }

        on_unmapped.disconnect();
        on_any_button.disconnect();
        on_any_finger.disconnect();
        finger = -1;
        pen.stop();
        closing = false;
        tiles.clear();
        requested.clear();
        shadow_tex.release();
        base_tex.release();
        overlay_tex.release();
        drawn_scale = 0;
        maybe_stop_hook();
    }

    void layout()
    {
        const auto og = output->get_relative_geometry();
        const int n   = tiles.size();
        const int avail_w = og.width - 2 * EDGE;
        std::vector<int> widths(n);
        int ph = 0, total = 0;
        bool fits = false;
        for (double s = 1.0; s >= S_MIN - 1e-6; s -= 0.05)
        {
            ph = std::max(40, (int)(std::max(40, (int)preview_height) * s));
            const int lo = std::max(40, (int)(std::max(40, (int)min_width) * s));
            const int hi = std::max(lo, (int)(std::max(40, (int)max_width) * s));
            total = 2 * CARD_PAD + (n - 1) * TILE_GAP;
            for (int i = 0; i < n; i++)
            {
                auto ws = tiles[i]->preview->window_size();
                int w   = (ws.height > 0) ? (int)std::round((double)ph * ws.width / ws.height) : lo;
                widths[i] = std::clamp(w, lo, hi);
                total += widths[i] + 2 * TILE_PAD;
            }

            if (total <= avail_w)
            {
                fits = true;
                break;
            }
        }

        list_mode = !fits;
        if (list_mode)
        {
            layout_list(og);
        } else
        {
            const int th = TILE_PAD + TITLE_H + TITLE_GAP + ph + TILE_PAD;
            card.width  = total;
            card.height = th + 2 * CARD_PAD;
            place_card(og);
            int x = card.x + CARD_PAD;
            for (int i = 0; i < n; i++)
            {
                auto& t = *tiles[i];
                t.tile  = {x, card.y + CARD_PAD, widths[i] + 2 * TILE_PAD, th};
                t.space = {x + TILE_PAD, t.tile.y + TILE_PAD + TITLE_H + TITLE_GAP, widths[i], ph};
                t.pic   = preview::fit_rect(t.preview->window_size(), t.space);
                t.close = {t.tile.x + t.tile.width - TILE_PAD - CLOSE + 2, t.tile.y + TILE_PAD, CLOSE, CLOSE};
                x += t.tile.width + TILE_GAP;
            }
        }

        box = {card.x - SHADOW, card.y - SHADOW, card.width + 2 * SHADOW, card.height + 2 * SHADOW};
        base_dirty   = true;
        shadow_dirty = true;
    }

    // Above the button (below it for a bar at the top), centred on it, kept
    // EDGE from the screen's sides.
    void place_card(const wf::geometry_t& og)
    {
        card.x = anchor.x + anchor.width / 2 - card.width / 2;
        card.x = std::clamp(card.x, og.x + EDGE, std::max(og.x + EDGE, og.x + og.width - EDGE - card.width));
        card.y = anchor.y - GAP - card.height;
        if (card.y < og.y + EDGE)
        {
            // A bar at the top of the screen: below the button instead.
            card.y = std::min(anchor.y + anchor.height + GAP,
                std::max(og.y + EDGE, og.y + og.height - EDGE - card.height));
        }
    }

    // Too many windows for previews: rows of icon and title, in columns
    // filled top to bottom, as many as the room above (or below) the button
    // needs. Windows that do not fit even in narrow columns are left out.
    void layout_list(const wf::geometry_t& og)
    {
        const int above  = anchor.y - GAP - (og.y + EDGE);
        const int below  = og.y + og.height - EDGE - (anchor.y + anchor.height + GAP);
        const int room_h = std::max(above, below) - 2 * CARD_PAD;
        const int room_w = og.width - 2 * EDGE - 2 * CARD_PAD;
        const int per_col  = std::max(1, (room_h + TILE_GAP) / (ROW_H + TILE_GAP));
        const int max_cols = std::max(1, (room_w + TILE_GAP) / (LIST_MIN_W + TILE_GAP));
        const int capacity = per_col * max_cols;
        if ((int)tiles.size() > capacity)
        {
            if ((hovered >= capacity) || (pressed >= capacity))
            {
                hovered = pressed = -1;
            }

            tiles.resize(capacity);
        }

        const int n    = tiles.size();
        const int cols = std::max(1, (n + per_col - 1) / per_col);
        const int rows = std::max(1, (n + cols - 1) / cols);
        const int col_w = std::min(LIST_W, (room_w - (cols - 1) * TILE_GAP) / cols);
        card.width  = 2 * CARD_PAD + cols * col_w + (cols - 1) * TILE_GAP;
        card.height = 2 * CARD_PAD + rows * ROW_H + (rows - 1) * TILE_GAP;
        place_card(og);
        for (int i = 0; i < n; i++)
        {
            auto& t = *tiles[i];
            const int c = i / rows, r = i % rows;
            t.tile  = {card.x + CARD_PAD + c * (col_w + TILE_GAP), card.y + CARD_PAD + r * (ROW_H + TILE_GAP),
                col_w, ROW_H};
            t.space = {0, 0, 0, 0};
            t.pic   = {0, 0, 0, 0};
            t.close = {t.tile.x + t.tile.width - TILE_PAD - CLOSE + 2, t.tile.y + TILE_PAD, CLOSE, CLOSE};
        }
    }

    void damage_all()
    {
        if (node)
        {
            node->damage(box);
        }
    }

    // A tile's background colour: the card's, under the pointer a little
    // darker on a light card (6 %, pressed 9 %) and a little lighter on a
    // dark one.
    wf::color_t tile_color(int i) const
    {
        const wf::color_t c = card_color;
        if (i == hovered)
        {
            return preview::tinted(c, (i == pressed) ? 0.09 : 0.06);
        }

        return c;
    }

    // The shadow round the card: two blurs, so drawn only when the card's
    // size changes, never on a hover change.
    void draw_shadow(float scale)
    {
        preview::canvas_t cv(box.width, box.height, scale);
        auto cr = cv.cr;
        cairo_translate(cr, -box.x, -box.y);
        preview::card_shadow(cr, card.x, card.y, card.width, card.height, CARD_RADIUS, scale,
            preview::is_dark(card_color));
        cairo_set_operator(cr, CAIRO_OPERATOR_CLEAR);
        preview::rounded_rect(cr, card.x, card.y, card.width, card.height, CARD_RADIUS);
        cairo_fill(cr);
        cv.upload(shadow_tex);
    }

    // The title, and after it, muted, the shell's label for it ("Title ·
    // Desktop 2"); the label keeps up to half the room, the title the rest.
    // The app's own name at its end is left out: all of them have it, and the
    // button under the pop-up says it.
    void draw_title(cairo_t *cr, wayfire_toplevel_view view, double x, double cy, int room)
    {
        const std::string title = title_without_app(view->get_title(), preview::app_name(view->get_app_id()));
        auto it = labels.find(view->get_id());
        if (it == labels.end())
        {
            preview::draw_text(cr, font, title, x, cy, room, text_color);
            return;
        }

        const std::string suffix = " \u00b7 " + it->second;
        auto ll = preview::text_layout(cr, font, suffix, room / 2, PANGO_ELLIPSIZE_END);
        int lw, lh;
        pango_layout_get_pixel_size(ll, &lw, &lh);
        g_object_unref(ll);
        auto tl = preview::text_layout(cr, font, title, std::max(1, room - lw));
        int tw, th;
        pango_layout_get_pixel_size(tl, &tw, &th);
        g_object_unref(tl);
        preview::draw_text(cr, font, title, x, cy, std::max(1, room - lw), text_color);
        wf::color_t muted = text_color;
        muted.a *= preview::is_dark(card_color) ? 0.55 : 0.66; // #A0A0A0 on #2C2C2C, #626262 on #ECECEC
        preview::draw_text(cr, font, suffix, x + tw, cy, std::min(lw, room - tw), muted, PANGO_ELLIPSIZE_END);
    }

    void draw_base(float scale)
    {
        preview::canvas_t cv(card.width, card.height, scale);
        auto cr = cv.cr;
        cairo_translate(cr, -card.x, -card.y);
        const wf::color_t surface = card_color;
        preview::set_source(cr, surface);
        preview::rounded_rect(cr, card.x, card.y, card.width, card.height, CARD_RADIUS);
        cairo_fill(cr);
        preview::set_ink(cr, surface, 0.10, 0.08); // the card's line
        cairo_set_line_width(cr, 1.0);
        preview::rounded_rect(cr, card.x + 0.5, card.y + 0.5, card.width - 1, card.height - 1,
            CARD_RADIUS - 0.5);
        cairo_stroke(cr);

        for (int i = 0; i < (int)tiles.size(); i++)
        {
            auto& t = *tiles[i];
            if (i == hovered)
            {
                preview::set_source(cr, tile_color(i));
                preview::rounded_rect(cr, t.tile.x, t.tile.y, t.tile.width, t.tile.height, TILE_RADIUS);
                cairo_fill(cr);
            }

            auto view = t.preview->view;
            double x  = t.tile.x + TILE_PAD;
            const double cy = t.tile.y + TILE_PAD + TITLE_H / 2.0;
            if (preview::draw_icon(cr, view->get_app_id(), x, cy - ICON / 2.0, ICON, scale))
            {
                x += ICON + 8;
            }

            const int right = (i == hovered) ? t.close.x - 4 : t.tile.x + t.tile.width - TILE_PAD;
            draw_title(cr, view, x, cy, right - (int)x);

            if (i == hovered)
            {
                // The close button: a square fill on hover, red under the pointer.
                const auto& c = t.close;
                if (close_hovered)
                {
                    preview::set_close_red(cr, pressed_close && (pressed == i));
                    preview::rounded_rect(cr, c.x, c.y, c.width, c.height, CLOSE_RADIUS);
                    cairo_fill(cr);
                    cairo_set_source_rgba(cr, 1, 1, 1, 1);
                } else
                {
                    preview::set_source(cr, text_color);
                }

                const double m = c.width / 2.0, r = 4.5;
                cairo_set_line_width(cr, 1.0);
                cairo_move_to(cr, c.x + m - r, c.y + m - r);
                cairo_line_to(cr, c.x + m + r, c.y + m + r);
                cairo_move_to(cr, c.x + m + r, c.y + m - r);
                cairo_line_to(cr, c.x + m - r, c.y + m + r);
                cairo_stroke(cr);
            }
        }

        cv.upload(base_tex);
    }

    void draw_overlay(float scale)
    {
        preview::canvas_t cv(card.width, card.height, scale);
        auto cr = cv.cr;
        cairo_translate(cr, -card.x, -card.y);
        for (int i = 0; i < (int)tiles.size(); i++)
        {
            const auto& p = tiles[i]->pic;
            if ((p.width <= 0) || (p.height <= 0))
            {
                continue;
            }

            cairo_set_fill_rule(cr, CAIRO_FILL_RULE_EVEN_ODD);
            cairo_rectangle(cr, p.x, p.y, p.width, p.height);
            preview::rounded_rect(cr, p.x, p.y, p.width, p.height, PIC_RADIUS);
            auto c = tile_color(i);
            cairo_set_source_rgba(cr, c.r, c.g, c.b, 1.0);
            cairo_fill(cr);
            cairo_set_fill_rule(cr, CAIRO_FILL_RULE_WINDING);
            preview::set_ink(cr, c, 0.08, 0.10);
            cairo_set_line_width(cr, 1.0);
            preview::rounded_rect(cr, p.x + 0.5, p.y + 0.5, p.width - 1, p.height - 1, PIC_RADIUS - 0.5);
            cairo_stroke(cr);
        }

        cv.upload(overlay_tex);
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
            base_dirty   = true;
            shadow_dirty = true;
            drawn_scale  = target.scale;
        }

        if (shadow_dirty)
        {
            draw_shadow(target.scale);
            shadow_dirty = false;
        }

        if (base_dirty)
        {
            draw_base(target.scale);
            if (!list_mode)
            {
                draw_overlay(target.scale);
            }

            base_dirty = false;
        }

        preview::draw_texture(shadow_tex, target, box, damage, alpha);
        preview::draw_texture(base_tex, target, card, damage, alpha);
        for (auto& t : tiles)
        {
            wf::region_t d = damage & t->pic;
            if (!d.empty())
            {
                t->preview->draw(target, t->pic, d, alpha);
                if (t->preview->view->minimized)
                {
                    preview::veil(target, t->pic, d, card_color, alpha * MINIMISED_VEIL);
                }
            }
        }

        if (!list_mode)
        {
            preview::draw_texture(overlay_tex, target, card, damage, alpha);
        }
    }

    // ------------------------------------------------------------ pointer --

    wf::point_t cursor() const
    {
        return on_output(wf::get_core().get_cursor_position());
    }

    wf::point_t on_output(wf::pointf_t at) const
    {
        auto og = output ? output->get_layout_geometry() : wf::geometry_t{0, 0, 0, 0};
        return {(int)std::floor(at.x) - og.x, (int)std::floor(at.y) - og.y};
    }

    // Only while the card has the pointer: after a finger kite-touch's
    // shield holds it (the card got a leave) and the cursor is hidden where
    // the mouse was left, so its position says nothing (a tile closing would
    // otherwise light up whatever lies under that spot).
    void update_hover()
    {
        const auto p = (finger >= 0) ? finger_at : cursor();
        int h = -1;
        for (int i = 0; inside && (i < (int)tiles.size()); i++)
        {
            if (tiles[i]->tile & p)
            {
                h = i;
            }
        }

        const bool ch = (h >= 0) && (tiles[h]->close & p);
        if ((h == hovered) && (ch == close_hovered))
        {
            return;
        }

        const int before = hovered;
        hovered = h;
        close_hovered = ch;
        base_dirty    = true;
        damage_all();
        if (h == before)
        {
            return;
        }

        peek_timer.disconnect();
        if (h < 0)
        {
            end_peek(true);
        } else if (finger >= 0)
        {
            // it taps; it does not rest on a tile to look
        } else if (peek_target)
        {
            start_peek(tiles[h]->preview->view);
        } else
        {
            auto v = tiles[h]->preview->view;
            peek_timer.set_timeout(std::max(0, (int)peek_delay), [this, v] ()
            {
                if ((hovered >= 0) && (hovered < (int)tiles.size()) && (tiles[hovered]->preview->view == v))
                {
                    start_peek(v);
                }
            });
        }
    }

    // The mouse's (and the pen's). They count for nothing while a finger is on
    // the card: kite-touch takes the pointer away as soon as it has landed.
    void handle_pointer_enter(wf::pointf_t) override
    {
        if (!fingered())
        {
            enter();
        }
    }

    void handle_pointer_motion(wf::pointf_t, uint32_t) override
    {
        if (node && !closing && !fingered())
        {
            update_hover();
        }
    }

    void handle_pointer_leave() override
    {
        if (!fingered())
        {
            leave();
        }
    }

    void handle_pointer_button(const wlr_pointer_button_event& ev) override
    {
        if (!fingered())
        {
            button(ev);
        }
    }

    void enter()
    {
        if (!node || closing)
        {
            return;
        }

        inside = true;
        hide_timer.disconnect();
        wf::get_core().set_cursor("default");
        update_hover();
    }

    void leave()
    {
        inside = false;
        if (!node || closing)
        {
            return;
        }

        peek_timer.disconnect();
        if (hovered >= 0)
        {
            hovered    = -1;
            base_dirty = true;
            damage_all();
        }

        end_peek(true);
        schedule_hide();
    }

    void button(const wlr_pointer_button_event& ev)
    {
        if (!node || closing)
        {
            return;
        }

        update_hover();
        if (ev.state == WL_POINTER_BUTTON_STATE_PRESSED)
        {
            pressed = hovered;
            pressed_close = close_hovered;
            base_dirty    = true;
            damage_all();
            return;
        }

        const int i = pressed;
        const bool on_close = pressed_close;
        pressed = -1;
        base_dirty = true;
        damage_all();
        if ((i < 0) || (i != hovered) || (i >= (int)tiles.size()))
        {
            return;
        }

        auto view = tiles[i]->preview->view;
        if ((ev.button == BTN_MIDDLE) || ((ev.button == BTN_LEFT) && on_close && close_hovered))
        {
            view->close();
        } else if (ev.button == BTN_LEFT)
        {
            end_peek(false);
            emit({{"event", "kite-peek/clicked"}, {"view_id", view->get_id()}});
            wf::get_core().default_wm->focus_raise_view(view, true);
            hide(false, true);
        }
    }

    // ------------------------------------------------------------- finger --

    int finger = -1; // the one on the card
    wf::point_t finger_at{0, 0};

    /** Whether a finger is on the card (should its lift ever stay out, one that
     *  has left the screen does not count). */
    bool fingered()
    {
        if ((finger >= 0) && !kite::finger::on_screen(finger))
        {
            finger  = -1;
            pressed = -1;
        }

        return finger >= 0;
    }

    void handle_touch_down(uint32_t ms, int id, wf::pointf_t at) override
    {
        if (!node || closing || fingered())
        {
            return;
        }

        finger    = id;
        finger_at = {(int)std::floor(at.x), (int)std::floor(at.y)};
        enter();
        peek_timer.disconnect(); // the mouse may have rested on this tile just before
        button(kite::pen::left_button(true, ms));
    }

    void handle_touch_motion(uint32_t, int id, wf::pointf_t at) override
    {
        if (node && !closing && (id == finger))
        {
            finger_at = {(int)std::floor(at.x), (int)std::floor(at.y)};
            update_hover();
        }
    }

    void handle_touch_up(uint32_t ms, int id, wf::pointf_t) override
    {
        if (id != finger)
        {
            return;
        }

        if (kite::finger::on_screen(id))
        {
            pressed = -1; // taken over by something, not lifted
        } else
        {
            button(kite::pen::left_button(false, ms));
        }

        finger = -1;
        leave();
        schedule_hide(FINGER_STAY_MS);
    }

    // A finger put down anywhere but on the card closes it. (None in Touchpad
    // mode: there it is the pointer that presses.)
    wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_down_event>> on_any_finger =
        [this] (wf::post_input_event_signal<wlr_touch_down_event> *ev)
    {
        if (ev->event && kite::finger::on_screen(ev->event->touch_id))
        {
            pressed_elsewhere(on_output(wf::get_core().get_touch_position(ev->event->touch_id)));
        }
    };

    // ---------------------------------------------------------------- pen --
    //
    // Wayfire keeps the pointer off while a pen is near, so what it would tell
    // the card about the pointer is told here for the pen.

    kite::pen::pen_t pen; // listens while the card is shown

    /** Whether the cursor is on the card, and nothing over it there. */
    bool on_card(const std::function<wf::scene::node_ptr()>& under) const
    {
        return node && !closing && (card & cursor()) && (under() == node);
    }

    void pen_near(bool on, uint32_t ms)
    {
        if (on && !inside)
        {
            handle_pointer_enter({0, 0});
        } else if (on)
        {
            handle_pointer_motion({0, 0}, ms);
        } else if (inside)
        {
            handle_pointer_leave();
        }
    }

    bool pen_lands(const wf::scene::node_ptr& under, uint32_t ms)
    {
        const bool on = on_card([&] () { return under; });
        pen_near(on, ms);
        if (on)
        {
            handle_pointer_button(kite::pen::left_button(true, ms));
        } else
        {
            pressed_elsewhere(cursor());
        }

        return on;
    }

    void pen_lifts(uint32_t ms, bool lost)
    {
        if (lost)
        {
            pressed    = -1;
            base_dirty = true;
            damage_all();
        } else
        {
            handle_pointer_button(kite::pen::left_button(false, ms));
        }
    }

    // A press anywhere but on the card closes it.
    void pressed_elsewhere(wf::point_t at)
    {
        if (node && !closing && !(card & at))
        {
            // Not inside this signal handler: the press is still going round.
            idle.run_once([this] () { hide(false, true); });
        }
    }

    wf::signal::connection_t<wf::post_input_event_signal<wlr_pointer_button_event>> on_any_button =
        [this] (wf::post_input_event_signal<wlr_pointer_button_event> *ev)
    {
        if (ev->event->state == WL_POINTER_BUTTON_STATE_PRESSED)
        {
            pressed_elsewhere(cursor());
        }
    };

    wf::signal::connection_t<wf::view_unmapped_signal> on_unmapped = [this] (wf::view_unmapped_signal *ev)
    {
        if (peek_target && (ev->view.get() == peek_target.get()))
        {
            end_peek(false);
        }

        // (A window that faded away for the peek and closes now keeps its place in FADED, which holds it, until
        // the peek is over: an X11 one can be shown again as the same view, and had stayed invisible.)
        auto it = std::find_if(tiles.begin(), tiles.end(),
            [&] (auto& t) { return t->preview->view.get() == ev->view.get(); });
        if (it == tiles.end())
        {
            return;
        }

        damage_all();
        tiles.erase(it);
        hovered = -1;
        pressed = -1;
        if (tiles.empty())
        {
            hide(false, true);
            return;
        }

        if (!closing)
        {
            layout();
            damage_all();
            update_hover();
        }
    };

    wf::signal::connection_t<wf::output_pre_remove_signal> on_output_removed = [this] (wf::output_pre_remove_signal *ev)
    {
        if (ev->output == output)
        {
            hide(true, true);
            end_peek(false);
            drop_peek_layer();
            output = nullptr;
        }
    };

    // --------------------------------------------------------------- peek --
    //
    // The peeked window is drawn at its place in a layer of our own under the
    // card (so it needs no raising and nothing to undo, and a minimised window
    // can be shown without being restored); every other window on the screen
    // fades out through a 2D transformer named "kite-peek".

    wayfire_toplevel_view peek_target = nullptr;
    std::unique_ptr<preview::view_preview_t> peek_picture;
    std::shared_ptr<preview::card_node_t> peek_node;
    preview::fade_t peek_fade;
    wf::geometry_t peek_box{0, 0, 0, 0};

    struct faded_t
    {
        std::shared_ptr<wf::view_interface_t> ref;
        std::shared_ptr<wf::scene::view_2d_transformer_t> tr;
        preview::fade_t fade;
    };
    std::map<wf::view_interface_t*, faded_t> faded;

    void start_peek(wayfire_toplevel_view v)
    {
        if (!output || (peek_target == v))
        {
            return;
        }

        peek_target = v;
        peek_picture = std::make_unique<preview::view_preview_t>(v, [this] ()
        {
            if (peek_node)
            {
                peek_node->damage(peek_box);
            }
        });
        if (peek_node)
        {
            peek_node->damage(peek_box);
        }

        peek_box = v->get_geometry();
        if (!peek_node)
        {
            peek_node = std::make_shared<preview::card_node_t>();
            peek_node->bbox  = [this] () { return peek_picture ? peek_box : wf::geometry_t{0, 0, 0, 0}; };
            peek_node->paint = [this] (const wf::render_target_t& t, const wf::region_t& d)
            {
                if (peek_picture)
                {
                    peek_picture->draw(t, peek_box, d, peek_fade.value());
                }
            };
            // Under the card, over everything else.
            wf::scene::add_back(output->node_for_layer(wf::scene::layer::OVERLAY), peek_node);
            peek_fade.set(0.0, 0);
        }

        peek_fade.set(1.0, PEEK_FADE_MS);
        peek_node->damage(peek_box);

        // Fade every other window out, and this one (and its dialogs) back in.
        std::set<wf::view_interface_t*> family;
        for (auto& f : v->enumerate_views(false))
        {
            family.insert(f.get());
        }

        auto views = output->wset()->get_views(wf::WSET_MAPPED_ONLY | wf::WSET_EXCLUDE_MINIMIZED);
        for (auto& w : views)
        {
            fade_view(w, family.count(w.get()) ? 1.0 : 0.0);
        }

        start_hook();
    }

    void fade_view(wayfire_toplevel_view w, double to)
    {
        auto it = faded.find(w.get());
        if (it == faded.end())
        {
            if (to >= 1.0)
            {
                return;
            }

            faded_t f;
            f.ref = w->shared_from_this();
            f.tr  = std::make_shared<wf::scene::view_2d_transformer_t>(w);
            w->get_transformed_node()->add_transformer(f.tr, wf::TRANSFORMER_2D, "kite-peek");
            f.fade.set(1.0, 0);
            it = faded.emplace(w.get(), std::move(f)).first;
        }

        it->second.fade.set(to, PEEK_FADE_MS);
    }

    // Puts the windows back: fading when ANIMATE, else at once.
    void end_peek(bool animate)
    {
        peek_timer.disconnect();
        if (!peek_target && faded.empty())
        {
            return;
        }

        peek_target = nullptr;
        if (!animate)
        {
            for (auto& [view, f] : faded)
            {
                auto tv = wf::toplevel_cast(f.ref.get());
                if (tv && tv->get_transformed_node())
                {
                    tv->get_transformed_node()->rem_transformer("kite-peek");
                }
            }

            faded.clear();
            drop_peek_layer();
            return;
        }

        for (auto& [view, f] : faded)
        {
            f.fade.set(1.0, PEEK_FADE_MS);
        }

        peek_fade.set(0.0, PEEK_FADE_MS);
        start_hook();
    }

    void drop_peek_layer()
    {
        if (peek_node)
        {
            peek_node->damage(peek_box);
            wf::scene::remove_child(peek_node);
            peek_node = nullptr;
        }

        peek_picture.reset();
        maybe_stop_hook();
    }

    // -------------------------------------------------------------- fades --

    wf::output_t *hook_output = nullptr;
    wf::effect_hook_t hook = [this] ()
    {
        bool busy = false;
        if (node)
        {
            damage_all();
            busy |= fade.running();
        }

        if (peek_node)
        {
            peek_node->damage(peek_box);
            busy |= peek_fade.running();
        }

        for (auto& [view, f] : faded)
        {
            const float a = f.fade.value();
            if (f.tr->alpha != a)
            {
                auto tv = wf::toplevel_cast(f.ref.get());
                tv->get_transformed_node()->begin_transform_update();
                f.tr->alpha = a;
                tv->get_transformed_node()->end_transform_update();
            }

            busy |= f.fade.running();
        }

        if (!busy)
        {
            // Settle on the next idle, never inside the hook itself.
            idle_settle.run_once([this] () { settle(); });
        }
    };
    wf::wl_idle_call idle_settle;

    void settle()
    {
        if (node && closing && !fade.running())
        {
            drop_card();
        }

        for (auto it = faded.begin(); it != faded.end();)
        {
            if (!it->second.fade.running() && (it->second.fade.value() >= 1.0))
            {
                auto tv = wf::toplevel_cast(it->second.ref.get());
                tv->get_transformed_node()->rem_transformer("kite-peek");
                it = faded.erase(it);
            } else
            {
                ++it;
            }
        }

        if (!peek_target && peek_node && !peek_fade.running())
        {
            drop_peek_layer();
        }

        maybe_stop_hook();
    }

    void start_hook()
    {
        if (!output)
        {
            return;
        }

        if (hook_output != output)
        {
            if (hook_output)
            {
                hook_output->render->rem_effect(&hook);
            }

            output->render->add_effect(&hook, wf::OUTPUT_EFFECT_PRE);
            hook_output = output;
        }

        output->render->schedule_redraw();
    }

    void maybe_stop_hook()
    {
        // Only while something fades: a steady card or peek repaints nothing.
        bool busy = (node && fade.running()) || (peek_node && peek_fade.running());
        for (auto& [view, f] : faded)
        {
            busy |= f.fade.running();
        }

        if (!busy && hook_output)
        {
            hook_output->render->rem_effect(&hook);
            hook_output = nullptr;
        }
    }
};
}

DECLARE_WAYFIRE_PLUGIN(kite::kite_peek_t);
