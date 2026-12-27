// Shared by kite-switcher (Alt+Tab) and kite-peek (the taskbar's hover
// pop-up): live pictures of windows drawn inside the compositor, and the
// cairo pieces both cards are made of.
//
// A view_preview_t renders one window's surfaces (with its title bar, without
// its client-side shadow) into a small framebuffer twice the size it is shown
// at, and draws that scaled down. It is rendered again only after the window
// itself reported damage, so a still window costs nothing per frame; the
// render instances are made afresh at each refresh, so new subsurfaces are
// picked up without listening to the scene graph.
#pragma once

#include "kite-easing.hpp"
#include "kite-web-icon.hpp"
#include "kite-window-title.hpp"

#include <wayfire/core.hpp>
#include <wayfire/geometry.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/output.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/plugins/common/cairo-util.hpp>
#include <wayfire/plugins/common/simple-texture.hpp>
#include <wayfire/region.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/view.hpp>

#include <cairo.h>
#include <pango/pangocairo.h>

#ifdef KITE_HAVE_PIXBUF
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <gio/gdesktopappinfo.h>
#include <gio/gio.h>
#endif

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <sys/stat.h>
#include <vector>

namespace kite
{
namespace preview
{
// ------------------------------------------------------------- cairo bits --

inline void rounded_rect(cairo_t *cr, double x, double y, double w, double h, double r)
{
    r = std::max(0.0, std::min(r, std::min(w, h) / 2.0));
    cairo_new_sub_path(cr);
    cairo_arc(cr, x + w - r, y + r, r, -M_PI / 2, 0);
    cairo_arc(cr, x + w - r, y + h - r, r, 0, M_PI / 2);
    cairo_arc(cr, x + r, y + h - r, r, M_PI / 2, M_PI);
    cairo_arc(cr, x + r, y + r, r, M_PI, 3 * M_PI / 2);
    cairo_close_path(cr);
}

// Three box blurs of radius R over an A8 image: close to a Gaussian.
inline void blur_a8(cairo_surface_t *img, int r)
{
    if (r <= 0)
    {
        return;
    }

    cairo_surface_flush(img);
    const int w = cairo_image_surface_get_width(img), h = cairo_image_surface_get_height(img);
    const int stride = cairo_image_surface_get_stride(img);
    unsigned char *data = cairo_image_surface_get_data(img);
    std::vector<unsigned char> tmp(std::max(w, h));
    auto pass = [&] (unsigned char *line, int n, int step)
    {
        for (int i = 0; i < n; i++)
        {
            tmp[i] = line[i * step];
        }

        int sum = 0;
        const int win = 2 * r + 1;
        for (int i = -r; i <= r; i++)
        {
            sum += (i >= 0 && i < n) ? tmp[i] : 0;
        }

        for (int i = 0; i < n; i++)
        {
            line[i * step] = (unsigned char)(sum / win);
            const int out = i - r, in = i + r + 1;
            sum -= (out >= 0 && out < n) ? tmp[out] : 0;
            sum += (in >= 0 && in < n) ? tmp[in] : 0;
        }
    };
    for (int k = 0; k < 3; k++)
    {
        for (int y = 0; y < h; y++)
        {
            pass(data + y * stride, w, 1);
        }

        for (int x = 0; x < w; x++)
        {
            pass(data + x, h, stride);
        }
    }

    cairo_surface_mark_dirty(img);
}

// A CSS-like box-shadow (offset DY, blur BLUR px, black at ALPHA) of a
// rounded rectangle, painted with a real blur so it fades to nothing.
// SCALE is the canvas's own scale (the blur is done in device pixels).
inline void box_shadow(cairo_t *cr, double x, double y, double w, double h, double r,
    double dy, double blur, double alpha, float scale)
{
    const int pad = (int)std::ceil(blur * scale) + 2;
    const int iw  = (int)std::ceil(w * scale) + 2 * pad, ih = (int)std::ceil(h * scale) + 2 * pad;
    auto mask = cairo_image_surface_create(CAIRO_FORMAT_A8, iw, ih);
    auto mc   = cairo_create(mask);
    cairo_scale(mc, scale, scale);
    rounded_rect(mc, pad / scale, pad / scale, w, h, r);
    cairo_set_source_rgba(mc, 0, 0, 0, 1);
    cairo_fill(mc);
    cairo_destroy(mc);
    // CSS blur B is a Gaussian with sigma B/2; three boxes of radius ~sigma.
    blur_a8(mask, (int)std::round(blur * scale / 2.0));
    cairo_save(cr);
    cairo_translate(cr, x - pad / scale, y + dy - pad / scale);
    cairo_scale(cr, 1.0 / scale, 1.0 / scale);
    cairo_set_source_rgba(cr, 0, 0, 0, alpha);
    cairo_mask_surface(cr, mask, 0, 0);
    cairo_restore(cr);
    cairo_surface_destroy(mask);
}

// ------------------------------------------------------------ dark mode --
//
// The plug-ins have no "dark" switch of their own: the shell's theme engine
// (kite-shell theme_mode / theme_shell) writes dark surface colours into
// their options, and whatever is not an option (hairlines, hover fills, the
// shadow's strength, the resting close button) follows the surface it is
// drawn on. So light options give exactly the light look of before.

// Whether a surface colour is dark (relative luminance of its sRGB values).
inline bool is_dark(const wf::color_t& c)
{
    return 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b < 0.5;
}

// Ink for hairlines and hover fills on SURFACE: black at LIGHT_ALPHA on a
// light surface, white at DARK_ALPHA on a dark one (Windows 11's
// "subtle fill" and "card stroke" in each theme).
inline void set_ink(cairo_t *cr, const wf::color_t& surface, double light_alpha, double dark_alpha)
{
    if (is_dark(surface))
    {
        cairo_set_source_rgba(cr, 1, 1, 1, dark_alpha);
    } else
    {
        cairo_set_source_rgba(cr, 0, 0, 0, light_alpha);
    }
}

// SURFACE with AMOUNT of that ink laid over it, opaque: a hovered tile
// (a little darker on a light card, a little lighter on a dark one).
inline wf::color_t tinted(const wf::color_t& surface, double amount)
{
    const double ink = is_dark(surface) ? 1.0 : 0.0;
    return {surface.r + (ink - surface.r) * amount, surface.g + (ink - surface.g) * amount,
        surface.b + (ink - surface.b) * amount, surface.a};
}

// How much stronger shadows are on a dark surface: a light-mode shadow is
// all but invisible against a dark desktop (Windows 11's dark flyouts and
// windows use about twice the alpha).
inline double shadow_strength(bool dark)
{
    return dark ? 1.8 : 1.0;
}

// The floating-card shadow of the design (Windows 11's flyouts):
// 0 8px 24px black at 14 % plus 0 2px 6px black at 8 % (stronger in dark).
inline void card_shadow(cairo_t *cr, double x, double y, double w, double h, double r, float scale,
    bool dark = false)
{
    const double k = shadow_strength(dark);
    box_shadow(cr, x, y, w, h, r, 8, 24, 0.14 * k, scale);
    box_shadow(cr, x, y, w, h, r, 2, 6, 0.08 * k, scale);
}

// Room a card needs around it for card_shadow.
constexpr int CARD_SHADOW_ROOM = 34;

inline void set_source(cairo_t *cr, const wf::color_t& c)
{
    cairo_set_source_rgba(cr, c.r, c.g, c.b, c.a);
}

// Windows 11's close red (#C42B1C) and its pressed shade (#A82518).
inline void set_close_red(cairo_t *cr, bool pressed)
{
    if (pressed)
    {
        cairo_set_source_rgba(cr, 0xa8 / 255.0, 0x25 / 255.0, 0x18 / 255.0, 1.0);
    } else
    {
        cairo_set_source_rgba(cr, 0xc4 / 255.0, 0x2b / 255.0, 0x1c / 255.0, 1.0);
    }
}

// A one-line Pango layout, ellipsised at MAX_WIDTH logical pixels. Window
// titles are cut in the middle by default: windows of one app often differ
// only at the end ("kite@host: ~/one", "kite@host: ~/two"), and the start
// still says what it is.
inline PangoLayout *text_layout(cairo_t *cr, const std::string& font, const std::string& text,
    int max_width, PangoEllipsizeMode mode = PANGO_ELLIPSIZE_MIDDLE)
{
    auto layout = pango_cairo_create_layout(cr);
    auto desc   = pango_font_description_from_string(font.c_str());
    pango_layout_set_font_description(layout, desc);
    pango_font_description_free(desc);
    pango_layout_set_text(layout, text.c_str(), -1);
    pango_layout_set_single_paragraph_mode(layout, TRUE);
    pango_layout_set_ellipsize(layout, mode);
    pango_layout_set_width(layout, std::max(1, max_width) * PANGO_SCALE);
    return layout;
}

// Draws TEXT left-aligned at X, vertically centred on CY.
inline void draw_text(cairo_t *cr, const std::string& font, const std::string& text,
    double x, double cy, int max_width, const wf::color_t& colour,
    PangoEllipsizeMode mode = PANGO_ELLIPSIZE_MIDDLE)
{
    auto layout = text_layout(cr, font, text, max_width, mode);
    int tw, th;
    pango_layout_get_pixel_size(layout, &tw, &th);
    set_source(cr, colour);
    cairo_move_to(cr, x, cy - th / 2.0);
    pango_cairo_show_layout(cr, layout);
    g_object_unref(layout);
}

// A cairo image of W x H logical pixels at SCALE, cleared, ready to draw on
// in logical coordinates.
struct canvas_t
{
    cairo_surface_t *surface = nullptr;
    cairo_t *cr = nullptr;

    canvas_t(int w, int h, float scale)
    {
        surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32,
            std::max(1, (int)std::ceil(w * scale)), std::max(1, (int)std::ceil(h * scale)));
        cr = cairo_create(surface);
        cairo_scale(cr, scale, scale);
    }

    // Uploads to TEX (needs no GL context of its own) and frees the image.
    void upload(wf::simple_texture_t& tex)
    {
        cairo_destroy(cr);
        cr = nullptr;
        cairo_surface_flush(surface);
        OpenGL::render_begin();
        cairo_surface_upload_to_texture(surface, tex);
        OpenGL::render_end();
        cairo_surface_destroy(surface);
        surface = nullptr;
    }

    ~canvas_t()
    {
        if (cr)
        {
            cairo_destroy(cr);
        }

        if (surface)
        {
            cairo_surface_destroy(surface);
        }
    }

    canvas_t(const canvas_t&) = delete;
    canvas_t& operator =(const canvas_t&) = delete;
};

// Draws a texture made by canvas_t at BOX (logical coordinates of TARGET).
inline void draw_texture(const wf::simple_texture_t& tex, const wf::render_target_t& target,
    const wf::geometry_t& box, const wf::region_t& damage, float alpha)
{
    if ((tex.tex == (GLuint)-1) || (alpha <= 0.0f))
    {
        return;
    }

    OpenGL::render_begin(target);
    for (const auto& b : damage)
    {
        target.logic_scissor(wlr_box_from_pixman_box(b));
        OpenGL::render_texture(wf::texture_t{tex.tex}, target, box, glm::vec4(alpha),
            OpenGL::TEXTURE_TRANSFORM_INVERT_Y);
    }

    OpenGL::render_end();
}

// Lays COLOUR at STRENGTH (0 to 1, times ALPHA) over RECT: how a minimised
// window's picture is shown faded towards the card, the same on every
// picture (a see-through draw would mix in whatever the picture holds).
inline void veil(const wf::render_target_t& target, const wf::geometry_t& rect,
    const wf::region_t& damage, const wf::color_t& colour, float strength)
{
    if (strength <= 0.0f)
    {
        return;
    }

    const wf::color_t c{colour.r * strength, colour.g * strength, colour.b * strength, strength};
    OpenGL::render_begin(target);
    for (const auto& b : damage)
    {
        target.logic_scissor(wlr_box_from_pixman_box(b));
        OpenGL::render_rectangle(rect, c, target.get_orthographic_projection());
    }

    OpenGL::render_end();
}

// ----------------------------------------------------------------- icons --
//
// The app's icon at SIZE pixels from its desktop file, looked up in KiteOS's
// own theme first, then the themes it inherits. Kept per app id for the
// compositor's lifetime (a few kB each).

#ifdef KITE_HAVE_PIXBUF
inline bool file_exists(const std::string& path)
{
    struct stat st;
    return stat(path.c_str(), &st) == 0 && S_ISREG(st.st_mode);
}

// The file of icon NAME for SIZE device pixels: a drawing (SVG) before
// pictures; of the pictures the smallest that has SIZE pixels, else the
// largest. (It used to be the smallest of all: a 16 px one was stretched.)
inline std::string find_icon_file(const std::string& name, int size)
{
    if (name.empty())
    {
        return "";
    }

    if (name[0] == '/')
    {
        return file_exists(name) ? name : "";
    }

    std::vector<std::string> bases;
    if (const char *home = getenv("HOME"))
    {
        bases.push_back(std::string(home) + "/.local/share/icons");
    }

    bases.push_back("/usr/share/icons");
    static const char *themes[] = {"KiteOS", "Adwaita", "hicolor"};
    std::vector<std::string> dirs = {"scalable/apps"};
    static const int sizes[] = {16, 22, 24, 32, 48, 64, 128, 256, 512};
    for (int s : sizes)
    {
        if (s >= size)
        {
            dirs.push_back(std::to_string(s) + "x" + std::to_string(s) + "/apps");
        }
    }

    for (int i = (int)(sizeof(sizes) / sizeof(sizes[0])) - 1; i >= 0; i--)
    {
        if (sizes[i] < size)
        {
            dirs.push_back(std::to_string(sizes[i]) + "x" + std::to_string(sizes[i]) + "/apps");
        }
    }

    static const char *exts[] = {".svg", ".png"};
    for (auto theme : themes)
    {
        for (auto& base : bases)
        {
            for (auto& dir : dirs)
            {
                for (auto ext : exts)
                {
                    auto path = base + "/" + theme + "/" + dir + "/" + name + ext;
                    if (file_exists(path))
                    {
                        return path;
                    }
                }
            }
        }
    }

    for (auto ext : exts)
    {
        auto path = "/usr/share/pixmaps/" + name + ext;
        if (file_exists(path))
        {
            return path;
        }
    }

    return "";
}

inline GDesktopAppInfo *find_app_info(const std::string& app_id)
{
    if (!is_icon_name(app_id))
    {
        return nullptr;
    }

    std::vector<std::string> tries = {app_id};
    const std::string web = kite_web_icon::launcher(app_id);
    if (!web.empty())
    {
        tries.push_back(web);
    }

    std::string lower = app_id;
    std::transform(lower.begin(), lower.end(), lower.begin(), ::tolower);
    if (lower != app_id)
    {
        tries.push_back(lower);
    }

    for (auto& t : tries)
    {
        if (auto info = g_desktop_app_info_new((t + ".desktop").c_str()))
        {
            return info;
        }
    }

    // org.example.App, or an X11 class: let GIO's search pick the best match.
    gchar ***groups = g_desktop_app_info_search(app_id.c_str());
    GDesktopAppInfo *found = nullptr;
    if (groups && groups[0] && groups[0][0])
    {
        found = g_desktop_app_info_new(groups[0][0]);
    }

    for (int i = 0; groups && groups[i]; i++)
    {
        g_strfreev(groups[i]);
    }

    g_free(groups);
    return found;
}

inline cairo_surface_t *surface_from_pixbuf(GdkPixbuf *pb)
{
    const int w = gdk_pixbuf_get_width(pb), h = gdk_pixbuf_get_height(pb);
    const int n = gdk_pixbuf_get_n_channels(pb), stride = gdk_pixbuf_get_rowstride(pb);
    const guchar *src = gdk_pixbuf_get_pixels(pb);
    const bool alpha  = gdk_pixbuf_get_has_alpha(pb);
    auto surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, w, h);
    cairo_surface_flush(surface);
    unsigned char *dst = cairo_image_surface_get_data(surface);
    const int dstride  = cairo_image_surface_get_stride(surface);
    for (int y = 0; y < h; y++)
    {
        for (int x = 0; x < w; x++)
        {
            const guchar *p = src + y * stride + x * n;
            const unsigned a = alpha ? p[3] : 255;
            uint32_t px = (a << 24) | ((p[0] * a / 255) << 16) | ((p[1] * a / 255) << 8) | (p[2] * a / 255);
            *(uint32_t*)(dst + y * dstride + x * 4) = px;
        }
    }

    cairo_surface_mark_dirty(surface);
    return surface;
}

// Borrowed pointer (cached), or nullptr when the app has no icon we can find.
inline cairo_surface_t *app_icon(const std::string& app_id, int size)
{
    static std::map<std::string, cairo_surface_t*> cache;
    const std::string key = app_id + "@" + std::to_string(size);
    auto it = cache.find(key);
    if (it != cache.end())
    {
        return it->second;
    }

    std::vector<std::string> names;
    if (auto info = find_app_info(app_id))
    {
        GIcon *icon = g_app_info_get_icon(G_APP_INFO(info));
        if (icon && G_IS_THEMED_ICON(icon))
        {
            auto list = g_themed_icon_get_names(G_THEMED_ICON(icon));
            for (int i = 0; list && list[i]; i++)
            {
                names.push_back(list[i]);
            }
        } else if (icon && G_IS_FILE_ICON(icon))
        {
            if (char *path = g_file_get_path(g_file_icon_get_file(G_FILE_ICON(icon))))
            {
                // A web app's picture: KiteOS's own drawing of it comes first,
                // as in the shell (kiteshell/appicon.py); asked by the app's
                // name, its file name and its Default twin (kite-web-icon.hpp).
                // A hicolor hit is the app's own picture again: it waits.
                std::string file = path;
                if (file.find("/icons/hicolor/") != std::string::npos)
                {
                    auto slash = file.rfind('/');
                    auto dot   = file.rfind('.');
                    if (dot != std::string::npos && dot > slash)
                    {
                        const char *label = g_app_info_get_name(G_APP_INFO(info));
                        for (auto& name : kite_web_icon::names(file.substr(slash + 1, dot - slash - 1),
                            label ? label : ""))
                        {
                            auto drawn = find_icon_file(name, size);
                            if (!drawn.empty() && (drawn.find("/hicolor/") == std::string::npos))
                            {
                                names.push_back(drawn);
                                break;
                            }
                        }
                    }
                }

                names.push_back(path);
                g_free(path);
            }
        }

        g_object_unref(info);
    }

    if (is_icon_name(app_id))
    {
        names.push_back(app_id);
        names.push_back(lower_ascii(app_id));
    }

    // Every window gets an icon, so the titles in a column line up: the
    // theme's generic application icon when the app has none of its own.
    names.push_back("application-default-icon");
    names.push_back("application-x-executable");

    cairo_surface_t *result = nullptr;
    for (auto& name : names)
    {
        auto path = find_icon_file(name, size);
        if (path.empty())
        {
            continue;
        }

        GError *err   = nullptr;
        GdkPixbuf *pb = gdk_pixbuf_new_from_file_at_scale(path.c_str(), size, size, TRUE, &err);
        if (err)
        {
            g_error_free(err);
        }

        if (pb)
        {
            result = surface_from_pixbuf(pb);
            g_object_unref(pb);
            break;
        }
    }

    cache[key] = result;
    return result;
}

// What the app is called in its desktop file (empty: nobody knows); kept.
inline const std::string& app_name(const std::string& app_id)
{
    static std::map<std::string, std::string> names;
    auto it = names.find(app_id);
    if (it == names.end())
    {
        std::string name;
        if (auto info = find_app_info(app_id))
        {
            const char *said = g_app_info_get_name(G_APP_INFO(info));
            name = said ? said : "";
            g_object_unref(info);
        }

        it = names.emplace(app_id, name).first;
    }

    return it->second;
}

#else
inline cairo_surface_t *app_icon(const std::string&, int)
{
    return nullptr;
}

inline const std::string& app_name(const std::string& app_id)
{
    return app_id;
}

#endif

// Paints the app's icon at X, Y in SIZE logical pixels; false when it has none.
inline bool draw_icon(cairo_t *cr, const std::string& app_id, double x, double y, int size, float scale)
{
    const int px = std::max(1, (int)std::round(size * scale));
    auto icon    = app_icon(app_id, px);
    if (!icon)
    {
        return false;
    }

    // On whole device pixels: between two of them the icon would be blurred.
    cairo_user_to_device(cr, &x, &y);
    x = std::round(x);
    y = std::round(y);
    cairo_device_to_user(cr, &x, &y);
    const int iw = std::max(cairo_image_surface_get_width(icon), cairo_image_surface_get_height(icon));
    cairo_save(cr);
    cairo_translate(cr, x, y);
    cairo_scale(cr, (double)size / iw, (double)size / iw);
    cairo_set_source_surface(cr, icon, 0, 0);
    cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_GOOD);
    cairo_paint(cr);
    cairo_restore(cr);
    return true;
}

// ------------------------------------------------------------ the picture --

// SPACE fitted to the window's shape, centred, never larger than the window.
inline wf::geometry_t fit_rect(wf::dimensions_t window, wf::geometry_t space)
{
    if ((window.width <= 0) || (window.height <= 0))
    {
        return {space.x + space.width / 2, space.y + space.height / 2, 0, 0};
    }

    double f = std::min({(double)space.width / window.width, (double)space.height / window.height, 1.0});
    int w    = std::max(1, (int)std::round(window.width * f));
    int h    = std::max(1, (int)std::round(window.height * f));
    return {space.x + (space.width - w) / 2, space.y + (space.height - h) / 2, w, h};
}

class view_preview_t
{
  public:
    // ON_DAMAGE runs when the window's contents change (never while this
    // preview is itself being rendered).
    view_preview_t(wayfire_toplevel_view view, std::function<void()> on_damage) :
        view(view), ref(view->shared_from_this()), on_damage(std::move(on_damage))
    {
        wf::get_core().output_layout->connect(&on_output_going);
    }

    ~view_preview_t()
    {
        children.clear();
        if (fb.fb != (uint32_t)-1)
        {
            OpenGL::render_begin();
            fb.release();
            OpenGL::render_end();
        }
    }

    view_preview_t(const view_preview_t&) = delete;
    view_preview_t& operator =(const view_preview_t&) = delete;

    wayfire_toplevel_view view;

    wf::dimensions_t window_size() const
    {
        auto g = view->get_geometry();
        return {g.width, g.height};
    }

    // Draws the picture into RECT of TARGET (inside a render instance's
    // render()), refreshing it first if the window changed.
    void draw(const wf::render_target_t& target, const wf::geometry_t& rect,
        const wf::region_t& damage, float alpha)
    {
        if ((rect.width <= 0) || (rect.height <= 0) || (alpha <= 0.0f))
        {
            return;
        }

        refresh(rect, target.scale);
        if (!have_picture)
        {
            return;
        }

        OpenGL::render_begin(target);
        for (const auto& b : damage)
        {
            target.logic_scissor(wlr_box_from_pixman_box(b));
            OpenGL::render_texture(wf::texture_t{fb.tex}, target, rect, glm::vec4(alpha));
        }

        OpenGL::render_end();
    }

    void mark_dirty()
    {
        dirty = true;
    }

  private:
    std::shared_ptr<wf::view_interface_t> ref; // keeps the view object valid
    std::function<void()> on_damage;
    std::vector<wf::scene::render_instance_uptr> children;
    wf::output_t *shown_on = nullptr; // the screen CHILDREN were made for: they use it to their end
    wf::render_target_t fb;
    wf::dimensions_t fb_size{0, 0};
    wf::geometry_t fb_geometry{0, 0, 0, 0};
    bool dirty = true;
    bool in_refresh   = false;
    bool have_picture = false;

    // The window's screen goes away while its picture is on a card of another
    // one: the picture is made again on the screen the window has gone to.
    wf::signal::connection_t<wf::output_pre_remove_signal> on_output_going =
        [this] (wf::output_pre_remove_signal *ev)
    {
        if (ev->output != shown_on)
        {
            return;
        }

        children.clear();
        shown_on = nullptr;
        dirty    = true;
        if (on_damage)
        {
            on_damage();
        }
    };

    void refresh(const wf::geometry_t& rect, float out_scale)
    {
        auto geom = view->get_geometry();
        if ((geom.width <= 0) || (geom.height <= 0) || !view->get_output())
        {
            return;
        }

        // Twice the size shown (smoother when scaled down), at most the
        // window's own size.
        const int w = std::max(1, std::min((int)std::ceil(rect.width * out_scale * 2),
            (int)std::ceil(geom.width * out_scale)));
        const int h = std::max(1, std::min((int)std::ceil(rect.height * out_scale * 2),
            (int)std::ceil(geom.height * out_scale)));
        if (!dirty && (fb_size == wf::dimensions_t{w, h}) && (fb_geometry == geom))
        {
            return;
        }

        in_refresh = true;
        OpenGL::render_begin();
        fb.allocate(w, h);
        OpenGL::render_end();
        fb.geometry = geom;
        fb.scale    = (float)w / geom.width;
        fb.subbuffer.reset();
        fb.wl_transform = WL_OUTPUT_TRANSFORM_NORMAL;
        fb.transform    = glm::mat4(1.0);

        children.clear();
        shown_on = view->get_output();
        view->get_surface_root_node()->gen_render_instances(children,
            [this] (const wf::region_t&)
        {
            if (!in_refresh)
            {
                dirty = true;
                if (on_damage)
                {
                    on_damage();
                }
            }
        }, view->get_output());

        // The whole window counts as visible to this picture. With
        // workarounds/enable_opaque_region_damage_optimizations (KiteOS's
        // wayfire.ini) a window covered by others gets no frame callbacks and
        // its damage is clipped to what shows on screen; computing the
        // picture's own visibility keeps the window drawing, and its damage
        // reaching ON_DAMAGE, for as long as this preview lives (previews
        // exist only while a pop-up, Alt+Tab or a snapshot shows them).
        const auto whole = view->get_surface_root_node()->get_bounding_box();
        for (auto& child : children)
        {
            wf::region_t visible{whole};
            child->compute_visibility(view->get_output(), visible);
        }

        wf::scene::render_pass_params_t params;
        params.instances = &children;
        params.target    = fb;
        params.damage    = wf::region_t{geom};
        params.background_color = {0.0f, 0.0f, 0.0f, 0.0f};
        wf::scene::run_render_pass(params, wf::scene::RPASS_CLEAR_BACKGROUND);

        fb_size      = {w, h};
        fb_geometry  = geom;
        dirty        = false;
        have_picture = true;
        in_refresh   = false;
    }
};

// ----------------------------------------------------------------- fades --

// Time-based fade for a card; the owner drives it from a pre-render hook. It
// eases in on the windows' decelerate curve (kite-easing.hpp), as windows
// open, and out on the accelerate curve, as they leave.
struct fade_t
{
    double from = 0.0, to = 0.0;
    int64_t start   = 0;
    int duration_ms = 100;

    void set(double target, int ms)
    {
        from  = value();
        to    = target;
        start = wf::get_current_time();
        duration_ms = std::max(0, ms);
    }

    double value() const
    {
        if (duration_ms <= 0)
        {
            return to;
        }

        // In: Windows 11's decelerate (quick, then settling). Out: its
        // accelerate, so a closing card stays solid and then goes at once;
        // the decelerate curve would leave it a faint ghost for most of the
        // fade (seen in the rig right after Alt was let go).
        static const cubic_bezier_t decelerate{0.1, 0.9, 0.2, 1.0};
        static const cubic_bezier_t accelerate{0.7, 0.0, 1.0, 0.5};
        double t = (double)(wf::get_current_time() - start) / duration_ms;
        t = std::clamp(t, 0.0, 1.0);
        return from + (to - from) * ((to >= from) ? decelerate(t) : accelerate(t));
    }

    bool running() const
    {
        return (duration_ms > 0) && (wf::get_current_time() - start < duration_ms);
    }
};

// ------------------------------------------------------------ card node --
//
// A scene node for a card in an output's overlay layer (output-local
// coordinates). Its owner supplies the bounding box and draws it; with a
// pointer handler set it also takes the pointer while the pointer is over
// the box (and ACCEPTS, when set, agrees).
class card_node_t : public wf::scene::node_t
{
  public:
    std::function<wf::geometry_t()> bbox;
    std::function<void(const wf::render_target_t&, const wf::region_t&)> paint;
    wf::pointer_interaction_t *pointer = nullptr;
    std::function<bool(wf::pointf_t)> accepts;

    card_node_t() : node_t(false)
    {}

    std::string stringify() const override
    {
        return "kite card";
    }

    wf::geometry_t get_bounding_box() override
    {
        return bbox ? bbox() : wf::geometry_t{0, 0, 0, 0};
    }

    std::optional<wf::scene::input_node_t> find_node_at(const wf::pointf_t& at) override
    {
        if (pointer && (get_bounding_box() & at) && (!accepts || accepts(at)))
        {
            wf::scene::input_node_t result;
            result.node = this;
            result.local_coords = at;
            return result;
        }

        return {};
    }

    wf::pointer_interaction_t& pointer_interaction() override
    {
        return pointer ? *pointer : node_t::pointer_interaction();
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
        std::shared_ptr<card_node_t> self;
        wf::scene::damage_callback push_to_parent;
        wf::signal::connection_t<wf::scene::node_damage_signal> on_damage =
            [this] (wf::scene::node_damage_signal *ev) { push_to_parent(ev->region); };

      public:
        instance_t(card_node_t *self, wf::scene::damage_callback push)
        {
            this->self = std::dynamic_pointer_cast<card_node_t>(self->shared_from_this());
            this->push_to_parent = push;
            self->connect(&on_damage);
        }

        void schedule_instructions(std::vector<wf::scene::render_instruction_t>& instructions,
            const wf::render_target_t& target, wf::region_t& damage) override
        {
            wf::region_t ours = damage & self->get_bounding_box();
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
            if (self->paint)
            {
                self->paint(target, region);
            }
        }
    };
};
}
}
