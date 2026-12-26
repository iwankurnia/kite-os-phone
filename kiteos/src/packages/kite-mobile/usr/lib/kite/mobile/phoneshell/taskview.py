"""Around Task view's cards. The compositor draws and moves the cards (they are
the apps' own pictures) and asks for this surface when it opens: how many apps
and how much memory, what a pause means, Close all. Cards that were closed to
save memory are drawn here when no app stands in their place.

Without the plug-in this shows a plain list of the open apps instead."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kitemobile as km  # noqa: E402

from . import look  # noqa: E402
from .surface import Layer, Surface  # noqa: E402

CHIPS = {"paused": "Paused", "playing": "Playing", "call": "In a call", "working": "Working", "always": "Always runs",
         "checkin": "Checking in"}


def chip_of(app, running):
    """What the card of APP (org.kiteos.Life1's dict) says; RUNNING its line
    in the shade [(id, name, words, kind)]."""
    kind = next((r[3] for r in running if r[0] == app.get("id")), None)
    if kind in CHIPS:
        return CHIPS[kind]
    return CHIPS.get(app.get("state"), "")


def memory_words(count, free):
    apps = "%d app%s" % (count, "" if count == 1 else "s")
    if not free:
        return apps
    return "%s  ·  %.1f GB memory free" % (apps, free / 1e9)


class TaskView(Surface):
    def __init__(self, shell):
        super().__init__(shell, "kite-task-view", "task_view", layer=Layer.TOP, keys=True)
        self.get_style_context().add_class("ms-night")
        over = Gtk.Overlay()
        self.kite_phone.base.pack_start(over, True, True, 0)
        self.scroller = look.scroller()
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.scroller.add(self.list)
        self.room = Gtk.Box()
        self.room.pack_start(self.scroller, True, True, 0)
        over.add(self.room)
        self.pill = km.Label("", "ms-pill", xalign=0.5)
        self.pill.set_halign(Gtk.Align.CENTER)
        self.pill.set_valign(Gtk.Align.START)
        over.add_overlay(self.pill)
        self.empty = km.Label("No apps are open", "ms-tile-title", xalign=0.5)
        self.empty.set_halign(Gtk.Align.CENTER)
        self.empty.set_valign(Gtk.Align.CENTER)
        self.empty.set_no_show_all(True)
        over.add_overlay(self.empty)
        foot = self.foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)      # with the words 82 high: under the cards
        foot.set_valign(Gtk.Align.END)
        foot.set_halign(Gtk.Align.CENTER)
        self.hint = km.Label("Paused apps use no battery. Swipe up to close.", "ms-quiet", lines=2, xalign=0.5)
        self.hint.set_justify(Gtk.Justification.CENTER)
        self.all = Gtk.Button()
        self.all.get_style_context().add_class("ms-glassy")
        self.all.add(km.Label("Close all", xalign=0.5))
        self.all.set_halign(Gtk.Align.CENTER)
        self.all.connect("clicked", lambda *_a: self.shell.close_all())
        foot.pack_start(self.hint, False, False, 0)
        foot.pack_start(self.all, False, False, 0)
        over.add_overlay(foot)
        self.foot.connect("size-allocate", lambda *_a: self._shape())
        self.kite_phone.on_fit.append(self._fit)
        self._fit()
        self.kite_phone.base.show_all()

    def _fit(self):
        top, right, bottom, left = self.kite_phone.get_insets()
        self.pill.set_margin_top(top + 16)
        self.foot.set_margin_bottom(bottom + 8)
        for widget in (self.foot, self.list):
            widget.set_margin_start(16 + left)
            widget.set_margin_end(16 + right)
        self.list.set_margin_top(top + 64)
        self.scroller.set_margin_bottom(bottom + 140)       # the words and the button stand clear of the list

    def ground(self, cr):
        if not self.shell.mover.plugin:         # the compositor has its own
            look.backdrop().paint(cr, 0, 0)
            look.tint(cr, "tasks")

    def _shape(self):
        """Touches between our controls belong to the cards behind."""
        if not self.shell.mover.plugin or self.get_window() is None:
            return
        import cairo
        region = cairo.Region()
        for widget in (self.all,):
            at = widget.translate_coordinates(self, 0, 0)
            if at and widget.get_mapped():
                region.union(cairo.RectangleInt(at[0], at[1], widget.get_allocated_width(), widget.get_allocated_height()))
        self.input_shape_combine_region(region)

    def update(self):
        tasks = self.shell.mover.state["tasks"]
        lost = self.shell.closed_apps
        self.pill.set_text(memory_words(len(tasks), self.shell.memory_free()))
        there = bool(tasks or lost)
        self.empty.set_visible(not there)
        self.all.set_visible(there)
        self.hint.set_visible(there and look.text_scale() < 1.45)
        if self.shell.mover.plugin:
            self.scroller.hide()
            self._shape()
            return
        for child in self.list.get_children():
            child.destroy()
        for task in tasks:
            app = self.shell.apps.by_key(task["app_id"])
            name = app.name if app else (task["title"] or task["app_id"])
            chip = self.shell.chips.get(task["app_id"], "")
            self.list.pack_start(self._card(app, name, chip or task["title"], lambda t=task: self._open(t),
                                            lambda t=task: self.shell.mover.close(t["app_id"])), False, False, 0)
        for app_id in lost:
            app = self.shell.apps.all.get(app_id)
            if app is not None:
                self.list.pack_start(self._card(app, app.name, "Closed to save memory. Starts again when you open it.",
                                                lambda a=app_id: (self.put_away(), self.shell.launch(a, None)),
                                                lambda a=app_id: self.shell.forget_closed(a)), False, False, 0)
        self.list.show_all()

    def _card(self, app, name, text, call, close):
        row = Gtk.Box(spacing=0)
        button = Gtk.Button()
        for style in ("ms-big-tile", "ms-line-tile"):
            button.get_style_context().add_class(style)
        box = Gtk.Box(spacing=16)
        image = Gtk.Image.new_from_surface(self.shell.apps.icon(app.id, 48, self.get_scale_factor())) if app else \
            Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.DND)
        box.pack_start(image, False, False, 0)
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        both.set_valign(Gtk.Align.CENTER)
        both.pack_start(km.Label(name, "ms-tile-title"), False, False, 0)
        if text and text != name:
            both.pack_start(km.Label(text, "ms-tile-text", lines=2), False, False, 0)
        box.pack_start(both, True, True, 0)
        button.add(box)
        button.get_accessible().set_name("Open %s%s" % (name, ", " + text if text and text != name else ""))
        button.connect("clicked", lambda *_a: call())
        row.pack_start(button, True, True, 0)
        end = km.IconButton("window-close-symbolic", "Close %s" % name, close, side="end", size=20)
        row.pack_end(end, False, False, 0)
        return row

    def _open(self, task):
        self.put_away()
        self.shell.mover.open(task)

    def arriving(self):
        self.shell.ask_memory()
        self.update()


class TooWide(Surface):
    """Under an app that is wider than the phone: Fit to screen or Actual
    size, a button to turn the phone, and once for each app why."""
    parks = False

    def __init__(self, shell):
        super().__init__(shell, "kite-zoom", "card", layer=Layer.TOP, edges="blr", frame=False)
        import gi.repository.GtkLayerShell as L
        L.set_margin(self, L.Edge.BOTTOM, 36)
        self.told = set()
        self.app_id = None
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.column.set_margin_start(16)
        self.column.set_margin_end(16)
        self.add(self.column)
        self.note = look.Glass("panel", 24)
        self.note.set_no_show_all(True)
        self.column.pack_start(self.note, False, False, 0)
        row = Gtk.Box(spacing=12)
        self.ways = km.TabPill([("fit", "Fit"), ("actual", "Actual size")], self._way, "fit")
        self.ways.set_valign(Gtk.Align.CENTER)
        row.set_center_widget(self.ways)
        turn = km.IconButton("object-rotate-right-symbolic", "Turn the picture", shell.turn, size=24)
        turn.get_style_context().add_class("ms-floating")
        row.pack_end(turn, False, False, 0)
        self.column.pack_start(row, False, False, 0)
        self.column.show_all()

    def _way(self, way):
        self.shell.mover.zoom(way == "actual")

    def follow(self, state):
        """The compositor says whether the app in front was made smaller."""
        turned = self.shell.hand_turned
        if turned and (state["base"] != "app" or state["app_id"] != turned):
            self.shell.turn(False)                      # it lay on its side for that app only
            turned = None
        wanted = (bool(state.get("fitted")) or bool(turned)) and state["base"] == "app" and not state["keyboard"] and not state["panel"]
        if not wanted:
            if self.get_visible():
                self.put_away()
            return
        way = "actual" if state.get("actual") else "fit"
        if self.ways.get_active_id() != way:
            self.ways.set_active_id(way)
        if state["app_id"] != self.app_id or not self.get_visible():
            self.app_id = state["app_id"]
            self._explain(state["app_id"])
            self.resize(1, 1)
            self.bring()

    def _explain(self, app_id):
        for child in self.note.get_children():
            child.destroy()
        if app_id in self.told:
            self.note.hide()
            return
        self.told.add(app_id)
        row = Gtk.Box(spacing=16)
        row.set_border_width(16)
        app = self.shell.apps.by_key(app_id)
        if app is not None:
            row.pack_start(Gtk.Image.new_from_surface(self.shell.apps.icon(app.id, 32, self.get_scale_factor())), False, False, 0)
        row.pack_start(km.Label("Made for bigger screens. Pinch to zoom, or turn the phone.", lines=4), True, True, 0)

        def away():
            self.note.hide()
            self.resize(1, 1)
        row.pack_end(km.IconButton("window-close-symbolic", "Got it", away, size=20), False, False, 0)
        self.note.pack_start(row, True, True, 0)
        row.show_all()
        self.note.show()
