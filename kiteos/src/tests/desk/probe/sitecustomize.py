"""Loaded by every Python program in the desk (PYTHONPATH): once the program
uses GTK 3 it answers questions about what it shows, on
$XDG_RUNTIME_DIR/probe/PID.sock. One line of JSON each way. The program itself
knows nothing of this. See tests/desk/desk."""
import os
import sys
import threading
import time


def install():
    import json
    import traceback
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango

    frames = {"clocks": {}, "on": False}

    def kids(widget):
        found = []
        if isinstance(widget, Gtk.Container):
            widget.forall(found.append)
        return found

    def count(widget, enough):
        """How many widgets are inside, counted no further than ENOUGH."""
        n = 0
        for child in kids(widget):
            n += 1 + count(child, enough) if n < enough else 0
        return n

    def acts(w):
        if isinstance(w, Gtk.ListBoxRow):
            return w.get_activatable()
        return isinstance(w, (Gtk.Button, Gtk.Switch, Gtk.Scale, Gtk.Entry, Gtk.TextView, Gtk.ComboBox,
                              Gtk.MenuItem, Gtk.FlowBoxChild))

    def rgba(c):
        return [round(c.red, 3), round(c.green, 3), round(c.blue, 3), round(c.alpha, 3)]

    def windows():
        return [w for w in Gtk.Window.list_toplevels() if w.get_mapped() and w.get_window() is not None]

    def describe(widget, window, clip, out, parent, seen=1.0, behind=False):
        if not widget.get_mapped() or not widget.get_child_visible():
            return
        spot = widget.translate_coordinates(window, 0, 0)
        if spot is None:
            return
        ctx = widget.get_style_context()
        faint = widget.get_opacity() * ctx.get_property("opacity", ctx.get_state())
        seen *= faint
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        x, y = spot
        shown = [max(clip[0], x), max(clip[1], y), min(clip[2], x + w), min(clip[3], y + h)]
        e = {"i": len(out), "type": type(widget).__name__, "rect": [x, y, w, h], "parent": parent,
             "shown": [shown[0], shown[1], max(0, shown[2] - shown[0]), max(0, shown[3] - shown[1])],
             "classes": ctx.list_classes(), "on": widget.is_sensitive(),
             "min": widget.get_preferred_width()[0], "nat": widget.get_preferred_width()[1]}
        a = widget.get_accessible()
        if a is not None and a.get_name():
            e["name"] = a.get_name()
        elif widget.get_ancestor(Gtk.ComboBox) is not None:     # GTK reports the drop-down for its inner button
            e["name"] = widget.get_ancestor(Gtk.ComboBox).get_accessible().get_name() or ""
        elif any(isinstance(m, Gtk.Label) for m in widget.list_mnemonic_labels()):      # "labelled by"
            e["name"] = widget.list_mnemonic_labels()[0].get_text()
        tip = widget.get_tooltip_text()
        if tip:
            e["tooltip"] = tip
        if acts(widget):
            e["target"] = True
        if isinstance(widget, (Gtk.ToggleButton, Gtk.Switch, Gtk.CheckMenuItem)):
            e["active"] = widget.get_active()
        if isinstance(widget, Gtk.ScrolledWindow):
            v, hz = widget.get_vadjustment(), widget.get_hadjustment()
            e["scroll"] = [round(v.get_value()), round(v.get_upper()), round(v.get_page_size())]
            e["hscroll"] = [round(hz.get_value()), round(hz.get_upper()), round(hz.get_page_size())]
        if isinstance(widget, Gtk.Image):
            e["icon"] = widget.get_icon_name()[0] if widget.get_storage_type() == Gtk.ImageType.ICON_NAME else ""
        if isinstance(widget, (Gtk.Label, Gtk.Entry)):
            layout = widget.get_layout()
            font = ctx.get_font(ctx.get_state())
            size = font.get_size() / Pango.SCALE
            if not font.get_size_is_absolute():
                size *= Gtk.Settings.get_default().get_property("gtk-xft-dpi") / 1024.0 / 72.0
            e.update(text=widget.get_text() or (widget.get_placeholder_text() or "" if isinstance(widget, Gtk.Entry) else ""),
                     words=list(layout.get_pixel_size()), px=round(size, 1), bold=int(font.get_weight()) >= 600,
                     colour=rgba(ctx.get_color(ctx.get_state())), cut=bool(layout.is_ellipsized()),
                     lines=layout.get_line_count(), seen=round(seen, 3), behind=behind)
            if isinstance(widget, Gtk.Label):
                e["wrap"] = widget.get_line_wrap()
                e["ellipsis"] = widget.get_ellipsize() != Pango.EllipsizeMode.NONE
        i = len(out)
        out.append(e)
        if isinstance(widget, (Gtk.ScrolledWindow, Gtk.Viewport)):
            clip = shown
        behind = behind or faint < 0.99 and count(widget, 12) >= 12     # a whole part made faint: it lies behind a card that is open
        for child in kids(widget):
            describe(child, window, clip, out, i, seen, behind)

    def tree(want=None):
        found = []
        for window in windows():
            title = window.get_title() or ""
            out = []
            w, h = window.get_allocated_width(), window.get_allocated_height()
            describe(window, window, [0, 0, w, h], out, -1)
            focus = window.get_focus()
            shadow = [max(0, w - window.get_size()[0]), max(0, h - window.get_size()[1])]       # not the window's own size
            found.append({"title": title, "width": w, "height": h, "active": window.is_active(),
                          "class": type(window).__name__, "kind": window.get_window_type().value_nick,
                          "min": [window.get_preferred_width()[0] - shadow[0], window.get_preferred_height()[0] - shadow[1]],
                          "id": hash(window), "focus": "%s %s" % (type(focus).__name__, (focus.get_accessible().get_name() or "")) if focus else None,
                          "widgets": out})
        return {"pid": os.getpid(), "windows": found}

    LONG = " A far longer text than anybody planned for, as a file, a network, a song or a translation may well bring along one day"
    SOLID = "Donaudampfschifffahrtsgesellschaftskapitaenswitwenrentenauszahlungsstellen_IMG_20261225_final_v2"

    def path(widget):
        way = []
        while widget is not None:
            cls = [c for c in widget.get_style_context().list_classes() if c.startswith("kite") or "-" not in c][:2]
            way.append(type(widget).__name__ + ("." + ".".join(cls) if cls else ""))
            widget = widget.get_parent()
        return " < ".join(way[:7])

    def long_words(limit=0):
        """Every label in turn gets a long text, and a long word without a space: does the
        window (or anything but a page that scrolls sideways) have to grow for it?"""
        found = []

        def outer(widget):
            """The widget whose width counts: the window, or what a sideways scroller holds."""
            top = widget
            while top.get_parent() is not None:
                top = top.get_parent()
            return top

        def walk(widget):
            if isinstance(widget, Gtk.Label) and widget.get_mapped() and widget.get_text().strip():
                top = outer(widget)
                markup, old = widget.get_use_markup(), widget.get_label()
                before = top.get_preferred_width()
                near = widget.get_parent()
                near_before = near.get_preferred_width()
                worst = [0, 0, 0]
                for extra in (LONG, " " + SOLID):
                    widget.set_text(widget.get_text() + extra)
                    after, near_after = top.get_preferred_width(), near.get_preferred_width()
                    worst = [max(worst[0], after[0] - before[0]), max(worst[1], after[1] - before[1]),
                             max(worst[2], near_after[0] - near_before[0])]
                    if markup:
                        widget.set_markup(old)
                    else:
                        widget.set_label(old)
                if worst[0] > 4 or worst[1] > 40 or worst[2] > 4:
                    found.append({"text": widget.get_text()[:60], "window_min_grows": worst[0], "window_natural_grows": worst[1],
                                  "parent_min_grows": worst[2], "wrap": widget.get_line_wrap(),
                                  "ellipsis": widget.get_ellipsize().value_nick, "max_chars": widget.get_max_width_chars(),
                                  "where": path(widget)})
            for child in kids(widget):
                walk(child)
        for window in windows():
            walk(window)
        return {"grow": found}

    def frame_watch(on):
        def before(clock, info):
            info["t"] = time.perf_counter()
            info["starts"].append(info["t"])

        def after(clock, info):
            if "t" in info:
                info["ms"].append((time.perf_counter() - info["t"]) * 1000)
        if on:
            frames["clocks"] = {}
            for window in windows():
                clock = window.get_window().get_frame_clock()
                info = {"title": window.get_title() or type(window).__name__, "starts": [], "ms": []}
                info["links"] = [(clock, clock.connect("before-paint", before, info)), (clock, clock.connect("after-paint", after, info))]
                frames["clocks"][hash(window)] = info
            frames["cpu"], frames["began"] = time.process_time(), time.monotonic()
            return {}
        if "cpu" not in frames:
            return {}                           # a program that started since
        out = []
        for info in frames["clocks"].values():
            for clock, link in info["links"]:
                clock.disconnect(link)
            ms = sorted(info["ms"])
            gaps = [(b - a) * 1000 for a, b in zip(info["starts"], info["starts"][1:])]
            if ms:
                out.append({"window": info["title"], "frames": len(ms), "median_ms": round(ms[len(ms) // 2], 1),
                            "p95_ms": round(ms[int(len(ms) * 0.95)], 1), "worst_ms": round(ms[-1], 1),
                            "late": sum(1 for g in gaps if 34 < g < 400)})
        return {"windows": out, "cpu_ms": round((time.process_time() - frames["cpu"]) * 1000),
                "seconds": round(time.monotonic() - frames["began"], 2)}

    # how long the main loop was held up: the longest wait of a 20 ms pulse
    lag = {"last": None, "worst": 0.0, "on": False}

    def pulse():
        now = time.monotonic()
        if lag["last"] is not None:
            lag["worst"] = max(lag["worst"], now - lag["last"] - 0.02)
        lag["last"] = now
        return lag["on"]

    space = {"Gtk": Gtk, "Gdk": Gdk, "GLib": GLib, "Gio": Gio, "Pango": Pango, "windows": windows, "kids": kids}

    def find(words, kind=None):
        for window in windows():
            stack = [window]
            while stack:
                w = stack.pop(0)
                name = w.get_accessible().get_name() if w.get_accessible() else None
                if words in (name, w.get_text() if isinstance(w, Gtk.Label) else None, w.get_tooltip_text()) and \
                        (kind is None or type(w).__name__ == kind):
                    return w
                stack.extend(k for k in kids(w) if k.get_mapped())
        return None
    space["find"] = find

    def memory():
        """What the program holds once everything free has gone back: KB of its own, KB malloc has given
        out, Python's objects (all, and how many of each kind), files, windows shown or not."""
        import collections
        import ctypes
        import gc

        class Heap(ctypes.Structure):
            _fields_ = [(n, ctypes.c_size_t) for n in ("arena", "ordblks", "smblks", "hblks", "hblkhd", "usmblks", "fsmblks", "uordblks", "fordblks", "keepcost")]
        gc.collect()
        gc.collect()
        libc = ctypes.CDLL(None)
        libc.mallinfo2.restype = Heap
        libc.malloc_trim(0)
        heap = libc.mallinfo2()
        with open("/proc/self/smaps_rollup", encoding="ascii") as f:
            private = sum(int(line.split()[1]) for line in f if line.startswith(("Private_Dirty", "Private_Clean")))
        kinds = collections.Counter("%s.%s" % (type(o).__module__, type(o).__name__) for o in gc.get_objects())
        return {"private_kb": private, "given_kb": (heap.uordblks + heap.hblkhd) // 1024, "objects": sys.getallocatedblocks(),
                "files": len(os.listdir("/proc/self/fd")), "windows": len(Gtk.Window.list_toplevels()), "kinds": dict(kinds)}

    def answer(q):
        do = q["do"]
        if do == "memory":
            return memory()
        if do == "tree":
            return tree()
        if do == "long":
            return long_words()
        if do == "frames":
            return frame_watch(q["on"])
        if do == "lag":
            if q["on"]:
                lag.update(last=None, worst=0.0, on=True)
                GLib.timeout_add(20, pulse, priority=GLib.PRIORITY_DEFAULT)
                return {}
            lag["on"] = False
            return {"worst_ms": round(lag["worst"] * 1000)}
        if do == "reveal":              # scroll so that the widget numbered i of window n is in sight
            w = find(q["words"])
            if w is None:
                return {"found": False}
            page = w.get_parent()
            while page is not None and not isinstance(page, Gtk.ScrolledWindow):
                page = page.get_parent()
            if page is not None:
                adj, spot = page.get_vadjustment(), w.translate_coordinates(page, 0, 0)
                if spot[1] < 0 or spot[1] + w.get_allocated_height() > page.get_allocated_height():
                    adj.set_value(adj.get_value() + spot[1] - page.get_allocated_height() / 3)
            return {"found": True}
        if do == "scroll":              # the largest page that goes on, further by most of what is in sight
            best = None
            for window in windows():
                stack = [window]
                while stack:
                    w = stack.pop()
                    if isinstance(w, Gtk.ScrolledWindow) and w.get_child_visible():
                        adj, size = w.get_vadjustment(), w.get_allocated_width() * w.get_allocated_height()
                        page = w.get_allocated_width() > 0.4 * window.get_allocated_width()     # not a list at the side
                        if page and adj.get_value() + adj.get_page_size() < adj.get_upper() - 2 and adj.get_page_size() > 80 and (best is None or size > best[0]):
                            best = (size, adj)
                    stack.extend(k for k in kids(w) if k.get_mapped())
            if best is None:
                return {"moved": False}
            adj = best[1]
            adj.set_value(min(adj.get_value() + adj.get_page_size() * 0.85, adj.get_upper() - adj.get_page_size()))
            return {"moved": True}
        if do == "eval":
            code = q["code"]
            try:
                return {"value": repr(eval(code, space))}
            except SyntaxError:
                exec(code, space)
                return {"value": repr(space.get("_"))}
        raise ValueError(do)

    folder = os.path.join(os.environ["XDG_RUNTIME_DIR"], "probe")
    os.makedirs(folder, exist_ok=True)
    name = os.path.join(folder, "%d.sock" % os.getpid())
    service = Gio.SocketService()
    service.add_address(Gio.UnixSocketAddress.new(name), Gio.SocketType.STREAM, Gio.SocketProtocol.DEFAULT, None)
    keep = []

    def incoming(_service, connection, _source):
        stream = Gio.DataInputStream.new(connection.get_input_stream())
        keep.append(connection)

        def got(s, result):
            try:
                line, _n = s.read_line_finish_utf8(result)
            except GLib.Error:
                line = None
            if line is None:
                keep.remove(connection)
                connection.close(None)
                return
            try:
                out = answer(json.loads(line))
            except Exception:
                out = {"error": traceback.format_exc()}
            try:
                connection.get_output_stream().write_all((json.dumps(out) + "\n").encode(), None)
            except GLib.Error:
                pass
            s.read_line_async(GLib.PRIORITY_DEFAULT, None, got)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, got)
        return False
    service.connect("incoming", incoming)
    service.start()
    install.keep = service


def wait():
    # as soon as the program has GTK (and is drawing with it), from its own main loop
    end = time.monotonic() + 60
    while time.monotonic() < end:
        module = sys.modules.get("gi.repository.Gtk")
        if module is not None and "gi.repository.GLib" in sys.modules:
            time.sleep(0.1)
            try:
                sys.modules["gi.repository.GLib"].idle_add(lambda: (install(), False)[1])
            except Exception as e:
                print("probe: %s" % e, file=sys.stderr)
            return
        time.sleep(0.05)


if os.environ.get("KITE_DESK_PROBE") and os.environ.get("XDG_RUNTIME_DIR"):
    threading.Thread(target=wait, daemon=True).start()
