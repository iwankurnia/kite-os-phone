"""What is wrong with a screen, from its widgets (probe.py) and its picture.

Rules: docs/PHONE-UX.md. A finding fails the run; a note is only written
down. An `allow = WORDS` line in the .screen file turns the findings that
contain WORDS into notes; say why beside it.
"""
import re

OFTEN = ("ListBoxRow", "Row", "SwitchRow", "SliderRow", "SwipeRow", "BigButton", "Fab")
CORNER = 24                     # a target this near to two edges of the screen stands in a corner


def luminance(rgb):
    def lin(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    a, b = luminance(a), luminance(b)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def say(widget):
    words = widget.get("name") or widget.get("text") or widget.get("tooltip") or ""
    classes = [c for c in widget["classes"] if c.startswith(("km-", "kite-"))]
    return "%s%s%s" % (widget["type"], " '%s'" % words[:40] if words else "", " .%s" % classes[0] if classes else "")


def inside(widgets, index, kinds):
    """The nearest widget around INDEX of one of KINDS (type names), or None."""
    index = widgets[index]["parent"]
    while index >= 0:
        if widgets[index]["type"] in kinds or (kinds == "target" and widgets[index].get("target")):
            return widgets[index]
        index = widgets[index]["parent"]
    return None


ROLES = {"km-tab": "page-tab", "km-segment": "radio-button", "km-chip": "radio-button", "km-title": "heading", "km-section": "heading"}


def roles(widgets, findings):
    """What a screen reader says a thing is."""
    for w in widgets:
        role = w.get("role")
        if role is None or w["shown"][2] < 1 or w["shown"][3] < 1:
            continue
        wanted = next((ROLES[c] for c in w["classes"] if c in ROLES), None)
        if wanted and role != wanted:
            findings.append("%s is a %s to the screen reader, not a %s" % (say(w), role, wanted))
        elif w.get("target") and role in ("drawing-area", "filler", "panel", "unknown", "invalid"):
            findings.append("%s takes a tap, and to the screen reader it is a %s" % (say(w), role))


def look(tree, picture, scale, size, variant, allow, lines=None, front=None):
    from PIL import Image, ImageStat
    findings, notes = [], []
    image = Image.open(picture).convert("RGB")
    normal = variant not in ("text160", "end160")
    small = ImageStat.Stat(image.crop((0, 40 * scale, image.width, image.height)).resize((90, 185)).convert("L"))
    if small.stddev[0] < 1.5:
        findings.append("the picture is empty")
    if variant == "dark" and small.mean[0] > 128:
        findings.append("bright in dark mode")
    phones = [w for w in tree["windows"] if w["type"] == "toplevel"]
    if front:                   # the shell has many surfaces at once: this one is judged
        phones = [w for w in phones if w.get("of") == front] or [w for w in phones if w["title"] == front]
    if not phones:
        return ["no window"], notes
    top = next((w for w in phones if w["active"]), phones[-1])
    if top["at"][1] <= 1 and top["height"] >= 0.95 * max(w["height"] for w in phones):
        phones = [top]                                      # a page over the app's window: that is what is seen
    if not any(w.get("text") and w.get("opacity", 1) > .05 and visible(w) or w["type"] == "Cell" and visible(w)
               for w in top["widgets"]):
        findings.append("nothing to read on it")
    for window in phones:
        widgets, (ox, oy) = window["widgets"], window["at"]
        if window["width"] > size[0]:
            findings.append("the window is %d wide, the screen %d" % (window["width"], size[0]))
        if "km-sheet-window" in widgets[0]["classes"] and window["height"] >= size[1] - 1:
            findings.append("the sheet is as high as the screen: it came as a page")
        layers = {w["layer"] for w in widgets if "km-sheet" in w["classes"]}
        for i, w in enumerate(widgets):
            x, y, width, height = w["rect"]
            sideways = any_sideways(widgets, i)
            moved = inside(widgets, i, ("_Slide", "KiteMobileSlide")) is not None
            if (x < -1 or x + width > window["width"] + 1) and not sideways and not moved and w["parent"] >= 0 and height > 1:
                parent = widgets[w["parent"]]["rect"]
                if parent[0] >= -1 and parent[0] + parent[2] <= window["width"] + 1:       # the outermost one is enough
                    findings.append("%s reaches from %d to %d of %d%s" % (say(w), x, x + width, window["width"],
                                                                          widest(widgets, i)))
            if w.get("target"):
                target(w, i, widgets, window, size, findings, notes)
                uppermost = not layers or w["layer"] in layers or any(w["layer"].startswith(n) for n in layers)
                if window is top and uppermost and not w.get("unseen") and y + oy + height > size[1] + 1 and height > 1 and w["on"] and not scrolls(widgets, i):
                    findings.append("%s ends at %d of %d and nothing scrolls there" % (say(w), y + oy + height, size[1]))
            if w.get("text") and w.get("words"):
                text(w, i, widgets, window, normal, findings, notes)
                if LAPTOP.search(w["text"]):
                    findings.append("words of a laptop: '%s'" % w["text"][:90])
                # only what is on top can be judged by the picture
                if window is top and (not layers or w["layer"] in layers or any(w["layer"].startswith(n) for n in layers)) \
                        and not covered(w, widgets):
                    colours(w, (ox, oy), image, scale, size, findings, notes)
        marks = []
        if has_kit(widgets):
            marks = grid(window, image if window is top else None, scale, size, variant, findings, notes)
            families(window, variant, findings, notes)
        if lines and window is top:
            overlay(picture, lines, marks, window["at"], scale, size)
        overlaps(widgets, findings)
        neighbours(widgets, findings)
        roles(widgets, findings)
        if variant in ("end", "end160") and window is top:              # nobody can scroll any further
            far = [w["scroll"] for w in widgets if w.get("scroll") and w["scroll"][0] < w["scroll"][1] - w["scroll"][2] - 1]
            if far:
                notes.append("not at the page's end: %s of %s, %s in sight" % tuple(far[0]))
            findings += ["%s lies under the round button for good" % say(w) for w in widgets if not far
                         and (w.get("words") or w.get("target")) and visible(w) and "km-fab" not in w["classes"] and
                         w["type"] != "Image" and covered(w, widgets, ("km-fab",))]
        if variant == "keyboard" and window is top:
            keyboard(window, size, findings, notes)
    wide = [v for v in findings if not any(a in v for a in allow)]
    notes += ["allowed: " + v for v in findings if v not in wide]
    seen = []
    for v in wide:
        if v not in seen:
            seen.append(v)
    return seen, notes


def unsaid(tree, wanted):
    """What has to stand on the screen and does not (`says =`): a page can be whole, and say nothing of what is chosen."""
    words = [w[k] for window in tree["windows"] for w in window["widgets"] for k in ("text", "name") if w.get(k) and visible(w)]
    return ["it does not say '%s'" % one for one in wanted if not any(one in text for text in words)]


# ---- one grid, few sizes (docs/PHONE-UX.md, "Spacing" and "Balance") ----
MARGIN = 16
TYPE = (12, 13, 14, 16, 18, 28, 56)
WEIGHTS = (400, 500, 600)
ROUND = (8, 12, 16, 24)
HEIGHTS = (48, 56, 64, 72)
SYMBOLS = (16, 20, 24, 32, 40, 48)      # 16 only for what the kit does not draw (a field's own)
WHOLE = ("km-card", "kite-card", "km-panel", "km-field", "km-search", "km-segments", "km-big", "km-section")


def has(w, *classes):
    return any(c in w["classes"] for c in classes)


def ink(image, scale, box):
    """What is drawn in BOX (x0, y0, x1, y1, units of the screen): the box of the
    pixels that differ from the ground, in units, or None."""
    x0, y0, x1, y1 = (int(round(v * scale)) for v in box)
    part = image.crop((max(0, x0), max(0, y0), min(image.width, x1), min(image.height, y1)))
    if part.width < 3 or part.height < 3:
        return None
    from PIL import ImageChops
    corner = part.crop((0, 0, part.width, 2)).resize((1, 1)).resize(part.size)
    seen = ImageChops.difference(part, corner).convert("L").point(lambda v: 255 if v > 70 else 0).getbbox()
    if seen is None:
        return None
    return [max(0, x0) / scale + seen[0] / scale, max(0, y0) / scale + seen[1] / scale,
            max(0, x0) / scale + seen[2] / scale, max(0, y0) / scale + seen[3] / scale]


def grid(window, image, scale, size, variant, findings, notes):
    """Margins, equal sides, common text edges, equal gaps, true centres. Returns
    the boxes to draw over the picture."""
    widgets, marks = window["widgets"], []
    width = window["width"]

    def off(w, what, found, wanted, near=1.0):
        if abs(found - wanted) > near:
            findings.append("grid: %s %s %.1f, should be %.1f" % (say(w), what, found, wanted))
            marks.append(w["rect"])

    def under(i, *classes):
        i = widgets[i]["parent"]
        while i >= 0:
            if has(widgets[i], *classes):
                return i
            i = widgets[i]["parent"]
        return None
    for i, w in enumerate(widgets):
        x, y, wide, high = w["rect"]
        if w["shown"][2] < 2 or w["shown"][3] < min(8, high) or any_sideways(widgets, i):
            continue
        card = under(i, "kite-card", "km-card", "km-swipe-row", "km-state", "km-snack")
        if has(w, *WHOLE) and card is None and not has(w, "km-bar"):
            pair = [v for v in widgets if v["parent"] == w["parent"] and has(v, "km-big") and v is not w] if has(w, "km-big") else []
            beside = [v for v in pair if abs(v["rect"][1] - y) < 2]
            if beside:
                off(w, "is as wide as its neighbour less", wide, beside[0]["rect"][2])
                off(w, "and its neighbour leave left", min(x, beside[0]["rect"][0]), MARGIN)
                off(w, "and its neighbour leave right", width - max(x + wide, beside[0]["rect"][0] + beside[0]["rect"][2]), MARGIN)
            else:
                off(w, "starts at", x, MARGIN)
                if not has(w, "km-section"):
                    off(w, "leaves at the right", width - x - wide, MARGIN)
        if has(w, "km-title", "km-sheet-title") and not has(w, "km-small"):
            off(w, "starts at", x, MARGIN)
        if has(w, "km-tabs", "km-grabber", "km-state"):
            off(w, "has its middle at", x + wide / 2, width / 2)
        if w["type"].endswith("Button") and w.get("target") and not has(w, "km-chip"):
            for v in children(widgets, i):          # one label or symbol: in the middle of what is drawn
                if v["type"].endswith("Label") and v.get("text") and has(w, "km-big", "km-tab", "km-segment"):
                    vx, vy, vw, vh = v["rect"]
                    off(w, "has its words' middle at", vy + vh / 2, y + high / 2)
                    if len([c for c in children(widgets, i) if c["type"].endswith(("Label", "Image"))]) == 1:
                        off(w, "has its words' middle across at", vx + vw / 2, x + wide / 2)
        if has(w, "km-bar"):
            even_inside(w, i, widgets, findings, marks)
        if has(w, "km-tabs"):
            tabs_inside(w, i, widgets, findings, marks)
        if w.get("grid"):
            equal_gaps(w, i, widgets, findings, marks)
    if image is not None:
        for i, w in enumerate(widgets):             # symbols at the side of a page or card: what is drawn ends on the margin
            if not has(w, "km-edge") or any_sideways(widgets, i) or w["shown"][3] < w["rect"][3] - 1:
                continue
            x, y, wide, high = w["rect"]
            ox, oy = window["at"]                       # its middle, and not the card's line at the edge
            found = ink(image, scale, (x + ox + 2, y + oy + high / 2 - 13, x + wide + ox - 2, y + oy + high / 2 + 13))
            if found is None or covered(w, widgets) or (any(has(v, "km-sheet") for v in widgets) and under(i, "km-sheet") is None):
                continue
            row = under(i, "kite-card", "km-card")
            left, right = (widgets[row]["rect"][0], widgets[row]["rect"][0] + widgets[row]["rect"][2]) if row is not None else (0, width)
            if x - left < 24 and row is None:
                off(w, "is drawn from", found[0] - left - window["at"][0], MARGIN, 1.5)
            elif right - (x + wide) < 24:
                off(w, "is drawn to, from the right,", right + window["at"][0] - found[2], MARGIN, 1.5)
    rows(widgets, findings, marks, off)
    return marks


def children(widgets, i):
    return [w for j, w in enumerate(widgets) if j > i and descends(widgets, j, i)]


def widest(widgets, i):
    """What inside widget I will not be narrower: the way down to it."""
    way = ""
    while True:
        inner = [j for j, w in enumerate(widgets) if w["parent"] == i]
        if not inner:
            return way
        i = max(inner, key=lambda j: widgets[j].get("min", 0))
        way += " > %s %d" % (widgets[i]["type"], widgets[i].get("min", 0))


def rows(widgets, findings, marks, off):
    """In each card: the words of all rows on one line, 16 inside; what ends a
    row 16 from the edge; as much room above the words as below."""
    for c, card in enumerate(widgets):
        if card["type"] != "ListBox" and not card["type"].endswith("Card"):
            continue
        cx, _cy, cw, _ch = card["rect"]
        starts = []
        for r, row in enumerate(widgets):
            if row["parent"] != c or not (row["type"].endswith("Row") or row["type"] == "ListBoxRow") or row["shown"][3] < row["rect"][3] - 1:
                continue
            inside_ = children(widgets, r)
            titles = [w for w in inside_ if has(w, "km-row-title")]
            if not titles:
                continue
            title = titles[0]
            starts.append((title["rect"][0], title))
            words = [w for w in inside_ if has(w, "km-row-title", "km-row-second") and w.get("text")]
            under = max(w["rect"][1] + w["rect"][3] for w in words) - 1         # a long value stands under the words
            words += [w for w in inside_ if has(w, "km-row-value") and w.get("text") and w["rect"][1] >= under]
            tall = any(w["type"] in ("Slider", "_Slider", "Scale", "ProgressBar") for w in inside_)
            top = min(w["rect"][1] for w in words) - row["rect"][1]
            foot = row["rect"][1] + row["rect"][3] - max(w["rect"][1] + w["rect"][3] for w in words)
            if not tall and not any(w["type"] == "KiteReflow" or w["type"] == "Reflow" for w in inside_):
                off(row, "has below its words %.0f and above" % foot, top, foot, 1.5)
            ends = [w for w in inside_ if (w["type"] == "Switch" or has(w, "km-row-value")) and w.get("shown")[2] > 0]
            arrow = [w for w in inside_ if has(w, "km-chevron", "km-row-more")]
            if ends and not arrow:
                last = max(w["rect"][0] + w["rect"][2] for w in ends)
                off(row, "ends, from the card's edge,", cx + cw - last, MARGIN)
        if starts:
            for line in (w for w in widgets if w["parent"] == c and has(w, "km-line") and w["shown"][2] > 2):
                off(line, "between the rows starts at", line["rect"][0], starts[0][0])
            first = starts[0][0]
            for start, title in starts[1:]:
                off(title, "starts its words at", start, first)
            symbols = [w for w in children(widgets, c) if w["type"] in ("Image", "Avatar", "Dot") and w["rect"][0] - cx < 24 and w["rect"][2] > 8]
            if not symbols:
                off(starts[0][1], "starts, from the card's edge,", first - cx, MARGIN)


def even_inside(w, i, widgets, findings, marks):
    """A bar of glass that holds things (class km-bar: a dock, a tool bar): the same
    room on all four sides, 12 at least, and no less between things than at the ends."""
    held = [v for v in children(widgets, i) if v["type"] in ("Image", "AppIcon", "Avatar") and v["rect"][2] > 1]
    if not held:
        return
    x, y, wide, high = w["rect"]
    boxes = sorted(v["rect"] for v in held)
    room = (boxes[0][0] - x, x + wide - max(b[0] + b[2] for b in boxes), min(b[1] for b in boxes) - y,
            y + high - max(b[1] + b[3] for b in boxes))
    between = [b[0] - a[0] - a[2] for a, b in zip(boxes, boxes[1:]) if b[1] < a[1] + a[3] and a[1] < b[1] + b[3]]
    if max(room) - min(room) > 1.5 or min(room) < 12:
        findings.append("grid: %s has inside, left, right, above, below: %d %d %d %d; equal and 12 at least" % (say(w), *room))
        marks.append(w["rect"])
    if between and min(between) < min(room) - 1:
        findings.append("grid: %s has %d between its things and %d at the ends" % (say(w), min(between), min(room)))
        marks.append(w["rect"])


def tabs_inside(w, i, widgets, findings, marks):
    """The tab pill: the highlight has 12 at least on both sides of its words, the same distance
    from the pill's edge all round, and all gaps between tabs are equal."""
    tabs = [(j, v) for j, v in enumerate(widgets) if has(v, "km-tab") and descends(widgets, j, i) and v["rect"][2] > 1]
    if not tabs:
        return
    x, y, wide, high = w["rect"]
    fills = []                                              # a tab's button is clear for 4 all round
    for j, v in tabs:
        a, b, c, d = v["rect"]
        fills.append((a + 4, b + 4, c - 8, d - 8))
        held = [k["rect"] if k["type"] == "Image" else (k["rect"][0] + (k["rect"][2] - k["words"][0]) / 2.0, 0, k["words"][0], 0)
                for k in children(widgets, j) if k["type"] == "Image" or k.get("words")]
        if held:
            left = min(h[0] for h in held) - fills[-1][0]
            right = fills[-1][0] + fills[-1][2] - max(h[0] + h[2] for h in held)
            if min(left, right) < 11.5 or abs(left - right) > 1.5:
                findings.append("grid: %s has %.0f and %.0f beside its words, 12 at least and equal" % (say(v), left, right))
                marks.append(v["rect"])
    fills.sort()
    room = (fills[0][0] - x, x + wide - fills[-1][0] - fills[-1][2], fills[0][1] - y, y + high - fills[0][1] - fills[0][3])
    if max(room) - min(room) > 1.5:
        findings.append("grid: %s has left, right, above, below its tabs: %d %d %d %d" % (say(w), *room))
        marks.append(w["rect"])
    gaps = [b[0] - a[0] - a[2] for a, b in zip(fills, fills[1:])]
    if gaps and (max(gaps) - min(gaps) > 1 or min(gaps) < 0):
        findings.append("grid: %s has gaps from %d to %d between its tabs" % (say(w), min(gaps), max(gaps)))
        marks.append(w["rect"])


def equal_gaps(w, i, widgets, findings, marks):
    kids = [v for v in widgets if v["parent"] == i and v["rect"][2] > 1]
    lines = {}
    for v in kids:
        lines.setdefault(v["rect"][1], []).append(v["rect"])
    for line in lines.values():
        line.sort()
        gaps = [b[0] - a[0] - a[2] for a, b in zip(line, line[1:])]
        if gaps and max(gaps) - min(gaps) > 1:
            findings.append("grid: %s has gaps from %d to %d in one line" % (say(w), min(gaps), max(gaps)))
            marks.append(w["rect"])


def families(window, variant, findings, notes):
    """Type sizes, weights, radii, heights and symbols that the kit does not have."""
    widgets = window["widgets"]
    sizes, weights, rounds, heights, symbols = {}, {}, {}, {}, {}
    for i, w in enumerate(widgets):
        if not visible(w):
            continue
        if w.get("text") and w.get("opacity", 1) > 0.05 and w["type"] != "Avatar":
            sizes.setdefault(round(w["px"]), w)
            weights.setdefault(w["weight"], w)
        high = w["rect"][3]
        if w.get("round") and w["rect"][2] > 8:
            inner = min(w["rect"][2], high) / 2.0
            if w["round"] < inner - 6:                      # else half the height
                rounds.setdefault(w["round"], w)
        if w.get("symbol") and w["symbol"] > 0:
            symbols.setdefault(w["symbol"], w)
        if w.get("target") and w["type"] != "TextView" and has(w, "km-big", "km-field", "km-search", "km-segment", "km-text", "km-tabs"):
            heights.setdefault(high, w)
        if w["type"].endswith("Row") and w.get("target"):
            heights.setdefault(high - (1 if any(has(v, "km-line") for v in widgets if v["parent"] == w["parent"]) else 0), w)
    notes.append("words %s, weights %s, round %s, heights %s, symbols %s" % tuple(
        " ".join(str(v) for v in sorted(d)) or "none" for d in (sizes, weights, rounds, heights, symbols)))
    if variant not in ("text160", "end160"):
        for found, family, what in ((sizes, TYPE, "words of %d px"), (weights, WEIGHTS, "words of weight %d"),
                                    (rounds, ROUND + (7, 11), "a radius of %d"), (symbols, SYMBOLS, "a symbol of %d")):
            for value, w in found.items():
                if value not in family:
                    findings.append("family: %s has %s; there are %s" % (say(w), what % value, ", ".join(map(str, family))))
        for value, w in heights.items():
            if value < 72 and min(abs(value - h) for h in HEIGHTS) > 1:
                findings.append("family: %s is %d high; there are %s" % (say(w), value, ", ".join(map(str, HEIGHTS))))
        layer = {}
        for w in widgets:                                   # a sheet over a page is a page of its own
            if visible(w) and w.get("text") and w.get("opacity", 1) > 0.05:
                layer.setdefault(w["layer"].split("/")[0] if "km-" else "", set()).add(round(w["px"]))
        # the pill's words floating over the page have a size of their own when four names have to fit
        page = {round(w["px"]) for i, w in enumerate(widgets) if visible(w) and w.get("text") and w.get("opacity", 1) > 0.05 and
                w["type"] != "Avatar" and not any(has(v, "km-tabs") and descends(widgets, i, j) for j, v in enumerate(widgets[:i]))}
        if len(page) > 5:
            findings.append("balance: %d sizes of words on one screen (%s), four are enough" % (
                len(page), " ".join(map(str, sorted(page)))))


def overlay(picture, out, marks, at, scale, size):
    """The picture with the margins (16), the cards' inner edge (32) and the
    middle drawn over it, what is off in red, and a blurred small copy beside
    it: with the words gone, title, groups and the one action must still show."""
    from PIL import Image, ImageDraw, ImageFilter
    image = Image.open(picture).convert("RGB")
    drawn = ImageDraw.Draw(image, "RGBA")
    width, height = size
    for x, colour in ((MARGIN, (0, 170, 255, 170)), (width - MARGIN, (0, 170, 255, 170)), (2 * MARGIN, (0, 200, 80, 130)),
                      (width - 2 * MARGIN, (0, 200, 80, 130)), (width / 2, (255, 0, 160, 130))):
        drawn.line((x * scale, 0, x * scale, height * scale), fill=colour, width=2)
    for x, y, w, h in marks:
        drawn.rectangle(((x + at[0]) * scale, (y + at[1]) * scale, (x + w + at[0]) * scale, (y + h + at[1]) * scale),
                        outline=(255, 0, 0, 255), width=4)
    half = image.resize((width * 3 // 2, height * 3 // 2), Image.LANCZOS)
    squint = Image.open(picture).convert("RGB").resize((width * 3 // 4, height * 3 // 4), Image.LANCZOS).filter(ImageFilter.GaussianBlur(6))
    sheet = Image.new("RGB", (half.width + 12 + squint.width, half.height), (90, 90, 90))
    sheet.paste(half, (0, 0))
    sheet.paste(squint, (half.width + 12, 0))
    sheet.save(out, quality=88)


def has_kit(widgets):
    return any(has(w, "km-page", "km-head", "km-sheet") for w in widgets)


def any_sideways(widgets, i):
    while i >= 0:
        if widgets[i].get("sideways"):
            return True
        i = widgets[i]["parent"]
    return False


def scrolls(widgets, i):
    """W lies in something a finger can scroll."""
    while i >= 0:
        if any(n in widgets[i]["type"] for n in ("Scrolle", "Viewport", "TreeView", "TextView")):
            return True
        i = widgets[i]["parent"]
    return False


def visible(w):
    return w["shown"][2] > 1 and w["shown"][3] > 1


def target(w, i, widgets, window, size, findings, notes):
    if not visible(w) or w["type"] in ("TextView",):
        return
    width, height = w["touch"]
    around = inside(widgets, i, "target")
    if around is not None and around["touch"][1] >= 48 and w["type"] in ("Switch", "CheckButton", "RadioButton"):
        return                                              # the row is the target
    if around is not None and around["type"] in ("Entry", "SearchEntry", "ComboBox", "ComboBoxText"):
        return
    need = 56 if w["type"] in OFTEN else 48
    x, y = w["at"]
    at_side = x < CORNER or x + width > window["width"] - CORNER
    at_end = y < CORNER + 36 or y + height > size[1] - CORNER
    if at_side and at_end and "km-row-more" not in w["classes"] and w["type"] not in OFTEN and width < window["width"] / 2:
        need = 64
    if width < min(need, 48 if need != 64 else 64) or height < need:
        findings.append("%s takes %d x %d, needs %d" % (say(w), width, height, need))
    if not (w.get("name") or w.get("text")) and not any(
            widgets[j].get("text") for j in range(i + 1, len(widgets)) if descends(widgets, j, i)):
        findings.append("%s at %d, %d has no name for the screen reader" % (w["type"], x, y))


def descends(widgets, j, i):
    j = widgets[j]["parent"]
    while j > i:
        j = widgets[j]["parent"]
    return j == i


# What nobody has here (docs/FUNCTIONS.md). Not "computer" alone: files come from one, and "this laptop" may be a device's name
LAPTOP = re.compile(r"\b(?:[Tt]his|[Tt]he) (?:computer|PC)\b(?! or)|\b(?:[Mm]ouse|[Tt]askbar|[Tt]rackpad|(?:[Rr]ight-|[Dd]ouble-)?[Cc]lick(?:ed|ing)?|the lid|Windows key|[Ss]ign(?:ed)? out)\b|"
                    r"\b(?:Ctrl|Alt|Super) ?\+")


def text(w, i, widgets, window, normal, findings, notes):
    if w["opacity"] < 0.05 or not visible(w):
        return
    if w["px"] < 11.6:
        findings.append("%s: words of %.1f px, 12 is the least" % (say(w), w["px"]))
    if w["type"] == "Entry" or w["type"] == "SearchEntry" or w["type"].endswith("Entry"):
        return
    width, height = w["rect"][2:]
    if not w["cut"] and (w["words"][0] > width + 1 or w["words"][1] > height + 0.05 * w["words"][1] + 1):
        findings.append("%s is cut off: words %s in %d x %d" % (say(w), w["words"], width, height))
    if w["cut"]:
        notes.append("shortened: '%s'" % w["text"][:50])


def overlaps(widgets, findings):
    """Words over words within one layer."""
    boxes = []
    for i, w in enumerate(widgets):
        if w["type"].endswith("Label") and w.get("text") and visible(w) and w["opacity"] > 0.05:
            x, y = w["shown"][0], w["shown"][1]
            boxes.append((w["layer"], x, y, x + min(w["shown"][2], w["words"][0]), y + w["shown"][3], w))
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            la, ax, ay, ar, ab, wa = boxes[a]
            lb, bx, by, br, bb, wb = boxes[b]
            if la == lb and min(ar, br) - max(ax, bx) > 2 and min(ab, bb) - max(ay, by) > 3:
                findings.append("%s lies over %s" % (say(wa), say(wb)))


def neighbours(widgets, findings):
    """Buttons side by side that do different things: their middles at least 60
    apart (48 and a gap of 12), unless they are parts of one control."""
    groups = ("km-tab", "km-segment", "km-chip")
    buttons = [(i, w) for i, w in enumerate(widgets) if w.get("target") and "Button" in w["type"] and visible(w) and
               not any(c in w["classes"] for c in groups) and inside(widgets, i, ("Entry", "SearchEntry")) is None]
    for n, (_i, a) in enumerate(buttons):
        for _j, b in buttons[n + 1:]:
            if a["layer"] != b["layer"]:
                continue
            ax, ay = a["at"][0] + a["touch"][0] / 2, a["at"][1] + a["touch"][1] / 2
            bx, by = b["at"][0] + b["touch"][0] / 2, b["at"][1] + b["touch"][1] / 2
            if abs(ax - bx) < 47.5 and abs(ay - by) < 47.5:
                findings.append("%s and %s are too close" % (say(a), say(b)))


OVER = ("km-snack", "km-tabs", "km-fab", "km-foot", "km-head")


def covered(w, widgets, kinds=OVER):
    """Something that lies over the page hides a part of W."""
    ax, ay, aw, ah = w["shown"]
    for over in widgets:
        if over["layer"] != w["layer"] and any(c in over["classes"] for c in kinds) \
                and not w["layer"].startswith(over["layer"] + "/"):
            bx, by, bw, bh = over["shown"]
            if min(ax + aw, bx + bw) - max(ax, bx) > 0 and min(ay + ah, by + bh) - max(ay, by) > 0:
                return True
    return False


def colours(w, origin, image, scale, size, findings, notes):
    """The words' contrast with what is really behind them."""
    if not w["on"] or w["opacity"] < 0.95 or "km-row-more" in w["classes"]:
        return
    x, y, width, height = w["shown"]
    if w["type"].endswith("Label"):
        ink_x, ink_y = w["ink"]
        x, width = max(x, w["rect"][0] + 0, 0), width
    left, topmost = int((x + origin[0]) * scale), int((y + origin[1]) * scale)
    right, bottom = int((x + width + origin[0]) * scale), int((y + height + origin[1]) * scale)
    left, topmost, right, bottom = max(0, left), max(0, topmost), min(image.width, right), min(image.height, bottom)
    if right - left < 12 or bottom - topmost < 12 or height < w["rect"][3] - 1:
        return                                              # half under something, or scrolled half away
    part = image.crop((left, topmost, right, bottom))
    counted = part.getcolors(part.width * part.height)
    # glass has a gradient: count alike colours together, then take their middle
    bins = {}
    for n, c in counted:
        bins.setdefault(tuple(v >> 4 for v in c[:3]), []).append((n, c))
    # large words can cover more than the picture behind them: they are not their own ground
    own = tuple(round(v * 255) for v in w["colour"][:3])
    behind = {k: g for k, g in bins.items() if sum(abs(p - q) for p, q in zip(g[0][1], own)) > 90}
    if sum(n for g in behind.values() for n, _c in g) > part.width * part.height * 0.25:
        bins = behind
    most = max(bins.values(), key=lambda group: sum(n for n, _c in group))
    total = sum(n for n, _c in most)
    ground = tuple(round(sum(n * c[i] for n, c in most) / total) for i in range(3))
    r, g, b, a = w["colour"]
    words = tuple(round((c * 255) * a + back * (1 - a)) for c, back in zip((r, g, b), ground))
    # is the colour there at all? (another widget may lie over it)
    near = sum(n for n, c in counted if sum(abs(p - q) for p, q in zip(c, words)) < 40)
    if near < 8:
        notes.append("not seen in the picture: '%s'" % w["text"][:40])
        return
    found = contrast(words, ground)
    need = 3.0 if w["px"] >= 24 or (w["bold"] and w["px"] >= 18.6) else 4.5
    if found < need:
        findings.append("%s: contrast %.2f, needs %.1f (#%02x%02x%02x on #%02x%02x%02x)" % (say(w), found, need, *words, *ground))


def keyboard(window, size, findings, notes):
    if window["height"] >= size[1] * 0.8:
        findings.append("the window did not make room for the keyboard (%d high)" % window["height"])
    focus = window["focus"]
    if focus and (focus[1] < 36 or focus[1] + focus[3] > window["height"]):
        findings.append("the field with the focus is out of sight: %s in %d" % (focus, window["height"]))
