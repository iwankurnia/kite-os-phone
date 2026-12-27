#!/usr/bin/python3
"""Runs a GTK 3 program written in Python and answers questions about what it
shows, over the socket $KITE_PROBE: probe.py PROGRAM [ARGUMENT ...]

One line of JSON each way: {"do": "tree"} -> every widget on the screen with
its place, words and colours; "quiet" -> once the windows are drawn and
nothing is waiting; "type", "stats", "count". The program itself knows nothing of this.
"""
import faulthandler
import json
import os
import resource
import runpy
import signal
import sys
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

STARTED = time.monotonic()
state = {"mapped": None, "drawn": 0, "last": 0.0, "frames": []}


def colour(rgba):
    return [round(rgba.red, 4), round(rgba.green, 4), round(rgba.blue, 4), round(rgba.alpha, 4)]


def kids_of(widget):
    found = []
    if isinstance(widget, Gtk.Container):
        widget.forall(found.append)
    return found


def acts(widget):
    """WIDGET takes a tap of its own."""
    if isinstance(widget, Gtk.ListBoxRow):
        return widget.get_activatable()
    if isinstance(widget, Gtk.FlowBoxChild):
        return True
    return isinstance(widget, (Gtk.Button, Gtk.Switch, Gtk.Scale, Gtk.Entry, Gtk.TextView, Gtk.ComboBox, Gtk.MenuItem))


def describe(widget, window, clip, out, parent, overlay):
    if not widget.get_mapped() or not widget.get_child_visible():
        return
    spot = widget.translate_coordinates(window, 0, 0)
    if spot is None:
        return
    context = widget.get_style_context()
    width, height = widget.get_allocated_width(), widget.get_allocated_height()
    x, y = spot
    edge = context.get_margin(context.get_state())          # the style sheet's margin is no part of what is seen
    x, y, width, height = x + edge.left, y + edge.top, width - edge.left - edge.right, height - edge.top - edge.bottom
    box = [x, y, x + width, y + height]
    shown = [max(clip[0], box[0]), max(clip[1], box[1]), min(clip[2], box[2]), min(clip[3], box[3])]
    entry = {"type": type(widget).__name__, "rect": [x, y, width, height], "parent": parent, "layer": overlay,
             "shown": [shown[0], shown[1], shown[2] - shown[0], shown[3] - shown[1]],
             "classes": context.list_classes(), "on": widget.is_sensitive(), "min": widget.get_preferred_width()[0]}
    accessible = widget.get_accessible()
    if accessible is not None:
        entry["name"] = accessible.get_name() or ""
        entry["role"] = accessible.get_role().value_nick
    if widget.get_opacity() == 0:
        entry["unseen"] = True
    if acts(widget) and widget.is_sensitive():
        entry["target"] = True
        entry["touch"], entry["at"] = [width, height], [x, y]
        entry["tooltip"] = widget.get_tooltip_text() or ""
    if isinstance(widget, Gtk.ScrolledWindow):
        adj = widget.get_vadjustment()
        entry["scroll"] = [round(adj.get_value()), round(adj.get_upper()), round(adj.get_page_size())]
    if isinstance(widget, Gtk.ListBoxRow) and widget.get_state_flags() & Gtk.StateFlags.ACTIVE:
        entry["pressed"] = True
    if isinstance(widget, Gtk.ListBoxRow) and context.get_state() & Gtk.StateFlags.ACTIVE:
        entry["pressed"] = "its look"
    if isinstance(widget, Gtk.ListBoxRow) and widget.get_state_flags() & Gtk.StateFlags.PRELIGHT:
        entry["pressed"] = "as if a pointer were over it"
    if isinstance(widget, (Gtk.ToggleButton, Gtk.Switch)):
        entry["active"] = widget.get_active()
    if isinstance(widget, (Gtk.Label, Gtk.Entry)):
        layout = widget.get_layout()
        ink = layout.get_pixel_size()
        font = context.get_font(context.get_state())
        size = font.get_size() / Pango.SCALE
        if not font.get_size_is_absolute():
            settings = Gtk.Settings.get_default()
            size = size * settings.get_property("gtk-xft-dpi") / 1024.0 / 72.0
        size = getattr(widget, "kite_px", size)             # a tab's words have a size of their own (kitemobile's TabPill)
        entry.update(text=widget.get_text() if isinstance(widget, Gtk.Label) else
                     (widget.get_text() or widget.get_placeholder_text() or ""), words=list(ink), px=round(size, 1),
                     bold=int(font.get_weight()) >= 600, colour=colour(context.get_color(context.get_state())),
                     cut=bool(layout.is_ellipsized()), lines=layout.get_line_count(), opacity=opacity(widget))
        if isinstance(widget, Gtk.Label):
            at = widget.get_layout_offsets()
            entry["ink"] = [at[0], at[1]]
        entry["weight"] = int(font.get_weight())
    if isinstance(widget, Gtk.Image):
        entry["symbol"] = widget.get_pixel_size()
    if isinstance(widget, (Gtk.Button, Gtk.Entry, Gtk.ListBox, Gtk.Box)):
        radius = context.get_property("border-radius", context.get_state())
        if radius:
            entry["round"] = radius
    if isinstance(widget, (Gtk.FlowBox, Gtk.Grid)):
        entry["grid"] = True
    if isinstance(widget, Gtk.ScrolledWindow):
        policy = widget.get_policy()
        entry["sideways"] = policy[0] != Gtk.PolicyType.NEVER
    index = len(out)
    out.append(entry)
    if isinstance(widget, (Gtk.ScrolledWindow, Gtk.Viewport)):
        clip = shown
    children = kids_of(widget)
    for i, child in enumerate(children):
        layer = overlay
        if isinstance(widget, Gtk.Overlay) and child is not widget.get_child():
            layer = "%s/%d.%d" % (overlay, index, i)
        describe(child, window, clip, out, index, layer)


def opacity(widget):
    value = 1.0
    while widget is not None:
        value *= widget.get_opacity()
        widget = widget.get_parent()
    return round(value, 3)


def stands(window):
    """Where a small surface of the shell says that it stands. (An app's window may have a function of that name.)"""
    place = getattr(window, "place", None)
    return place if isinstance(place, (tuple, list)) else (0, 0)


said = []                       # [when, words]: what was said over a page's foot, for tests that look too slowly to read it


def listen():
    widgets = sys.modules.get("kitemobile.widgets")
    bar = getattr(widgets, "Snackbar", None)
    if bar is None or hasattr(bar, "kite_heard"):
        return
    made, bar.kite_heard = bar.__init__, True

    def init(self, text, *args, **how):
        said.append([time.monotonic(), text])
        del said[:-20]
        made(self, text, *args, **how)
    bar.__init__ = init


def tree():
    listen()
    windows = []
    for window in Gtk.Window.list_toplevels():
        if not window.get_mapped() or window.get_window() is None:
            continue
        out = []
        width, height = window.get_allocated_width(), window.get_allocated_height()
        describe(window, window, [0, 0, width, height], out, -1, "")
        focus = window.get_focus()
        rect = None
        if focus is not None and focus.get_mapped():
            x, y = focus.translate_coordinates(window, 0, 0)
            rect = [x, y, focus.get_allocated_width(), focus.get_allocated_height()]
        windows.append({"title": window.get_title() or "", "width": width, "height": height,
                        "at": list(stands(window)),
                        "of": getattr(window, "kite_sheet_of", None),               # whose sheet it is
                        "active": window.is_active(), "focus": rect, "widgets": out,
                        "type": window.get_window_type().value_nick})
    now = time.monotonic()
    return {"pid": os.getpid(), "windows": windows, "said": [[round(now - when, 1), words] for when, words in said]}


# -- frames
def on_draw(widget, _cr):
    if isinstance(widget, Gtk.Window):
        state["last"] = time.monotonic()
        state["drawn"] += 1
        if state["mapped"] is None:
            state["mapped"] = state["last"]
    return False


def watch(window):
    window.connect("draw", on_draw)
    window.connect_after("size-allocate", too_wide)


told = set()


def too_wide(window, _allocation):
    """What makes a page wider than its window, said at the moment it is laid out: a while
    later nothing may be left of it. Not while frames are measured: this walk is what made a gliding
    list look five times as dear as it was (12 of 15 ms, 25 December 2026)."""
    if counter[0] is not None:
        counter[0].layouts += 1
        return
    def walk(widget):
        if isinstance(widget, Gtk.ScrolledWindow) and widget.get_policy()[0] != Gtk.PolicyType.NEVER:
            return                              # it is there to be wider
        for child in kids_of(widget):
            if child.get_mapped() and child.get_allocated_width() > window.get_allocated_width():
                way, inner = [], child
                while inner is not None:
                    way.append("%s %d" % (type(inner).__name__, inner.get_preferred_width()[0]))
                    inner = max((k for k in kids_of(inner) if k.get_visible()), key=lambda k: k.get_preferred_width()[0], default=None)
                words = " > ".join(way)
                if words not in told:
                    told.add(words)
                    print("kitemobile: wider than the window (%d): %s" % (child.get_allocated_width(), words), file=sys.stderr, flush=True)
                return
            walk(child)
    walk(window)


def memory():
    out = {}
    with open("/proc/self/smaps_rollup", encoding="ascii") as f:
        for line in f:
            if line.startswith(("Rss:", "Pss:", "Private_Dirty:", "Private_Clean:")):
                out[line.split(":")[0]] = int(line.split()[1])
    return out


class Counter:
    """Frames of the first window, their time in GTK, and draws of a kind of widget."""

    def __init__(self, kind):
        self.window = next(w for w in Gtk.Window.list_toplevels() if w.get_mapped())
        self.clock = self.window.get_window().get_frame_clock()
        self.frames, self.starts, self.drawn, self.links = [], [], 0, []
        self.work, self.painted, self.cpu = [], [], time.process_time()
        self.kernel, self.faults, self.r = [], [], None
        self.layouts = 0                        # how often the window was laid out again
        self.links.append((self.window, self.window.connect("draw", self.area)))
        self.links.append((self.clock, self.clock.connect("before-paint", self.before)))
        self.links.append((self.clock, self.clock.connect("after-paint", self.after)))

        def walk(widget):
            if type(widget).__name__ == kind:
                self.links.append((widget, widget.connect("draw", self.draw)))
            for child in kids_of(widget):
                walk(child)
        walk(self.window)
        self.t = self.w = 0.0

    def area(self, _window, cr):
        """How much of the window is painted in this frame, in screens."""
        whole = self.window.get_allocated_width() * self.window.get_allocated_height()
        self.painted.append(sum(r.width * r.height for r in cr.copy_clip_rectangle_list()) / whole)
        return False

    def draw(self, *_):
        self.drawn += 1
        return False

    def before(self, _clock):
        self.t, self.w, self.r = time.perf_counter(), time.thread_time(), resource.getrusage(resource.RUSAGE_THREAD)
        self.starts.append(self.t)

    def after(self, _clock):
        self.frames.append((time.perf_counter() - self.t) * 1000.0)
        self.work.append((time.thread_time() - self.w) * 1000.0)
        now = resource.getrusage(resource.RUSAGE_THREAD)
        self.kernel.append((now.ru_stime - self.r.ru_stime) * 1000.0)
        self.faults.append(now.ru_minflt - self.r.ru_minflt)

    def stop(self):
        for thing, link in self.links:
            thing.disconnect(link)
        gaps = [(b - a) * 1000.0 for a, b in zip(self.starts, self.starts[1:])]
        times = sorted(self.frames)

        work = sorted(self.work)
        painted = sorted(self.painted)

        def at(part):
            return round(times[min(len(times) - 1, int(len(times) * part))], 2) if times else 0
        return {"frames": len(times), "median_ms": at(0.5), "p95_ms": at(0.95), "worst_ms": at(1.0), "draws": self.drawn,
                "layouts": self.layouts,
                "work_ms": round(work[len(work) // 2], 2) if work else 0,       # the processor's own time in a frame
                "kernel_ms": round(sum(self.kernel) / max(1, len(self.kernel)), 2),     # of that in the kernel, on average
                "new_pages": sorted(self.faults)[len(self.faults) // 2] if self.faults else 0,  # memory asked for again in a frame
                "painted": round(painted[len(painted) // 2], 3) if painted else 0,
                "cpu_ms": round((time.process_time() - self.cpu) * 1000),       # all of the program's, for all of the time
                "gaps_over_34ms": sum(1 for g in gaps if 34 < g < 500)}


counter = [None]


events = []
busy = []                       # [when, ms]: this program's main loop did not come round


def pulse(last=[None]):
    now = time.monotonic()
    if last[0] is not None and now - last[0] > 0.17:
        busy.append([round(now % 1000, 3), round((now - last[0]) * 1000 - 50)])
        del busy[:-12]
    last[0] = now
    return True


def trace(event, *_data):
    """The last touches and presses this program heard of (KITE_PROBE_TOUCH=1)."""
    if event.type in (Gdk.EventType.TOUCH_BEGIN, Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL, Gdk.EventType.TOUCH_UPDATE,
                      Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
        kind = event.type.value_nick
        if not events or events[-1][0] != kind or kind != "touch-update":
            found, x, y = event.get_root_coords()
            sequence = event.get_event_sequence()
            events.append([kind, round(time.monotonic() % 1000, 3), round(x), round(y), hash(sequence) % 10000 if sequence else 0])
            del events[:-30]
        # stuck for longer than that under a finger: say where
        faulthandler.cancel_dump_traceback_later()
        if event.type in (Gdk.EventType.TOUCH_BEGIN, Gdk.EventType.TOUCH_UPDATE):
            faulthandler.dump_traceback_later(0.3, file=sys.stderr)
    Gtk.main_do_event(event)


def named(widget, words):
    """The fields called WORDS under WIDGET."""
    if widget.get_mapped():
        if isinstance(widget, Gtk.Entry) and widget.get_accessible().get_name() == words:
            yield widget
        for child in kids_of(widget):
            yield from named(child, words)


def bring(words, exact=True):
    """As a finger would scroll: the control named WORDS into the middle of its page, when it is not
    wholly in sight; without WORDS every page to its end."""
    def up(widget):
        while widget is not None and not isinstance(widget, Gtk.ScrolledWindow):
            widget = widget.get_parent()
        return widget

    def walk(widget):
        if not widget.get_mapped():
            return False
        if not words:
            if isinstance(widget, Gtk.ScrolledWindow):
                adj = widget.get_vadjustment()
                adj.set_value(adj.get_upper() - adj.get_page_size())
        elif widget is words or isinstance(words, str) and (
                words in (widget.get_accessible().get_name(), widget.get_text() if isinstance(widget, Gtk.Label) else None)) or \
                not exact and isinstance(words, str) and acts(widget) and words.lower() in (widget.get_accessible().get_name() or "").lower():
            page = up(widget)
            if page is not None:
                adj, (_x, y) = page.get_vadjustment(), widget.translate_coordinates(page, 0, 0)
                height, room = widget.get_allocated_height(), page.get_allocated_height()
                if y < 0 or y + height > room - 72:                     # 72: the page's button lies over its end
                    adj.set_value(adj.get_value() + y + height / 2 - room / 2)
            return True
        return any([walk(child) for child in kids_of(widget)]) if not words else any(walk(c) for c in kids_of(widget))
    tops = [window for window in Gtk.Window.list_toplevels() if window.get_mapped()]
    if words and exact:                         # the field itself, not the words over it: they may stand clear of the page's button alone
        field = next((w for top in tops for w in named(top, words)), None)
        if field is not None:
            words = field
    found = [walk(window) for window in tops]
    if words and exact and not any(found):
        bring(words, False)
    return {}


def answer(request):
    do = request["do"]
    if do == "touches":
        return {"touches": events, "busy": busy}
    if do == "tree":
        return tree()
    if do == "bring":
        return bring(request.get("words", ""))
    if do == "stats":
        return dict(memory(), first_frame_ms=round((state["mapped"] - STARTED) * 1000))
    if do == "type":
        windows = sorted((w for w in Gtk.Window.list_toplevels() if w.get_mapped()), key=lambda w: (
            not w.is_active(), not isinstance(w.get_focus(), (Gtk.Editable, Gtk.TextView))))       # a sheet has one of its own
        focus = windows[0].get_focus() if windows else None
        if isinstance(focus, Gtk.Editable):
            if request.get("over"):
                focus.delete_selection()
            focus.set_position(focus.insert_text(request["text"], focus.get_position()))      # the cursor goes along, as when typed
        elif isinstance(focus, Gtk.TextView):
            focus.get_buffer().insert_at_cursor(request["text"])
        else:
            raise RuntimeError("no field has the focus")
        return {}
    if do == "count":
        counter[0] = Counter(request.get("kind", "Row"))
        return {}
    if do == "counted":
        found = counter[0].stop()
        counter[0] = None
        return found
    if do == "strips":
        found = []

        def look(widget):
            strips = getattr(getattr(widget, "kite_kinetic", None), "strips", None)
            if strips is not None and widget.get_mapped():
                found.append(strips)
            for child in kids_of(widget):
                look(child)
        for window in Gtk.Window.list_toplevels():
            if window.get_mapped():
                look(window)
        return {"gliding": any(s.gliding for s in found), "kept": sum(len(s.kept) for s in found)}
    if do == "scroll":
        found = []

        def walk(widget):
            if isinstance(widget, Gtk.ScrolledWindow) and widget.get_mapped():
                adj = widget.get_vadjustment()
                if adj.get_upper() > adj.get_page_size() + 1:
                    found.append(round(adj.get_value(), 1))
            for child in kids_of(widget):
                walk(child)
        for window in Gtk.Window.list_toplevels():
            if window.get_mapped():
                walk(window)
        return {"values": found}
    if do == "tabs":                            # which tabs' pages are made, and which somebody has been to
        frame = next(w.kite_phone for w in Gtk.Window.list_toplevels() if getattr(getattr(w, "kite_phone", None), "tabs", None))
        return {"made": list(frame.tab_pages), "seen": sorted(frame.tabs_seen), "mapped": [i for i, p in frame.tab_pages.items() if p.get_mapped()],
                "laid": [i for i, p in frame.tab_pages.items() if p.get_allocated_height() > 100]}
    raise RuntimeError("unknown question %s" % do)


def serve(stream_in, stream_out):
    def write(data):
        stream_out.write_all((json.dumps(data) + "\n").encode(), None)

    def reply(request):
        try:
            write(answer(request))
        except Exception as e:
            write({"error": "%s: %s" % (type(e).__name__, e)})
        ask()
        return False

    def quiet(settle, began):
        """Answer once a window was drawn and 250 ms went by without a frame
        (or, with a spinner that never rests, after 1.5 s)."""
        now = time.monotonic()
        rested = now - max(state["last"], began)
        if state["mapped"] is not None and (rested > 0.25 + settle / 1000.0 or now - began > 1.5 + settle / 1000.0):
            write({"frames": state["drawn"]})
            ask()
            return False
        return True

    def got(stream, result):
        line, _length = stream.read_line_finish_utf8(result)
        if line is None:
            return
        request = json.loads(line)
        if request["do"] == "quiet":
            GLib.timeout_add(40, quiet, request.get("settle", 0), time.monotonic())
        else:
            GLib.idle_add(reply, request)

    def ask():
        stream_in.read_line_async(GLib.PRIORITY_DEFAULT, None, got)
    ask()


def main():
    program = sys.argv[1]
    if os.environ.get("KITE_PROBE_RTL"):
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
        # (kiteui says LTR, as KiteOS's words are English; the layouts have to stand the day they are not)
        Gtk.Widget.set_default_direction = staticmethod(lambda _direction: None)
    made = Gtk.Window.__init__

    def init(self, *args, **kwargs):
        made(self, *args, **kwargs)
        watch(self)
    Gtk.Window.__init__ = init
    for kind in (Gtk.ApplicationWindow, Gtk.Dialog, Gtk.MessageDialog):
        own = kind.__init__

        def init_kind(self, *args, _own=own, **kwargs):
            _own(self, *args, **kwargs)
            watch(self)
        kind.__init__ = init_kind
    if os.environ.get("KITE_PROBE_TOUCH"):
        Gdk.event_handler_set(trace)
        GLib.timeout_add(50, pulse, priority=GLib.PRIORITY_HIGH)
    service = Gio.SocketService()
    service.add_address(Gio.UnixSocketAddress.new(os.environ["KITE_PROBE"]), Gio.SocketType.STREAM,
                        Gio.SocketProtocol.DEFAULT, None)
    keep = []

    def incoming(_service, connection, _source):
        stream = Gio.DataInputStream.new(connection.get_input_stream())
        keep.append((connection, stream))
        serve(stream, connection.get_output_stream())
        return False
    service.connect("incoming", incoming)
    service.start()
    sys.argv = sys.argv[1:]
    sys.path[0] = os.path.dirname(os.path.realpath(program))
    runpy.run_path(program, run_name="__main__")


if __name__ == "__main__":
    faulthandler.register(signal.SIGUSR1)
    Gdk.set_allowed_backends("wayland")
    main()
