"""One container, in the Containers page (the side bar stays): Logs |
Terminal | Stats | Inspect | Mounts.

Battery: the log stream runs only while Logs is the tab on screen, the stats
stream only while Stats is (about one sample a second from the engine);
both close when the tab, the page or the window goes away. The terminal is
a `podman exec -it` in VTE with the cursor not blinking: it wakes only
when the shell in it writes. Nothing here has a timer of its own except a
0.1 s one-shot that gathers log lines that arrive together into one insert.
"""
import json
import os
import re
import threading

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

from . import containers, util  # noqa: E402
from .ui_containers import PAGE_WIDTH, menu_at, state_dot, toolbar, words  # noqa: E402

try:
    gi.require_version("Vte", "2.91")
    from gi.repository import Vte  # noqa: E402
except (ValueError, ImportError):
    Vte = None

TABS = (("logs", "Logs"), ("terminal", "Terminal"), ("stats", "Stats"), ("inspect", "Inspect"),
        ("mounts", "Mounts"))
LOG_TAIL = 2000          # lines asked for when the log opens
LOG_CAP = 5000           # lines kept in the view (memory stays bounded)
SEARCH_CAP = 2000        # matches highlighted at most
# Lines coloured by what they say, whichever stream they came on (nginx and
# many others write ordinary notices to stderr, so stderr itself is no sign)
ERROR_LINE = re.compile(r"^.*\b(error|err|fatal|panic|exception|traceback|critical|crit|emerg|alert)\b.*$",
                        re.IGNORECASE | re.MULTILINE)
WARN_LINE = re.compile(r"^.*\b(warn|warning)\b.*$", re.IGNORECASE | re.MULTILINE)


def theme_colour(widget, name, fallback):
    ok, colour = widget.get_style_context().lookup_color(name)
    if ok:
        return colour
    rgba = Gdk.RGBA()
    rgba.parse(fallback)
    return rgba


def text_view():
    view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
    kiteui.add_class(view, "kite-mono", "kite-machines-log")
    view.set_left_margin(12)
    view.set_right_margin(12)
    view.set_top_margin(8)
    view.set_bottom_margin(8)
    return view


def framed(widget):
    scroller = Gtk.ScrolledWindow()
    kiteui.add_class(scroller, "kite-machines-log-frame")
    scroller.add(widget)
    return scroller


class Finder:
    """Search with highlight in a TextView: every match tinted, Enter goes
    to the next one."""

    def __init__(self, view, entry, count_label):
        self.view = view
        self.buf = view.get_buffer()
        self.entry = entry
        self.count = count_label
        self.match = self.buf.create_tag("match", background_rgba=self._tint(0.30))
        self.current = self.buf.create_tag("current", background_rgba=self._tint(0.65))
        self.cursor = None
        entry.connect("search-changed", lambda *_: self.highlight_all())
        entry.connect("activate", lambda *_: self.next(1))
        entry.connect("next-match", lambda *_: self.next(1))
        entry.connect("previous-match", lambda *_: self.next(-1))

    def _tint(self, alpha):
        colour = theme_colour(self.view, "theme_selected_bg_color", "#0067c0")
        colour.alpha = alpha
        return colour

    def text(self):
        return self.entry.get_text()

    def highlight_all(self):
        buf = self.buf
        buf.remove_tag(self.match, buf.get_start_iter(), buf.get_end_iter())
        buf.remove_tag(self.current, buf.get_start_iter(), buf.get_end_iter())
        self.cursor = None
        found = self.highlight(buf.get_start_iter(), buf.get_end_iter())
        self.show_count(found)
        if found:
            self.next(1, from_start=True)

    def highlight(self, start, end):
        text = self.text()
        if not text:
            return 0
        found = 0
        it = start.copy()
        flags = Gtk.TextSearchFlags.CASE_INSENSITIVE | Gtk.TextSearchFlags.TEXT_ONLY
        while found < SEARCH_CAP:
            hit = it.forward_search(text, flags, end)
            if hit is None:
                break
            a, b = hit
            self.buf.apply_tag(self.match, a, b)
            found += 1
            it = b
        return found

    def show_count(self, found):
        if not self.text():
            self.count.set_text("")
        elif found == 0:
            self.count.set_text("No matches")
        else:
            self.count.set_text("%s%s" % ("" if found < SEARCH_CAP else "over ",
                                          util.plural(found, "match", "matches")))

    def next(self, direction, from_start=False):
        text = self.text()
        if not text:
            return
        buf = self.buf
        flags = Gtk.TextSearchFlags.CASE_INSENSITIVE | Gtk.TextSearchFlags.TEXT_ONLY
        if from_start:
            start = buf.get_end_iter() if direction < 0 else buf.get_start_iter()
        elif self.cursor is not None:
            start = buf.get_iter_at_mark(self.cursor)
        else:
            start = buf.get_start_iter()
        hit = start.forward_search(text, flags, None) if direction > 0 else start.backward_search(text, flags, None)
        if hit is None:                         # round to the other end
            start = buf.get_start_iter() if direction > 0 else buf.get_end_iter()
            hit = start.forward_search(text, flags, None) if direction > 0 else start.backward_search(text, flags, None)
        if hit is None:
            return
        a, b = hit
        buf.remove_tag(self.current, buf.get_start_iter(), buf.get_end_iter())
        buf.apply_tag(self.current, a, b)
        mark_at = b if direction > 0 else a
        if self.cursor is None:
            self.cursor = buf.create_mark(None, mark_at, False)
        else:
            buf.move_mark(self.cursor, mark_at)
        self.view.scroll_to_iter(a, 0.1, True, 0.0, 0.4)


def search_bar(placeholder):
    entry = kiteui.search_entry(placeholder)
    entry.set_size_request(200, -1)
    count = kiteui.label("", "kite-muted")
    return entry, count


# ------------------------------------------------------------------- logs --
class LogsView(Gtk.Box):
    def __init__(self, detail):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.detail = detail
        self.stream = None
        self.demux = None
        self.lock = threading.Lock()
        self.pending = []
        self.flush_source = 0
        self.stick = True
        self.auto = False              # we are scrolling, not the person
        self.settle_source = 0
        self.generation = 0
        entry, count = search_bar("Search the log")
        self.timestamps = Gtk.ToggleButton(label="Timestamps")
        kiteui.add_class(self.timestamps, "kite-pill")
        self.timestamps.connect("toggled", lambda *_: self.restart())
        self.wrap = Gtk.ToggleButton(label="Wrap lines")
        kiteui.add_class(self.wrap, "kite-pill")
        self.wrap.set_active(True)
        self.wrap.connect("toggled", self.on_wrap)
        copy = kiteui.round_button("edit-copy-symbolic", "Copy the log (or what is selected)")
        copy.connect("clicked", self.on_copy)
        clear = kiteui.round_button("kite-machines-clean-symbolic", "Clear the view (the log is kept)")
        clear.connect("clicked", lambda *_: self.view.get_buffer().set_text(""))
        self.state = kiteui.label("", "kite-muted")
        bar = Gtk.Box(spacing=8)
        bar.pack_start(entry, False, False, 0)
        bar.pack_start(count, False, False, 0)
        buttons = Gtk.Box(spacing=6)
        buttons.pack_start(copy, False, False, 0)
        buttons.pack_start(clear, False, False, 0)
        self.pack_start(toolbar(bar, self.state, self.timestamps, self.wrap, buttons), False, False, 0)
        self.view = text_view()
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        buf = self.view.get_buffer()
        # created in this order so a line with both words is red (later tags win)
        self.warn_tag = buf.create_tag("warning", foreground_rgba=theme_colour(self.view, "kite_warning_text",
                                                                                "#9d5d00"))
        self.err_tag = buf.create_tag("error", foreground_rgba=theme_colour(self.view, "kite_danger_text", "#c42b1c"))
        self.finder = Finder(self.view, entry, count)
        self.scroller = framed(self.view)
        self.scroller.get_vadjustment().connect("value-changed", self.on_scrolled)
        self.end_mark = buf.create_mark("end", buf.get_end_iter(), False)
        self.pack_start(self.scroller, True, True, 0)

    def on_wrap(self, button):
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR if button.get_active() else Gtk.WrapMode.NONE)

    def on_scrolled(self, adj):
        if not self.auto:
            self.stick = adj.get_value() >= adj.get_upper() - adj.get_page_size() - 24

    def settle(self):
        """At the end once GTK has measured the new lines (a low-priority
        one-shot idle after an insert: scroll_to_mark alone stops short)."""
        self.settle_source = 0
        if self.stick:
            adj = self.scroller.get_vadjustment()
            self.view.scroll_to_mark(self.end_mark, 0.0, True, 0.0, 1.0)
            adj.set_value(adj.get_upper() - adj.get_page_size())
        self.auto = False
        return False

    def on_copy(self, _button):
        buf = self.view.get_buffer()
        bounds = buf.get_selection_bounds()
        start, end = bounds if bounds else (buf.get_start_iter(), buf.get_end_iter())
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(buf.get_text(start, end, False), -1)
        self.detail.ctx.toast("Copied the selection" if bounds else "Copied the log")

    def start(self):
        if self.stream is not None:
            return
        info = self.detail.info or {}
        tty = bool((info.get("Config") or {}).get("Tty")) if info else None
        self.generation += 1
        generation = self.generation
        self.demux = containers.LogDemux(tty)
        self.view.get_buffer().set_text("")
        self.stick = True
        demux = self.demux
        self.state.set_text("Following" if self.detail.running() else "")

        def on_data(chunk):
            parts = demux.feed(chunk)
            if not parts:
                return
            with self.lock:
                if generation != self.generation:
                    return
                self.pending.extend(parts)
                if not self.flush_source:
                    self.flush_source = GLib.timeout_add(100, self.flush)

        def on_end(error):
            GLib.idle_add(self.ended, generation, error)
        try:
            self.stream = self.detail.client.logs(self.detail.ident, on_data, on_end, follow=True, tail=LOG_TAIL,
                                                  timestamps=self.timestamps.get_active())
        except Exception as e:            # noqa: BLE001
            self.state.set_text(words(e))

    def ended(self, generation, error):
        if generation != self.generation:
            return False
        self.stream = None
        if error is not None:
            self.state.set_text(words(error))
        else:
            self.state.set_text("" if self.detail.running() else "Stopped: the log is complete")
        return False

    def stop(self):
        stream, self.stream = self.stream, None
        if self.settle_source:
            GLib.source_remove(self.settle_source)
            self.settle_source = 0
            self.auto = False
        with self.lock:
            self.generation += 1
            self.pending = []
            if self.flush_source:
                GLib.source_remove(self.flush_source)
                self.flush_source = 0
        if stream is not None:
            stream.close()

    def restart(self):
        self.stop()
        if self.detail.tab == "logs" and self.detail.on_screen:
            self.start()

    def flush(self):
        with self.lock:
            parts, self.pending = self.pending, []
            self.flush_source = 0
        if not parts:
            return False
        buf = self.view.get_buffer()
        start_offset = buf.get_end_iter().get_offset()
        text = "".join(t for _stream, t in parts)
        buf.insert(buf.get_end_iter(), text)
        for pattern, tag_ in ((WARN_LINE, self.warn_tag), (ERROR_LINE, self.err_tag)):
            for match in pattern.finditer(text):
                buf.apply_tag(tag_, buf.get_iter_at_offset(start_offset + match.start()),
                              buf.get_iter_at_offset(start_offset + match.end()))
        lines = buf.get_line_count()
        if lines > LOG_CAP:
            cut = buf.get_iter_at_line(lines - LOG_CAP)
            removed = cut.get_offset()
            buf.delete(buf.get_start_iter(), cut)
            start_offset = max(0, start_offset - removed)
        if self.finder.text():
            if self.finder.highlight(buf.get_iter_at_offset(start_offset), buf.get_end_iter()):
                self.finder.show_count(self._count_matches())
        if self.stick:
            self.auto = True
            buf.move_mark(self.end_mark, buf.get_end_iter())
            self.view.scroll_to_mark(self.end_mark, 0.0, True, 0.0, 1.0)
            if not self.settle_source:
                self.settle_source = GLib.idle_add(self.settle, priority=GLib.PRIORITY_LOW)
        return False

    def _count_matches(self):
        buf = self.view.get_buffer()
        it = buf.get_start_iter()
        n = 1 if it.starts_tag(self.finder.match) else 0
        while n < SEARCH_CAP and it.forward_to_tag_toggle(self.finder.match):
            if it.starts_tag(self.finder.match):
                n += 1
        return n


# --------------------------------------------------------------- terminal --
class TerminalView(Gtk.Box):
    def __init__(self, detail):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.detail = detail
        self.term = None
        self.child_running = False
        self.stack = Gtk.Stack(hhomogeneous=False)
        self.pack_start(self.stack, True, True, 0)
        self.off_holder = Gtk.Box()
        self.stack.add_named(self.off_holder, "off")
        self.on_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.stack.add_named(self.on_box, "on")
        self.ended_bar = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                      transition_duration=120)
        again = kiteui.pill_button("Reconnect", suggested=True)
        again.connect("clicked", lambda *_: self.spawn())
        self.ended_bar.add(kiteui.banner("The terminal session ended.", button=again))
        self.on_box.pack_start(self.ended_bar, False, False, 0)

    def show_off(self, title, text, button=None):
        for child in self.off_holder.get_children():
            self.off_holder.remove(child)
        state = kiteui.empty_state("utilities-terminal-symbolic", title, text, button)
        state.set_hexpand(True)
        self.off_holder.pack_start(state, True, True, 0)
        self.off_holder.show_all()
        self.stack.set_visible_child_name("off")

    def refresh(self):
        """The container's state changed or the tab came on screen."""
        if Vte is None:
            self.show_off("No terminal", "The terminal needs VTE (gir1.2-vte-2.91), which is not installed.")
            return
        if not self.detail.running():
            if self.term is not None and self.child_running:
                return                          # the exec ends by itself; keep its last words
            start = kiteui.pill_button("Start the container", suggested=True)
            start.connect("clicked", lambda b: self.detail.action("start", b))
            self.show_off("The container is not running", "A terminal opens a shell inside a running container.",
                          start)
            return
        if self.term is None:
            self.make()
        self.stack.set_visible_child_name("on")
        if not self.child_running:
            self.spawn()
        GLib.idle_add(lambda: (self.term is not None and self.term.grab_focus(), False)[1])

    def make(self):
        term = self.term = Vte.Terminal()
        term.set_scrollback_lines(5000)
        term.set_audible_bell(False)
        term.set_mouse_autohide(True)
        term.set_scroll_on_keystroke(True)
        term.set_cursor_blink_mode(Vte.CursorBlinkMode.OFF)     # no idle wake-ups
        term.set_font(Pango.FontDescription.from_string("JetBrains Mono, monospace 10"))
        fg = theme_colour(self, "theme_fg_color", "#1b1b1b")
        bg = theme_colour(self, "theme_base_color", "#ffffff")
        term.set_colors(fg, bg, None)
        term.connect("child-exited", self.on_exited)
        term.connect("key-press-event", self.on_key)
        holder = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.add_class(holder, "kite-machines-terminal")
        holder.add(term)
        self.on_box.pack_start(holder, True, True, 0)
        self.on_box.show_all()

    def on_key(self, term, event):
        ctrl_shift = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
        if event.state & ctrl_shift == ctrl_shift:
            key = Gdk.keyval_to_lower(event.keyval)
            if key == Gdk.KEY_c:
                term.copy_clipboard_format(Vte.Format.TEXT)
                return True
            if key == Gdk.KEY_v:
                term.paste_clipboard()
                return True
        return False

    def spawn(self):
        if self.term is None:
            return
        self.ended_bar.set_reveal_child(False)
        client = self.detail.client
        argv = client.exec_argv(self.detail.ident)
        env = ["%s=%s" % kv for kv in client.cli_env().items() if kv[0] not in ("TERM", "COLORTERM")]
        self.term.reset(True, True)
        self.child_running = True
        self.term.spawn_async(Vte.PtyFlags.DEFAULT, os.path.expanduser("~"), argv, env,
                              GLib.SpawnFlags.SEARCH_PATH, None, None, -1, None, self.spawned)

    def spawned(self, term, _pid, error):
        if error is not None:
            self.child_running = False
            term.feed(("Could not start %s: %s\r\n" % (self.detail.client.cli(), error.message)).encode())
            self.ended_bar.set_reveal_child(True)

    def on_exited(self, _term, _status):
        self.child_running = False
        self.ended_bar.set_reveal_child(True)

    def close(self):
        if self.term is not None:
            self.term.destroy()                 # the pty closes: the exec gets SIGHUP
            self.term = None


# ------------------------------------------------------------------ stats --
class Graph(Gtk.DrawingArea):
    """The last 60 values of one or two series, as a filled line."""

    def __init__(self, series, fixed_max=None, height=72):
        super().__init__()
        self.series = series                # [History]
        self.fixed_max = fixed_max
        self.set_size_request(120, height)
        kiteui.add_class(self, "kite-machines-graph")
        self.connect("draw", self.on_draw)

    def on_draw(self, widget, cr):
        width = widget.get_allocated_width()
        height = widget.get_allocated_height()
        accent = theme_colour(widget, "theme_selected_bg_color", "#0067c0")
        fg = theme_colour(widget, "theme_fg_color", "#1b1b1b")
        cr.set_line_width(1)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.10)
        for i in range(1, 4):                   # quiet guide lines
            y = round(height * i / 4) + 0.5
            cr.move_to(0, y)
            cr.line_to(width, y)
        cr.stroke()
        top = self.fixed_max or max([h.peak() for h in self.series] + [1e-9])
        top = top * (1.0 if self.fixed_max else 1.15)
        colours = ((accent, 0.18, 1.0), (fg, 0.0, 0.45))
        for history, (colour, fill, line) in zip(self.series, colours):
            values = list(history)
            if len(values) < 2:
                continue
            step = width / float(history.size - 1)
            x0 = width - step * (len(values) - 1)
            points = [(x0 + i * step, height - 1 - min(v / top, 1.0) * (height - 2)) for i, v in enumerate(values)]
            if fill:
                cr.move_to(points[0][0], height)
                for x, y in points:
                    cr.line_to(x, y)
                cr.line_to(points[-1][0], height)
                cr.close_path()
                cr.set_source_rgba(colour.red, colour.green, colour.blue, fill)
                cr.fill()
            cr.move_to(*points[0])
            for x, y in points[1:]:
                cr.line_to(x, y)
            cr.set_line_width(1.5)
            cr.set_source_rgba(colour.red, colour.green, colour.blue, line)
            cr.stroke()
        return False


class StatTile(Gtk.Box):
    def __init__(self, title, series, fixed_max=None, legend=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        head = Gtk.Box(spacing=8)
        head.pack_start(kiteui.label(title, "kite-section"), False, False, 0)
        if legend:
            head.pack_end(kiteui.label(legend, "kite-muted", "kite-small"), False, False, 0)
        self.pack_start(head, False, False, 0)
        self.value = kiteui.label("–", "kite-machines-stat-value", ellipsize=True)
        self.pack_start(self.value, False, False, 0)
        self.sub = kiteui.label("", "kite-muted", ellipsize=True)
        self.pack_start(self.sub, False, False, 0)
        self.graph = Graph(series, fixed_max)
        self.graph.set_margin_top(6)
        self.pack_start(self.graph, True, True, 0)

    def set(self, value, sub):
        self.value.set_text(value)
        self.sub.set_text(sub)
        self.graph.queue_draw()


def rate(n):
    return "%s/s" % (util.size(n) or "0 B")


class StatsView(Gtk.Box):
    def __init__(self, detail):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.detail = detail
        self.stream = None
        self.previous = None
        self.generation = 0
        self.cpu = containers.History(60)
        self.mem = containers.History(60)
        self.rx = containers.History(60)
        self.tx = containers.History(60)
        self.rd = containers.History(60)
        self.wr = containers.History(60)
        self.stack = Gtk.Stack(hhomogeneous=False)
        self.pack_start(self.stack, True, True, 0)
        self.off_holder = Gtk.Box()
        self.stack.add_named(self.off_holder, "off")
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                           min_children_per_line=1, max_children_per_line=2,
                           column_spacing=12, row_spacing=12)
        flow.set_valign(Gtk.Align.START)
        self.tiles = {
            "cpu": StatTile("Processor", [self.cpu]),
            "mem": StatTile("Memory", [self.mem]),
            "net": StatTile("Network", [self.rx, self.tx], legend="received · sent"),
            "disk": StatTile("Disk", [self.rd, self.wr], legend="read · written"),
        }
        for key in ("cpu", "mem", "net", "disk"):
            child = Gtk.FlowBoxChild()
            child.set_can_focus(False)
            child.add(kiteui.card_box(self.tiles[key], padding=16))
            flow.add(child)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.add(flow)
        self.stack.add_named(scroller, "on")
        self.note = kiteui.label("Live while this tab is open.", "kite-muted", "kite-small", wrap=True)
        self.interval = None
        self.note.set_no_show_all(True)
        self.pack_end(self.note, False, False, 0)

    def start(self):
        if self.stream is not None:
            return
        if not self.detail.running():
            for child in self.off_holder.get_children():
                self.off_holder.remove(child)
            state = kiteui.empty_state("kite-machines-container-symbolic", "The container is not running",
                                       "Its processor, memory, network and disk use show here while it runs.")
            state.set_hexpand(True)
            self.off_holder.pack_start(state, True, True, 0)
            self.off_holder.show_all()
            self.stack.set_visible_child_name("off")
            self.note.hide()
            return
        self.note.show()
        self.stack.set_visible_child_name("on")
        self.generation += 1
        generation = self.generation

        def on_stats(sample):
            GLib.idle_add(self.add, generation, sample)

        def on_end(error):
            GLib.idle_add(self.ended, generation, error)
        try:
            self.stream = self.detail.client.stats(self.detail.ident, on_stats, on_end)
        except Exception as e:             # noqa: BLE001
            self.detail.ctx.toast(words(e))

    def stop(self):
        self.generation += 1
        stream, self.stream = self.stream, None
        if stream is not None:
            stream.close()

    def ended(self, generation, error):
        if generation == self.generation:
            self.stream = None
            if error is not None and self.detail.on_screen:
                self.detail.ctx.toast("Stats stopped: %s" % words(error))
        return False

    def add(self, generation, sample):
        if generation != self.generation:
            return False
        n = containers.stats_numbers(sample, self.previous)
        first = self.previous is None
        if not first:
            span = n["_time"] - self.previous["_time"]
            if 0.5 <= span <= 60 and (self.interval is None or abs(span - self.interval) > 0.5):
                self.interval = span
                minutes = span * self.cpu.size / 60.0
                self.note.set_text("Live while this tab is open: a sample every %s, the last %s in the graphs." % (
                    util.plural(int(round(span)), "second"),
                    util.plural(int(round(minutes)), "minute") if minutes >= 1.5 else "minute"))
        self.previous = n
        if first and not (sample.get("precpu_stats") or {}).get("system_cpu_usage"):
            return False                        # nothing to compare the first sample with
        cpus = n["cpus"]
        self.cpu.add(n["cpu"])
        self.mem.add(n["mem"])
        for history, key in ((self.rx, "net_rx_rate"), (self.tx, "net_tx_rate"),
                             (self.rd, "blk_read_rate"), (self.wr, "blk_write_rate")):
            history.add(n[key])
        self.tiles["cpu"].graph.fixed_max = max(100.0, self.cpu.peak())
        self.tiles["cpu"].set("%.1f %%" % n["cpu"], "%s · 100 %% is one processor · %s" % (
            util.plural(cpus, "processor"), util.plural(n["pids"], "process", "processes")))
        if n["mem_limit"]:
            mem_sub = "of %s (%.0f %%)" % (util.size(n["mem_limit"]), n["mem_percent"])
        else:
            mem_sub = "No limit"
        self.tiles["mem"].set(util.size(n["mem"]) or "0 B", mem_sub)
        self.tiles["net"].set("%s  ·  %s" % (rate(n["net_rx_rate"]), rate(n["net_tx_rate"])),
                              "%s received, %s sent in all" % (util.size(n["net_rx"]) or "0 B",
                                                               util.size(n["net_tx"]) or "0 B"))
        self.tiles["disk"].set("%s  ·  %s" % (rate(n["blk_read_rate"]), rate(n["blk_write_rate"])),
                               "%s read, %s written in all" % (util.size(n["blk_read"]) or "0 B",
                                                              util.size(n["blk_write"]) or "0 B"))
        return False


# ---------------------------------------------------------------- inspect --
class InspectView(Gtk.Box):
    def __init__(self, detail):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.detail = detail
        entry, count = search_bar("Search")
        copy = kiteui.round_button("edit-copy-symbolic", "Copy the JSON")
        copy.connect("clicked", self.on_copy)
        bar = Gtk.Box(spacing=8)
        bar.pack_start(entry, False, False, 0)
        bar.pack_start(count, False, False, 0)
        bar.pack_end(copy, False, False, 0)
        self.pack_start(bar, False, False, 0)
        self.view = text_view()
        self.finder = Finder(self.view, entry, count)
        self.pack_start(framed(self.view), True, True, 0)
        self.shown_text = None

    def set_info(self, info):
        text = json.dumps(info, indent=2, sort_keys=False, ensure_ascii=False)
        if text == self.shown_text:
            return
        self.shown_text = text
        self.view.get_buffer().set_text(text)
        if self.finder.text():
            self.finder.highlight_all()

    def on_copy(self, _button):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.shown_text or "", -1)
        self.detail.ctx.toast("Copied")


# ----------------------------------------------------------------- mounts --
class MountsView(Gtk.Box):
    def __init__(self, detail):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.detail = detail
        self.holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.add(self.holder)
        self.pack_start(scroller, True, True, 0)
        self.shown_rows = None

    def set_info(self, info):
        rows = containers.mount_rows(info)
        if rows == self.shown_rows:
            return
        self.shown_rows = rows
        for child in self.holder.get_children():
            self.holder.remove(child)
            child.destroy()
        if not rows:
            self.holder.pack_start(kiteui.empty_state(
                "folder-symbolic", "No volumes or folders",
                "Everything this container writes stays inside it and goes when it is deleted. "
                "Give it a volume when you run it to keep data."), False, False, 0)
            self.holder.show_all()
            return
        card = kiteui.Card()
        for m in rows:
            access = "read and write" if m["writable"] else "read only"
            if m["type"] == "volume":
                sub = "Volume %s · %s" % (m["name"] or m["source"], access)
                icon = "kite-machines-volume-symbolic"
            elif m["type"] == "bind":
                sub = "Folder %s · %s" % (m["source"].replace(os.path.expanduser("~"), "~", 1), access)
                icon = "folder-symbolic"
            else:
                sub = "%s · in memory, gone when it stops" % (m["type"] or "tmpfs")
                icon = "drive-harddisk-symbolic"
            control = None
            if m["path"] and os.path.isdir(m["path"]) and os.access(m["path"], os.R_OK | os.X_OK):
                control = kiteui.pill_button("Open in Files", icon="folder-open-symbolic")
                control.connect("clicked", lambda _b, p=m["path"]: self.detail.ctx.open_uri(
                    GLib.filename_to_uri(p, None)))
            card.add_row(kiteui.Row(m["destination"], sub, icon=icon, control=control))
        self.holder.pack_start(card, False, False, 0)
        self.holder.show_all()


# ----------------------------------------------------------------- detail --
class ContainerDetail(Gtk.Box):
    def __init__(self, ctx, client, ident, on_back, tab="logs", page=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        kiteui.add_class(self, "kite-machines-detail")
        self.ctx = ctx
        self.client = client
        self.ident = ident
        self.on_back = on_back
        self.page = page
        self.info = None
        self.tab = tab if tab in dict(TABS) else "logs"
        self.on_screen = False
        self.loading = False
        self.closed = False

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        top = Gtk.Box(spacing=12)
        back = kiteui.round_button("go-previous-symbolic", "Back to the containers")
        back.connect("clicked", lambda *_: self.on_back())
        back.set_valign(Gtk.Align.START)          # beside the name, also when the buttons wrap under
        back.set_margin_top(4)
        top.pack_start(back, False, False, 0)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.title = kiteui.label(util.short_id(ident), "kite-title", ellipsize=True)
        line = Gtk.Box(spacing=8)
        self.dot = state_dot("stopped")
        line.pack_start(self.dot, False, False, 0)
        self.subtitle = kiteui.label("", "kite-subtitle", ellipsize=True)
        line.pack_start(self.subtitle, True, True, 0)
        titles.pack_start(self.title, False, False, 0)
        titles.pack_start(line, False, False, 0)
        self.actions = Gtk.Box(spacing=6)
        self.actions.set_halign(Gtk.Align.END)
        self.start_stop = kiteui.pill_button("Stop", icon="media-playback-stop-symbolic")
        self.start_stop.connect("clicked", lambda b: self.action("stop" if self.running() or self.paused()
                                                                  else "start", b))
        restart = kiteui.round_button("view-refresh-symbolic", "Restart")
        restart.connect("clicked", lambda b: self.action("restart", b))
        self.restart_button = restart
        delete = kiteui.round_button("user-trash-symbolic", "Delete")
        delete.connect("clicked", lambda b: self.page.delete_container(self.row(), b) if self.page else None)
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", self.on_more)
        for w in (self.start_stop, restart, delete, more):
            self.actions.pack_start(w, False, False, 0)
        top.pack_start(kiteui.Reflow(titles, self.actions, lead_room=220), True, True, 0)
        head.pack_start(top, False, False, 0)
        # tabs: a drop-down in a narrow window
        self.tabs = kiteui.choice_or_list(kiteui.pill_group(TABS, on_change=self.show_tab, active=self.tab), TABS)
        head.pack_start(self.tabs, False, False, 0)
        holder = kiteui.page(head, width=PAGE_WIDTH, scroll=False)
        holder.column.set_margin_bottom(12)
        self.pack_start(holder, False, False, 0)

        self.stack = Gtk.Stack(hhomogeneous=False)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(100)
        self.views = {"logs": LogsView(self), "terminal": TerminalView(self), "stats": StatsView(self),
                      "inspect": InspectView(self), "mounts": MountsView(self)}
        for key, _label in TABS:
            self.stack.add_named(self.views[key], key)
        body = kiteui.page(self.stack, width=PAGE_WIDTH, scroll=False)
        body.column.set_margin_top(0)
        body.column.set_child_packing(self.stack, True, True, 0, Gtk.PackType.START)
        self.pack_start(body, True, True, 0)
        self.stack.set_visible_child_name(self.tab)
        self.load()

    # ---- state ----
    def state(self):
        return ((self.info or {}).get("State") or {}).get("Status", "").lower()

    def running(self):
        return self.state() == "running"

    def paused(self):
        return self.state() == "paused"

    def name(self):
        return ((self.info or {}).get("Name") or "").lstrip("/") or util.short_id(self.ident)

    def row(self):
        return {"id": self.ident, "name": self.name(), "running": self.running(), "paused": self.paused()}

    def load(self):
        if self.loading or self.closed:
            return
        self.loading = True
        client = self.client

        def done(info):
            self.loading = False
            if self.closed:
                return
            was_running = self.running()
            first = self.info is None
            self.info = info
            self.show_info()
            if first or was_running != self.running():
                self.state_changed(started=not first and not was_running and self.running())

        def failed(error):
            self.loading = False
            if self.closed:
                return False
            if getattr(error, "status", 0) == 404:
                self.ctx.toast("The container is gone.")
                self.on_back()
            else:
                self.ctx.toast(words(error))
            return False
        self.ctx.run(lambda: client.container(self.ident), done, failed)

    def show_info(self):
        info = self.info
        state = self.state()
        image = (info.get("Config") or {}).get("Image") or info.get("ImageName") or ""
        row = containers.container_row({"Names": [info.get("Name") or ""], "State": state, "Image": image,
                                        "Id": self.ident})
        self.title.set_text(self.name())
        words_now = containers.STATE_WORDS.get(state, state.capitalize())
        started = containers.parse_time((info.get("State") or {}).get("StartedAt"))
        finished = containers.parse_time((info.get("State") or {}).get("FinishedAt"))
        extra = ""
        if state == "running" and started:
            extra = " since %s" % containers.when_words(started)
        elif state in ("exited", "stopped") and finished:
            extra = " at %s" % containers.when_words(finished)
            code = (info.get("State") or {}).get("ExitCode")
            if code:
                extra += " (exit code %s)" % code
        self.subtitle.set_text("%s%s · %s · %s" % (words_now, extra, row["image"], util.short_id(self.ident)))
        ctx = self.dot.get_style_context()
        for kind in ("running", "paused", "busy", "failed", "stopped"):
            ctx.remove_class(kind)
        ctx.add_class(containers.state_kind(state))
        on = self.running() or self.paused()
        box = self.start_stop.get_child()
        if isinstance(box, Gtk.Box):
            image_widget, text = box.get_children()
            image_widget.set_from_icon_name("media-playback-stop-symbolic" if on else "media-playback-start-symbolic",
                                            Gtk.IconSize.BUTTON)
            text.set_text("Stop" if on else "Start")
        self.restart_button.set_sensitive(on)
        self.views["inspect"].set_info(info)
        self.views["mounts"].set_info(info)

    def state_changed(self, started=False):
        if not self.on_screen:
            return
        if self.tab == "logs":
            if started:
                self.views["logs"].stop()
            self.views["logs"].start()
        elif self.tab == "terminal":
            self.views["terminal"].refresh()
        elif self.tab == "stats":
            self.views["stats"].stop()
            self.views["stats"].start()

    def on_event(self, event):
        actor = (event.get("Actor") or {}).get("ID") or event.get("id") or ""
        if not actor or not (self.ident.startswith(actor) or actor.startswith(self.ident)):
            return
        action = (event.get("Action") or event.get("status") or "")
        if action in ("destroy", "remove"):
            self.ctx.toast("%s was deleted" % self.name())
            self.on_back()
            return
        self.load()

    # ---- the page contract (from the Containers page) ----
    def shown(self):
        self.on_screen = True
        if self.info is not None:
            self.tab_on(self.tab)

    def hidden(self):
        self.on_screen = False
        self.views["logs"].stop()
        self.views["stats"].stop()

    def close(self):
        self.closed = True
        self.hidden()
        self.views["terminal"].close()

    # ---- tabs ----
    def show_tab(self, tab):
        if tab not in self.views:
            return
        old, self.tab = self.tab, tab
        if self.tabs.get_active_id() != tab:
            self.tabs.set_active_id(tab)
        if old != tab:
            if old == "logs":
                self.views["logs"].stop()
            elif old == "stats":
                self.views["stats"].stop()
        self.stack.set_visible_child_name(tab)
        if self.on_screen and self.info is not None:
            self.tab_on(tab)

    def tab_on(self, tab):
        if tab == "logs":
            self.views["logs"].start()
        elif tab == "stats":
            self.views["stats"].start()
        elif tab == "terminal":
            self.views["terminal"].refresh()

    # ---- actions ----
    def action(self, action, widget=None):
        if self.page is not None:
            self.page.container_action(action, self.row(), widget)   # its event reloads us

    def on_more(self, button):
        paused = self.paused()
        running = self.running()
        page = self.page
        items = [
            ("Resume" if paused else "Pause", lambda: self.action("unpause" if paused else "pause"),
             running or paused, "media-playback-pause-symbolic"),
            ("Stop at once (kill)", lambda: self.action("kill"), running, None),
            None,
            ("Rename…", lambda: page.rename_container(self.row()), page is not None, None),
            ("Copy the ID", lambda: page.copy(self.ident), page is not None, "edit-copy-symbolic"),
        ]
        for port in containers.port_links(_inspect_ports(self.info or {})):
            if port["url"]:
                items.append(("Open %s" % port["url"], lambda u=port["url"]: self.ctx.open_uri(u), True, None))
        menu_at(button, items)


def _inspect_ports(info):
    """NetworkSettings.Ports of an inspect answer as /containers/json's list."""
    out = []
    for key, bindings in ((info.get("NetworkSettings") or {}).get("Ports") or {}).items():
        inner, _sep, proto = key.partition("/")
        for b in bindings or []:
            try:
                out.append({"PrivatePort": int(inner), "PublicPort": int(b.get("HostPort") or 0),
                            "Type": proto or "tcp", "IP": b.get("HostIp") or ""})
            except ValueError:
                continue
    return out
