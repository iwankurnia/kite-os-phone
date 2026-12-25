// Where things are drawn while they move: the card under a finger, Task view's
// places, the preview of Back, and what a frame's list of pictures costs to
// repaint. Logical pixels, the screen's top left is 0, 0. Free of Wayfire
// (tests/motion-layout.cpp).
#pragma once

#include "kite-motion-spring.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace kite
{
namespace motion
{
struct rect_t
{
    double x = 0, y = 0, w = 0, h = 0;

    double right() const
    {
        return x + w;
    }

    double bottom() const
    {
        return y + h;
    }

    double cx() const
    {
        return x + w / 2;
    }

    double cy() const
    {
        return y + h / 2;
    }

    bool empty() const
    {
        return (w <= 0) || (h <= 0);
    }

    bool holds(double px, double py) const
    {
        return (px >= x) && (px < right()) && (py >= y) && (py < bottom());
    }

    rect_t grown(double by) const
    {
        return {x - by, y - by, w + 2 * by, h + 2 * by};
    }

    rect_t moved(double dx, double dy) const
    {
        return {x + dx, y + dy, w, h};
    }

    /** Smaller or larger about its middle. */
    rect_t scaled(double by) const
    {
        return {cx() - w * by / 2, cy() - h * by / 2, w * by, h * by};
    }

    rect_t cut(const rect_t& o) const
    {
        const double l = std::max(x, o.x), t = std::max(y, o.y);
        const double r = std::min(right(), o.right()), b = std::min(bottom(), o.bottom());
        return (r > l) && (b > t) ? rect_t{l, t, r - l, b - t} : rect_t{};
    }

    bool meets(const rect_t& o) const
    {
        return !cut(o).empty();
    }

    bool operator ==(const rect_t& o) const
    {
        return (x == o.x) && (y == o.y) && (w == o.w) && (h == o.h);
    }

    bool operator !=(const rect_t& o) const
    {
        return !(*this == o);
    }
};

inline rect_t mix(const rect_t& a, const rect_t& b, double p)
{
    return {mix(a.x, b.x, p), mix(a.y, b.y, p), mix(a.w, b.w, p), mix(a.h, b.h, p)};
}

struct screen_t
{
    double w = 0, h = 0;

    rect_t whole() const
    {
        return {0, 0, w, h};
    }
};


/** A card is the whole screen made smaller: its width gives the scale, its
 *  height how much of the picture shows, from the top. */
struct card_pose_t
{
    rect_t at;
    double radius = 0;
};

inline double card_scale(double lift, screen_t s)
{
    return std::clamp(1 - tuning::CARD_SHRINK * std::max(0.0, lift) / s.h, tuning::CARD_LEAST, 1.0);
}

/** Under a finger that is LIFT above the bottom and SHIFT to the right: the
 *  card's lower edge stays exactly as far below the finger as it was. */
inline card_pose_t card_under_finger(double lift, double shift, screen_t s)
{
    const double k = card_scale(lift, s);
    const double w = s.w * k, h = s.h * k;
    const double round = std::max(ramp(lift, 0, 60), ramp(std::abs(shift), 0, 40));
    return {{s.w / 2 + shift - w / 2, s.h - lift - h, w, h}, tuning::CARD_RADIUS * round};
}

/** The app PLACES to the right of the one under the finger (-1: before it). */
inline card_pose_t card_beside(const card_pose_t& front, int places)
{
    card_pose_t p = front;
    p.at.x += places * (front.at.w + tuning::CARD_GAP);
    return p;
}

/** How far apart two apps are when they are not lifted. */
inline double card_step(screen_t s)
{
    return s.w + tuning::CARD_GAP;
}

/** Something of the whole screen, drawn into a card at POSE. */
inline rect_t into(const rect_t& r, const rect_t& pose, screen_t s)
{
    const double k = pose.w / s.w;
    return {pose.x + r.x * k, pose.y + r.y * k, r.w * k, r.h * k};
}

/** Four springs and one for the opacity: a card on its way. */
struct card_spring_t
{
    spring_t cx, cy, w, h, alpha{1, 1.0 / 200};

    void set(const rect_t& r, double a = 1)
    {
        cx.set(r.cx());
        cy.set(r.cy());
        w.set(r.w);
        h.set(r.h);
        alpha.set(a);
    }

    void to(const rect_t& r, spring_spec_t how, double a = 1)
    {
        cx.to(r.cx(), how);
        cy.to(r.cy(), how);
        w.to(r.w, how);
        h.to(r.h, how);
        alpha.to(a, tuning::FADE);
    }

    /** The speed of each side of it, from two places DT apart. */
    void push(const rect_t& a, const rect_t& b, double dt)
    {
        cx.velocity = (b.cx() - a.cx()) / dt;
        cy.velocity = (b.cy() - a.cy()) / dt;
        w.velocity  = (b.w - a.w) / dt;
        h.velocity  = (b.h - a.h) / dt;
    }

    void step(double dt)
    {
        for (auto s : {&cx, &cy, &w, &h, &alpha})
        {
            s->step(dt);
        }
    }

    void finish()
    {
        for (auto s : {&cx, &cy, &w, &h, &alpha})
        {
            s->finish();
        }
    }

    bool resting() const
    {
        return cx.resting() && cy.resting() && w.resting() && h.resting() && alpha.resting();
    }

    rect_t at() const
    {
        const double ww = std::max(1.0, w.value), hh = std::max(1.0, h.value);
        return {cx.value - ww / 2, cy.value - hh / 2, ww, hh};
    }

    rect_t target() const
    {
        return {cx.target - w.target / 2, cy.target - h.target / 2, w.target, h.target};
    }
};

/** Task view: two columns upright, more in landscape. Every app is on the side
 *  it was on along the bottom edge: the one in front at the right, the one
 *  before it at its left, older ones below in the same order. An odd number
 *  leaves the last place at the left empty: the oldest app is on the right,
 *  as every other first one of a row. */
struct tasks_layout_t
{
    std::vector<rect_t> cards; // the latest first; the picture alone, its name is HEADER above it
    double full = 0;           // how far it can be scrolled (0: all of it is there)
    static constexpr double HEADER = 32, GAP = 12, SIDE = 16, TOP = 92, BOTTOM = 120;
};

inline tasks_layout_t tasks_layout(int count, screen_t s)
{
    tasks_layout_t l;
    const double tall = s.h - l.TOP - l.BOTTOM;
    if (count == 1)
    {
        // Alone it is in the middle, and larger.
        const double h = std::max(80.0, std::min(tall - l.HEADER, 0.6 * s.h));
        const double w = std::min(h * s.w / s.h, s.w - 2 * l.SIDE);
        l.cards.push_back({(s.w - w) / 2, l.TOP + l.HEADER + (tall - l.HEADER - h) / 2, w, h});
        return l;
    }

    const double room = s.w - 2 * l.SIDE;
    const int columns = std::max(2, (int)std::floor((room + l.GAP) / (158 + l.GAP)));
    const double w    = (room - (columns - 1) * l.GAP) / columns;
    double h = (tall - l.GAP) / 2 - l.HEADER;
    if (h < 140)
    {
        h = tall - l.HEADER; // landscape: one row
    }

    h = std::max(80.0, std::min({h, 248.0, w * s.h / s.w}));
    for (int i = 0; i < count; i++)
    {
        const int row = i / columns, column = columns - 1 - i % columns;
        l.cards.push_back({l.SIDE + column * (w + l.GAP), l.TOP + l.HEADER + row * (l.HEADER + h + l.GAP), w, h});
    }

    if (count)
    {
        l.full = std::max(0.0, l.cards.back().bottom() + l.BOTTOM - s.h);
    }

    return l;
}

/** The page under a finger that is IN from the left (or the right) edge:
 *  smaller, a little away from the edge, 8 from the other one. */
inline card_pose_t back_preview(double in, bool from_left, screen_t s)
{
    const double q = 1 - ramp(in, 0, s.w * tuning::BACK_FULL);
    const double e = 1 - q * q;
    const double k = 1 - tuning::BACK_SHRINK * e;
    const double w = s.w * k, h = s.h * k;
    const double shift = tuning::BACK_SHIFT * e * (from_left ? 1 : -1);
    return {{(s.w - w) / 2 + shift, (s.h - h) / 2, w, h}, tuning::CARD_RADIUS * ramp(in, 0, 40)};
}

// -------------------------------------------------------- a frame's pictures --

/** One thing drawn. KEY says which thing it is from frame to frame. */
struct item_t
{
    enum kind_t
    {
        PICTURE,
        FILL,
        SHADOW,
        ARC, // the waiting ring
    };

    kind_t kind = FILL;
    uint64_t key = 0, version = 0;
    rect_t dst;       // all of the picture (or the shape)
    rect_t clip;      // what of it shows
    double top = 0, bottom = 0; // the clip's corner radii
    float alpha = 1;
    float shade = 1; // darker by this: what dims the screen costs no pass of its own
    float r = 0, g = 0, b = 0;
    bool opaque = false; // the picture itself has no holes
    double turn = 0;     // ARC: how far round; PICTURE: its pixels to one of the screen's
    std::vector<rect_t> changed; // of the picture, in dst's coordinates

    bool like(const item_t& o) const
    {
        return (kind == o.kind) && (key == o.key) && (dst == o.dst) && (clip == o.clip) && (top == o.top) &&
               (bottom == o.bottom) && (alpha == o.alpha) && (shade == o.shade) && (r == o.r) && (g == o.g) && (b == o.b) &&
               (opaque == o.opaque) && (turn == o.turn);
    }

    /** All it touches. */
    rect_t reach() const
    {
        return kind == SHADOW ? clip.grown(top) : clip;
    }

    /** What it surely covers completely: a rectangle inside its round corners. */
    rect_t solid() const
    {
        if ((kind == SHADOW) || (kind == ARC) || (alpha < 1) || ((kind == PICTURE) && !opaque))
        {
            return {};
        }

        const rect_t shown = (kind == PICTURE) ? clip.cut(dst) : clip;
        const double t = std::ceil(top), b = std::ceil(bottom);
        return {shown.x, shown.y + t, shown.w, shown.h - t - b};
    }
};

/** What has to be painted again when the list of pictures OLD becomes NOW. */
inline std::vector<rect_t> repaint(const std::vector<item_t>& old, const std::vector<item_t>& now, screen_t s)
{
    bool same = old.size() == now.size();
    for (size_t i = 0; same && (i < now.size()); i++)
    {
        same = (old[i].key == now[i].key) && (old[i].kind == now[i].kind);
    }

    if (!same)
    {
        // Something came or went. What is above and below may have been left
        // out before: the whole screen, once.
        return {s.whole()};
    }

    std::vector<rect_t> out;
    auto add = [&] (const rect_t& r)
    {
        const auto c = r.cut(s.whole());
        if (!c.empty())
        {
            out.push_back(c);
        }
    };
    for (size_t i = 0; i < now.size(); i++)
    {
        if (!now[i].like(old[i]))
        {
            add(old[i].reach());
            add(now[i].reach());
        } else if (now[i].version != old[i].version)
        {
            if (now[i].changed.empty())
            {
                add(now[i].reach());
            }

            for (const auto& c : now[i].changed)
            {
                add(c.cut(now[i].reach()));
            }
        }
    }

    return out;
}
}
}
