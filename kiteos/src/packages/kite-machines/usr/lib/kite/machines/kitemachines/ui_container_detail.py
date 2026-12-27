"""One container, in the Containers page (the side bar stays): Logs |
Inspect | Mounts | Terminal | Files | Stats, in Docker Desktop's order.
LogsView also shows several containers' logs as one (ui_project).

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
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

from . import containers, details, live, ui_dialog, util  # noqa: E402
from .ui_containers import PAGE_WIDTH, menu_at, port_link, state_dot, toolbar, words  # noqa: E402

try:
    gi.require_version("Vte", "2.91")
    from gi.repository import Vte  # noqa: E402
except (ValueError, ImportError):
    Vte = None

TABS = (("logs", "Logs"), ("inspect", "Inspect"), ("mounts", "Mounts"), ("terminal", "Terminal"),
        ("files", "Files"), ("stats", "Stats"))
LOG_TAIL = 2000          # lines asked for when the log opens
LOG_CAP = 5000           # lines kept in the view (memory stays bounded) ...
LOG_CHARS = 2000000      # ... and characters: a program may write for ever without a line end
SEARCH_CAP = 2000        # matches highlighted at most
SEARCH_S = 1.0           # the window stands still for a pattern no longer than that
# Lines coloured by what they say, whichever stream they came on (nginx and
# many others write ordinary notices to stderr, so stderr itself is no sign)
ERROR_LINE = re.compile(r"^.*\b(error|err|fatal|panic|exception|traceback|critical|crit|emerg|alert)\b.*$",
                        re.IGNORECASE | re.MULTILINE)
WEB = re.compile(r"https?://[^\s\"'<>\x00-\x1f]*[^\s\"'<>\x00-\x1f.,;:)\]}]")
NAME = re.compile(r"^\S+ *\|", re.MULTILINE)
PLAIN = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\r(?=\n)|\x00")     # colours and cursor movements
WARN_LINE = re.compile(r"^.*\b(warn|warning)\b.*$", re.IGNORECASE | re.MULTILINE)


def theme_colour(widget, name, fallback):
    ok, colour = widget.get_style_context().lookup_color(name)
    if ok:
        return colour
    rgba = Gdk.RGBA()
    rgba.parse(fallback)
    return rgba


def text_view(name):
    view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
    view.get_accessible().set_name(name)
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

    def __init__(self, view, entry, count_label, pattern=None):
        """PATTERN: the toggle that takes the words for a regular expression."""
        self.pattern = pattern
        self.wrong = ""
        self.view = view
        self.buf = view.get_buffer()
        self.entry = entry
        self.count = count_label
        self.match = self.buf.create_tag("match", background_rgba=self._tint(0.30))
        self.current = self.buf.create_tag("current", background_rgba=self._tint(0.65))
        self.cursor = None
        self.shown = None                       # the mark the view was last sent to
        self.again = 0
        entry.connect("search-changed", lambda *_: self.highlight_all())
        entry.connect("activate", lambda *_: self.next(1))
        entry.connect("next-match", lambda *_: self.next(1))
        entry.connect("previous-match", lambda *_: self.next(-1))
        if pattern is not None:
            pattern.connect("toggled", lambda *_: self.highlight_all())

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
        if self.by_pattern():
            return self.highlight_pattern(start, end)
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

    # ---- by a regular expression, line by line (util.Pattern) ----
    def by_pattern(self):
        return self.pattern is not None and self.pattern.get_active()

    def highlight_pattern(self, start, end):
        self.wrong = ""
        try:
            want = util.Pattern(self.text())
            found, line, until = 0, start.copy(), time.monotonic() + SEARCH_S
            line.set_line_offset(0)
            while found < SEARCH_CAP:
                if time.monotonic() > until:        # each line gives up by itself, but there are many
                    raise ValueError("This pattern takes too long")
                stop = line.copy()
                if not stop.ends_line():
                    stop.forward_to_line_end()
                for first, last in want.found(line.get_slice(stop)):
                    a, b = line.copy(), line.copy()
                    a.forward_chars(first)
                    b.forward_chars(last)
                    self.buf.apply_tag(self.match, a, b)
                    found += 1
                if not line.forward_line() or line.compare(end) >= 0:
                    break
            return found
        except ValueError as e:
            self.wrong = str(e)
            return 0

    def next_pattern(self, direction, start):
        """The next marked piece from START: (its start, its end) or None."""
        at = start.copy()
        if direction > 0:
            if not at.starts_tag(self.match) and not at.forward_to_tag_toggle(self.match):
                return None
            if not at.starts_tag(self.match) and not at.forward_to_tag_toggle(self.match):
                return None
            stop = at.copy()
            stop.forward_to_tag_toggle(self.match)
            return (at, stop) if at.starts_tag(self.match) else None
        if not at.ends_tag(self.match) and not at.backward_to_tag_toggle(self.match):
            return None
        if not at.ends_tag(self.match) and not at.backward_to_tag_toggle(self.match):
            return None
        first = at.copy()
        first.backward_to_tag_toggle(self.match)
        return (first, at) if at.ends_tag(self.match) else None

    def search(self, direction, start, text, flags):
        if self.by_pattern():
            return self.next_pattern(direction, start)
        return start.forward_search(text, flags, None) if direction > 0 else start.backward_search(text, flags, None)

    def show_count(self, found):
        if not self.text():
            self.count.set_text("")
        elif self.by_pattern() and self.wrong:
            self.count.set_text(self.wrong)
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
        hit = self.search(direction, start, text, flags)
        if hit is None:                         # round to the other end
            start = buf.get_start_iter() if direction > 0 else buf.get_end_iter()
            hit = self.search(direction, start, text, flags)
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
        if self.shown is None:
            self.shown = buf.create_mark(None, a, True)
        else:
            buf.move_mark(self.shown, a)
        # (to a mark: GTK goes there once it has measured the lines before it; to
        # an iter it went to where the line would be if none was wrapped)
        self.view.scroll_to_mark(self.shown, 0.1, True, 0.0, 0.4)
        if not self.again:                      # and once more when the lines around it are measured too
            self.again = GLib.idle_add(self.settle, priority=GLib.PRIORITY_LOW)

    def settle(self):
        self.again = 0
        if self.shown is not None and self.text():
            self.view.scroll_to_mark(self.shown, 0.1, True, 0.0, 0.4)
        return False


def search_bar(placeholder):
    entry = kiteui.search_entry(placeholder)
    entry.set_size_request(200, -1)
    count = kiteui.label("", "kite-muted")
    return entry, count


# ------------------------------------------------------------------- logs --
class Merger:
    """The logs of several containers as one: each line behind its container's name, and what was
    there already in the order of its time (the engine sends one container after the other)."""

    def __init__(self, names, timestamps):
        self.width = max([len(n) for n in names] + [1])
        self.timestamps = timestamps
        self.half = {}                          # name -> a line whose end has not come yet

    def lines(self, name, text):
        text = self.half.pop(name, "") + text
        *whole, rest = text.split("\n")
        if rest:
            self.half[name] = rest
        out = []
        for line in whole:
            when, _space, said = line.partition(" ")
            if not re.match(r"\d{4}-\d\d-\d\dT", when):
                when, said = "", line
            out.append((when, "%s | %s%s\n" % (name.ljust(self.width), when + " " if self.timestamps and when else "", said)))
        return out


class LogsView(Gtk.Box):
    """DETAIL: .ctx, .client, .running(), .on_screen, .tab and .log_sources(), [(container id, name, tty)]:
    one container's log as it is, or several merged."""

    def __init__(self, detail):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.detail = detail
        self.streams = []
        self.open = 0                  # how many of them have not ended
        self.lock = threading.Lock()
        self.pending = []
        self.flush_source = 0
        self.stick = True
        self.auto = False              # we are scrolling, not the person
        self.settle_source = 0
        self.generation = 0
        entry, count = search_bar("Search the log")
        self.entry = entry
        self.pattern = Gtk.ToggleButton(label=".*")
        self.pattern.set_tooltip_text("Search by a regular expression, such as error|warn")
        self.pattern.get_accessible().set_name("Regular expression")
        kiteui.add_class(self.pattern, "kite-pill", "kite-machines-toggle")
        self.timestamps = Gtk.ToggleButton(label="Timestamps")
        kiteui.add_class(self.timestamps, "kite-pill", "kite-machines-toggle")
        self.timestamps.connect("toggled", lambda *_: self.restart())
        self.wrap = Gtk.ToggleButton(label="Wrap lines")
        kiteui.add_class(self.wrap, "kite-pill", "kite-machines-toggle")
        self.wrap.set_active(True)
        self.wrap.connect("toggled", self.on_wrap)
        copy = kiteui.round_button("edit-copy-symbolic", "Copy the log (or what is selected)")
        copy.connect("clicked", self.on_copy)
        save = kiteui.round_button("document-save-symbolic", "Save the whole log…")
        save.connect("clicked", self.on_save)
        clear = kiteui.round_button("kite-machines-clean-symbolic", "Clear the view (the log is kept)")
        clear.connect("clicked", lambda *_: self.view.get_buffer().set_text(""))
        self.state = kiteui.label("", "kite-muted")
        bar = Gtk.Box(spacing=8)
        bar.pack_start(entry, False, False, 0)
        bar.pack_start(self.pattern, False, False, 0)
        bar.pack_start(count, False, False, 0)
        buttons = Gtk.Box(spacing=6)
        for button in (copy, save, clear):
            buttons.pack_start(button, False, False, 0)
        self.bar = toolbar(bar, self.state, self.timestamps, self.wrap, buttons)
        self.pack_start(self.bar, False, False, 0)
        self.view = text_view("Log")
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        buf = self.view.get_buffer()
        # created in this order so a line with both words is red (later tags win)
        self.name_tag = buf.create_tag("name", foreground_rgba=theme_colour(self.view, "kite_accent", "#0067c0"))
        self.warn_tag = buf.create_tag("warning", foreground_rgba=theme_colour(self.view, "kite_warning_text",
                                                                                "#9d5d00"))
        self.err_tag = buf.create_tag("error", foreground_rgba=theme_colour(self.view, "kite_danger_text", "#c42b1c"))
        self.link_tag = buf.create_tag("link", underline=Pango.Underline.SINGLE)
        self.finder = Finder(self.view, entry, count, self.pattern)
        self.view.connect("button-release-event", self.on_click)
        self.connect("key-press-event", self.on_key)
        overlay = Gtk.Overlay()
        self.scroller = framed(self.view)
        self.scroller.get_vadjustment().connect("value-changed", self.on_scrolled)
        overlay.add(self.scroller)
        self.follow = kiteui.pill_button("Go on following", icon="go-down-symbolic")     # after scrolling up
        kiteui.add_class(self.follow, "kite-machines-follow")
        self.follow.set_halign(Gtk.Align.CENTER)
        self.follow.set_valign(Gtk.Align.END)
        self.follow.set_margin_bottom(12)
        self.follow.connect("clicked", self.on_follow)
        self.follow.show_all()
        self.follow.hide()
        self.follow.set_no_show_all(True)
        overlay.add_overlay(self.follow)
        self.end_mark = buf.create_mark("end", buf.get_end_iter(), False)
        self.pack_start(overlay, True, True, 0)

    def on_wrap(self, button):
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR if button.get_active() else Gtk.WrapMode.NONE)

    def on_key(self, _box, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK and Gdk.keyval_to_lower(event.keyval) == Gdk.KEY_f:
            self.entry.grab_focus()
            return True
        return False

    def on_scrolled(self, adj):
        if not self.auto:
            self.stick = adj.get_value() >= adj.get_upper() - adj.get_page_size() - 24
            self.follow.set_visible(not self.stick and bool(self.open) and self.detail.running())

    def on_follow(self, _button):
        self.stick = True
        self.follow.hide()
        self.settle()

    def on_click(self, view, event):
        """A web address in the log opens in the browser."""
        if event.button != 1 or view.get_buffer().get_has_selection():
            return False
        x, y = view.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, int(event.x), int(event.y))
        inside, at = view.get_iter_at_location(x, y)
        if not inside or not at.has_tag(self.link_tag):
            return False
        start, end = at.copy(), at.copy()
        if not start.starts_tag(self.link_tag):
            start.backward_to_tag_toggle(self.link_tag)
        end.forward_to_tag_toggle(self.link_tag)
        self.detail.ctx.open_uri(start.get_text(end))
        return False

    def settle(self):
        """At the end once GTK has measured the new lines (a low-priority
        one-shot idle after an insert: scroll_to_mark alone stops short)."""
        self.settle_source = 0
        if self.stick:
            adj = self.scroller.get_vadjustment()
            self.auto = True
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

    def on_save(self, _button):
        """All of it, not only the last lines that are shown."""
        path = ui_dialog.save_as(self.detail.ctx, "Save the log", "%s.log" % self.detail.name())
        if not path:
            return
        client, sources, stamps = self.detail.client, self.detail.log_sources(), self.timestamps.get_active()

        def work(_say, box):
            part = path + ".part"               # what was there stays until the new one is whole
            try:
                write(part, box)
                box.check()
                os.replace(part, path)
            finally:
                if os.path.exists(part):
                    os.unlink(part)

        def write(part, box):
            with open(part, "w", encoding="utf-8") as f:
                for ident, name, tty in sources:
                    if len(sources) > 1:
                        f.write("==> %s\n" % name)
                    demux = containers.LogDemux(tty)

                    def take(response, demux=demux):
                        while True:
                            data = response.read1(1 << 16)
                            if not data:
                                return
                            f.writelines(text for _which, text in demux.feed(data))
                    client.log_whole(ident, take, stamps, box)
        ui_dialog.job(self.detail.ctx, "Saving the log", work,
                      lambda _r: self.detail.ctx.toast("Saved %s" % os.path.basename(path)))

    def start(self):
        if self.streams or not self.detail.log_sources():
            return
        self.generation += 1
        generation = self.generation
        self.view.get_buffer().set_text("")
        self.stick = True
        self.follow.hide()
        self.state.set_text("Following" if self.detail.running() else "")
        sources = self.detail.log_sources()
        stamps = self.timestamps.get_active()
        merger = Merger([name for _i, name, _t in sources], stamps) if len(sources) > 1 else None

        def reader(name, demux):
            def on_data(chunk):
                parts = [text for _stream, text in demux.feed(chunk)]
                if not parts:
                    return
                with self.lock:
                    if generation != self.generation:
                        return
                    if merger is not None:
                        parts = merger.lines(name, "".join(parts))
                    self.pending.extend(parts)
                    if not self.flush_source:
                        # several logs: a little longer, so that what was there already comes in one piece
                        self.flush_source = GLib.timeout_add(300 if merger is not None else 100, self.flush)
            return on_data

        def on_end(error):
            GLib.idle_add(self.ended, generation, error)
        try:
            for ident, name, tty in sources:
                self.streams.append(self.detail.client.logs(
                    ident, reader(name, containers.LogDemux(tty)), on_end, follow=True,
                    tail=LOG_TAIL if merger is None else max(100, LOG_TAIL // len(sources)), timestamps=stamps or merger is not None))
            self.open = len(self.streams)
        except Exception as e:            # noqa: BLE001
            self.state.set_text(words(e))

    def ended(self, generation, error):
        if generation != self.generation:
            return False
        self.open -= 1
        if error is not None:
            self.state.set_text(words(error))
        elif self.open <= 0:
            self.streams = []
            self.follow.hide()
            self.state.set_text("" if self.detail.running() else "Stopped: the log is complete")
        return False

    def stop(self):
        streams, self.streams, self.open = self.streams, [], 0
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
        for stream in streams:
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
        if self.stick:                          # (somebody who reads further up keeps the place)
            self.detail.ctx.sampled()
        buf = self.view.get_buffer()
        start_offset = buf.get_end_iter().get_offset()
        merged = isinstance(parts[0], tuple)
        if merged:                              # by their time; lines without one stay where they are
            parts = [text for _when, text in sorted(parts, key=lambda p: p[0])]
        text = "".join(parts)
        if len(text) > LOG_CHARS:               # more in a tenth of a second than is kept: its end
            text = text[-LOG_CHARS:]
        text = PLAIN.sub("", text)
        if text.count("\n") > LOG_CAP:
            text = "\n".join(text.split("\n")[-LOG_CAP:])
        buf.insert(buf.get_end_iter(), text)
        for pattern, tag_ in ((WARN_LINE, self.warn_tag), (ERROR_LINE, self.err_tag), (WEB, self.link_tag)) + (
                ((NAME, self.name_tag),) if merged else ()):
            for match in pattern.finditer(text):
                buf.apply_tag(tag_, buf.get_iter_at_offset(start_offset + match.start()),
                              buf.get_iter_at_offset(start_offset + match.end()))
        lines, chars = buf.get_line_count(), buf.get_char_count()
        if lines > LOG_CAP or chars > LOG_CHARS:
            cut = buf.get_iter_at_line(max(0, lines - LOG_CAP))
            if chars - cut.get_offset() > LOG_CHARS:
                cut = buf.get_iter_at_offset(chars - LOG_CHARS * 3 // 4)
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
        self.term, self.mark = None, ""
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
        self.mark = "%d-%d" % (os.getpid(), GLib.get_monotonic_time())
        argv = client.exec_argv(self.detail.ident, mark=self.mark)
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
            if self.child_running and self.detail.running():
                self.detail.client.end_terminal(self.detail.ident, self.mark)
            self.child_running = False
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
        kiteui.let_go(scroller).add(flow)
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
            self.stream = self.detail.client.stats(self.detail.ident, on_stats, on_end, live.interval())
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
        n = containers.one_numbers(sample, self.previous)
        if n is None:
            return False
        self.detail.ctx.sampled()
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
        if first and "Stats" not in sample and not (sample.get("precpu_stats") or {}).get("system_cpu_usage"):
            return False                        # nothing to compare the first sample with
        cpus = n["cpus"] or self.detail.page.totals.host.get("cpus") or 1
        self.cpu.add(n["cpu"])
        self.mem.add(n["mem"])
        for history, key in ((self.rx, "net_rx_rate"), (self.tx, "net_tx_rate"),
                             (self.rd, "blk_read_rate"), (self.wr, "blk_write_rate")):
            history.add(n[key])
        self.tiles["cpu"].graph.fixed_max = max(100.0, self.cpu.peak())
        self.tiles["cpu"].set(live.percent(n["cpu"]), "%s · 100 %% is one processor · %s" % (
            util.plural(cpus, "processor"), util.plural(n["pids"], "process", "processes")))
        if n["mem_limit"]:
            mem_sub = "of %s (%.0f %%)" % (util.memory(n["mem_limit"]), n["mem_percent"])
        else:
            mem_sub = "No limit"
        self.tiles["mem"].set(util.memory(n["mem"]), mem_sub)
        self.tiles["net"].set("%s  ·  %s" % (rate(n["net_rx_rate"]), rate(n["net_tx_rate"])),
                              "%s received, %s sent in all" % (util.size(n["net_rx"]) or "0 B",
                                                               util.size(n["net_tx"]) or "0 B"))
        self.tiles["disk"].set("%s  ·  %s" % (rate(n["blk_read_rate"]), rate(n["blk_write_rate"])),
                               "%s read, %s written in all" % (util.size(n["blk_read"]) or "0 B",
                                                              util.size(n["blk_write"]) or "0 B"))
        return False


# ---------------------------------------------------------------- inspect --
class GroupsView(Gtk.Box):
    """[(title, [(name, value)])] as cards, every value to select and copy, with a search over all."""

    def __init__(self, ctx, raw_name):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.ctx = ctx
        self.groups, self.shown_text = [], None
        entry = kiteui.search_entry("Search")
        entry.set_size_request(200, -1)
        entry.connect("search-changed", lambda *_: self.show_groups())
        self.entry = entry
        self.raw = Gtk.ToggleButton(label="JSON")
        self.raw.set_tooltip_text("Everything the engine says, as it says it")
        kiteui.add_class(self.raw, "kite-pill", "kite-machines-toggle")
        self.raw.connect("toggled", self.on_raw)
        self.count = kiteui.label("", "kite-muted")
        copy = kiteui.round_button("edit-copy-symbolic", "Copy the JSON")
        copy.connect("clicked", self.on_copy)
        self.pack_start(toolbar(entry, self.count, self.raw, copy), False, False, 0)
        self.stack = Gtk.Stack(hhomogeneous=False)
        self.holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.holder.set_margin_bottom(12)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(scroller).add(self.holder)
        self.stack.add_named(scroller, "groups")
        self.view = text_view(raw_name)
        self.finder = Finder(self.view, entry, self.count)
        self.stack.add_named(framed(self.view), "raw")
        self.pack_start(self.stack, True, True, 0)

    def on_raw(self, button):
        self.stack.set_visible_child_name("raw" if button.get_active() else "groups")
        self.show_groups()

    def set_info(self, info, groups):
        text = json.dumps(info, indent=2, sort_keys=False, ensure_ascii=False)
        if text == self.shown_text:
            return
        self.shown_text, self.groups = text, groups
        self.view.get_buffer().set_text(text)
        if self.finder.text():
            self.finder.highlight_all()
        self.show_groups()

    def show_groups(self):
        if self.raw.get_active():
            return
        place = kiteui.focus_place(self.holder)
        for child in self.holder.get_children():
            child.destroy()
        wanted, found = self.entry.get_text().strip().lower(), 0
        for title, rows in self.groups:
            rows = [(k, v) for k, v in rows if wanted in (title + " " + k + " " + v).lower()]
            if not rows:
                continue
            found += len(rows)
            self.holder.pack_start(kiteui.section_label(title), False, False, 0)
            card = kiteui.Card()
            for name, value in rows:
                card.add_row(self.line(name, value))
            self.holder.pack_start(card, False, False, 0)
        self.count.set_text(("No matches" if not found else util.plural(found, "match", "matches")) if wanted else "")
        self.holder.show_all()
        kiteui.focus_at(self.holder, place)

    def line(self, name, value):
        row = Gtk.ListBoxRow(activatable=False, selectable=False, can_focus=False)
        words = kiteui.label(name, "kite-muted", wrap=True)
        words.set_valign(Gtk.Align.START)
        words.set_margin_top(3)
        said = kiteui.label(value, wrap=True, selectable=True)
        said.set_max_width_chars(90)
        said.set_valign(Gtk.Align.START)
        said.set_margin_top(3)
        said.set_can_focus(False)               # selected with the mouse; Tab has "Copy"
        copy = kiteui.round_button("edit-copy-symbolic", "Copy", compact=True)
        copy.connect("clicked", lambda _b: (Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(value, -1),
                                            self.ctx.toast("Copied %s" % name)))
        copy.set_valign(Gtk.Align.START)
        line = Gtk.Box(spacing=12)
        line.pack_start(said, True, True, 0)
        line.pack_end(copy, False, False, 0)
        box = Gtk.Box()
        kiteui.add_class(box, "kite-row", "kite-machines-fact")
        box.pack_start(NameValue(words, line), True, True, 0)
        row.add(box)
        return row

    def on_copy(self, _button):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.shown_text or "", -1)
        self.ctx.toast("Copied")


class NameValue(Gtk.Container):
    """A name in a column of its own with its value beside it; under each other in a narrow window."""
    __gtype_name__ = "KiteMachinesNameValue"
    GAP = 12
    name = value = None

    def __init__(self, name, value):
        super().__init__()
        self.set_has_window(False)
        self.name, self.value = name, value
        for child in (name, value):
            child.set_parent(self)

    def do_forall(self, _internals, callback, *data):
        for child in (self.name, self.value):
            if child is not None:
                callback(child, *data)

    def do_remove(self, child):
        if child is self.name:
            self.name = None
        elif child is self.value:
            self.value = None
        else:
            return
        child.unparent()

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        low = max(c.get_preferred_width()[0] for c in (self.name, self.value))
        return low, max(low, 600)

    @staticmethod
    def column(width):
        return 0 if width < 420 else min(210, width // 3)

    def heights(self, width):
        first = self.column(width)
        if first:
            return (self.name.get_preferred_height_for_width(first)[1],
                    self.value.get_preferred_height_for_width(width - first - self.GAP)[1])
        return self.name.get_preferred_height_for_width(width)[1], self.value.get_preferred_height_for_width(width)[1]

    def do_get_preferred_height_for_width(self, width):
        a, b = self.heights(width)
        tall = max(a, b) if self.column(width) else a + b
        return tall, tall

    def do_get_preferred_height(self):
        return self.do_get_preferred_height_for_width(600)

    def do_size_allocate(self, a):
        self.set_allocation(a)
        first = self.column(a.width)
        name_h, value_h = self.heights(a.width)
        for child, x, y, w, h in ((self.name, 0, 0, first or a.width, name_h),
                                  (self.value, first + self.GAP if first else 0, 0 if first else name_h,
                                   a.width - first - self.GAP if first else a.width, value_h)):
            r = Gdk.Rectangle()
            r.x, r.y, r.width, r.height = a.x + x, a.y + y, max(1, w), max(1, h)
            child.size_allocate(r)


class InspectView(GroupsView):
    def __init__(self, detail):
        super().__init__(detail.ctx, "Everything the engine knows of the container")
        self.detail = detail


# ----------------------------------------------------------------- mounts --
class MountsView(Gtk.Box):
    def __init__(self, detail):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.detail = detail
        self.holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(scroller).add(self.holder)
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
            if m["type"] == "volume" and m["name"]:
                control = kiteui.pill_button("Show the volume")
                control.connect("clicked", lambda _b, n=m["name"]: self.detail.ctx.show_page("volumes", volume=n))
            elif m["path"] and os.path.isdir(m["path"]) and os.access(m["path"], os.R_OK | os.X_OK):
                control = kiteui.pill_button("Open in Files", icon="folder-open-symbolic")
                control.connect("clicked", lambda _b, p=m["path"]: self.detail.ctx.open_uri(
                    GLib.filename_to_uri(p, None)))
            card.add_row(kiteui.Row(m["destination"], sub, icon=icon, control=control))
        self.holder.pack_start(card, False, False, 0)
        self.holder.show_all()


# ------------------------------------------------------------------ files --
class FilesTab(Gtk.Box):
    """The files in the container (ui_files), read when the tab is first seen."""

    def __init__(self, detail):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.detail = detail
        self.browser = None
        self.was_running = None

    def start(self):
        from . import files, ui_files
        running = self.detail.running()
        if self.browser is None:
            self.browser = ui_files.FileBrowser(self.detail.ctx, files.ContainerFiles(self.detail.client, self.detail.ident, running),
                                                self.detail.name())
            self.pack_start(self.browser, True, True, 0)
            self.browser.show_all()
            self.browser.go("/")
        elif running != self.was_running:
            self.browser.files.running = running
            self.browser.files.forget()
            self.browser.reload()
        self.was_running = running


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
        self.ports = kiteui.Wrap(spacing=10, line_spacing=2)
        titles.pack_start(self.ports, False, False, 0)
        self.ports_shown = None
        self.actions = Gtk.Box(spacing=6)
        self.actions.set_halign(Gtk.Align.END)
        self.start_stop = kiteui.pill_button("Stop", icon="media-playback-stop-symbolic")
        self.start_stop.connect("clicked", lambda b: self.action("stop" if self.running() or self.paused()
                                                                  else "start", b))
        restart = kiteui.round_button("view-refresh-symbolic", "Restart")
        restart.connect("clicked", lambda b: self.action("restart", b))
        self.restart_button = restart
        delete = kiteui.round_button("user-trash-symbolic", "Delete")
        delete.connect("clicked", lambda _b: self.page.delete_containers([self.row()]))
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
                      "inspect": InspectView(self), "mounts": MountsView(self),
                      "files": FilesTab(self)}
        for key, _label in TABS:
            self.stack.add_named(self.views[key], key)
            self.views[key].show()              # a stack shows no hidden child: "Open in terminal" came out at Logs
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
        info = self.info or {}
        return {"id": self.ident, "name": self.name(), "running": self.running(), "paused": self.paused(),
                "image_id": info.get("Image") or "", "image_full": (info.get("Config") or {}).get("Image") or "",
                "ports": containers.port_links(_inspect_ports(info))}

    def log_sources(self):
        """What LogsView reads: [(container id, name, whether it has a terminal)]."""
        if self.info is None:
            return []
        return [(self.ident, self.name(), bool((self.info.get("Config") or {}).get("Tty")))]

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
        ports = [p for p in self.row()["ports"] if p["url"]] if self.running() else []
        if ports != self.ports_shown:
            self.ports_shown = ports
            for child in self.ports.get_children():
                child.destroy()
            for p in ports[:8]:
                self.ports.add(port_link(self.ctx, p))
            self.ports.show_all()
            self.ports.set_visible(bool(ports))
        self.views["inspect"].set_info(info, details.inspect_groups(info, self.page.totals.host.get("cpus") or 0))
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
        elif self.tab == "files":
            self.views["files"].start()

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
        elif tab == "files":
            self.views["files"].start()

    # ---- actions ----
    def action(self, action, widget=None):
        if self.page is not None:
            self.page.container_action(action, self.row(), widget)   # its event reloads us

    def on_more(self, button):
        if self.page is not None and self.info is not None:
            menu_at(button, self.page.menu_items(self.row(), here=True))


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
