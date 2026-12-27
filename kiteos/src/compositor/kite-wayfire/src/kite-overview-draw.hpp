// What Task view (kite-overview) is painted with: one small shader program
// that draws a picture, a plain shape, an outline or a soft shadow, each with
// round corners worked out per pixel. So cards, thumbnails and rings can grow
// and shrink on every frame of an animation without a single texture made for
// them, and their edges stay smooth at any scale and between two pixels.
//
// A picture is made smaller by averaging every pixel that falls into the new
// one (TAPS x TAPS readings, as many as the reduction needs): sharp, without
// the glitter a plain two-pixel reading gives small text.
//
// All places are in the target's logical coordinates. Use between begin() and
// end(); nothing else may bind a framebuffer in between.
#pragma once

#include "kite-overview-layout.hpp"

#include <wayfire/geometry.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/region.hpp>
#include <wayfire/util.hpp>
#include <wayfire/util/log.hpp>

#include <algorithm>
#include <cmath>
#include <vector>

namespace kite
{
namespace overview
{
class painter_t
{
  public:
    painter_t() = default;
    painter_t(const painter_t&) = delete;
    painter_t& operator =(const painter_t&) = delete;

    /** Makes the program before it is needed: a graphics driver may take a tenth of a second for it. */
    void warm()
    {
        if (!program && !refused)
        {
            OpenGL::render_begin();
            make();
            GL_CALL(glUseProgram(0));
            OpenGL::render_end();
        }
    }

    /** The program is made on first use; false when the driver refuses it. */
    bool begin(const wf::render_target_t& target, const wf::region_t& region)
    {
        this->target = &target;
        boxes.clear();
        for (const auto& b : region)
        {
            boxes.push_back(wlr_box_from_pixman_box(b));
        }

        OpenGL::render_begin(target);
        if (!program && !refused)
        {
            make();
        }

        if (!program)
        {
            return false;
        }

        GL_CALL(glUseProgram(program));
        GL_CALL(glActiveTexture(GL_TEXTURE0));
        GL_CALL(glUniform1i(u_tex, 0));
        const auto matrix = target.get_orthographic_projection();
        GL_CALL(glUniformMatrix4fv(u_mvp, 1, GL_FALSE, &matrix[0][0]));
        px = 1.0 / std::max(0.01f, target.scale);
        GL_CALL(glUniform1f(u_px, px));
        GL_CALL(glEnableVertexAttribArray(a_pos));
        GL_CALL(glEnable(GL_BLEND));
        GL_CALL(glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA));
        return true;
    }

    void end()
    {
        GL_CALL(glDisableVertexAttribArray(a_pos));
        GL_CALL(glBindTexture(GL_TEXTURE_2D, 0));
        GL_CALL(glUseProgram(0));
        OpenGL::render_end();
        target = nullptr;
    }

    /** Frees the program (needs the GL context: call from the plug-in). */
    void release()
    {
        if (program)
        {
            OpenGL::render_begin();
            GL_CALL(glDeleteProgram(program));
            OpenGL::render_end();
            program = 0;
        }

        refused = false;
    }

    /** TEX (its size in pixels: TW x TH) on DST: SRC is the part of it to
     *  show, 0 to 1 from the top left. FLIPPED: its first row is the lowest
     *  (what was drawn by GL; cairo's pictures start at the top). SHAPE cuts
     *  it (DST itself when empty), its corners RADIUS round. */
    void picture(GLuint tex, double tw, double th, bool flipped, const rect_t& dst, const rect_t& src, float alpha,
        const rect_t& shape = {}, double radius = 0)
    {
        if ((tex == (GLuint)-1) || (alpha <= 0) || dst.empty())
        {
            return;
        }

        const rect_t& cut = shape.empty() ? dst : shape;
        // How many of the picture's pixels go into one of the screen's.
        const double fx = src.w * tw / std::max(1e-6, dst.w / px), fy = src.h * th / std::max(1e-6, dst.h / px);
        const int taps  = std::clamp((int)std::ceil(std::max(fx, fy) - 0.05), 1, 8);
        GL_CALL(glBindTexture(GL_TEXTURE_2D, tex));
        GL_CALL(glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR));
        GL_CALL(glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR));
        GL_CALL(glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE));
        GL_CALL(glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE));
        // Texture coordinates of a point: uv = base + point * step.
        const double sx = src.w / dst.w, sy = src.h / dst.h;
        double ox = src.x - dst.x * sx, oy = src.y - dst.y * sy, ky = sy;
        if (flipped)
        {
            oy = 1.0 - oy;
            ky = -sy;
        }

        GL_CALL(glUniform4f(u_uv, ox, oy, sx, ky));
        GL_CALL(glUniform1i(u_taps, taps));
        GL_CALL(glUniform1i(u_mode, PICTURE));
        GL_CALL(glUniform4f(u_colour, alpha, alpha, alpha, alpha));
        shape_at(cut, radius, 0);
        draw(cut.grown(px));
    }

    void fill(const rect_t& r, const wf::color_t& colour, double radius, float alpha = 1)
    {
        if (r.empty() || (alpha <= 0))
        {
            return;
        }

        GL_CALL(glUniform1i(u_mode, FILL));
        ink(colour, alpha);
        shape_at(r, radius, 0);
        draw(r.grown(px));
    }

    /** An outline WIDTH thick, its outer edge on R. */
    void outline(const rect_t& r, double width, const wf::color_t& colour, double radius, float alpha = 1)
    {
        if (r.empty() || (alpha <= 0))
        {
            return;
        }

        GL_CALL(glUniform1i(u_mode, OUTLINE));
        ink(colour, alpha);
        shape_at(r, radius, width);
        draw(r.grown(px));
    }

    /** A soft shadow under R, DY lower, BLUR wide (as CSS writes it). */
    void shadow(const rect_t& r, double radius, double dy, double blur, double spread, float alpha)
    {
        if (r.empty() || (alpha <= 0))
        {
            return;
        }

        const rect_t s = r.grown(spread).moved(0, dy);
        GL_CALL(glUniform1i(u_mode, SHADOW));
        ink(wf::color_t{0, 0, 0, 1}, alpha);
        shape_at(s, radius + spread, blur / 2.0);
        draw(s.grown(blur * 1.5));
    }

  private:
    enum mode_t
    {
        PICTURE = 0,
        FILL    = 1,
        OUTLINE = 2,
        SHADOW  = 3,
    };

    const wf::render_target_t *target = nullptr;
    std::vector<wlr_box> boxes;
    double px = 1;
    GLuint program = 0;
    bool refused   = false;
    GLint a_pos = 0, u_mvp = -1, u_tex = -1, u_px = -1, u_uv = -1, u_taps = -1, u_mode = -1, u_colour = -1,
        u_box = -1, u_edge = -1;

    void ink(const wf::color_t& c, float alpha)
    {
        const float a = c.a * alpha;
        GL_CALL(glUniform4f(u_colour, c.r * a, c.g * a, c.b * a, a));
    }

    void shape_at(const rect_t& r, double radius, double extra)
    {
        GL_CALL(glUniform4f(u_box, r.cx(), r.cy(), r.w / 2.0, r.h / 2.0));
        GL_CALL(glUniform2f(u_edge, std::max(0.0, std::min(radius, std::min(r.w, r.h) / 2.0)), extra));
    }

    void draw(const rect_t& r)
    {
        const GLfloat points[] = {
            (GLfloat)r.x, (GLfloat)r.y, (GLfloat)r.right(), (GLfloat)r.y,
            (GLfloat)r.right(), (GLfloat)r.bottom(), (GLfloat)r.x, (GLfloat)r.bottom(),
        };
        GL_CALL(glBindBuffer(GL_ARRAY_BUFFER, 0));
        GL_CALL(glVertexAttribPointer(a_pos, 2, GL_FLOAT, GL_FALSE, 0, points));
        for (auto& b : boxes)
        {
            const rect_t box{(double)b.x, (double)b.y, (double)b.width, (double)b.height};
            if (box.meets(r))
            {
                target->logic_scissor(b);
                GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
            }
        }
    }

    void make()
    {
        static const char *vertex = R"(#version 100
attribute highp vec2 position;
uniform highp mat4 mvp;
varying highp vec2 at;
void main() {
    gl_Position = mvp * vec4(position, 0.0, 1.0);
    at = position;
})";
        static const char *fragment = R"(#version 100
precision highp float;
varying highp vec2 at;
uniform sampler2D tex;
uniform highp float px;
uniform highp vec4 uv;
uniform int taps;
uniform int mode;
uniform highp vec4 colour;
uniform highp vec4 box;
uniform highp vec2 edge;

float outside(vec2 p) {
    vec2 q = abs(p - box.xy) - box.zw + edge.x;
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - edge.x;
}

vec4 averaged() {
    vec2 mid = uv.xy + at * uv.zw;
    if (taps <= 1) {
        return texture2D(tex, mid);
    }
    vec2 one = uv.zw * px / float(taps);
    vec2 first = mid - one * (float(taps) - 1.0) * 0.5;
    vec4 sum = vec4(0.0);
    for (int y = 0; y < 8; y++) {
        if (y >= taps) { break; }
        for (int x = 0; x < 8; x++) {
            if (x >= taps) { break; }
            sum += texture2D(tex, first + one * vec2(float(x), float(y)));
        }
    }
    return sum / float(taps * taps);
}

void main() {
    float d = outside(at);
    if (mode == 3) {
        // Half of a Gaussian's edge, near enough: 1 well inside, 0 well out.
        float t = clamp(0.5 - d / (edge.y * 3.4), 0.0, 1.0);
        gl_FragColor = colour * (t * t * (3.0 - 2.0 * t));
        return;
    }
    float cover = clamp(0.5 - d / px, 0.0, 1.0);
    if (mode == 2) {
        cover *= clamp(0.5 + (d + edge.y) / px, 0.0, 1.0);
    }
    gl_FragColor = ((mode == 0) ? averaged() * colour : colour) * cover;
})";
        program = OpenGL::compile_program(vertex, fragment);
        if (!program)
        {
            refused = true;
            LOGE("kite-overview: the graphics driver refused Task view's shader");
            return;
        }

        a_pos    = glGetAttribLocation(program, "position");
        u_mvp    = glGetUniformLocation(program, "mvp");
        u_tex    = glGetUniformLocation(program, "tex");
        u_px     = glGetUniformLocation(program, "px");
        u_uv     = glGetUniformLocation(program, "uv");
        u_taps   = glGetUniformLocation(program, "taps");
        u_mode   = glGetUniformLocation(program, "mode");
        u_colour = glGetUniformLocation(program, "colour");
        u_box    = glGetUniformLocation(program, "box");
        u_edge   = glGetUniformLocation(program, "edge");
    }
};
}
}
