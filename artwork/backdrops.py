#!/usr/bin/env python3
"""KiteOS's wallpapers and login backgrounds, drawn by this one script.

    python3 artwork/backdrops.py OUT_DIR [NAME...]     writes NAME.svg

render-wallpapers.py renders them to the JPEGs that ship. Standard library only; the
same on every run. All of it is KiteOS's own drawing.

The set is silk (owner, 2026-12-23: "use Silk for the wallpapers and login screens"): the
petal of the coloured icons (artwork/icons, Petal) drawn out to a ribbon. Bloom, the
default, is three ribbons opening; the others let it stream, lie in sheets, or stretch its
curves into hills, water and light. Flower is the petals themselves. Rules, from what the makers of
Windows', KDE's and GNOME's wallpapers have written about theirs:
  * the top left is calm (desktop icons), the subject is on the right or low;
  * the strongest colour is low and in the middle, where the frosted taskbar and Start
    pick it up;
  * NAME and NAME-dark are one picture at two times of day: the same shapes, the same
    light from the top left, only light and colour change;
  * one or two main colours and a sparing third; large matte shapes, no hard glints;
  * a light picture is not white, a dark one not black;
  * it still looks good blurred: the lock and login screens frost it (kitelock/wallpaper.py),
    so the login pictures are a few big shapes round a deep, calm middle: the small salmon
    line of an error (#ffb4ab) must be readable there, the clock at the top and what
    stands in the lower corners too. Bright silk enters at the upper sides only.

A picture is drawn in a frame of 1920 x 1080 and shown 60 units further at the top and
the bottom (1920 x 1200). Everything is drawn MARGIN further out on all sides, because a
blur fades at the edge of what is drawn; the renderer cuts that off.
"""
import math
import os
import random
import sys

W, H = 1920, 1200                 # what is shown
TOP = -60                         # its first row, in the units of the drawings
MARGIN = 240


# ───────────────────────────── colours and curves ─────────────────────────────

def rgb(c):
    return [int(c[i:i + 2], 16) for i in (1, 3, 5)]


def mix(a, b, t):
    t = max(0, min(1, t))
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(rgb(a), rgb(b)))


def lerp(p, q, t):
    return p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t


def P(*pts):
    return " ".join(f"{x:.1f} {y:.1f}" for x, y in pts)


def smooth(pts, closed=False):
    """A smooth path through the points."""
    n = len(pts)

    def at(i):
        return pts[i % n] if closed else pts[max(0, min(n - 1, i))]
    d = f"M{P(pts[0])}"
    for i in range(n if closed else n - 1):
        p0, p1, p2, p3 = at(i - 1), at(i), at(i + 1), at(i + 2)
        d += "C" + P((p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6),
                     (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6), p2)
    return d + ("Z" if closed else "")


class Picture:
    """An SVG being drawn."""

    def __init__(self):
        self.defs, self.body, self.n = [], [], 0

    def _id(self):
        self.n += 1
        return f"i{self.n}"

    def add(self, text):
        self.body.append(text)

    def linear(self, a, b, *stops):
        """A gradient from a to b; a stop is (offset, colour[, opacity])."""
        i = self._id()
        self.defs.append(
            f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="{a[0]:.0f}" y1="{a[1]:.0f}" x2="{b[0]:.0f}" y2="{b[1]:.0f}">'
            + "".join(self._stop(*s) for s in stops) + "</linearGradient>")
        return f"url(#{i})"

    def radial(self, c, r, *stops, focus=None):
        i = self._id()
        f = f' fx="{focus[0]:.0f}" fy="{focus[1]:.0f}"' if focus else ""
        self.defs.append(f'<radialGradient id="{i}" gradientUnits="userSpaceOnUse" cx="{c[0]:.0f}" cy="{c[1]:.0f}" r="{r:.0f}"{f}>'
                         + "".join(self._stop(*s) for s in stops) + "</radialGradient>")
        return f"url(#{i})"

    @staticmethod
    def _stop(o, c, q=1):
        return f'<stop offset="{o:.3f}" stop-color="{c}"' + (f' stop-opacity="{q:.3g}"' if q < 1 else "") + "/>"

    def blur(self, d):
        i = self._id()
        self.defs.append(f'<filter id="{i}" filterUnits="userSpaceOnUse" x="-900" y="-900" width="3800" height="3000"><feGaussianBlur stdDeviation="{d}"/></filter>')
        return f' filter="url(#{i})"'

    def clip(self, d):
        i = self._id()
        self.defs.append(f'<clipPath id="{i}"><path d="{d}"/></clipPath>')
        return f' clip-path="url(#{i})"'

    def ground(self, *stops, a=(0, 0), b=(1920, 1080)):
        self.add(f'<rect x="{-MARGIN - 10}" y="{TOP - MARGIN - 10}" width="{W + 2 * MARGIN + 20}" height="{H + 2 * MARGIN + 20}" fill="{self.linear(a, b, *stops)}"/>')

    def glow(self, c, r, colour, opacity):
        fill = self.radial(c, r, (0, colour, opacity), (.35, colour, opacity * .62), (.7, colour, opacity * .18), (1, colour, 0))
        self.add(f'<circle cx="{c[0]}" cy="{c[1]}" r="{r}" fill="{fill}"/>')

    def group(self, draw, attrs):
        """What draw() adds, inside one <g>."""
        outer, self.body = self.body, []
        draw()
        inner, self.body = self.body, outer
        self.add(f"<g{attrs}>" + "".join(inner) + "</g>")

    def svg(self):
        w, h = W + 2 * MARGIN, H + 2 * MARGIN
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{-MARGIN} {TOP - MARGIN} {w} {h}"><defs>'
                + "".join(self.defs) + "</defs>" + "".join(self.body) + "</svg>\n")


# ───────────────────────────── the petal ─────────────────────────────
# A petal's colours: at its foot, in the middle, near its tip, and its light.
SKY = ("#1E63E8", "#4AA4FA", "#A4DAFF", "#F0FAFF")
INDIGO = ("#3430C4", "#5B78F6", "#A4BAFF", "#F0F3FF")
VIOLET = ("#5626C2", "#8A5CF3", "#CBB0FF", "#F8F1FF")
AQUA = ("#0B7FA8", "#22B8D4", "#9BEBF2", "#EFFEFF")
MINT = ("#0B8C84", "#2CC7A8", "#A6F0D6", "#F0FFF8")
ROSE = ("#B8307C", "#F0689E", "#FFBCD2", "#FFF4F8")
CORAL = ("#C93A54", "#FA7C6C", "#FFC6AE", "#FFF6EF")
GOLD = ("#D9730B", "#FBB040", "#FFDF9A", "#FFFBEC")
LEAF = ("#2E8B4A", "#6CC46A", "#C2ECA4", "#F8FFEC")


def night(cols, deep=0.42):
    """The same petal at night: each colour falls towards its own foot, not towards grey."""
    foot, mid, tip, light = cols
    return mix(foot, "#0A0A46", deep), mix(mid, foot, deep), mix(tip, mid, deep * 1.1), mix(light, tip, .55)


def petal(p, foot, angle, long, wide, cols, opacity=.95, light_at=.22, fold=.45, shadow=.35, shadow_colour="#1B1466", lean=0.0, n=60):
    """A petal from its foot in a direction (0 is up, clockwise): a sheet bent along its middle, lit from one side."""
    t = math.radians(angle)
    along, across = (math.sin(t), -math.cos(t)), (math.cos(t), math.sin(t))

    def at(f, s):
        return foot[0] + along[0] * long * f + across[0] * wide * s, foot[1] + along[1] * long * f + across[1] * wide * s
    tip = at(1, lean)
    left, right = (at(.16, -.62), at(.74, -.98 + lean)), (at(.16, .62), at(.74, .98 + lean))
    outline = f"M{P(foot)}C{P(*left, tip)}C{P(right[1], right[0], foot)}Z"
    base, mid, end, light = cols
    if shadow:
        p.add(f'<path d="{outline}" fill="{shadow_colour}" opacity="{shadow}" transform="translate({-long * .012:.0f} {long * .03:.0f})"{p.blur(round(long * .035))}/>')
    strips = []
    for i in range(n - 1):
        u, v = i / (n - 1), min(1, (i + 1.6) / (n - 1))
        (a1, a2), (b1, b2) = ((lerp(left[0], right[0], w), lerp(left[1], right[1], w)) for w in (u, v))
        lit = (.5 + .5 * math.cos(math.pi * 1.25 * (u - light_at))) ** 1.25
        crease = math.exp(-((u - .5) / .10) ** 2) * fold * .8

        def shade(c, k):
            return mix(mix(c, base, (1 - lit) * .55 * k), light, max(0, lit - .55) * k * .9 + crease * .25)
        fill = p.linear(foot, tip, (0, shade(base, .5)), (.42, shade(mid, 1)), (.8, shade(end, 1)), (1, shade(mix(end, light, .45), .8)))
        strips.append(f'<path d="M{P(foot)}C{P(a1, a2, tip)}C{P(b2, b1, foot)}Z" fill="{fill}"/>')
    p.add(f'<g opacity="{opacity}">' + "".join(strips) + "</g>")
    p.add(f'<g{p.clip(outline)}><path d="M{P(foot)}C{P(*left, tip)}" fill="none" stroke="{light}" stroke-width="{long * .03:.0f}" opacity=".42"{p.blur(round(long * .014))}/>'
          f'<path d="{outline}" fill="none" stroke="{light}" stroke-width="3" opacity=".5"/></g>')


def flower(p, foot, size, outer, inner, **kw):
    """Two rings of petals round a foot, the outer ones first."""
    for (angle, long, wide), cols in zip(((-122, .84, .27), (-94, 1.0, .30), (-60, 1.08, .31), (64, 1.02, .30), (-26, 1.14, .32), (32, 1.1, .32), (2, 1.17, .33)), outer):
        petal(p, foot, angle - 14, size * long, size * wide, cols, **kw)
    for (angle, long, wide), cols in zip(((-78, .66, .23), (47, .64, .22), (-44, .74, .25), (15, .76, .25), (-14, .61, .21)), inner):
        petal(p, foot, angle - 14, size * long, size * wide, cols, fold=.6, **{**kw, "shadow": .45})


def lotus(dark):
    """The flower."""
    p = Picture()
    if dark:
        p.ground((0, "#0C1130"), (.55, "#141A4C"), (1, "#2A2078"))
        p.glow((1430, 640), 1050, "#4A48E0", .55)

        def tone(c):
            return night(c, .58)
    else:
        p.ground((0, "#F1F5FE"), (.55, "#DFE9FC"), (1, "#C4D3F8"))
        p.glow((1430, 620), 950, "#A4C2FF", .75)

        def tone(c):
            return c
    flower(p, (1470, 1010), 855, [tone(c) for c in (VIOLET, SKY, INDIGO, VIOLET, SKY, VIOLET, INDIGO)], [tone(c) for c in (VIOLET, SKY, SKY, INDIGO, INDIGO)])
    return p


# ───────────────────────────── silk: a petal drawn out ─────────────────────────────

def path_of(q):
    return f"M{P(q[0])}" + "".join(f"C{P(*q[i:i + 3])}" for i in range(1, len(q), 3))


def back_of(q):
    q = q[::-1]
    return f"L{P(q[0])}" + "".join(f"C{P(*q[i:i + 3])}" for i in range(1, len(q), 3)) + "Z"


def ribbon(p, a, b, cols, deep, phase=0.0, folds=1.0, shadow=.4, shadow_colour="#05062A", light="#FFFFFF", edge=1.0, n=170):
    """A sheet of silk between two curves; where they cross it turns over. cols run along it, its folds fall to deep."""
    if shadow:
        p.add(f'<path d="{path_of(a)}{back_of(b)}" fill="{shadow_colour}" opacity="{shadow}" transform="translate(-6 40)"{p.blur(38)}/>')
    strips, last = [], len(cols) - 1

    def across(i):                         # closer together towards the edges, where the light changes fast
        k = min(1, i / (n - 1))
        return k * k * (3 - 2 * k)
    for i in range(n - 1):
        u, v = across(i), across(i + 1.6)
        q, r = ([lerp(s, t, w) for s, t in zip(a, b)] for w in (u, v))
        stops = []
        for k, c in enumerate(cols):
            f = k / last
            lit = .5 + .5 * math.cos(math.pi * folds * (1.15 * u + .55 * math.sin(3.1 * f + phase)) + phase)
            lit = lit * lit * (3 - 2 * lit)
            rim = (math.exp(-(u / .07) ** 2) * .5 + math.exp(-((1 - u) / .04) ** 2) * .28) * edge
            stops.append((f, mix(mix(deep, c, .30 + .70 * lit), light, max(0, lit - .80) * 1.2 + rim)))
        strips.append(f'<path d="{path_of(q)}{back_of(r)}" fill="{p.linear(a[0], a[-1], *stops)}"/>')
    p.add("<g>" + "".join(strips) + f'<path d="{path_of(a)}" fill="none" stroke="{light}" stroke-width="2" opacity="{.7 * edge:.2f}"/>'
          f'<path d="{path_of(b)}" fill="none" stroke="{light}" stroke-width="1.4" opacity="{.45 * edge:.2f}"/></g>')


def bloom(dark):
    """The default: three ribbons of silk, opening like petals."""
    p = Picture()
    if dark:
        p.ground((0, "#0B1030"), (1, "#1B1E62"))
        p.glow((1500, 520), 1100, "#3338D0", .55)
        cols = (("#1E6BF0", "#38A8FF", "#6FE0FF", "#7C7CFF", "#9A5CF8"), ("#4A32E0", "#7A5CF8", "#B07CFF", "#FF9AC8", "#FFB48A"), ("#1466D8", "#22B4F2", "#8CF0FF", "#5B8CFF", "#4A4CF0"))
        deep, kw = ("#10207E", "#2A168A", "#0C348C"), {"shadow": .55, "shadow_colour": "#03041A", "light": "#E4E6FF"}
    else:
        p.ground((0, "#F0F4FE"), (1, "#CBD8FA"))
        p.glow((1500, 420), 1000, "#BCCAFF", .8)
        cols = (("#6CB4FF", "#8CD2FF", "#C4EEFF", "#B4B4FF", "#C49CFF"), ("#8A84F8", "#AC9CFF", "#D4B8FF", "#FFC0DC", "#FFD2B0"), ("#5CB8FA", "#86E0FF", "#D4F8FF", "#A0BEFF", "#8C94FF"))
        deep, kw = ("#3F74E8", "#6A58E0", "#3A8CE4"), {"shadow": .30, "shadow_colour": "#3C3FB8"}
    ribbon(p, [(330, 1420), (820, 900), (980, 60), (1500, 40), (1850, 30), (1960, 380), (2240, 520)], [(980, 1440), (1040, 760), (1300, 560), (1580, 420), (1800, 310), (1960, 160), (2240, 60)], cols[0], deep[0], .3, **kw)
    ribbon(p, [(620, 1440), (1010, 1080), (1120, 330), (1640, 420), (1900, 465), (1990, 760), (2240, 900)], [(1240, 1440), (1330, 980), (1420, 830), (1690, 770), (1900, 724), (2010, 560), (2240, 380)], cols[1], deep[1], 1.0, **kw)
    ribbon(p, [(900, 1440), (1230, 1190), (1330, 760), (1740, 830), (1960, 868), (2040, 1010), (2240, 1110)], [(1520, 1440), (1590, 1170), (1660, 1110), (1820, 1080), (1980, 1050), (2060, 960), (2240, 800)], cols[2], deep[2], .5, **kw)
    return p


def ripple(dark):
    """Silk streaming down from the right."""
    p = Picture()
    if dark:
        p.ground((0, "#0B1030"), (1, "#1B1A5C"))
        p.glow((1560, 420), 1050, "#4038D0", .5)
        cols = (("#7A5CF8", "#5C7CFF", "#48B4FF", "#7CE0FF", "#4A8CF8"), ("#E87CC0", "#A06CFF", "#6C6CFF", "#4AA0FF", "#5CD0FF"))
        deep, kw = ("#1C1C84", "#2A168A"), {"shadow": .55, "shadow_colour": "#03041A", "light": "#E4E6FF"}
    else:
        p.ground((0, "#F1F4FE"), (1, "#CFD9FA"))
        p.glow((1560, 380), 1000, "#CFC8FF", .8)
        cols = (("#C0B0FF", "#A4B8FF", "#90D4FF", "#C8F0FF", "#8CBCFF"), ("#FFC4DC", "#CDB0FF", "#A8A8FF", "#8CC8FF", "#A8E6FF"))
        deep, kw = ("#5468E4", "#6A58E0"), {"shadow": .30, "shadow_colour": "#3C3FB8"}
    ribbon(p, [(2240, 60), (1720, 110), (1500, 400), (1180, 620), (900, 812), (620, 900), (160, 1440)], [(2240, 420), (1790, 390), (1600, 560), (1330, 820), (1090, 1050), (860, 1180), (700, 1440)], cols[0], deep[0], .5, **kw)
    ribbon(p, [(2240, 500), (1850, 520), (1690, 700), (1470, 890), (1290, 1046), (1080, 1170), (860, 1440)], [(2240, 900), (1960, 880), (1840, 1000), (1700, 1130), (1560, 1240), (1470, 1300), (1420, 1440)], cols[1], deep[1], 1.1, **kw)
    return p


def lagoon():
    """Silk in the colours of shallow water."""
    p = Picture()
    p.ground((0, "#EAF7F8"), (.5, "#D2EEF2"), (1, "#A0DCE8"))
    p.glow((1450, 480), 1000, "#A8F0EA", .7)
    kw = {"shadow": .24, "shadow_colour": "#0A5A78", "light": "#F4FFFF"}
    ribbon(p, [(-320, 940), (300, 1160), (760, 1030), (1120, 660), (1400, 372), (1700, 180), (2240, 260)], [(-320, 1180), (300, 1340), (900, 1270), (1290, 960), (1580, 730), (1850, 590), (2240, 640)],
           ("#7CE0E0", "#A0F0E4", "#C8FAF0", "#8CE0F0", "#7CC4F8"), "#1C9CB4", .3, **kw)
    ribbon(p, [(200, 1440), (700, 1330), (1100, 1200), (1400, 900), (1620, 680), (1900, 560), (2240, 660)], [(560, 1440), (980, 1400), (1330, 1330), (1620, 1090), (1820, 925), (2010, 880), (2240, 960)],
           ("#58C8C4", "#74E0CC", "#A8F4DC", "#74D8E8", "#5CB4F0"), "#0E8490", .9, **kw)
    return p


def waves():
    """Broad silk waves, all across, low on the picture."""
    p = Picture()
    p.ground((0, "#EEF3FE"), (.6, "#DDE8FD"), (1, "#B9CEFA"), a=(0, 0), b=(300, 1100))
    p.glow((1450, 330), 620, "#FFE0C8", .8)
    for y, lift, cols, deep, phase in ((560, 90, ("#CFE4FF", "#DCD8FF", "#FFE0EC", "#FFE6D2", "#E2DCFF"), "#8FB0F4", .2),
                                       (690, 110, ("#A8CEFF", "#B4BCFF", "#D8C4FF", "#C4D4FF", "#A6DAFF"), "#6C8CF0", .9),
                                       (820, 100, ("#6FB4FF", "#7C9CFF", "#A48CFF", "#8AA8FF", "#78CCFF"), "#3F62E0", .4),
                                       (960, 90, ("#3F86F6", "#5272F6", "#7A62F0", "#5A7CF8", "#4AA8FA"), "#2A3CC0", 1.1)):
        def line(dy, k):
            return [(-320, y + dy + 40), (120, y + dy + 40 - lift * k), (420, y + dy + lift * 1.3 * k), (820, y + dy + lift * .5), (1240, y + dy - lift * .5 * k), (1500, y + dy - lift * 1.9), (2240, y + dy - lift * .5)]
        ribbon(p, line(0, 1), line(330, .7), cols, deep, phase, shadow=.22, shadow_colour="#3448B8", edge=.8)
    return p


def nightfall():
    """One line of light on the dark: the least that is still a petal."""
    p = Picture()
    p.ground((0, "#0B0F2C"), (.6, "#11163F"), (1, "#1D1B5A"))
    p.glow((1420, 760), 1100, "#3A34C8", .5)
    ribbon(p, [(-320, 900), (300, 1180), (760, 1120), (1120, 760), (1400, 480), (1700, 300), (2240, 420)], [(-320, 960), (300, 1230), (800, 1230), (1200, 900), (1500, 640), (1800, 560), (2240, 330)],
           ("#2456E8", "#3D8CFF", "#74D4FF", "#9A84FF", "#C486FF"), "#141A78", .3, shadow=.6, light="#E8ECFF")
    ribbon(p, [(-320, 1090), (420, 1330), (980, 1290), (1360, 1010), (1600, 830), (1860, 760), (2240, 860)], [(-320, 1120), (420, 1360), (1020, 1350), (1420, 1100), (1680, 940), (1900, 900), (2240, 800)],
           ("#1C3CC0", "#2E6CF0", "#4FB0FF", "#6E6CFF", "#8A5CF0"), "#10145E", .8, shadow=.5, light="#D8DEFF", edge=.7)
    return p


# ───────────────────────────── land, water and light ─────────────────────────────

def heights(y, amp, seed, parts=5):
    """A rounded skyline as a function of x."""
    r = random.Random(seed)
    w = [(r.uniform(.5, 1) / (j + 1), r.uniform(.5, 1.1) * (j + 1), r.uniform(0, 6.3)) for j in range(parts)]
    return lambda x: y - amp * sum(q * math.sin(x / 1920 * 2 * math.pi * z + f) for q, z, f in w)


def skyline(f, step=80):
    return smooth([(x, f(x)) for x in range(-400, 2401, step)])


def land(p, f, top, low, light, deep=300, rim=.7, opacity=1, step=80, ys=None):
    """Everything below a skyline, lit along its edge."""
    d = skyline(f, step)
    body = d + "L2400 1500L-400 1500Z"
    y = ys if ys is not None else min(f(x) for x in range(0, 1921, 60))
    p.add(f'<path d="{body}" fill="{p.linear((0, y), (0, y + deep), (0, top), (1, low))}" opacity="{opacity}"/>')
    if rim:
        p.add(f'<g{p.clip(body)}><path d="{d}" fill="none" stroke="{light}" stroke-width="26" opacity="{rim * .5:.2f}"{p.blur(12)}/>'
              f'<path d="{d}" fill="none" stroke="{light}" stroke-width="3" opacity="{rim}"/></g>')


def disc(p, c, r, top, low, low_opacity=.6):
    p.add(f'<circle cx="{c[0]}" cy="{c[1]}" r="{r}" fill="{p.linear((0, c[1] - r), (0, c[1] + r), (0, top), (1, low, low_opacity))}"/>')


def stars(p, count, seed, low=430):
    r = random.Random(seed)
    p.add("".join(f'<circle cx="{r.uniform(-20, 1940):.0f}" cy="{r.uniform(-80, low):.0f}" r="{r.choice((1.1, 1.1, 1.5, 2))}" fill="#FFFFFF" opacity="{r.uniform(.25, .75):.2f}"/>' for _ in range(count)))


def lake(p, y, draw, colours, tint, mirror=.72):
    """Water from y down, showing what draw() draws above it."""
    here = p.clip(f"M-400 {y}H2400V1600H-400Z")

    def water():
        p.add(f'<rect x="-400" y="{y}" width="2800" height="900" fill="{p.linear((0, y), (0, 1140), *colours)}"/>')
        p.group(draw, f' transform="translate(0 {2 * y}) scale(1 -1)" opacity="{mirror}"{p.blur(5)}')
        p.add(f'<rect x="-400" y="{y}" width="2800" height="900" fill="{p.linear((0, y), (0, 1140), *tint)}"/>')
    p.group(water, here)
    p.add(f'<rect x="-400" y="{y - 1}" width="2800" height="3" fill="#FFFFFF" opacity=".35"/>')


def clouds(p, places, colour, opacity):
    """Long soft clouds: (x, y, width)."""
    p.add(f'<g fill="{colour}" opacity="{opacity}"{p.blur(20)}>' + "".join(
        f'<ellipse cx="{x}" cy="{y}" rx="{w}" ry="{w * .16:.0f}"/><ellipse cx="{x + w * .25:.0f}" cy="{y - w * .12:.0f}" rx="{w * .5:.0f}" ry="{w * .17:.0f}"/>' for x, y, w in places) + "</g>")


KITES = {"blue": ("#A8E4FF", "#4AA4FA", "#5B5BF0", "#7A45E6"), "rose": ("#FFD0DC", "#FF8FB4", "#E8469F", "#A02A9A"), "gold": ("#FFF0B8", "#FFC23A", "#FB8A2A", "#E0553A")}


def kite(p, x, y, size, turn, cols, tail="#FFFFFF", tail_opacity=.75):
    """KiteOS's kite: four facets and a tail."""
    lt, rt, lb, rb = cols
    s = smooth([(0, 200), (34, 290), (-30, 380), (26, 470), (-18, 560), (10, 640)])
    p.add(f'<g transform="translate({x} {y}) rotate({turn}) scale({size})"><path d="{s}" fill="none" stroke="{tail}" stroke-width="7" stroke-linecap="round" opacity="{tail_opacity}"/>'
          + "".join(f'<path d="{d}" fill="{p.linear(a, b, (0, mix(c, "#FFFFFF", .22)), (1, c))}" stroke="{c}" stroke-width="1"/>' for d, c, a, b in (
              ("M0 -150L-108 -20H0Z", lt, (-60, -120), (0, -10)), ("M0 -150L108 -20H0Z", rt, (20, -130), (80, 0)), ("M-108 -20L0 200V-20Z", lb, (-90, -20), (0, 180)), ("M108 -20L0 200V-20Z", rb, (30, -20), (30, 190))))
          + "</g>")


def pines(p, f, places, colour, light=None):
    """Fir trees with their feet on the ground f: (x, height)."""
    out = []
    for x, h in places:
        y, w = f(x) + h * .12, h * .20
        out.append(f"M{P((x, y - h))}" + "".join(f"L{P((x + w * a, y - h * b))}L{P((x + w * c, y - h * b))}" for a, b, c in ((.45, .66, .22), (.75, .38, .38), (1.0, .10, .16)))
                   + f"L{P((x + w * .16, y))}L{P((x - w * .16, y))}" + "".join(f"L{P((x - w * a, y - h * b))}L{P((x - w * c, y - h * d))}" for a, b, c, d in ((.16, .10, 1.0, .10), (.38, .38, .75, .38), (.22, .66, .45, .66))) + "Z")
    fill = colour if light is None else p.linear((0, 420), (0, 760), (0, light), (1, colour))
    p.add(f'<path d="{"".join(out)}" fill="{fill}" stroke="{fill}" stroke-width="3" stroke-linejoin="round"/>')


def horizon():
    """The sea at first light, one kite over it."""
    p = Picture()
    p.ground((0, "#7FB0F8"), (.42, "#BFC4FB"), (.60, "#FFD2C2"), (.68, "#FFE8BE"), a=(0, -60), b=(0, 1140))
    p.glow((1290, 690), 900, "#FFE0A6", .8)

    def far():
        disc(p, (1290, 640), 112, "#FFFDF2", "#FFD592", .8)
        land(p, heights(672, 34, 12), "#B79AEA", "#E6B4D6", "#FFEAF2")
        land(p, heights(706, 26, 27), "#7F7CF0", "#A894F0", "#E0DAFF")
    far()
    lake(p, 740, far, ((0, "#FFD9C6"), (.35, "#B9B4F8"), (1, "#4A72EC")), ((0, "#FFFFFF", .2), (.3, "#7C84F0", .1), (1, "#2C50D4", .6)))
    clouds(p, ((420, 470, 260), (1700, 300, 220)), "#FFF6F0", .55)
    kite(p, 1500, 250, .62, 16, KITES["blue"])
    return p


def peaks(dark):
    """Ranges behind one another, a sun or a moon."""
    p = Picture()
    if dark:
        p.ground((0, "#0C1034"), (.5, "#262668"), (.85, "#5A3C9A"), a=(0, -60), b=(0, 900))
        stars(p, 90, 5)
        p.glow((1330, 400), 560, "#A8A4FF", .6)
        disc(p, (1330, 400), 92, "#FFFFFF", "#B4B0FA", .9)
        rows = ((560, "#6A4AAE", "#8C5AB4", "#D8BCFF"), (660, "#4A3A9C", "#6A48A8", "#B8A8FF"), (770, "#302E84", "#4A3A98", "#8C94FF"), (890, "#20226A", "#2E2C80", "#6C84FC"), (1010, "#141848", "#1C1E5C", "#4A68E8"))
    else:
        p.ground((0, "#7CA8F8"), (.45, "#C0BCFC"), (.75, "#FFCDC4"), (1, "#FFE6BE"), a=(0, -60), b=(0, 760))
        p.glow((1330, 420), 640, "#FFE2AC", .85)
        disc(p, (1330, 420), 112, "#FFFDF2", "#FFD9A0", .8)
        rows = ((560, "#F4BAD2", "#FFDCCC", "#FFF3E8"), (660, "#CCA2EC", "#F0BEDC", "#FFE9F4"), (770, "#9484F0", "#C2A0EE", "#EBDDFF"), (890, "#6470EA", "#8C84F0", "#C9D2FF"), (1010, "#4450D6", "#5860E0", "#A8B6FF"))
    for i, (y, top, low, light) in enumerate(rows):
        land(p, crags(y + 20, 230 - i * 34, 43 + i * 9, 1.35 - i * .12), top, low, light, deep=330, rim=.5, step=12)
        if i < 4:
            haze(p, y + 105, light, .30 if dark else .42, (500, 1500, 800, 1300)[i])
    return p


def crags(y, amp, seed, wide=1.0):
    """A skyline of mountains: a few summits of very different height, straight flanks with a shoulder, tops hardly round."""
    r = random.Random(seed)
    pts, x = [], -700
    while x < 2700:
        high, span = amp * r.choice((.35, .55, .8, 1.25)) * r.uniform(.85, 1.1), wide * r.uniform(230, 430)
        pts += [(x, y + amp * r.uniform(0, .25)), (x + span * .30, y - high * r.uniform(.38, .5)), (x + span * .36, y - high * r.uniform(.50, .58)), (x + span * .55, y - high),
                (x + span * .70, y - high * r.uniform(.55, .7)), (x + span * .76, y - high * r.uniform(.50, .56))]
        x += span

    def f(x):
        out = 0
        for d in (-12, -6, 0, 6, 12):                   # the mean of a few rounds the tops
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                if x0 <= x + d <= x1:
                    out += y0 + (y1 - y0) * (x + d - x0) / (x1 - x0)
                    break
        return out / 5
    return f


def haze(p, y, colour, opacity, x=960, tall=60):
    """Mist lying between two ranges."""
    p.add(f'<ellipse cx="{x}" cy="{y}" rx="1500" ry="{tall}" fill="{colour}" opacity="{opacity}"{p.blur(38)}/>')


def mist():
    """Blue mountains in the morning, mist between them."""
    p = Picture()
    p.ground((0, "#C6D8EE"), (.5, "#DDE8F4"), (1, "#EDF2F8"), a=(0, -60), b=(0, 800))
    p.glow((1380, 330), 520, "#FFF6E8", .9)
    disc(p, (1380, 330), 78, "#FFFFFF", "#FFF4E2", .8)
    for i, (y, top, low) in enumerate(((560, "#A9BFDD", "#DCE7F3"), (660, "#89A6CF", "#CCDCEE"), (770, "#6787BC", "#B4CAE4"), (890, "#4A6AA6", "#8FACD2"), (1020, "#33528E", "#4E70AA"))):
        land(p, crags(y + 20, 240 - i * 34, 71 + i * 4, 1.4 - i * .1), top, low, "#F4F9FF", deep=300, rim=.35, step=12)
        if i < 4:
            haze(p, y + 110, "#F2F7FC", .7, (500, 1400, 700, 1300)[i], 70)
    return p


def mirror():
    """A lake at dusk, firs on its far shore."""
    p = Picture()
    p.ground((0, "#2C3A94"), (.35, "#7A58C0"), (.55, "#E07CAC"), (.66, "#FFB48C"), a=(0, -60), b=(0, 1140))
    p.glow((1450, 640), 700, "#FFC890", .75)

    def shore():
        disc(p, (1450, 620), 96, "#FFF4DC", "#FFB97C", .9)
        land(p, heights(626, 60, 33), "#A05CB4", "#D87CA8", "#FFD0DC", rim=.6)
        f = heights(676, 22, 9)
        r = random.Random(8)
        pines(p, f, [(x + r.uniform(-14, 14), r.uniform(70, 170) * (1 if abs(x - 1450) > 210 else .5)) for x in range(-200, 2140, 46)], "#33246E", "#4C3088")
        land(p, f, "#33246E", "#2A1E62", "#8C6CD0", rim=0)
    shore()
    lake(p, 700, shore, ((0, "#E89C8C"), (.25, "#A85CA8"), (1, "#28307E")), ((0, "#FFE0D0", .16), (.35, "#6A48A8", .12), (1, "#161C58", .62)))
    return p


def cabin():
    """A cabin in the snow at night, its windows lit."""
    p = Picture()
    p.ground((0, "#0E1640"), (.5, "#25357E"), (.8, "#5A62B4"), a=(0, -60), b=(0, 840))
    stars(p, 110, 21, 480)
    p.glow((1480, 210), 420, "#AEBEFF", .55)
    disc(p, (1480, 210), 66, "#FFFFFF", "#C8D0FF", .95)
    land(p, crags(650, 230, 91, 1.4), "#4A58A8", "#6C7CC4", "#C4D0FF", rim=.45, step=12)
    f = heights(760, 34, 15)
    r = random.Random(4)
    pines(p, f, [(x + r.uniform(-20, 20), r.uniform(150, 290)) for x in range(-200, 2140, 64) if not 850 < x < 1400], "#1C2A66", "#34488E")
    land(p, f, "#A6B6E6", "#C6D2F4", "#F2F6FF", deep=260)
    x, y = 1120, 800
    p.glow((x, y - 40), 330, "#FFC46A", .55)
    p.add(f'<path d="M{x - 104} {y - 84}H{x + 104}V{y + 34}H{x - 104}Z" fill="{p.linear((x - 104, y), (x + 104, y), (0, "#8A5A50"), (1, "#5A3448"))}"/>'
          f'<path d="M{x + 46} {y - 190}h34v70h-34z" fill="#6A4254"/><path d="M{x + 40} {y - 200}h46v16h-46z" fill="#EAF0FF"/>'
          f'<path d="M{x - 140} {y - 76}L{x} {y - 176}L{x + 140} {y - 76}Q{x + 134} {y - 62} {x + 118} {y - 66}L{x} {y - 146}L{x - 118} {y - 66}Q{x - 134} {y - 62} {x - 140} {y - 76}Z" fill="#F2F6FF"/>'
          f'<path d="M{x - 100} {y - 84}L{x} {y - 152}L{x + 100} {y - 84}Z" fill="#7A4C50"/>'
          + "".join(f'<rect x="{x + dx}" y="{y - 56}" width="42" height="42" rx="5" fill="{p.linear((0, y - 56), (0, y - 14), (0, "#FFF0B4"), (1, "#FFB84A"))}"/>' for dx in (-78, 36))
          + f'<rect x="{x - 20}" y="{y - 52}" width="40" height="86" rx="5" fill="#3E2440"/>')
    land(p, heights(870, 40, 62), "#B4C2F0", "#7484CC", "#FFFFFF", deep=330)
    pines(p, heights(960, 40, 44), ((150, 330), (300, 250), (1690, 360), (1830, 270)), "#141E54", "#24346E")
    land(p, heights(980, 40, 44), "#A8B8EC", "#4A5AA6", "#F4F7FF", deep=220)
    return p


def meadow():
    """Green hills and a tree of petals."""
    p = Picture()
    p.ground((0, "#A9D4F6"), (.5, "#D6ECF4"), (.8, "#F6F6DC"), a=(0, -60), b=(0, 860))
    p.glow((520, 300), 760, "#FFFBE4", .75)
    clouds(p, ((640, 330, 250), (1640, 210, 240)), "#FFFFFF", .7)
    land(p, heights(660, 70, 17), "#A8D8B0", "#CDEBC0", "#F4FFE8")
    land(p, heights(740, 70, 52), "#7CC48C", "#B0DE9C", "#EAFFD8")
    f = heights(850, 60, 31)
    x, y = 1330, f(1330)
    p.add(f'<ellipse cx="{x + 60}" cy="{y + 40}" rx="300" ry="34" fill="#1E6A4A" opacity=".28"{p.blur(16)}/>')
    land(p, f, "#58B070", "#8CD084", "#DCFFC4")
    p.add(f'<ellipse cx="{x + 70}" cy="{y + 34}" rx="280" ry="26" fill="#1E6A4A" opacity=".30"{p.blur(14)}/>'
          f'<ellipse cx="{x + 12}" cy="{y + 32}" rx="60" ry="10" fill="#0E4A38" opacity=".45"{p.blur(5)}/>'
          f'<path d="M{x - 34} {y + 34}C{x - 12} {y + 14} {x - 10} {y - 60} {x} {y - 250}C{x + 10} {y - 60} {x + 14} {y + 14} {x + 40} {y + 34}Q{x + 2} {y + 26} {x - 34} {y + 34}Z" fill="{p.linear((x - 14, 0), (x + 16, 0), (0, "#9A6A4A"), (1, "#5E3A34"))}"/>')
    foot = (x, y - 130)
    green = ("#1F7D50", "#4DB56C", "#A6E09A", "#F6FFE6")
    for angle, long, cols in ((-104, 250, green), (104, 240, green), (-72, 330, LEAF), (74, 320, green), (-40, 380, green), (42, 370, LEAF), (0, 410, LEAF), (-58, 230, LEAF), (58, 226, green), (-22, 280, LEAF), (24, 270, LEAF)):
        petal(p, foot, angle, long, long * .32, cols, shadow=.25, shadow_colour="#0E4A38")
    land(p, heights(1010, 46, 5), "#3F9C66", "#2F8558", "#C4F4B0", deep=260)
    return p


def dunes():
    """Sand in long curves, the sun low."""
    p = Picture()
    p.ground((0, "#F7B98C"), (.45, "#FFD9B4"), (.8, "#FFEBCB"), a=(0, -60), b=(0, 700))
    p.glow((1320, 330), 700, "#FFF4D4", .9)
    disc(p, (1320, 330), 112, "#FFFDF0", "#FFE2A8", .85)
    for y, amp, seed, top, low, light in ((600, 56, 21, "#F6B48C", "#FCD0A8", "#FFF0DC"), (690, 80, 5, "#EE9670", "#F8BC92", "#FFE4CA")):
        land(p, heights(y, amp, seed, 3), top, low, light, deep=300)
    for a, b, cols, deep, phase in (
            ([(-320, 860), (300, 700), (700, 900), (1180, 820), (1560, 756), (1840, 640), (2240, 700)], [(-320, 1200), (300, 1160), (700, 1240), (1180, 1190), (1560, 1140), (1840, 1000), (2240, 1040)], ("#F2946A", "#FBB888", "#FFD4A8", "#F59C70", "#E8785C"), "#C4525A", .5),
            ([(-320, 1010), (260, 1090), (760, 1120), (1240, 960), (1560, 860), (1880, 900), (2240, 860)], [(-320, 1440), (260, 1440), (760, 1440), (1240, 1440), (1560, 1440), (1880, 1440), (2240, 1440)], ("#DE6A58", "#EE8464", "#FCAA7C", "#E8725E", "#C24E62"), "#8C3260", .8)):
        ribbon(p, a, b, cols, deep, phase, shadow=.25, shadow_colour="#8C3A50", light="#FFF2DC", edge=.8)
    return p


def coast():
    """Waves running up a beach at sunset."""
    p = Picture()
    p.ground((0, "#6C8CE8"), (.4, "#C8A4E8"), (.62, "#FFB4A4"), (.72, "#FFD6A0"), a=(0, -60), b=(0, 860))
    p.glow((1300, 560), 860, "#FFDCA0", .85)
    disc(p, (1300, 540), 104, "#FFFBEA", "#FFC888", .9)
    clouds(p, ((560, 300, 240), (1660, 220, 200)), "#FFE4E0", .5)
    p.add(f'<rect x="-400" y="600" width="2800" height="900" fill="{p.linear((0, 600), (0, 900), (0, "#F2A6A8"), (.35, "#9C84D8"), (1, "#4A78DC"))}"/>'
          f'<g fill="#FFE9C0"{p.blur(3)}>' + "".join(f'<rect x="{1300 - w / 2 + dx}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" opacity="{q}"/>' for y, w, h, dx, q in (
              (612, 190, 9, 0, .85), (636, 240, 9, 14, .7), (660, 200, 10, -20, .6), (686, 270, 10, 10, .48), (714, 220, 11, -14, .4), (744, 280, 11, 16, .3))) + "</g>")
    for y, lift, cols, deep, phase in ((800, 46, ("#5C8CE8", "#7CA8F4", "#B4C8FF", "#8CB0F8", "#6C98EC"), "#3658B8", .3), (900, 54, ("#4AA0E0", "#74C8F0", "#C4F0FC", "#8CD8F4", "#5CB0E8"), "#2A70B4", .9)):
        a = [(-320, y + 20), (200, y - lift), (560, y + lift), (960, y), (1360, y - lift), (1700, y - lift), (2240, y + lift * .4)]
        ribbon(p, a, [(x, v + 200) for x, v in a], cols, deep, phase, shadow=.2, shadow_colour="#1E3C8C", edge=1.0)
    a = [(-320, 1010), (260, 960), (620, 1070), (1020, 1030), (1420, 990), (1760, 930), (2240, 990)]
    ribbon(p, a, [(x, 1460) for x, _v in a], ("#FFDDB4", "#FFE8C8", "#FFF2DC", "#FFE0BA", "#FBCB9C"), "#E8A47C", .4, shadow=.28, shadow_colour="#2A4C8C", light="#FFFFFF", edge=1.0)
    return p


def curtain(p, line, height, cols, opacity=.9, seed=1, step=9):
    """Northern light: rays standing on a line, each fading upwards."""
    r = random.Random(seed)
    w = [(r.uniform(.4, 1), r.uniform(1.5, 9), r.uniform(0, 6.3)) for _ in range(5)]
    rays = []
    for x in range(-260, 2180, step):
        y, f = line(x), (x + 260) / 2440
        k = .55 + .45 * sum(q * math.sin(f * 6.28 * z + t) for q, z, t in w) / 2.6
        h = height * (.6 + .4 * k)
        i = 0 if f < .5 else 1
        c, d = (mix(row[i], row[i + 1], f * 2 - i) for row in cols)          # at its foot, and higher up
        g = p.linear((x, y - h), (x, y + 46), (0, d, 0), (.45, d, .30 * k), (.86, c, .85 * k), (1, c, 0))
        rays.append(f'<rect x="{x}" y="{y - h:.0f}" width="{step + 4}" height="{h + 46:.0f}" fill="{g}"/>')
    p.add(f'<g opacity="{opacity}"{p.blur(9)}>' + "".join(rays) + "</g>")


GREEN_LIGHT = (("#3CF0C0", "#4AD8F0", "#8C8CFF"), ("#3C90F0", "#6C6CF8", "#C46CF0"))


def aurora():
    p = Picture()
    p.ground((0, "#0A1230"), (.6, "#122258"), (1, "#1E3A78"), a=(0, -60), b=(0, 900))
    stars(p, 120, 77, 560)
    p.glow((1200, 640), 1000, "#2A9CB0", .35)
    curtain(p, lambda x: 470 + 90 * math.sin(x / 420) - x * .05, 420, GREEN_LIGHT, .55, 3)
    curtain(p, lambda x: 640 + 120 * math.sin(x / 520 + 1.1) - x * .07, 520, GREEN_LIGHT, .95, 9)
    land(p, crags(810, 210, 12, 1.4), "#1C3A74", "#1A2E64", "#7CE8E0", rim=.4, step=12)
    land(p, heights(880, 50, 27), "#132656", "#101C46", "#5CB8E0", rim=.4)
    land(p, heights(1010, 40, 8), "#0D1A40", "#0A1230", "#3C7CC8", rim=.3)
    return p


def kites(dark):
    """Three kites, high up."""
    p = Picture()
    if dark:
        p.ground((0, "#111542"), (.55, "#3A2C84"), (1, "#7C4CA8"), a=(0, -60), b=(0, 1140))
        stars(p, 90, 13, 620)
        p.glow((1230, 420), 640, "#8C84FF", .45)
        clouds(p, ((330, 900, 420), (1000, 1010, 460), (1660, 900, 440)), "#8C68C8", .55)
        clouds(p, ((700, 1080, 560), (1500, 1110, 560)), "#B07CC8", .55)
    else:
        p.ground((0, "#78B8F8"), (.55, "#BCDCFC"), (1, "#FFE9D8"), a=(0, -60), b=(0, 1140))
        p.glow((1230, 420), 700, "#FFFFFF", .6)
        clouds(p, ((330, 900, 420), (1000, 1010, 460), (1660, 900, 440)), "#FFFFFF", .8)
        clouds(p, ((700, 1080, 560), (1500, 1110, 560)), "#FFF2E8", .9)
    kite(p, 1700, 520, .74, -14, KITES["rose"], tail_opacity=.6)
    kite(p, 880, 560, .56, 22, KITES["gold"], tail_opacity=.6)
    kite(p, 1270, 380, 1.32, 12, KITES["blue"])
    return p


# ───────────────────────────── shapes ─────────────────────────────

def petalish(c, r, seed, wobble=.07, n=40, squash=.86):
    """A large closed curve, softly wavy."""
    q = random.Random(seed)
    f = [(q.uniform(.4, 1), k, q.uniform(0, 6.3)) for k in (2, 3, 5)]
    return [(c[0] + r * (1 + wobble * sum(a * math.sin(k * t + b) for a, k, b in f)) * math.cos(t), c[1] + squash * r * (1 + wobble * sum(a * math.sin(k * t + b) for a, k, b in f)) * math.sin(t))
            for t in (i * 2 * math.pi / n for i in range(n))]


def folds(dark):
    """Sheets of paper laid over one another, from the lower right."""
    p = Picture()
    if dark:
        p.ground((0, "#10153C"), (1, "#1D2262"))
        steps, shadow, light = ("#1C2468", "#262E86", "#343AA6", "#4648C4", "#5450D0", "#6A5CDC", "#7E68E2", "#9676E6"), ("#04051C", .6), "#C4C8FF"
    else:
        p.ground((0, "#EDF2FD"), (1, "#D8E3FB"))
        steps, shadow, light = ("#DCE8FF", "#C4DAFF", "#A8CAFF", "#8CB4FF", "#8098FA", "#8C80F4", "#A878F0", "#D08CE8"), ("#2A3490", .30), "#FFFFFF"
    for i, c in enumerate(steps):
        d = smooth(petalish((1760 - i * 6, 1010 + i * 10), 1330 - i * 158, 50 + i, .075 + i * .004), closed=True)
        p.add(f'<path d="{d}" fill="{shadow[0]}" opacity="{shadow[1]}" transform="translate(-10 16)"{p.blur(24)}/>'
              f'<path d="{d}" fill="{p.linear((900, 200), (1900, 1200), (0, mix(c, light, .20)), (1, mix(c, steps[min(i + 1, 7)], .45)))}"/>'
              f'<g{p.clip(d)}><path d="{d}" fill="none" stroke="{light}" stroke-width="4" opacity=".55"/></g>')
    return p


def contour(dark):
    """The lines of a map of the flower."""
    p = Picture()
    if dark:
        p.ground((0, "#0F1438"), (1, "#1E1F5C"))
        p.glow((1430, 560), 900, "#3C3CC8", .45)
        cols, opacity = ("#4FC4FF", "#7C8CFF", "#C08CFF"), .95
    else:
        p.ground((0, "#F0F4FE"), (1, "#DAE4FB"))
        p.glow((1430, 560), 900, "#C0CCFF", .7)
        cols, opacity = ("#2C8CF0", "#5460EC", "#9A50E4"), .9
    stroke = p.linear((500, 200), (2000, 1100), (0, cols[0]), (.5, cols[1]), (1, cols[2]))
    lines = "".join(f'<path d="{smooth(petalish(c, r0 + i * gap, seed, .10, 48), closed=True)}" opacity="{1 - i / count * .72:.2f}"/>'
                    for c, r0, gap, count, seed in (((1470, 470), 46, 50, 13, 7), ((800, 1010), 40, 46, 9, 3)) for i in range(count))
    p.add(f'<g fill="none" stroke="{stroke}" stroke-width="3.6" opacity="{opacity}">{lines}</g>')
    return p


def ball(p, x, y, r, cols, dark, ground=True):
    """A matte ball with the light from the top left."""
    foot, mid, tip, light = cols
    if ground:
        p.add(f'<ellipse cx="{x + r * .16:.0f}" cy="{y + r * 1.04:.0f}" rx="{r * .92:.0f}" ry="{r * .22:.0f}" fill="{"#03041C" if dark else "#3A3890"}" opacity="{.6 if dark else .30}"{p.blur(round(r * .14))}/>')
    f = p.radial((x - r * .12, y - r * .16), r * 1.18, (0, mix(tip, light, .55)), (.35, tip), (.72, mid), (1, foot), focus=(x - r * .42, y - r * .48))
    p.add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{f}"/>')
    shape = f"M{x - r} {y}A{r} {r} 0 1 1 {x + r} {y}A{r} {r} 0 1 1 {x - r} {y}Z"
    p.add(f'<g{p.clip(shape)}><circle cx="{x + r * .10:.0f}" cy="{y + r * .12:.0f}" r="{r * 1.02:.0f}" fill="none" stroke="{light}" stroke-width="{r * .10:.0f}" opacity=".30"{p.blur(round(r * .05))}/></g>')


def pebbles(dark):
    p = Picture()
    if dark:
        p.ground((0, "#0F1436"), (.6, "#1A1C58"), (1, "#2C2478"))
        p.glow((1380, 700), 900, "#4A3CD0", .5)
        tone = night
    else:
        p.ground((0, "#F2F4FD"), (.6, "#E2E7FB"), (1, "#C9D0F6"))
        p.glow((1380, 640), 900, "#D8CCFF", .7)

        def tone(c):
            return c
    for x, y, r, cols in ((1690, 500, 170, SKY), (1330, 640, 300, VIOLET), (1010, 840, 150, CORAL), (1640, 860, 210, INDIGO), (1090, 480, 96, AQUA), (1420, 960, 84, GOLD)):
        ball(p, x, y, r, tone(cols), dark)
    return p


def glass(dark):
    """Panes over coloured light."""
    p = Picture()
    if dark:
        p.ground((0, "#0F1438"), (1, "#1C1D58"))
        lights, pane, line = (("#2C6CF0", .85), ("#8A3CE8", .8), ("#E0489C", .6), ("#18A8C8", .6)), ("#FFFFFF", .20, .05), "#E4E8FF"
    else:
        p.ground((0, "#EFF3FE"), (1, "#D5E0FB"))
        lights, pane, line = (("#5CA8FF", .85), ("#A684FF", .8), ("#FF9CC4", .7), ("#6CE0E4", .7)), ("#FFFFFF", .72, .24), "#FFFFFF"
    for (x, y, r), (c, q) in zip(((1020, 760, 420), (1500, 420, 460), (1780, 900, 420), (1330, 1010, 380)), lights):
        p.add(f'<circle cx="{x}" cy="{y}" r="{r * .72:.0f}" fill="{c}" opacity="{q}"{p.blur(90)}/>')
    for x, y, w, h, turn in ((1500, 430, 620, 400, -10), (1090, 700, 440, 300, 8), (1620, 830, 560, 360, 6), (1270, 900, 360, 240, -6)):
        shape = f'x="{x - w / 2}" y="{y - h / 2}" width="{w}" height="{h}" rx="44"'
        g = p.linear((x - w / 2, y - h / 2), (x + w / 2, y + h / 2), (0, pane[0], pane[1]), (1, pane[0], pane[2]))
        edge = p.linear((x - w / 2, y - h / 2), (x + w / 2, y + h / 2), (0, line, .95), (.5, line, .25), (1, line, .55))
        p.add(f'<g transform="rotate({turn} {x} {y})"><rect {shape} fill="#1A1A70" opacity="{.34 if dark else .16}" transform="translate(0 26)"{p.blur(26)}/><rect {shape} fill="{g}"/><rect {shape} fill="none" stroke="{edge}" stroke-width="3"/></g>')
    return p


def orbit(dark):
    """The edge of a planet, its ring and two moons."""
    p = Picture()
    c, r = (1130, 1960), 1240
    if dark:
        p.ground((0, "#0A0E2A"), (1, "#1A1A54"))
        stars(p, 130, 33, 760)
        air, body, line, tone = "#5C8CFF", ((0, "#4C84F0"), (.22, "#3456D4"), (.55, "#22288C"), (1, "#121650")), ("#8CA8FF", .55), night
    else:
        p.ground((0, "#EEF3FE"), (1, "#D6DFFB"))
        air, body, line = "#8CB0FF", ((0, "#C4DCFF"), (.22, "#9CC0FF"), (.55, "#8C94F8"), (1, "#8C6CE8")), ("#7C84F0", .5)

        def tone(x):
            return x
    p.add(f'<circle cx="{c[0]}" cy="{c[1]}" r="{r + 40}" fill="{air}" opacity=".75"{p.blur(60)}/>')
    p.add(f'<circle cx="{c[0]}" cy="{c[1]}" r="{r}" fill="{p.linear((c[0] - 500, c[1] - r), (c[0] + 700, c[1] - r + 900), *body)}"/>')
    ring = f"M{c[0] - r} {c[1]}A{r} {r} 0 1 1 {c[0] + r} {c[1]}A{r} {r} 0 1 1 {c[0] - r} {c[1]}Z"
    p.add(f'<g{p.clip(ring)}><circle cx="{c[0]}" cy="{c[1]}" r="{r}" fill="none" stroke="#FFFFFF" stroke-width="30" opacity=".5"{p.blur(12)}/></g>')
    for rx, ry, w, q in ((1010, 176, 3, 1), (830, 138, 2, .7)):
        p.add(f'<ellipse cx="1180" cy="470" rx="{rx}" ry="{ry}" transform="rotate(-10 1180 470)" fill="none" stroke="{line[0]}" stroke-width="{w}" opacity="{line[1] * q:.2f}"/>')
    ball(p, 1560, 300, 118, tone(VIOLET), dark, False)
    ball(p, 760, 640, 40, tone(ROSE), dark, False)
    return p


# ───────────────────────────── login backgrounds ─────────────────────────────
# Seen frosted, behind white text: petals from two corners, a calm middle, middling light.

def login_silk(ground, middle, upper, lower, turned=False, deep=.30):
    """Two broad sheets of silk flowing from edge to edge, over and under a deep, calm middle, each with
    another behind it. ground: the page's stops; upper, lower: (colours, what their folds fall to); turned:
    the picture mirrored; deep: how far the colours go down, for the text that stands on them."""
    p = Picture()
    p.ground(*ground)
    p.glow((960, 540), 1050, middle, .6)
    sheets = (
        (upper, 1.7, ((-320, 330), (220, 560), (600, 470), (1040, 290), (1480, 110), (1800, 150), (2240, 360)), -560, .55, .20),
        (lower, 2.6, ((-320, 560), (260, 830), (680, 930), (1120, 790), (1560, 650), (1840, 440), (2240, 560)), 760, .55, .20),
        (upper, .5, ((-320, 150), (200, 400), (560, 330), (1000, 150), (1440, -30), (1760, -10), (2240, 190)), -620, .10, .75),
        (lower, 1.1, ((-320, 760), (240, 990), (700, 1080), (1140, 950), (1580, 820), (1860, 650), (2240, 770)), 620, .10, .75))

    def flow():
        for (cols, fall), phase, line, tall, back, edge in sheets:
            a = [(1920 - x if turned else x, y) for x, y in line]
            b = [(x, y + tall) for x, y in a]
            ribbon(p, a, b, [mix(c, fall, deep + back) for c in cols], fall, phase, shadow=.34, light=cols[2], edge=edge)
    p.group(flow, p.blur(7))
    p.glow((960, 500), 560, middle, .5)
    return p


def silk_at_night(silk):
    """The same silk at night."""
    cols, deep = silk
    return tuple(mix(c, deep, .5) for c in cols), mix(deep, "#080824", .45)


def login_dusk():
    p = Picture()
    p.ground((0, "#1C2064"), (.45, "#3E2E80"), (.75, "#66346E"), (1, "#B0586C"), a=(0, -60), b=(0, 1000))
    p.glow((1640, 820), 620, "#FF9C78", .6)
    for y, amp, seed, top, low, light in ((740, 60, 11, "#5C3278", "#6A3A6C", "#E8A8CC"), (840, 70, 4, "#4A2E7C", "#5C3880", "#B08CE8"), (950, 70, 23, "#2A2464", "#382C70", "#7C78E0")):
        land(p, heights(y, amp, seed), top, low, light, rim=.45)
    kite(p, 1560, 330, 1.1, 14, KITES["blue"])
    return p


def login_aurora():
    p = Picture()
    p.ground((0, "#0E1A48"), (1, "#1A3E70"), a=(0, -60), b=(0, 1100))
    p.glow((960, 640), 1100, "#1E6C90", .3)
    curtain(p, lambda x: 370 + 100 * math.sin(x / 480), 470, GREEN_LIGHT, .75, 5)
    curtain(p, lambda x: 990 + 110 * math.sin(x / 560 + 2), 380, GREEN_LIGHT, .75, 11)
    return p


PICTURES = {
    "bloom": lambda: bloom(False), "bloom-dark": lambda: bloom(True), "flower": lambda: lotus(False), "flower-dark": lambda: lotus(True),
    "aurora": aurora, "waves": waves, "dunes": dunes, "lagoon": lagoon, "nightfall": nightfall, "horizon": horizon,
    "mist": mist, "mirror": mirror, "cabin": cabin, "meadow": meadow, "coast": coast,
    **{name + ("-dark" if dark else ""): (lambda draw=draw, dark=dark: draw(dark))
       for name, draw in (("ripple", ripple), ("pebbles", pebbles), ("peaks", peaks), ("glass", glass), ("orbit", orbit), ("folds", folds), ("kites", kites), ("contour", contour))
       for dark in (False, True)},
    "login-frosted": lambda: login_silk(((0, "#2A3EA8"), (.5, "#282E8C"), (1, "#38268C")), "#2C3292", (("#6A4AF0", "#A07CFF", "#D8B4FF", "#F09CD0", "#B07CF8"), "#38229C"), (("#2E7CF6", "#54B4FF", "#A0E0FF", "#7C9CFF", "#6A70F8"), "#1C30A0")),
    "login-aurora": login_aurora, "login-dusk": login_dusk,
    "login-haze": lambda: login_silk(((0, "#7A4A84"), (.5, "#554082"), (1, "#404C8C")), "#584484", (("#2E7CF6", "#54B4FF", "#A0E0FF", "#7C9CFF", "#6A70F8"), "#1C30A0"), (("#E8508C", "#FF8CB4", "#FFD0DC", "#F088D0", "#B870F0"), "#7C2070"), True),
    "login-haze-dark": lambda: login_silk(((0, "#32144A"), (.5, "#20164A"), (1, "#142444")), "#26184E", silk_at_night((("#2E7CF6", "#54B4FF", "#A0E0FF", "#7C9CFF", "#6A70F8"), "#1C30A0")), silk_at_night((("#E8508C", "#FF8CB4", "#FFD0DC", "#F088D0", "#B870F0"), "#7C2070")), True),
    "login-tide": lambda: login_silk(((0, "#186C88"), (.5, "#165078"), (1, "#20468C")), "#1A5680", (("#1CA8C8", "#4CD8E0", "#B0F8F0", "#58D0F0", "#3CA0F0"), "#0C5484"), (("#1CB49C", "#5CE0B8", "#C4FCDC", "#5CDCD0", "#34B4D8"), "#0A5C68")),
    "login-tide-dark": lambda: login_silk(((0, "#0A2C44"), (.5, "#0C284C"), (1, "#122050")), "#0E2E50", silk_at_night((("#1CA8C8", "#4CD8E0", "#B0F8F0", "#58D0F0", "#3CA0F0"), "#0C5484")), silk_at_night((("#1CB49C", "#5CE0B8", "#C4FCDC", "#5CDCD0", "#34B4D8"), "#0A5C68"))),
    "login-ember": lambda: login_silk(((0, "#94443A"), (.5, "#7C3048"), (1, "#602A64")), "#7E3448", (("#F0604C", "#FF9C74", "#FFD8AC", "#FF9090", "#E860A0"), "#8A2648"), (("#F08C28", "#FFC058", "#FFECB0", "#FFB074", "#F07C6C"), "#94401C"), True, deep=.38),
    "login-ember-dark": lambda: login_silk(((0, "#421626"), (.5, "#3A1434"), (1, "#26143E")), "#421A36", silk_at_night((("#F0604C", "#FF9C74", "#FFD8AC", "#FF9090", "#E860A0"), "#8A2648")), silk_at_night((("#F08C28", "#FFC058", "#FFECB0", "#FFB074", "#F07C6C"), "#94401C")), True),
    "login-prism": lambda: login_silk(((0, "#30688C"), (.5, "#404488"), (1, "#6C3474")), "#424888", (("#E8508C", "#FF8CB4", "#FFD0DC", "#F088D0", "#B870F0"), "#7C2070"), (("#4CB060", "#8CDC80", "#DCF8A8", "#7CDCA4", "#48BCC0"), "#1A5C54")),
    "login-prism-dark": lambda: login_silk(((0, "#0E2A42"), (.5, "#1C1A4A"), (1, "#3A1438")), "#22204C", silk_at_night((("#E8508C", "#FF8CB4", "#FFD0DC", "#F088D0", "#B870F0"), "#7C2070")), silk_at_night((("#4CB060", "#8CDC80", "#DCF8A8", "#7CDCA4", "#48BCC0"), "#1A5C54"))),
}


def main(argv):
    if not argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    os.makedirs(argv[0], exist_ok=True)
    for name in argv[1:] or PICTURES:
        with open(os.path.join(argv[0], name + ".svg"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(PICTURES[name]().svg())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
