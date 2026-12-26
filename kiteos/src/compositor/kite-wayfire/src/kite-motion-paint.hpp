// Paints a frame's list of pictures (item_t) for kite-mobile-motion, with as
// little work for the graphics chip as it can be done:
//
// - from front to back every item is cut by what surely covers it, so no
//   pixel is painted twice where a card or a page is opaque;
// - the inside of an opaque item is copied without blending and without the
//   round-corner sum; only its border of at most a corner's height is blended;
// - round corners and shadows are worked out per pixel: no texture is made
//   for them, at any size.
//
// Apps' own textures are used as they are (wf::texture_t), nothing is copied.
#pragma once

#include "kite-motion-layout.hpp"

#include <wayfire/geometry.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/plugins/common/cairo-util.hpp>
#include <wayfire/region.hpp>
#include <wayfire/util/log.hpp>

#include <GLES2/gl2ext.h>
#include <functional>
#include <vector>

namespace kite
{
namespace motion
{
/** The whole pixels around R. */
inline wf::geometry_t around(const rect_t& r)
{
    const int x = std::floor(r.x + 1e-6), y = std::floor(r.y + 1e-6);
    return {x, y, (int)std::ceil(r.right() - 1e-6) - x, (int)std::ceil(r.bottom() - 1e-6) - y};
}

/** The whole pixels inside R. */
inline wf::geometry_t within(const rect_t& r)
{
    const int x = std::ceil(r.x - 1e-6), y = std::ceil(r.y - 1e-6);
    return {x, y, std::max(0, (int)std::floor(r.right() + 1e-6) - x), std::max(0, (int)std::floor(r.bottom() + 1e-6) - y)};
}

class painter_t
{
  public:
    painter_t() = default;
    painter_t(const painter_t&) = delete;
    painter_t& operator =(const painter_t&) = delete;

    /** Which texture is behind a PICTURE item; tex_id of -1: none (left out). */
    using source_t = std::function<wf::texture_t(const item_t&)>;

    /** ITEMS lie from the bottom up. Outside of a render pass of its own:
     *  binds TARGET itself. Returns how many pixels it painted (logical). */
    double paint(const wf::render_target_t& target, const wf::region_t& damage, const std::vector<item_t>& items,
        const source_t& source)
    {
        std::vector<wf::region_t> parts(items.size());
        wf::region_t left = damage;
        for (size_t i = items.size(); i-- > 0;)
        {
            parts[i] = left & around(items[i].reach().grown(0.34));
            const auto inside = within(items[i].solid());
            if ((inside.width > 0) && (inside.height > 0))
            {
                left ^= inside;
            }

            if (left.empty())
            {
                break;
            }
        }

        OpenGL::render_begin(target);
        if (!ready() && !make())
        {
            OpenGL::render_end();
            return 0;
        }

        this->target = &target;
        px     = 1.0 / std::max(0.01f, target.scale);
        matrix = target.get_orthographic_projection();
        area   = 0;
        for (size_t i = 0; i < items.size(); i++)
        {
            if (!parts[i].empty() && (items[i].alpha > 0))
            {
                draw(items[i], parts[i], source);
            }
        }

        this->target = nullptr;
        GL_CALL(glEnable(GL_BLEND));
        GL_CALL(glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA));
        OpenGL::render_end();
        return area;
    }

    /** False when the graphics driver cannot do it: the plug-in then moves
     *  nothing, and windows simply come and go. */
    bool prepare()
    {
        OpenGL::render_begin();
        const bool ok = ready() || make();
        OpenGL::render_end();
        return ok;
    }

    /** Needs no context of its own; call it before the plug-in goes. */
    void release()
    {
        if (made)
        {
            OpenGL::render_begin();
            plain.free_resources();
            shaped.free_resources();
            shapes.free_resources();
            OpenGL::render_end();
        }

        made = refused = false;
    }

    /** SOURCE, blurred at 1 / DOWN of its size, into BUFFER: three passes over
     *  a picture so small that this costs less than one frame. */
    void blur(const wf::texture_t& source, wf::framebuffer_t& buffer, int width, int height)
    {
        OpenGL::render_begin();
        if (!ready() && !make())
        {
            OpenGL::render_end();
            return;
        }

        wf::framebuffer_t other;
        buffer.allocate(width, height);
        other.allocate(width, height);
        OpenGL::render_end();
        pass(source, other, 4.0 / width, 4.0 / height, 0.35); // spread while it shrinks
        for (double r : {1.5, 3.5})
        {
            pass(wf::texture_t{other.tex}, buffer, r / width, 0, 1);
            pass(wf::texture_t{buffer.tex}, other, 0, r / height, 1);
        }

        pass(wf::texture_t{other.tex}, buffer, 1.0 / width, 1.0 / height, 1);
        OpenGL::render_begin();
        other.release();
        OpenGL::render_end();
    }

    /** Draws, a small thing each time, all that a movement draws with: see
     *  kite-motion-rehearsal.hpp. STEP counts from 0 to STEPS; WHERE is a place
     *  in TARGET that nobody sees. */
    static constexpr int STEPS = 7;
    // The pictures are of no power of two, as windows are: a driver may read those in another way, with other code.
    static constexpr int WIDE = 18, HIGH = 14;

    void practise(int step, const wf::render_target_t& target, const wf::geometry_t& where)
    {
        const rect_t all{(double)where.x, (double)where.y, (double)where.width, (double)where.height};
        const auto whole = target.get_orthographic_projection();
        item_t i;
        i.key = 1;
        i.dst = i.clip = all;
        i.top = i.bottom = 4;
        std::vector<item_t> items;
        switch (step)
        {
          case 0: // plain colours, a shadow, the waiting ring
            for (auto kind : {item_t::FILL, item_t::SHADOW, item_t::ARC})
            {
                i.kind  = kind;
                i.alpha = kind == item_t::FILL ? 1 : 0.5;
                items.push_back(i);
            }

            paint(target, wf::region_t{where}, items, [] (const item_t&) { return wf::texture_t{(GLuint)-1}; });
            break;

          case 1: // an app's picture as it hands it over, with and without clear parts, and a copy of one
          case 2:
          case 3:
          {
            wf::framebuffer_t copy;
            GLuint own = 0;
            OpenGL::render_begin();
            const std::vector<uint32_t> grey(WIDE * HIGH, 0xff808080);
            if (step == 3)
            {
                copy.allocate(WIDE, HIGH);
            } else
            {
                GL_CALL(glGenTextures(1, &own));
                GL_CALL(glBindTexture(GL_TEXTURE_2D, own));
                GL_CALL(glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR));
                GL_CALL(glTexImage2D(GL_TEXTURE_2D, 0, GL_BGRA_EXT, WIDE, HIGH, 0, GL_BGRA_EXT, GL_UNSIGNED_BYTE, grey.data()));
                GL_CALL(glBindTexture(GL_TEXTURE_2D, 0));
            }

            OpenGL::render_end();
            wf::texture_t tex{step == 3 ? copy.tex : own};
            tex.type = step == 2 ? wf::TEXTURE_TYPE_RGBX : wf::TEXTURE_TYPE_RGBA;
            i.kind   = item_t::PICTURE;
            i.opaque = true; // its middle is copied, its border is blended
            items    = {i};
            paint(target, wf::region_t{where}, items, [&] (const item_t&) { return tex; });
            // Wayfire's own way, for windows at rest, moved and turned ones
            OpenGL::render_begin(target);
            target.logic_scissor(where);
            OpenGL::render_transformed_texture(tex, where, whole, glm::vec4(1, 1, 1, 0.5));
            OpenGL::render_end();
            OpenGL::render_begin();
            copy.release();
            if (own)
            {
                GL_CALL(glDeleteTextures(1, &own));
            }

            OpenGL::render_end();
            break;
          }

          case 4: // what is drawn here with cairo: Back's bubble, names, signs (red and blue change places in the reading)
          {
            auto drawn = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, WIDE, HIGH);
            wf::simple_texture_t tex;
            OpenGL::render_begin();
            cairo_surface_upload_to_texture(drawn, tex);
            OpenGL::render_end();
            cairo_surface_destroy(drawn);
            wf::texture_t as_read{tex.tex};
            as_read.invert_y = true;
            i.kind   = item_t::PICTURE;
            i.opaque = false;
            items    = {i};
            paint(target, wf::region_t{where}, items, [&] (const item_t&) { return as_read; });
            break;
          }

          case 5: // Wayfire's plain colour, and the screen as it is, kept (the lock, a turn)
          {
            OpenGL::render_begin(target);
            target.logic_scissor(where);
            OpenGL::render_rectangle(where, {0.5, 0.5, 0.5, 0.5}, whole);
            OpenGL::render_end();
            wf::framebuffer_t copy;
            OpenGL::render_begin();
            copy.allocate(WIDE, HIGH);
            GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, target.fb));
            GL_CALL(glBindFramebuffer(GL_DRAW_FRAMEBUFFER, copy.fb));
            GL_CALL(glDisable(GL_SCISSOR_TEST));
            GL_CALL(glBlitFramebuffer(0, 0, WIDE, HIGH, 0, 0, WIDE, HIGH, GL_COLOR_BUFFER_BIT, GL_NEAREST));
            copy.release();
            OpenGL::render_end();
            break;
          }

          default: // the wallpaper behind Task view, melted
          {
            wf::framebuffer_t from, to;
            OpenGL::render_begin();
            from.allocate(WIDE, HIGH);
            OpenGL::render_end();
            blur(wf::texture_t{from.tex}, to, WIDE, HIGH);
            OpenGL::render_begin();
            from.release();
            to.release();
            OpenGL::render_end();
            break;
          }
        }

        // A driver may put it off until the frame is handed over: not that.
        OpenGL::render_begin();
        GL_CALL(glFlush());
        OpenGL::render_end();
    }

  private:
    OpenGL::program_t plain, shaped, shapes, soft;
    const wf::render_target_t *target = nullptr;
    glm::mat4 matrix{1.0};
    double px = 1, area = 0;
    bool made = false, refused = false;

    bool ready() const
    {
        return made;
    }

    void draw(const item_t& i, const wf::region_t& part, const source_t& source)
    {
        if (i.kind != item_t::PICTURE)
        {
            wf::region_t border = part;
            const auto inside   = within(i.solid());
            if ((i.kind == item_t::FILL) && (inside.width > 0) && (inside.height > 0))
            {
                // The plain middle: a clear, the cheapest thing there is.
                wf::region_t middle = part & inside;
                border ^= inside;
                for (const auto& b : middle)
                {
                    scissor(b);
                    OpenGL::clear({i.r * i.shade, i.g * i.shade, i.b * i.shade, 1.0}, GL_COLOR_BUFFER_BIT);
                }
            }

            if (!border.empty())
            {
                shape(i, border);
            }

            return;
        }

        const auto tex = source(i);
        const rect_t shown = i.clip.cut(i.dst);
        if ((tex.tex_id == (GLuint) - 1) || shown.empty())
        {
            return;
        }

        const auto inside = within(i.solid());
        wf::region_t border = part;
        if ((inside.width > 0) && (inside.height > 0))
        {
            wf::region_t middle = part & inside;
            border ^= inside;
            if (!middle.empty())
            {
                GL_CALL(glDisable(GL_BLEND));
                picture(plain, i, tex, shown, middle);
            }
        }

        if (!border.empty())
        {
            GL_CALL(glEnable(GL_BLEND));
            GL_CALL(glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA));
            picture(shaped, i, tex, shown, border);
        }
    }

    void scissor(const pixman_box32_t& b)
    {
        target->logic_scissor(wlr_box_from_pixman_box(b));
        area += double(b.x2 - b.x1) * (b.y2 - b.y1);
    }

    static void quad(OpenGL::program_t& p, const rect_t& r, GLfloat (& points)[8])
    {
        const GLfloat all[] = {
            (GLfloat)r.x, (GLfloat)r.y, (GLfloat)r.right(), (GLfloat)r.y,
            (GLfloat)r.right(), (GLfloat)r.bottom(), (GLfloat)r.x, (GLfloat)r.bottom(),
        };
        std::copy(std::begin(all), std::end(all), points);
        GL_CALL(glBindBuffer(GL_ARRAY_BUFFER, 0));
        p.attrib_pointer("position", 2, 0, points);
    }

    void run(const wf::region_t& part)
    {
        for (const auto& b : part)
        {
            scissor(b);
            GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
        }
    }

    void picture(OpenGL::program_t& p, const item_t& i, const wf::texture_t& tex, const rect_t& shown,
        const wf::region_t& part)
    {
        p.use(tex.type);
        p.set_active_texture(tex);
        GL_CALL(glTexParameteri(tex.target, GL_TEXTURE_MAG_FILTER, GL_LINEAR));
        GL_CALL(glTexParameteri(tex.target, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE));
        GL_CALL(glTexParameteri(tex.target, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE));
        p.uniformMatrix4f("mvp", matrix);
        p.uniform4f("place", {i.dst.x, i.dst.y, 1.0 / i.dst.w, 1.0 / i.dst.h});
        // Shrunk by more than a third: four readings, or small text glitters.
        const bool four = i.turn > 1.34; // turn: the picture's pixels to one of the screen's
        const float e   = four ? 0.25f * i.turn * px : 0.0f;
        p.uniform2f("spread", e / i.dst.w, e / i.dst.h);
        p.uniform1f("shade", i.shade);
        if (&p == &shaped)
        {
            p.uniform1f("strength", i.alpha);
            edges(p, i);
        }

        GLfloat points[8];
        quad(p, shown.grown(&p == &shaped ? px : 0), points);
        run(part);
        p.deactivate();
        GL_CALL(glBindTexture(tex.target, 0));
    }

    void edges(OpenGL::program_t& p, const item_t& i)
    {
        const double most = std::min(i.clip.w, i.clip.h) / 2;
        p.uniform4f("box", {i.clip.cx(), i.clip.cy(), i.clip.w / 2, i.clip.h / 2});
        p.uniform2f("corner", std::clamp(i.top, 0.0, most), std::clamp(i.bottom, 0.0, most));
        p.uniform1f("px", px);
    }

    void shape(const item_t& i, const wf::region_t& part)
    {
        GL_CALL(glEnable(GL_BLEND));
        GL_CALL(glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA));
        shapes.use(wf::TEXTURE_TYPE_RGBA);
        shapes.uniformMatrix4f("mvp", matrix);
        const float a = i.alpha, c = a * i.shade;
        shapes.uniform4f("ink", {i.r * c, i.g * c, i.b * c, a});
        item_t e = i;
        if (i.kind == item_t::SHADOW)
        {
            e.top = e.bottom = i.bottom; // top is how far it reaches
        }

        edges(shapes, e);
        shapes.uniform1f("mode", i.kind == item_t::SHADOW ? 1 : (i.kind == item_t::ARC ? 2 : 0));
        shapes.uniform1f("extra", i.kind == item_t::SHADOW ? i.top : i.turn);
        GLfloat points[8];
        quad(shapes, i.reach().grown(px), points);
        run(part);
        shapes.deactivate();
    }

    void pass(const wf::texture_t& from, wf::framebuffer_t& to, double dx, double dy, double both)
    {
        OpenGL::render_begin(to);
        GL_CALL(glDisable(GL_BLEND));
        soft.use(from.type);
        soft.set_active_texture(from);
        GL_CALL(glTexParameteri(from.target, GL_TEXTURE_MAG_FILTER, GL_LINEAR));
        GL_CALL(glTexParameteri(from.target, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE));
        GL_CALL(glTexParameteri(from.target, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE));
        soft.uniform2f("stride", dx, dy);
        soft.uniform1f("both", both);
        static const GLfloat points[] = {-1, -1, 1, -1, 1, 1, -1, 1};
        soft.attrib_pointer("position", 2, 0, points);
        GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
        soft.deactivate();
        GL_CALL(glBindTexture(from.target, 0));
        GL_CALL(glEnable(GL_BLEND));
        OpenGL::render_end();
    }

    bool make()
    {
        if (refused)
        {
            return false;
        }

        static const char *vertex = R"(#version 100
attribute highp vec2 position;
uniform highp mat4 mvp;
varying highp vec2 at;
void main() {
    gl_Position = mvp * vec4(position, 0.0, 1.0);
    at = position;
})";
        static const std::string head = R"(#version 100
@builtin_ext@
precision highp float;
varying highp vec2 at;
@builtin@
uniform highp vec4 place;
uniform highp vec2 spread;
uniform highp float shade;
vec4 read_it() {
    vec2 uv = (at - place.xy) * place.zw;
    uv.y = 1.0 - uv.y;
    if (spread.x == 0.0) {
        return get_pixel(uv);
    }
    return 0.25 * (get_pixel(uv + spread) + get_pixel(uv - spread) +
        get_pixel(uv + vec2(spread.x, -spread.y)) + get_pixel(uv + vec2(-spread.x, spread.y)));
}
vec4 seen() {
    vec4 c = read_it();
    return vec4(c.rgb * shade, c.a);
}
)";
        static const std::string corners = R"(
uniform highp vec4 box;
uniform highp vec2 corner;
uniform highp float px;
float outside(vec2 p) {
    vec2 d = p - box.xy;
    float r = d.y < 0.0 ? corner.x : corner.y;
    vec2 q = abs(d) - box.zw + r;
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
}
)";
        plain.compile(vertex, head + "void main() { gl_FragColor = seen(); }\n");
        shaped.compile(vertex, head + corners + R"(
uniform highp float strength;
void main() {
    gl_FragColor = seen() * (strength * clamp(0.5 - outside(at) / px, 0.0, 1.0));
}
)");
        const std::string fill = R"(#version 100
precision highp float;
varying highp vec2 at;
uniform highp vec4 ink;
uniform highp float mode;
uniform highp float extra;
)" + corners + R"(
void main() {
    float d = outside(at);
    if (mode > 1.5) {
        // The waiting ring: 3 wide, a quarter of it missing, turned by extra.
        float ring = clamp(0.5 - (abs(d + 1.5) - 1.5) / px, 0.0, 1.0);
        vec2 p = at - box.xy;
        float a = fract(atan(p.y, p.x) / 6.2831853 - extra);
        gl_FragColor = ink * (ring * smoothstep(0.05, 0.9, a));
    } else if (mode > 0.5) {
        float t = clamp(1.0 - max(d, 0.0) / extra, 0.0, 1.0);
        gl_FragColor = ink * (t * t * (3.0 - 2.0 * t));
    } else {
        gl_FragColor = ink * clamp(0.5 - d / px, 0.0, 1.0);
    }
}
)";
        const GLuint id = OpenGL::compile_program(vertex, fill);
        static const char *whole = R"(#version 100
attribute highp vec2 position;
varying highp vec2 at;
void main() {
    gl_Position = vec4(position, 0.0, 1.0);
    at = position * 0.5 + 0.5;
})";
        soft.compile(whole, R"(#version 100
@builtin_ext@
precision highp float;
varying highp vec2 at;
@builtin@
uniform highp vec2 stride;
uniform highp float both;
void main() {
    vec4 s = get_pixel(at) * 0.28;
    s += (get_pixel(at + stride) + get_pixel(at - stride)) * 0.22;
    vec2 o = both < 0.9 ? vec2(stride.x, -stride.y) : stride * 2.0;
    s += (get_pixel(at + o) + get_pixel(at - o)) * 0.14;
    gl_FragColor = s;
}
)");
        if (!id || !plain.get_program_id(wf::TEXTURE_TYPE_RGBA) || !shaped.get_program_id(wf::TEXTURE_TYPE_RGBA) ||
            !soft.get_program_id(wf::TEXTURE_TYPE_RGBA))
        {
            refused = true;
            LOGE("kite-mobile-motion: the graphics driver refused a shader; nothing will be drawn by it");
            return false;
        }

        shapes.set_simple(id);
        made = true;
        return true;
    }
};
}
}
