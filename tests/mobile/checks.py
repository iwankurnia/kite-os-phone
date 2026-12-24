"""What is wrong with a screen, from its widgets (probe.py) and its picture.

Rules: docs/PHONE-UX.md. A finding fails the run; a note is only written
down. An `allow = WORDS` line in the .screen file turns the findings that
contain WORDS into notes; say why beside it.
"""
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


def look(tree, picture, scale, size, variant, allow, front=None):
    from PIL import Image
    findings, notes = [], []
    image = Image.open(picture).convert("RGB")
    normal = variant != "text160"
    phones = [w for w in tree["windows"] if w["type"] == "toplevel"]
    if front:                   # the shell has many surfaces at once: this one is judged
        phones = [w for w in phones if w["title"] == front]
    if not phones:
        return ["no window"], notes
    top = next((w for w in phones if w["active"]), phones[-1])
    if top["height"] >= size[1] * 0.95:
        phones = [top]                                      # a page over the app's window: that is what is seen
    for window in phones:
        widgets, (ox, oy) = window["widgets"], window["at"]
        if window["width"] > size[0]:
            findings.append("the window is %d wide, the screen %d" % (window["width"], size[0]))
        layers = {w["layer"] for w in widgets if "km-sheet" in w["classes"]}
        for i, w in enumerate(widgets):
            x, y, width, height = w["rect"]
            sideways = any_sideways(widgets, i)
            moved = inside(widgets, i, ("_Slide", "KiteMobileSlide")) is not None
            if (x < -1 or x + width > window["width"] + 1) and not sideways and not moved and w["parent"] >= 0 and height > 1:
                parent = widgets[w["parent"]]["rect"]
                if parent[0] >= -1 and parent[0] + parent[2] <= window["width"] + 1:       # the outermost one is enough
                    findings.append("%s reaches from %d to %d of %d" % (say(w), x, x + width, window["width"]))
            if w.get("target"):
                target(w, i, widgets, window, size, findings, notes)
            if w.get("text") and w.get("words"):
                text(w, i, widgets, window, normal, findings, notes)
                # only what is on top can be judged by the picture
                if window is top and (not layers or w["layer"] in layers or any(w["layer"].startswith(n) for n in layers)) \
                        and not covered(w, widgets):
                    colours(w, (ox, oy), image, scale, size, findings, notes)
        overlaps(widgets, findings)
        neighbours(widgets, findings)
        if variant == "keyboard" and window is top:
            keyboard(window, size, findings, notes)
    wide = [v for v in findings if not any(a in v for a in allow)]
    notes += ["allowed: " + v for v in findings if v not in wide]
    seen = []
    for v in wide:
        if v not in seen:
            seen.append(v)
    return seen, notes


def any_sideways(widgets, i):
    while i >= 0:
        if widgets[i].get("sideways"):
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


def text(w, i, widgets, window, normal, findings, notes):
    if w["opacity"] < 0.05 or not visible(w):
        return
    if w["px"] < 11.6:
        findings.append("%s: words of %.1f px, 12 is the least" % (say(w), w["px"]))
    if w["type"] == "Entry" or w["type"] == "SearchEntry" or w["type"].endswith("Entry"):
        return
    width, height = w["rect"][2:]
    if not w["cut"] and (w["words"][0] > width + 1 or w["words"][1] > height + 1):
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


def covered(w, widgets):
    """Something that lies over the page hides a part of W."""
    ax, ay, aw, ah = w["shown"]
    for over in widgets:
        if over["layer"] != w["layer"] and any(c in over["classes"] for c in ("km-snack", "km-tabs", "km-fab", "km-foot", "km-head")) \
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
