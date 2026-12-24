// Where everything is in Task view (kite-overview): the desktop as a card, its
// neighbours at the sides, the windows laid out on it, the row of desktop
// thumbnails. Kept apart from Wayfire so that tests/overview-layout.cpp can
// check it without a compositor. The behaviour is GNOME's overview's, written
// from docs/notes/gnome-task-view.md; coordinates are the output's own, in
// logical pixels, and never rounded here (the drawing puts what is at rest on
// whole screen pixels).
#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <numeric>
#include <vector>

namespace kite
{
namespace overview
{
struct rect_t
{
    double x = 0, y = 0, w = 0, h = 0;

    double cx() const
    {
        return x + w / 2.0;
    }

    double cy() const
    {
        return y + h / 2.0;
    }

    double right() const
    {
        return x + w;
    }

    double bottom() const
    {
        return y + h;
    }

    bool empty() const
    {
        return (w <= 0) || (h <= 0);
    }

    bool has(double px, double py) const
    {
        return (px >= x) && (py >= y) && (px < x + w) && (py < y + h);
    }

    bool meets(const rect_t& o) const
    {
        return !empty() && !o.empty() && (x < o.x + o.w) && (o.x < x + w) && (y < o.y + o.h) && (o.y < y + h);
    }

    rect_t moved(double dx, double dy) const
    {
        return {x + dx, y + dy, w, h};
    }

    rect_t grown(double d) const
    {
        return {x - d, y - d, w + 2 * d, h + 2 * d};
    }

    /** K times the size, about the point PX, PY. */
    rect_t scaled(double k, double px, double py) const
    {
        return {px + (x - px) * k, py + (y - py) * k, w * k, h * k};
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

inline double lerp(double a, double b, double t)
{
    return a + (b - a) * t;
}

inline rect_t lerp(const rect_t& a, const rect_t& b, double t)
{
    return {lerp(a.x, b.x, t), lerp(a.y, b.y, t), lerp(a.w, b.w, t), lerp(a.h, b.h, t)};
}

/** What lies in A, as it lies in B (A stretched onto B). */
inline rect_t mapped(const rect_t& r, const rect_t& a, const rect_t& b)
{
    if ((a.w <= 0) || (a.h <= 0))
    {
        return b;
    }

    const double kx = b.w / a.w, ky = b.h / a.h;
    return {b.x + (r.x - a.x) * kx, b.y + (r.y - a.y) * ky, r.w * kx, r.h * ky};
}

// ------------------------------------------------------------ the picture --

constexpr double SPACING_RATIO = 0.02;  // the breathing space, of the work area's height
constexpr double CARD_MAX = 0.80;       // the card, of the work area's height, at most
constexpr double INACTIVE = 0.94;       // a neighbour's size beside the card on screen
constexpr double GAP_MIN  = 24, GAP_MAX = 80; // between two cards
constexpr double CARD_RADIUS  = 24;
constexpr double SEARCH_TOP   = 12;     // over the search field,
constexpr double SEARCH_H     = 36;     // its height,
constexpr double SEARCH_UNDER = 12;     // and under it
constexpr double THUMB_RATIO  = 0.08;   // a thumbnail, of the work area's height
constexpr double THUMB_MIN    = 48;
constexpr double THUMB_GAP    = 10;
constexpr double THUMB_FILL   = 0.9;    // the row is at most this much of the screen's width
constexpr double NAME_H = 25;           // the line of names under the thumbnails
constexpr double THUMB_CLOSE = 22;      // the X on a thumbnail
constexpr double ROW_EDGE = 12;         // the row never starts nearer to the screen's edge than this
constexpr double AWAY   = 100;          // between two desktops while Task view is shut (none is seen)

struct frame_in_t
{
    rect_t output;        // the screen, its own coordinates: 0, 0, width, height
    rect_t work;          // what the taskbar and a status bar leave
    double lift   = 0;    // px at the foot kept clear besides (a taskbar that hides, but is up now)
    bool search   = true; // the search field is on this screen
    int thumbs    = 0;    // places in the row of thumbnails, "New desktop" too (0: no row on this screen)
};

struct frame_t
{
    rect_t card;          // the desktop on screen
    double pitch = 0;     // from one card's middle to the next one's
    rect_t strip;         // the row of thumbnails
    double thumb_w = 0, thumb_h = 0;
};

inline double clamp(double v, double lo, double hi)
{
    return std::max(lo, std::min(v, hi));
}

/** The gap between two cards of width CARD_W on a screen AREA_W wide. */
inline double card_gap(double area_w, double card_w)
{
    return clamp((area_w - card_w) / 2.0 - 0.4 * card_w, GAP_MIN, GAP_MAX);
}

inline frame_t frame(const frame_in_t& in)
{
    frame_t out;
    const double height = std::max(1.0, in.work.h - in.lift);
    const double s  = std::round(SPACING_RATIO * height);
    double top      = in.work.y + (in.search ? SEARCH_TOP + SEARCH_H + SEARCH_UNDER : s);
    const double foot = in.work.y + height - s;
    const double aspect = in.work.w / std::max(1.0, in.work.h);

    if (in.thumbs > 0)
    {
        double h = std::max(THUMB_MIN, std::round(THUMB_RATIO * height));
        double w = h * aspect;
        const double room = THUMB_FILL * in.output.w - (in.thumbs - 1) * THUMB_GAP;
        if (w * in.thumbs > room)
        {
            w = std::max(8.0, room / in.thumbs);
            h = w / aspect;
        }

        out.thumb_w = std::round(w);
        out.thumb_h = std::round(h);
        const double row = in.thumbs * out.thumb_w + (in.thumbs - 1) * THUMB_GAP;
        top += std::round(0.4 * s);
        out.strip = {in.output.x + (in.output.w - row) / 2.0, top, row, out.thumb_h + NAME_H};
        top = out.strip.bottom() + s;
    }

    const double room = std::max(1.0, foot - top);
    const double h    = std::min(room, CARD_MAX * height);
    const double w    = std::min(h * aspect, in.output.w * 0.92);
    out.card  = {in.output.x + (in.output.w - w) / 2.0, top + (room - w / aspect) / 2.0, w, w / aspect};
    out.pitch = w + card_gap(in.output.w, w);
    return out;
}

/** The thumbnail of desktop I of N, "New desktop" being the last (their full
 *  number may be shrinking or growing: SHARE is how much of its place each
 *  has, 0 to 1). SHIFT: how far the row is from the middle; it stays on the
 *  screen, though. */
inline std::vector<rect_t> thumbs(const frame_t& f, const std::vector<double>& share, double extra_before = -1,
    double extra_w = 0, double shift = 0)
{
    std::vector<rect_t> out(share.size());
    double total = 0;
    for (size_t i = 0; i < share.size(); i++)
    {
        total += (f.thumb_w + THUMB_GAP) * share[i];
    }

    total += extra_w - THUMB_GAP;
    double x = f.strip.cx() - total / 2.0;
    const double left = std::min(0.0, ROW_EDGE - x), right = std::max(0.0, 2 * f.strip.cx() - ROW_EDGE - x - total);
    x += std::max(left, std::min(shift, right));
    for (size_t i = 0; i < share.size(); i++)
    {
        if ((double)i == extra_before)
        {
            x += extra_w;
        }

        out[i] = {x, f.strip.y, f.thumb_w * share[i], f.thumb_h};
        x += (f.thumb_w + THUMB_GAP) * share[i];
    }

    return out;
}

/** How far the row, which is centred, has to be from the middle after a click
 *  in it, so that the right thing lies under the pointer for the next one:
 *  PLACES is by how many places it got wider (-1, 0 or 1), a place being STEP
 *  wide. After "New desktop": that again. After an X: the next desktop's, or,
 *  when it was the LAST one's, the one's before it. */
inline double hold_shift(int places, double step, bool last)
{
    return -std::abs(places) * step / 2 + (last ? step : 0);
}

/** The X that takes a desktop away, on its thumbnail's top right corner. */
inline rect_t thumb_close(const rect_t& thumb)
{
    return {thumb.right() - THUMB_CLOSE / 2 - 8, thumb.y - THUMB_CLOSE / 2 + 8, THUMB_CLOSE, THUMB_CLOSE};
}

/** A thumbnail's name, under it: where a click renames the desktop. */
inline rect_t thumb_name(const rect_t& thumb)
{
    return {thumb.x, thumb.bottom() + 6, thumb.w, NAME_H - 4};
}

/** The card of a desktop OFFSET places to the right of the one on screen
 *  (fractions while it slides), Task view being P open (0 shut, 1 open). */
inline rect_t card_at(const rect_t& output, const frame_t& f, double offset, double p)
{
    const rect_t base  = lerp(output, f.card, p);
    const double pitch = lerp(output.w + AWAY, f.pitch, p);
    const double k     = 1.0 - (1.0 - INACTIVE) * std::min(1.0, std::fabs(offset)) * clamp(p, 0, 1);
    return base.moved(offset * pitch, 0).scaled(k, base.cx() + offset * pitch, base.cy());
}

/** R, a place on the card of the desktop on screen (Task view P open), as it
 *  is on the card OFFSET places to the right. */
inline rect_t on_card(const rect_t& r, const rect_t& output, const frame_t& f, double offset, double p)
{
    return mapped(r, card_at(output, f, 0, p), card_at(output, f, offset, p));
}

/** The other way round. */
inline rect_t off_card(const rect_t& r, const rect_t& output, const frame_t& f, double offset, double p)
{
    return mapped(r, card_at(output, f, offset, p), card_at(output, f, 0, p));
}

// ------------------------------------------------------------ the windows --

constexpr double WINDOW_MAX = 0.95; // a picture is never larger than this much of its window
constexpr double AREA_WEIGHT = 0.1; // how much a fuller card counts beside larger pictures
constexpr double SPREAD_PAD  = 28;  // from the card's edge to the pictures
constexpr double ICON_ABOVE  = 0.7; // how much of the icon lies on the picture

/** The icon on the pictures of one desktop, by how large they are: 64 px
 *  mostly, smaller when there are so many windows that it would cover them. */
inline double icon_for(const std::vector<rect_t>& slots)
{
    if (slots.empty())
    {
        return 64;
    }

    double sum = 0;
    for (auto& r : slots)
    {
        sum += std::min(r.w, r.h * 1.3);
    }

    const double want = 0.36 * sum / slots.size();
    for (double s : {64.0, 48.0, 32.0, 24.0})
    {
        if (want >= s)
        {
            return s;
        }
    }

    return 16;
}

/** The space between two pictures with an icon that size on them. */
inline double gap_for(double icon)
{
    return std::round(icon * (1.0 - ICON_ABOVE)) + 13;
}

struct spread_t
{
    std::vector<rect_t> slots; // in the order the windows came in
    double icon = 64;
};

/** The rows for windows of size SIZES (already weighted), sorted top to
 *  bottom in ORDER, N of them, each as even in width as it gets. */
inline std::vector<std::vector<size_t>> fill_rows(const std::vector<rect_t>& sizes, const std::vector<size_t>& order,
    size_t n)
{
    double total = 0;
    for (auto& r : sizes)
    {
        total += r.w;
    }

    const double ideal = total / n;
    std::vector<std::vector<size_t>> rows(n);
    size_t next = 0;
    for (size_t row = 0; row < n; row++)
    {
        double width = 0;
        while (next < order.size())
        {
            const size_t left_rows = n - row - 1;
            const double w = sizes[order[next]].w;
            if (!rows[row].empty())
            {
                if (order.size() - next <= left_rows)
                {
                    break; // the rows below need one each
                }

                if ((row + 1 < n) && (width + w > ideal) &&
                    (std::fabs(width + w - ideal) >= std::fabs(width - ideal)))
                {
                    break;
                }
            }

            rows[row].push_back(order[next++]);
            width += w;
        }
    }

    return rows;
}

/** One try: the windows in N rows on AREA with GAP between them. SCALE is
 *  the factor of the weighted sizes; SCORE is what the tries are compared by. */
struct attempt_t
{
    std::vector<std::vector<size_t>> rows;
    double scale = 0, score = -1;
};

inline attempt_t attempt(const std::vector<rect_t>& sizes, const std::vector<size_t>& order, const rect_t& area,
    double gap, double largest, size_t n)
{
    attempt_t a;
    a.rows = fill_rows(sizes, order, n);
    double scale = largest, heights = 0;
    for (auto& row : a.rows)
    {
        double width = 0, height = 0;
        for (size_t i : row)
        {
            width += sizes[i].w;
            height = std::max(height, sizes[i].h);
        }

        scale    = std::min(scale, std::max(1.0, area.w - gap * (row.size() - 1.0)) / std::max(1.0, width));
        heights += height;
    }

    scale = std::min(scale, std::max(1.0, area.h - gap * (n - 1.0)) / std::max(1.0, heights));
    double covered = 0;
    for (auto& r : sizes)
    {
        covered += r.w * r.h * scale * scale;
    }

    a.scale = scale;
    a.score = scale / largest + AREA_WEIGHT * covered / std::max(1.0, area.w * area.h);
    return a;
}

/** Lays WINDOWS (where they really are on their desktop, WORK being its work
 *  area) out on CARD. */
inline std::vector<rect_t> spread_with(const std::vector<rect_t>& windows, const rect_t& work, const rect_t& card,
    double gap, double foot)
{
    std::vector<rect_t> out(windows.size());
    if (windows.empty() || work.empty() || card.empty())
    {
        return out;
    }

    const rect_t area = {card.x + SPREAD_PAD, card.y + SPREAD_PAD, std::max(1.0, card.w - 2 * SPREAD_PAD),
        std::max(1.0, card.h - 2 * SPREAD_PAD - foot)};
    const double shrink = card.w / work.w;
    std::vector<rect_t> sizes(windows.size());
    std::vector<double> weight(windows.size());
    for (size_t i = 0; i < windows.size(); i++)
    {
        const double h = std::max(1.0, windows[i].h);
        weight[i] = clamp(1.5 - 0.5 * h / work.h, 1.0, 1.5); // small windows count for more
        sizes[i]  = {0, 0, std::max(1.0, windows[i].w) * weight[i], h * weight[i]};
    }

    std::vector<size_t> order(windows.size());
    std::iota(order.begin(), order.end(), 0);
    std::stable_sort(order.begin(), order.end(),
        [&] (size_t a, size_t b) { return windows[a].cy() < windows[b].cy(); });

    // A lone window is no larger on the card than it is on the desktop.
    const double largest = WINDOW_MAX * shrink;
    attempt_t best;
    for (size_t n = 1; n <= windows.size(); n++)
    {
        auto a = attempt(sizes, order, area, gap, largest, n);
        if (a.score > best.score + 1e-9)
        {
            best = std::move(a);
        } else if (n > 2 * best.rows.size() + 1)
        {
            break; // it only gets worse from here
        }
    }

    double height = gap * (best.rows.size() - 1.0);
    for (auto& row : best.rows)
    {
        double h = 0;
        for (size_t i : row)
        {
            h = std::max(h, sizes[i].h * best.scale);
        }

        height += h;
    }

    double y = area.y + (area.h - height) / 2.0;
    for (auto& row : best.rows)
    {
        std::stable_sort(row.begin(), row.end(),
            [&] (size_t a, size_t b) { return windows[a].cx() < windows[b].cx(); });
        double w = gap * (row.size() - 1.0), h = 0;
        for (size_t i : row)
        {
            w += sizes[i].w * best.scale;
            h  = std::max(h, sizes[i].h * best.scale);
        }

        double x = area.x + (area.w - w) / 2.0;
        for (size_t i : row)
        {
            const double cell = sizes[i].w * best.scale;
            const double k    = std::min(weight[i] * best.scale, WINDOW_MAX);
            const double pw = std::max(1.0, windows[i].w * k), ph = std::max(1.0, windows[i].h * k);
            // One row: middles in line. More: they stand on the row's foot.
            const double py = (best.rows.size() == 1) ? y + (h - ph) / 2.0 : y + h - ph;
            out[i] = {x + (cell - pw) / 2.0, py, pw, ph};
            x += cell + gap;
        }

        y += h + gap;
    }

    return out;
}

inline spread_t spread(const std::vector<rect_t>& windows, const rect_t& work, const rect_t& card)
{
    spread_t s;
    const double foot = 12; // the last row's icons hang over
    s.slots = spread_with(windows, work, card, gap_for(64), foot);
    s.icon  = icon_for(s.slots);
    if (s.icon < 64)
    {
        // Many windows: smaller icons need less room between the pictures.
        s.slots = spread_with(windows, work, card, gap_for(s.icon), foot * s.icon / 64);
    }

    return s;
}

// ----------------------------------------------------------- the keyboard --

/** The picture an arrow key goes to from FROM: of those wholly that way, the
 *  one whose middle is nearest; FROM itself when there is none. */
inline int neighbour(const std::vector<rect_t>& slots, int from, int dx, int dy)
{
    if ((from < 0) || (from >= (int)slots.size()))
    {
        return slots.empty() ? -1 : 0;
    }

    const auto& f = slots[from];
    int best = from;
    double distance = -1;
    for (int i = 0; i < (int)slots.size(); i++)
    {
        const auto& r = slots[i];
        if ((i == from) || r.empty())
        {
            continue;
        }

        const bool that_way = (dx > 0) ? (r.x >= f.right() - 1) : (dx < 0) ? (r.right() <= f.x + 1) :
            (dy > 0) ? (r.y >= f.bottom() - 1) : (r.bottom() <= f.y + 1);
        if (!that_way)
        {
            continue;
        }

        const double d = std::hypot(r.cx() - f.cx(), r.cy() - f.cy());
        if ((distance < 0) || (d < distance))
        {
            distance = d;
            best     = i;
        }
    }

    return best;
}

/** The pictures in reading order (Tab goes round them): rows top to bottom,
 *  each left to right. Two are in one row when their feet are level. */
inline std::vector<int> reading_order(const std::vector<rect_t>& slots)
{
    std::vector<int> order(slots.size());
    std::iota(order.begin(), order.end(), 0);
    std::stable_sort(order.begin(), order.end(), [&] (int a, int b) { return slots[a].cy() < slots[b].cy(); });
    std::vector<int> out;
    for (size_t i = 0; i < order.size();)
    {
        size_t j = i + 1;
        const auto& first = slots[order[i]];
        while ((j < order.size()) && (slots[order[j]].y < first.bottom()) && (slots[order[j]].cy() < first.bottom()))
        {
            j++;
        }

        std::stable_sort(order.begin() + i, order.begin() + j,
            [&] (int a, int b) { return slots[a].cx() < slots[b].cx(); });
        out.insert(out.end(), order.begin() + i, order.begin() + j);
        i = j;
    }

    return out;
}

// -------------------------------------------------------- dragging a window --

constexpr double DRAG_LARGEST = 256; // a dragged picture's longest side
constexpr double CUT = 10;           // px into a thumbnail that still count as between two
constexpr double PLACEHOLDER = 24;   // the opening for a new desktop between two thumbnails

/** How much smaller a dragged picture W x H gets. */
inline double drag_scale(double w, double h)
{
    const double longest = std::max(w, h);
    return (longest <= DRAG_LARGEST) ? 1.0 : DRAG_LARGEST / longest;
}

struct strip_hit_t
{
    int desk = -1;   // over this thumbnail
    int before = -1; // or between two: a new desktop would come before this one
};

/** What a point is over in the row of THUMBS ("New desktop" is the last of
 *  them, with no width when there is none). CUTS: between two counts (a
 *  window is being dragged and there may be one more desktop). */
inline strip_hit_t strip_hit(const std::vector<rect_t>& thumbs, double x, double y, bool cuts)
{
    strip_hit_t hit;
    for (size_t i = 0; i < thumbs.size(); i++)
    {
        const auto& t = thumbs[i];
        if (t.empty() || (y < t.y - CUT) || (y >= t.bottom() + CUT))
        {
            continue;
        }

        if (cuts && (x >= t.x - THUMB_GAP - ((i == 0) ? CUT : 0)) && (x < t.x + CUT))
        {
            hit.before = i;
            return hit;
        }

        if ((x >= t.x) && (x < t.right()))
        {
            if (cuts && (x >= t.right() - CUT) && (i + 1 < thumbs.size()))
            {
                hit.before = i + 1;
            } else
            {
                hit.desk = i;
            }

            return hit;
        }
    }

    return hit;
}
}
}
