import math, os, sys, cairo, gi
gi.require_version("GdkPixbuf", "2.0"); gi.require_version("Gdk", "3.0"); gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkPixbuf, PangoCairo
T, R_, B, L, M = (256, 22), (418, 184), (256, 424), (94, 184), (256, 184)
def rounded(pts, r):
    out, n = [], len(pts)
    for i in range(n):
        p, a, b = pts[i], pts[i - 1], pts[(i + 1) % n]
        def toward(q):
            d = math.hypot(q[0] - p[0], q[1] - p[1]); k = min(r / d, .5); return p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k
        s, e = toward(a), toward(b)
        out.append("%s%.1f %.1f Q%.1f %.1f %.1f %.1f" % ("L" if i else "M", *s, *p, *e))
    return " ".join(out) + "Z"
KITE = rounded([T, R_, B, L], 30)
def grad(i, x0, y0, x1, y1, *cols):
    return '<linearGradient id="%s" gradientUnits="userSpaceOnUse" x1="%d" y1="%d" x2="%d" y2="%d">%s</linearGradient>' % (
        i, x0, y0, x1, y1, "".join('<stop offset="%.2f" stop-color="%s"/>' % (k / (len(cols) - 1), c) for k, c in enumerate(cols)))
BLUR = '<filter id="s" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="11"/></filter>'
def tail(bows):
    return '<path d="M256 418 C 196 448, 322 470, 262 506 C 232 524, 250 542, 270 546" fill="none" stroke="url(#tail)" stroke-width="17" stroke-linecap="round" stroke-linejoin="round"/>'
FOLD = '<linearGradient id="fold" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0c0440" stop-opacity=".62"/><stop offset=".35" stop-color="#0c0440" stop-opacity=".24"/><stop offset="1" stop-color="#0c0440" stop-opacity="0"/></linearGradient><linearGradient id="side"><stop offset="0" stop-color="#062a80" stop-opacity="0"/><stop offset="1" stop-color="#062a80" stop-opacity=".34"/></linearGradient><linearGradient id="side2"><stop offset="0" stop-color="#0c0440" stop-opacity=".6"/><stop offset="1" stop-color="#0c0440" stop-opacity="0"/></linearGradient>'
TAIL = FOLD + grad("tail", 256, 424, 262, 546, "#B45CFF", "#FF4FA0", "#FF9A3D") + '<linearGradient id="bow1"><stop offset="0" stop-color="#FF7AB8"/><stop offset="1" stop-color="#FF3D8B"/></linearGradient><linearGradient id="bow2"><stop offset="0" stop-color="#FFC45C"/><stop offset="1" stop-color="#FF8A1F"/></linearGradient>'
def svg(defs, body): return '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="560" viewBox="0 0 512 560"><defs>%s%s%s<clipPath id="k"><path d="%s"/></clipPath></defs>%s</svg>' % (BLUR, TAIL, defs, KITE, body)
def poly(p, f, extra=""): return '<path d="M%s Z" fill="%s" %s/>' % (" L".join("%d %d" % q for q in p), f, extra)
A = svg(grad("a", 110, 180, 256, 20, "#1E8BFF", "#6FE6FF") + grad("b", 256, 30, 410, 190, "#A6F0FF", "#2FA8FF") + grad("c", 256, 184, 330, 420, "#4C7DFF", "#4326E0") + grad("d", 110, 184, 256, 420, "#B06BFF", "#8A24E8"),
  tail(True) + '<g clip-path="url(#k)">' + poly([L, M, B, (0, 430)], "url(#d)") + poly([M, (512, 184), (512, 430), B], "url(#c)")
  + '<path d="M60 184 H452 V236 H60Z" fill="url(#fold)"/>' + poly([(60, 0), T, M, (60, 184)], "url(#a)") + poly([T, (460, 0), (460, 184), M], "url(#b)")
  + '<path d="M226 0 H256 V184 H226Z" fill="url(#side)"/></g>')
Bk = svg(grad("u", 110, 40, 400, 190, "#7DF0FF", "#2D9BFF", "#2F62FF") + grad("l", 130, 184, 380, 420, "#FF5CC4", "#A43BFF", "#5A2BF0") + grad("w", 256, 20, 256, 430, "#FFFFFF", "#E7DEFF"),
  tail(True) + '<g clip-path="url(#k)">' + poly([(0, 150), (512, 150), (512, 430), (0, 430)], "url(#l)") + '<path d="M60 184 H452 V236 H60Z" fill="url(#fold)"/>'
  + poly([(0, 0), (512, 0), (512, 184), (0, 184)], "url(#u)") + poly([T, (512, 0), (512, 430), B], "#0a1a7a", 'opacity=".17"') + '</g>')
C = svg(grad("g", 110, 60, 400, 400, "#5CEBFF", "#2F86FF", "#7A3BFF", "#FF4FB0"),
  tail(True) + '<g clip-path="url(#k)"><path d="%s" fill="url(#g)"/>' % KITE + poly([T, (512, 0), (512, 430), B], "#120a66", 'opacity=".16"')
  + '<path d="M60 184 H452 V226 H60Z" fill="url(#fold)" opacity=".7"/><path d="M256 0 H292 V430 H256Z" fill="url(#side2)" opacity=".7"/><path d="M256 22 V424 M94 184 H418" stroke="#fff" stroke-width="13" stroke-linecap="round"/></g>')
S, W, H = 3, 360, 740
def screen(svgtext, turn, size=150):
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W * S, H * S); c = cairo.Context(s); c.scale(S, S); c.set_source_rgb(0, 0, 0); c.paint()
    ld = GdkPixbuf.PixbufLoader.new_with_type("svg"); ld.set_size(size * S, int(size * S * 560 / 512)); ld.write(svgtext.encode()); ld.close(); p = ld.get_pixbuf()
    top = 216; w, h = p.get_width() / S, p.get_height() / S
    c.save(); c.translate((W - w) / 2, top); c.scale(1 / S, 1 / S); Gdk.cairo_set_source_pixbuf(c, p, 0, 0); c.paint(); c.restore()
    l = PangoCairo.create_layout(c); l.set_markup('<span font_family="Inter" font_size="%d" weight="300" foreground="#ffffff">Kite<span weight="600">OS</span></span>' % (32 * .75 * 1024), -1)
    ink, _ = l.get_pixel_extents(); c.move_to((W - ink.width) / 2 - ink.x, top + h + 26 - ink.y); PangoCairo.show_layout(c, l)
    for i in range(54):
        a = turn - i * math.radians(5); c.new_path(); c.set_source_rgba(1, 1, 1, .95 * (1 - i / 54) ** 1.4); c.set_line_width(3)
        c.set_line_cap(cairo.LINE_CAP_ROUND if i == 0 else cairo.LINE_CAP_BUTT); c.arc(W / 2, 606, 13, a - math.radians(5.6), a); c.stroke()
    return s
if __name__ == "__main__":
    for n, t in (("A", A), ("B", Bk), ("C", C)): open("kite-%s.svg" % n, "w").write(t)
    gap = 60; o = cairo.ImageSurface(cairo.FORMAT_RGB24, 3 * W * S // 2 + 4 * gap, H * S // 2 + 2 * gap + 40); c = cairo.Context(o); c.set_source_rgb(.32, .34, .38); c.paint()
    for i, (n, t) in enumerate((("A", A), ("B", Bk), ("C", C))):
        f = screen(t, (-.6, 1.4, 3.4)[i]); x = gap + i * (W * S // 2 + gap)
        c.save(); c.translate(x, gap + 40); c.scale(.5, .5); c.set_source_surface(f, 0, 0); c.get_source().set_filter(cairo.FILTER_BEST); c.paint(); c.restore()
        c.set_source_rgb(1, 1, 1); c.select_font_face("Inter", 0, 1); c.set_font_size(40); c.move_to(x, gap + 20); c.show_text(n)
    o.write_to_png("boot-choice.png")
