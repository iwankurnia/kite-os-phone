"""Notes on a phone (docs/design/screens/Notes): the notebooks, a notebook's
pages over the whole screen, and the tools at the foot, in reach of a thumb.

Notebooks, their files, sync, encryption and the writing surface are
kite-notes' own (kitenotes); here are the screens and who does what:

- A finger scrolls, two fingers zoom, a pen writes at once.
- A tool that was tapped is in the hand: then a finger writes too, until Done
  (or Back). With "Pen only" the finger goes on scrolling even then.

Nothing is lost: a page is on the disk a second after the last stroke, every three while one writes on, and typed
words a second after the first one that is not there, as on a laptop; besides at once
when another app comes in front (this one is paused a moment later), and a stroke
that is being written then stays.
"""
import json
import math
import os

import gi

gi.require_version("Gtk", "3.0")
import cairo  # noqa: E402
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from kitemobile import curves, glass, metrics  # noqa: E402
from kitenotes import dialogs, export, model, prefs as prefs_mod, render, search  # noqa: E402

from . import paper, plural, share, space  # noqa: E402
from .form import Form, Nothing  # noqa: E402
from .kept import unsaved  # noqa: E402
from .longlist import TILES, Look, LongList  # noqa: E402
from .pictures import Pictures  # noqa: E402

TOOLS = (("pen", "Pen", "kite-notes-pen-symbolic"), ("highlighter", "Highlighter", "kite-notes-highlighter-symbolic"),
         ("eraser", "Eraser", "kite-notes-eraser-symbolic"), ("lasso", "Lasso", "kite-notes-lasso-symbolic"),
         ("shape", "Shapes", "kite-notes-shapes-symbolic"), ("text", "Text", "kite-notes-text-symbolic"))
SIZES = ((110, "S"), (140, "M"), (200, "L"), (280, "XL"))
FINGER_WIDTH = 45               # hundredths of a millimetre on the paper
HOLD_MS = 500                   # GTK's own long press
TYPING_PX = 16                  # typed words are at least this large while they are typed
SHEET = 1.42                    # a page's height to its width (A4, A5): the pictures' shape


def surface_of(nb, pid, page, wide, scale, strip=None):
    """A page as a picture WIDE across (any thread). STRIP: the colour of the
    notebook's back, down its left."""
    high = int(wide * SHEET)
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, wide * scale, high * scale)
    surface.set_device_scale(scale, scale)
    cr = cairo.Context(surface)
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    w_mm, _h = nb.size_mm(pid)
    try:
        render.draw_page_items(cr, nb, pid, page, wide / w_mm)
    except Exception:                       # noqa: BLE001 - a damaged page stops nothing
        pass
    if strip:
        cr.set_source_rgb(*render.hex_rgb(strip))
        cr.rectangle(0, 0, 6, high)
        cr.fill()
    surface.flush()
    return surface


def locked_cover(colour, wide, scale):
    """Nothing of a locked notebook is shown: its colour and a lock."""
    high = int(wide * SHEET)
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, wide * scale, high * scale)
    surface.set_device_scale(scale, scale)
    cr = cairo.Context(surface)
    cr.set_source_rgb(*render.hex_rgb(colour))
    cr.paint()
    info = Gtk.IconTheme.get_default().lookup_icon_for_scale("kite-notes-lock-symbolic", 40, scale,
                                                             Gtk.IconLookupFlags.FORCE_SIZE)
    if info is not None:
        pixbuf, _was = info.load_symbolic(Gdk.RGBA(1, 1, 1, 0.95), None, None, None)
        cr.set_source_surface(Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None), (wide - 40) / 2, (high - 40) / 2)
        cr.paint()
    surface.flush()
    return surface


dialogs.PLACE = "this phone"


class Drawn(Pictures):
    """Pictures that are drawn and not loaded."""

    def _finish(self, thing):
        return thing


class Canvas(paper.Canvas):
    """The laptop's writing surface, for fingers."""
    top_room = space.CARD_GAP
    foot_room = 2 * metrics.WITH_PICTURE + metrics.WIDE     # the last lines come out above the tools
    cache_pixels = 9_000_000                                # 36 MB a page at most (paper.PIXELS for all)
    grab = 28

    def __init__(self, win, *args, **how):
        self.win = win
        self.writing = False            # a tool is in the hand
        self.speed = self.across = None
        self.hold = 0
        super().__init__(*args, **how)
        for bar in (self.vbar, self.hbar):      # as the kit's pages: no bars to pull
            bar.set_no_show_all(True)
            bar.set_opacity(0)
            self.set_overlay_pass_through(bar, True)

    @staticmethod
    def side_room(width):
        return space.CARD_GAP

    def _sync_adjustments(self):
        """No bars: nothing to keep up to date with each step."""

    def _allocated(self):
        """Turned: a page that filled the width fills the new one."""
        width = self.area.get_allocated_width()
        before, self.laid = getattr(self, "laid", 0), width
        if self.nb and before > 50 and width > 50 and width != before and \
                abs(self.zoom - self._fit_zoom(before)) < 0.01:
            self.zoom = self._fit_zoom(width)
        super()._allocated()
        if self.editing:
            GLib.idle_add(self.show_editor)

    def _finger_writes(self):
        return self.writing and super()._finger_writes()

    # -- a finger that scrolls: it glides on, and a long press is a menu
    def _touch(self, area, event):
        if event.type == Gdk.EventType.TOUCH_BEGIN:
            self.halt()
        answer = super()._touch(area, event)
        if event.type == Gdk.EventType.TOUCH_BEGIN and self.active and self.active["kind"] == "finger":
            self.finger_down(self.active)
            GLib.idle_add(self.warm)
        return answer

    def _end_gesture(self):
        super()._end_gesture()
        self._still_soon()

    def _begin(self, who, vx, vy, pressure, erase=False):
        self.win.writes()
        super()._begin(who, vx, vy, pressure, erase=erase)

    def _start_gesture(self):
        self._no_hold()
        super()._start_gesture()

    def _no_hold(self):
        if self.hold:
            GLib.source_remove(self.hold)
            self.hold = 0

    def _held(self, a):
        self.hold = 0
        if self.active is a and not a["moved"]:
            self.active = None
            km.haptic("long-press")
            pid, _spot = self.page_at(a["x0"], a["y0"], near=True)
            self.win.page_held(pid)
        return False

    def finger_down(self, a):
        self.speed, self.across = curves.Speed(), curves.Speed()
        self._no_hold()
        self.hold = GLib.timeout_add(HOLD_MS, self._held, a)

    def _move(self, who, vx, vy, pressure):
        a = self.active
        if a and a.get("who") == who and a["kind"] == "finger":
            now = GLib.get_monotonic_time() / 1e6
            self.speed.add(now, vy)
            self.across.add(now, vx)
            if not a["moved"] and math.hypot(vx - a["x0"], vy - a["y0"]) > metrics.SLOP:
                a["moved"] = True
                a["x"], a["y"] = vx, vy         # it begins where the finger is: no jump
                self._no_hold()
        super()._move(who, vx, vy, pressure)

    def _end(self, who, vx, vy):
        a = self.active
        self._no_hold()
        speed, across, self.speed, self.across = self.speed, self.across, None, None
        if a and a.get("who") == who and a["kind"] == "finger":
            if a["moved"]:
                self.active = None
                now = GLib.get_monotonic_time() / 1e6
                self._still_soon()
                self._glide(-across.value(now), -speed.value(now))
                return
            if not self.writing:                # a tap while reading does nothing
                self.active = None
                return
        super()._end(who, vx, vy)

    def _glide(self, vx, vy):
        if max(abs(vx), abs(vy)) < curves.FLING_MIN or metrics.reduced_motion():
            return
        one, two = curves.Fling(vx or 0.01), curves.Fling(vy or 0.01)
        x, y, longest, state = self.sx, self.sy, max(one.duration, two.duration), {}

        def tick(_w, clock):
            now = clock.get_frame_time() / 1e6
            t = now - state.setdefault("start", now)
            self.scroll_by(x + one.position(t) - self.sx, y + two.position(t) - self.sy)
            self.at_once()
            if t < longest:
                return True
            self.stop = None
            self._still_soon()
            return False
        handle = self.area.add_tick_callback(tick)
        self.stop = lambda: self.area.remove_tick_callback(handle)

    # -- leaving in the middle of something
    def reset_input(self, *args):
        """The window goes away, or lost its grab (a call, a gesture along the
        edge): the stroke so far is written, not dropped."""
        self._no_hold()
        a = self.active
        if a and a.get("kind") == "stroke" and self.nb and len(a["points"]) > 6:
            self.active = None
            self._disarm_snap(a)
            self._layer_done(a)
            self._commit_stroke(a)
        super().reset_input(*args)

    # -- typing
    def start_text(self, pid, item, new):
        """The page comes near enough to read what one types."""
        px = item.get("size", 120) / 10 * render.PT_MM * self.scale
        if px < TYPING_PX:
            x, y = self.to_view(pid, item["x"], item["y"])
            self.set_zoom(self.zoom * TYPING_PX / px, x, y)
            x, _y = self.to_view(pid, item["x"], item["y"])
            self.scroll_by(x - space.MARGIN, 0)
        if new:                                 # no wider than what one sees: it wraps in sight
            seen = (self.area.get_allocated_width() - 2 * space.MARGIN) * model.UNIT / self.scale
            item = dict(item, w=int(min(item["w"], seen)))
        super().start_text(pid, item, new)
        self.win.typing(True)
        GLib.idle_add(self.show_editor)

    def finish_text(self):
        was = self.editing is not None
        super().finish_text()
        if was:
            self.win.typing(False)

    def _editor_grew(self):
        super()._editor_grew()
        self.show_editor()

    def show_editor(self):
        """The line that is typed stays above the keyboard and the tools."""
        if not self.editing or not self.editor:
            return False
        _x, y = self.to_view(self.editing["page"], self.editing["item"]["x"], self.editing["item"]["y"])
        bottom = y + self.editor.get_size_request()[1]
        room = self.area.get_allocated_height() - self.win.covered() - space.CARD_GAP
        if bottom > room:
            self.scroll_by(0, bottom - room)
        elif y < space.CARD_GAP:
            self.scroll_by(0, y - space.CARD_GAP)
        return False


class Dot(Gtk.Button):
    """A colour to choose, 48 to touch, ringed when it is the one."""

    def __init__(self, colour, name, chosen, on_click):
        super().__init__()
        self.rgb, self.chosen = render.hex_rgb(colour), chosen
        area = Gtk.DrawingArea(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        area.set_size_request(metrics.APP, metrics.APP)
        area.connect("draw", self._draw)
        self.add(area)
        kiteui.add_class(self, "km-icon")
        km.set_name(self, name + (", chosen" if chosen else ""))
        self.connect("clicked", lambda *_: on_click())

    def _draw(self, area, cr):
        middle = area.get_allocated_width() / 2.0
        ctx = area.get_style_context()
        if self.chosen:
            found, c = ctx.lookup_color("kite_accent")
            cr.set_source_rgb(c.red, c.green, c.blue)
            cr.set_line_width(2)
            cr.arc(middle, middle, middle - 5, 0, 2 * math.pi)
            cr.stroke()
        cr.arc(middle, middle, middle - 9, 0, 2 * math.pi)
        cr.set_source_rgb(*self.rgb)
        cr.fill_preserve()
        ink = ctx.get_color(ctx.get_state())
        cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.28)
        cr.set_line_width(1)
        cr.stroke()
        return False


COLOUR_NAMES = {"#1b1b1f": "Black", "#1d3a8a": "Blue", "#c62828": "Red", "#2e7d32": "Green", "#ef6c00": "Orange",
                "#7b1fa2": "Purple", "#ffd600": "Yellow", "#7cf27c": "Light green", "#ff80ab": "Pink",
                "#80d8ff": "Light blue", "#ffab40": "Light orange"}


def line(*widgets, even=False):
    """WIDGETS side by side: EVEN, all of one width; else the last one but
    what is fixed takes the room."""
    box = Gtk.Box(homogeneous=even)
    for widget in widgets:
        box.pack_start(widget, even or widget.get_hexpand(), True, 0)
    return box


def on_glass(widget, radius=metrics.ROUND):
    glass.behind(widget, glass.Glass(radius))
    return widget


class LibraryPage(km.Page):
    def __init__(self, win):
        super().__init__("Notes", on_refresh=self.refresh, foot=km.BigButton("New notebook", win.new_notebook,
                                                                             icon="list-add-symbolic"),
                         actions=[km.IconButton("system-search-symbolic", "Search", win.open_search),
                                  km.IconButton("view-more-symbolic", "More", win._more_menu)])
        self.win = win
        scale = Gdk.Display.get_default().get_monitor(0).get_scale_factor()
        self.pics = Drawn(scale)
        self.longs = LongList(self.scroller, self.describe, win.open_notebook, win.held_notebook, kind=TILES, columns=2,
                              ratio=SHEET)
        self.add(self.longs)

    def refresh(self):
        if self.win.syncer:
            self.win.sync_now()
        self.win.fill_library()
        self.refreshed()

    def show_notebooks(self, notebooks):
        self.longs.set_sections([(None, notebooks)])
        if notebooks:
            self.set_state("ready")
        else:
            self.set_state("empty", "No notebooks yet", "Write with a finger or a pen, or import a PDF and write on its "
                           "pages.", "kite-notes-notebook-symbolic", ("Import a PDF", self.win.import_pdf))

    def describe(self, nb):
        first, pages = nb.page_ids[0] if nb.page_ids else None, len(nb.page_ids)
        picture, colour = None, nb.data.get("cover", model.COVERS[0])
        wide, scale = max(1, self.longs._cell_size(self.longs.width or 328)[1]), self.pics.scale
        if nb.locked:
            picture = self.pics.get((colour, wide), lambda: locked_cover(colour, wide, scale), lambda _k: self.longs.update(nb))
        elif first:
            def make():
                own = model.Notebook(nb.path, nb.data)      # its pages are read here, not kept
                own.codec = nb.codec
                return surface_of(own, first, own.page(first), wide, scale, colour)
            picture = self.pics.get((nb.id, nb.data.get("modified"), colour, wide), make, lambda _k: self.longs.update(nb),
                                    lambda _k: nb in self.longs.near)
        kind = "PDF, " if nb.data.get("pdf") else ""
        return Look(nb.title, kind + plural(pages, "page"), picture, full=True,
                    name="%s, %s%s" % (nb.title, "locked, " if nb.locked else "", plural(pages, "page")))


class SearchPage(km.Page):
    def __init__(self, win):
        self.win = win
        self.field = km.SearchField("Titles and typed words", self.look)
        super().__init__("Search", top=self.field)
        self.on_shown = self.field.grab_focus
        self.look("")

    def look(self, text):
        query = text.strip()
        if not query:
            self.clear()
            self.set_state("ready")
            self.add(km.Label("Finds notebooks by name, and pages by the words typed on them. Handwriting is not read.",
                              "km-second", lines=4, use="second"))
            return
        folder, keys = self.win.folder, dict(self.win.keys)

        def done(hits):
            if self.field.get_text().strip() != query:
                return
            self.clear()
            if not hits:
                self.set_state("empty", "Nothing found", "No title and no typed words match “%s”." % query,
                               "system-search-symbolic")
                return
            self.set_state("ready")
            card = km.Card()
            for hit in hits:
                facts = [p for p in ("Page %d" % hit["page_number"] if hit.get("page_number") else "", hit.get("snippet")) if p]
                card.add_row(km.Row(hit.get("title") or "Untitled", " · ".join(facts), icon="kite-notes-notebook-symbolic",
                                    on_activate=lambda h=hit: self.win._open_hit(h)))
            self.add(card)
        kiteui.run_async(lambda: search.search(folder, query, keys=keys), done)


class Sheet:
    """A page of the open notebook, as the list of pages has it."""

    def __init__(self, pid, number):
        self.pid, self.number = pid, number


class PagesPage(km.Page):
    def __init__(self, win):
        super().__init__("Pages", foot=km.BigButton("Add a page", win.add_page_here, icon="list-add-symbolic"))
        self.win = win
        self.pics = Drawn(Gdk.Display.get_default().get_monitor(0).get_scale_factor())
        self.longs = LongList(self.scroller, self.describe, self.go, lambda s: win.page_held(s.pid), kind=TILES, columns=3,
                              ratio=SHEET, second=False)
        self.add(self.longs)
        self.fill_pages()
        self.on_shown = lambda: [self.longs.reveal(s) for s in self.longs.items() if s.pid == win.canvas.current]

    def fill_pages(self):
        nb = self.win.nb
        if nb is not None:
            self.longs.set_sections([(None, [Sheet(pid, n) for n, pid in enumerate(nb.page_ids, 1)])])

    def describe(self, sheet):
        nb, pid, scale = self.win.nb, sheet.pid, self.pics.scale
        if nb is None or pid not in nb.page_ids:
            return Look(str(sheet.number))
        wide = max(1, self.longs._cell_size(self.longs.width or 328)[1])
        page = dict(nb.page(pid))
        page["items"] = list(page.get("items", ()))         # as it is now: strokes replace the list, never change it
        picture = self.pics.get((pid, self.win.canvas.versions.get(pid, 0), wide),
                                lambda: surface_of(nb, pid, page, wide, scale), lambda _k: self.longs.update(sheet),
                                lambda _k: sheet in self.longs.near)
        here = pid == self.win.canvas.current
        return Look("Page %d" % sheet.number, "", picture, full=True, marked=here,
                    name="Page %d%s" % (sheet.number, ", open now" if here else ""))

    def go(self, sheet):
        self.win.canvas.show_page(sheet.pid)
        self.win.phone.pop()


class NotebookPage(km.Page):
    """The pages over the whole screen; what can be done floats at the foot."""

    def __init__(self, win):
        self.floating = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP, valign=Gtk.Align.END)
        self.undo, self.redo = (km.IconButton(icon, name, call) for icon, name, call in (
            ("edit-undo-symbolic", "Undo", win.canvas.undo), ("edit-redo-symbolic", "Redo", win.canvas.redo)))
        self.more = km.IconButton("view-more-symbolic", "More", win._more_menu)
        self.done = km.IconButton("object-select-symbolic", "Done", win.put_down)
        super().__init__("", scroll=False)
        self.win = win
        for button in (self.undo, self.redo, self.more, self.done):
            self.add_action(button)
        self.more.at_side("end")                # it and Done take turns in the corner
        for button in (self.undo, self.redo, self.done):
            button.set_no_show_all(True)
        over = Gtk.Overlay()
        over.add(win.canvas)
        over.add_overlay(self.floating)
        self.over = over
        for side in ("start", "end"):
            getattr(self.floating, "set_margin_" + side)(space.MARGIN)
        self.fill(over)
        self.fade.set_no_show_all(True)         # the paper needs no veil at its lower end
        self.fade.hide()
        self.on_back, self.on_left = win._notebook_back, win._notebook_left
        self.over_foot = win.covered

    def _room(self, *_):
        """The paper goes on behind the tools, to the edge of the screen."""
        super()._room()
        if self.column is not None and self.column.get_margin_bottom() != self._under:
            self.column.set_margin_bottom(self._under)
        if getattr(self, "floating", None) is not None:
            self.floating.set_margin_bottom(self._insets[1] + space.HEAD_GAP)
        return False


def window(Base):                           # noqa: N803 - a class
    class PhoneNotes(Base):
        def _build(self):
            self.phone = Form(self)
            self.library, self.page, self.pages_page = None, None, None
            for name in ("side_stack", "main_stack", "centre", "layout", "thumb_list", "undo_button", "redo_button",
                         "mode_icons", "mode_button", "image_button", "new_button", "rail", "tools", "tools_icons",
                         "sync_icon", "sync_where", "sync_button", "search", "nb_info", "toolbar"):
                setattr(self, name, Nothing())
            self.nb_title, self.sync_line = km.Label(""), km.Label("")
            self.options = None
            self._finger_width()
            self.canvas = Canvas(self, self.prefs, on_changed=self._page_edited, on_page=self._page_in_view,
                                 on_state=self._update_state, on_menu=None, on_pen=self._pen_found)
            self.canvas.area.set_name("page")
            km.set_name(self.canvas.area, "The page")
            self.library = LibraryPage(self)
            self.phone.push(self.library)
            self.connect("notify::is-active", self._seen)

        def _finger_width(self):
            """The pen of a laptop starts at a hair's width; a finger's line has
            to be seen under the finger. Only until somebody chose a width."""
            try:
                with open(prefs_mod.path(), encoding="utf-8") as f:
                    chosen = "pen" in json.load(f)
            except (OSError, ValueError, TypeError):
                chosen = False
            if not chosen:
                self.prefs["pen"]["width"] = FINGER_WIDTH

        # ------------------------------------------------------- leaving --
        def _seen(self, *_):
            """Something else is in front: what is not on the disk goes there now,
            because this app may be paused, and one day ended, from here on."""
            if not self.is_active() and self.nb is not None:
                self.canvas.keep_text()
                self.save_now(tell=False)

        def _save_failed(self, error, tell=True):
            unsaved(True)
            if error is not None and getattr(error, "errno", None) == 28:
                self.save_error = "The storage is full. Make room in Settings, Storage; what you wrote stays here until then."
                if tell and not getattr(self, "_told_full", False):
                    self._told_full = True          # once: every stroke would bring it back
                    km.message(self, "Could not save this notebook", self.save_error)
                return False
            return super()._save_failed(error, tell)

        def save_now(self, tell=True):
            saved = super().save_now(tell)
            if saved:
                self._no_worry()
            return saved

        def _all_saved(self):
            self._no_worry()
            super()._all_saved()

        def _no_worry(self):
            if getattr(self, "_told_full", False) or self.save_error:
                self._told_full, self.save_error = False, ""
                unsaved(False)

        # ------------------------------------------------------- library --
        def fill_library(self):
            self.notebooks = model.list_notebooks(self.folder)
            for nb in self.notebooks:
                if nb.encrypted and nb.id in self.keys:
                    self._use_kept_key(nb)
            if self.library is not None:
                self.library.show_notebooks(self.notebooks)

        def open_search(self):
            self.phone.push(SearchPage(self))

        def held_notebook(self, nb):
            self.sheet(nb.title, self._cover_items(nb))

        def sheet(self, title, items):
            """A menu's items (kiteui.popup_menu's) as a sheet."""
            actions = [None if i is None else (i[3] or "document-properties-symbolic", i[0].rstrip("…"), i[1],
                                               "off" if not i[2] else "danger" if i[0].startswith("Delete") else None)
                       for i in items]
            km.ActionSheet(self, title, actions).open()

        def open_notebook(self, nb, page_id=None):
            super().open_notebook(nb, page_id)
            if self.nb is None or self.page is not None:
                return
            self.page = NotebookPage(self)
            self.page.set_title(self.nb.title)
            self._words()
            self.canvas.writing = False
            self._foot()
            self._update_state()
            self.canvas.show_all()
            self.phone.push(self.page)

        def show_library(self):
            stays = not super().show_library()
            if not stays and self.page is not None and self.page in self.phone.stack.pages:
                self.phone.pop(self.library)
            return not stays

        def _notebook_back(self):
            """Back: out of a text box, the tool put down, then the library."""
            if self.canvas.editing:
                self.canvas.finish_text()
                return True
            if self.canvas.selection:
                self.canvas.clear_selection()
                return True
            if self.canvas.writing:
                self.put_down()
                return True
            if self.nb is not None and not self.save_now(tell=False):
                return not self.close_notebook()    # it asks; "Keep it open" stays here
            return False                    # _notebook_left() closes it once it is out of sight

        def _notebook_left(self):
            self.page.over.remove(self.canvas)
            self.page = None
            Base.show_library(self)

        def new_notebook(self):
            sheet = km.Sheet(self, "New notebook")
            field = km.Field("Name", placeholder="Untitled", on_done=lambda *_: make())
            chosen = {"pattern": "lined", "size": "A5", "cover": COVERS[len(self.notebooks) % len(COVERS)]}
            sheet.add(field, km.Section("Paper"),
                      km.Segmented([(k, n) for k, n in dialogs.PATTERN_NAMES], lambda v: chosen.update(pattern=v), "lined",
                                   name="Paper"),
                      km.Section("Size"),
                      km.Segmented([("A5", "A5"), ("A4", "A4")], lambda v: chosen.update(size=v), "A5", name="Size"),
                      km.Section("Cover"))
            covers = Gtk.Box(homogeneous=True)

            def fill():
                for child in covers.get_children():
                    child.destroy()
                for colour in COVERS:
                    covers.pack_start(Dot(colour, COVER_NAMES.get(colour, "Colour"), colour == chosen["cover"],
                                          lambda c=colour: (chosen.update(cover=c), fill())), True, True, 0)
                covers.show_all()
            fill()
            sheet.add(covers)

            def make():
                sheet.close()
                try:
                    paper = dict(model.default_paper(), pattern=chosen["pattern"], size=chosen["size"])
                    nb = model.create(self.folder, field.get_text().strip() or "Untitled", paper=paper, cover=chosen["cover"])
                except OSError as e:
                    km.message(self, "Could not make the notebook", e.strerror or str(e))
                    return
                if self.syncer:
                    self.syncer.saved([nb.path], self._message_for(nb, "new"))
                self.open_notebook(nb)
                self.take("pen")
            sheet.set_foot(km.BigButton("Create", make))
            sheet.open()

        # ------------------------------------------------------ the pages --
        def _words(self):
            if self.page is None or self.nb is None:
                return
            ids = self.nb.page_ids
            here = ids.index(self.canvas.current) + 1 if self.canvas.current in ids else 1
            state = self.sync_status.get("state", "local")
            how = {"idle": "Synced", "pushed": "Synced", "committed": "Sending soon", "pulling": "Syncing", "pushing": "Syncing",
                   "error": "Not synced"}.get(state)
            words = "Page %d of %d" % (here, len(ids))
            if self.save_error and (self.dirty or self.dirty_nb):
                how = "Not saved"
            self.page.set_subtitle(" · ".join(t for t in (words, how) if t))

        def set_title(self, title):
            super().set_title(title)
            if getattr(self, "page", None) is not None and self.nb is not None:     # (the first title comes before _build)
                self.page.set_title(title)

        def _page_in_view(self, pid):
            super()._page_in_view(pid)
            self._words()
            self.canvas.forget_far(self.dirty)

        def _fill_pages(self):
            self.nb_title.set_text(self.nb.title)
            if self.pages_page is not None:
                self.pages_page.fill_pages()
            self._words()

        def _clear_thumbs(self):
            """The list of pages is made when it is opened."""

        def _mark_current(self, _pid):
            pass

        def _refresh_thumbs(self):
            self.thumb_stale = set()

        def open_pages(self):
            self.canvas.finish_text()
            self.pages_page = PagesPage(self)
            self.pages_page.on_left = lambda: setattr(self, "pages_page", None)
            self.phone.push(self.pages_page)

        def add_page_here(self):
            self.add_page()
            if self.pages_page is not None:
                self.phone.pop()

        def page_held(self, pid):
            """A long press on a page: what can be done with it."""
            nb = self.nb
            if nb is None or pid not in nb.page_ids:
                return
            own, whole = nb.page(pid).get("pattern"), pid not in nb.damaged
            items = [i for i in self._page_items(pid) if i is None or not i[0].startswith("Paper: ")]
            items = [i for n, i in enumerate(items) if i is not None or (n and items[n - 1] is not None)]

            def paper():
                km.choose(self, "Paper of this page", [("", "As the notebook")] + [(k, n) for k, n in dialogs.PATTERN_NAMES],
                          own or "", lambda v: self.set_page_pattern(pid, v or None))
            first = [("Paste", self.paste, whole, "edit-paste-symbolic")] if self.pages_page is None else []
            first.append(("Paper", paper, whole and not nb.page(pid).get("background"), "kite-notes-paper-symbolic"))
            self.sheet("Page %d" % (nb.page_ids.index(pid) + 1), first + items)

        def delete_page(self, pid):
            """At once, with the way back in sight."""
            nb, index = self.nb, self.nb.page_ids.index(pid)
            self.save_now()
            if pid in nb.damaged:           # it cannot be put back from what is in memory
                return super().delete_page(pid)
            page = dict(nb.page(pid), items=list(nb.page(pid)["items"]))
            self.dirty.discard(pid)
            nb.delete_page(pid)
            self.canvas.forget_history(pid)
            self._pages_changed()

            def back():
                if self.nb is not nb:
                    return
                new = nb.add_page(after=nb.page_ids[index - 1] if index else None, pattern=page.get("pattern"),
                                  background=page.get("background"))
                nb.page(new)["items"] = page["items"]
                nb.save_page(new)
                if not index:
                    nb.move_page(new, 0)
                self.saved_items[new] = list(page["items"])
                self._pages_changed(new)
            self.phone.snack("Page %d is deleted" % (index + 1), undo=back)
            return None

        def _update_state(self):
            page = self.page
            if page is None:
                return
            can_undo, can_redo = self.canvas.can_undo(), self.canvas.can_redo()
            writing = self.canvas.writing
            page.undo.set_visible(writing or can_undo or can_redo)
            page.redo.set_visible(writing or can_undo or can_redo)
            page.undo.set_sensitive(can_undo)
            page.redo.set_sensitive(can_redo)
            page.more.set_visible(not writing)
            page.done.set_visible(writing)
            has = bool(self.canvas.selection)
            if has != getattr(self, "_had_selection", False):
                self._had_selection = has
                self._foot()

        # ------------------------------------------------------ the tools --
        def take(self, tool):
            """A tool was tapped: into the hand; the one in the hand again: its
            options come and go."""
            self.canvas.finish_text()
            if self.canvas.writing and tool == self.prefs["tool"]:
                self.options = not self.options
            else:
                if tool != "lasso":
                    self.canvas.clear_selection()
                self.prefs["tool"] = tool
                self._save_prefs()
                self.canvas.writing = self.options = True
            self._foot()
            self._update_state()
            self.phone.back_changed()

        def _tool_chosen(self, tool):       # the laptop's code asks for a tool (a picture was put in: the lasso)
            self.canvas.writing = False
            self.take(tool)

        def put_down(self):
            self.canvas.finish_text()
            self.canvas.clear_selection()
            self.canvas.writing = self.options = False
            self._foot()
            self._update_state()
            self.phone.back_changed()
            self.save_now()

        def writes(self):
            """A stroke begins: the options make room for the page."""
            if self.options and self.prefs["tool"] != "text":
                self.options = False
                self._foot()

        def typing(self, on):
            self.options = on or self.options
            self._foot()

        def covered(self):
            """How much of the paper's lower end the tools cover."""
            return self.page.floating.get_allocated_height() + self.page.floating.get_margin_bottom() if self.page else 0

        def _build_toolbar(self):
            if self.page is not None:
                self._foot()

        def _foot(self):
            """The tools, and over them what is chosen or how the tool writes."""
            if self.page is None:
                return
            box = self.page.floating
            for child in box.get_children():
                child.destroy()
            typing = self.canvas.editing is not None
            self.page.quiet_back = typing or self.canvas.writing or bool(self.canvas.selection)
            if self.canvas.selection:
                box.pack_start(self._selection_tools(), False, False, 0)
            elif self.options and self.canvas.writing:
                box.pack_start(self._options(self.prefs["tool"]), False, False, 0)
            if not typing:
                row = Gtk.Box(spacing=space.SMALL, halign=Gtk.Align.CENTER)
                kiteui.add_class(row, "kk-pill")
                on_glass(row, metrics.TWO_LINES / 2)
                for tool, name, icon in TOOLS:
                    row.pack_start(self._toggle(icon, name, self.canvas.writing and tool == self.prefs["tool"],
                                                lambda t=tool: self.take(t)), False, False, 0)
                box.pack_start(row, False, False, 0)
            box.show_all()

        @staticmethod
        def _toggle(icon, name, on, callback):
            button = Gtk.ToggleButton(active=on)
            button.add(kiteui.icon_image(icon, metrics.ICON))
            kiteui.add_class(button, "kk-tool", "kk-round")
            km.set_name(button, name)
            button.connect("clicked", lambda *_: callback())
            return button

        def _selection_tools(self):
            row = Gtk.Box(homogeneous=True)
            kiteui.add_class(row, "kk-tools")
            on_glass(row)
            for icon, name, callback in (("kite-notes-colour-symbolic", "Colour", self._choose_colour),
                                         ("edit-copy-symbolic", "Copy", lambda: (self.copy(), self.phone.snack("Copied"))),
                                         ("list-add-symbolic", "Duplicate", self.duplicate_selection),
                                         ("edit-cut-symbolic", "Cut", self.cut),
                                         ("edit-delete-symbolic", "Delete", self.delete_selection)):
                button = Gtk.Button()
                button.add(kiteui.icon_image(icon, metrics.ICON))
                kiteui.add_class(button, "kk-tool", "kk-low")
                km.set_name(button, name)
                button.connect("clicked", lambda _b, c=callback: c())
                row.pack_start(button, True, True, 0)
            return row

        def _choose_colour(self):
            from kitenotes import edit
            sheet = km.Sheet(self, "Colour")

            def pick(colour):
                sheet.close()
                self.canvas.change_selection(lambda items: edit.recolour(items, colour))
            for colours in (prefs_mod.PEN_COLOURS, prefs_mod.HIGHLIGHTER_COLOURS):
                sheet.add(line(*(Dot(c, COLOUR_NAMES.get(c, "Colour"), False, lambda c=c: pick(c)) for c in colours), even=True))
            sheet.open()

        def _options(self, tool):
            """How TOOL writes: which pen, how wide, what colour."""
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            kiteui.add_class(box, "kk-tools", "kk-options")
            on_glass(box)
            conf = self.prefs.get(tool) or {}
            if tool in ("pen", "shape"):
                kinds, key = (prefs_mod.PEN_STYLES, "style") if tool == "pen" else (prefs_mod.SHAPE_KINDS, "kind")
                buttons = [self._toggle(icon, name, conf.get(key) == kind, lambda k=kind: self._choose_kind(tool, key, k))
                           for kind, name, icon in kinds]
                if tool == "pen" and self.canvas.pen_available and metrics.text_scale() <= metrics.CUT_SCALE:
                    only = Gtk.ToggleButton(label="Pen only", active=self.prefs["mode"] == "pen", hexpand=True,
                                            valign=Gtk.Align.CENTER)
                    kiteui.add_class(only, "kk-tool", "kk-round", "kk-words")
                    only.connect("clicked", lambda *_: (self._toggle_mode(), self._foot()))
                    box.pack_start(line(*buttons, only), False, False, 0)
                else:
                    box.pack_start(line(*(self._centred(b) for b in buttons), even=True), False, False, 0)
                    if tool == "pen" and self.canvas.pen_available:
                        box.pack_start(km.SwitchRow("Pen only", active=self.prefs["mode"] == "pen",
                                                    on_change=lambda _on: self._toggle_mode()), False, False, 0)
            if tool == "eraser":
                modes = km.Segmented([("stroke", "Whole strokes"), ("partial", "Part of a stroke")],
                                     lambda m: self._set_conf("eraser", mode=m), conf["mode"], name="What it erases")
                kiteui.add_class(modes, "kk-inside")
                box.pack_start(modes, False, False, 0)
            if tool == "lasso":
                hint = km.Label("Draw around what you want to move, copy or colour", use="second", lines=2, xalign=0.5)
                hint.set_justify(Gtk.Justification.CENTER)
                kiteui.add_class(hint, "kk-hint")
                box.pack_start(hint, False, False, 0)
            if tool in ("pen", "highlighter", "shape", "eraser"):
                box.pack_start(self._width(tool), False, False, 0)
            if tool in ("pen", "highlighter", "shape", "text"):
                colours = prefs_mod.HIGHLIGHTER_COLOURS if tool == "highlighter" else prefs_mod.PEN_COLOURS
                change = (lambda c: self._set_text(colour=c)) if tool == "text" else (lambda c: self._set_conf(tool, colour=c))
                box.pack_start(line(*(Dot(c, COLOUR_NAMES.get(c, "Colour"), c == conf["colour"], lambda c=c: change(c))
                                      for c in colours), even=True), False, False, 0)
            if tool == "text":
                sizes = km.Segmented([(v, n) for v, n in SIZES], lambda v: self._set_text(size=int(v)), int(conf["size"]),
                                     name="Size")
                sizes.set_hexpand(True)
                bold = self._toggle("format-text-bold-symbolic", "Bold", bool(conf["bold"]),
                                    lambda: self._set_text(bold=not conf["bold"]))
                row = line(sizes, bold)
                kiteui.add_class(row, "kk-inside")
                row.set_spacing(space.HEAD_GAP)
                box.pack_start(row, False, False, 0)
            return box

        @staticmethod
        def _centred(widget):
            box = Gtk.Box()
            box.set_center_widget(widget)
            return box

        def _width(self, tool):
            """A slider, finer at its fine end, with the line it makes beside it."""
            conf, key = self.prefs[tool], "size" if tool == "eraser" else "width"
            low, high = prefs_mod.width_range(tool, conf)
            dot = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
            dot.set_size_request(metrics.APP, metrics.APP)

            def draw(area, cr):
                middle = area.get_allocated_width() / 2.0
                px = conf.get(key, low) / model.UNIT * self.canvas.scale * (2 if tool == "eraser" else 1)
                r = max(1.0, min(middle - 1, px / 2))
                cr.arc(middle, middle, r, 0, 2 * math.pi)
                if tool == "eraser":
                    ctx = area.get_style_context()
                    ink = ctx.get_color(ctx.get_state())
                    cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.8)
                    cr.set_line_width(1)
                    cr.stroke()
                else:
                    cr.set_source_rgba(*render.hex_rgb(conf.get("colour", "#1b1b1f")),
                                       render.HIGHLIGHTER_ALPHA if tool == "highlighter" else 1)
                    cr.fill()
                return False
            dot.connect("draw", draw)
            words = "Size" if tool == "eraser" else "Width"

            def moved(value):
                conf[key] = int(round(math.exp(value)))
                dot.queue_draw()
                self._save_prefs_soon()
            slider = km.Slider(math.log(max(low, conf.get(key, low))), math.log(low), math.log(high), 0.01, moved, words)
            slider.set_hexpand(True)
            row = Gtk.Box(spacing=space.CARD_GAP)
            kiteui.add_class(row, "kk-line")
            row.pack_start(km.Label(words, use="second"), False, False, 0)
            row.pack_start(slider, True, True, 0)
            row.pack_start(dot, False, False, 0)
            return row

        # -- pen and finger
        def _show_mode(self):
            self._devices_changed()

        def _devices_changed(self):
            _touch, pen = self.input_kinds()
            if pen != self.canvas.pen_available:
                self.canvas.pen_available = pen
                self._foot()

        def _pen_found(self):
            self.prefs["mode"] = "pen"
            self._save_prefs()
            self._foot()
            if not getattr(self, "_pen_note_shown", False):
                self._pen_note_shown = True
                self.phone.snack("Pen found: a finger now moves the page", undo=lambda: (self._toggle_mode(), self._foot()))

        def _apply_header(self, _width):
            return False

        # ----------------------------------------------------- the menus --
        def _more_menu(self):
            if self.nb is None:
                self.sheet("Notes", [
                    ("Import a PDF", self.import_pdf, True, "x-office-document-symbolic"),
                    ("Sync now", self.sync_now, self._can_sync(), "view-refresh-symbolic"),
                    ("Settings", self.settings, True, "preferences-system-symbolic")])
                return
            nb = self.nb
            self.sheet(nb.title, [
                ("All pages", self.open_pages, True, "view-grid-symbolic"),
                ("Add a page", self.add_page, True, "list-add-symbolic"),
                ("Insert a picture", self.insert_picture, True, "insert-image-symbolic"),
                ("Fit the page", self.canvas.fit_width, True, "zoom-fit-best-symbolic"),
                None,
                ("Share as a PDF", self.share_pdf, True, "send-to-symbolic"),
                ("Export", self.export, True, "document-export-symbolic"),
                ("Paper and cover", self.notebook_settings, True, "kite-notes-paper-symbolic"),
                ("Rename", lambda: self.rename_notebook(nb), True, "document-edit-symbolic"),
                None] + self._encryption_items(nb) + [
                ("Sync now", self.sync_now, self._can_sync(), "view-refresh-symbolic"),
                None,
                ("Delete the notebook", lambda: self.delete_notebook(nb), True, "user-trash-symbolic")])

        def settings(self):
            from . import notesync
            self.phone.push(notesync.SettingsPage(self))

        def _can_sync(self):
            return self.syncer is not None and self.sync_status.get("state") not in ("local", "no-remote")

        def share_pdf(self):
            """The whole notebook as a PDF, for another app or person."""
            import copy
            nb = self.nb
            if not self.save_now():
                return
            own = model.Notebook(nb.path, copy.deepcopy(nb.data))
            own.codec, own.moved, own.damaged = nb.codec, dict(nb.moved), dict(nb.damaged)

            def work():
                target = os.path.join(share.folder_for_now(), export.safe_name(nb.title) + ".pdf")
                export.export_pdf(own, list(own.page_ids), target)
                return target
            self.phone.snack("Making the PDF")
            kiteui.run_async(work, lambda path: share.files(self, [path]),
                             lambda e: km.message(self, "Could not make the PDF", str(e)))

        def delete_notebook(self, nb):
            """To the trash at once, with the way back in sight."""
            from kitefiles import trash
            if nb is self.nb and not self.show_library():
                return
            try:
                thrown = trash.trash(nb.path)
            except OSError:
                super().delete_notebook(nb)         # it asks, and deletes for good where there is no trash
                return
            if self.syncer:
                self.syncer.saved([nb.path], self._message_for(nb, "deleted"))
            self.fill_library()

            def back():
                try:
                    trash.restore(thrown)
                except OSError as e:
                    km.message(self, "Could not put it back", e.strerror or str(e))
                    return
                if self.syncer:
                    self.syncer.saved([nb.path], self._message_for(nb, "put back"))
                self.fill_library()
            self.phone.snack("Moved to the trash", undo=back)

        # ---------------------------------------------------------- sync --
        def _sync_notify(self, status):
            super()._sync_notify(status)
            if self.library is None:
                return
            state = self.sync_status.get("state", "local")
            self.library.set_subtitle("" if state in ("local", "no-remote") else self.sync_line.get_text())
            self._words()

        def _files_changed(self, paths):
            if self.nb is None:
                self.fill_library()
            else:
                super()._files_changed(paths)
    return PhoneNotes


COVERS = model.COVERS[:6]       # so many stand side by side, 48 each
COVER_NAMES = dict(zip(model.COVERS, ("Blue", "Orange", "Green", "Purple", "Pink", "Teal", "Grey")))
