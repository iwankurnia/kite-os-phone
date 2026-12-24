"""What the system's apps on a phone (Settings, App Centre, Task Manager, Firewall) share:
the parts of a page with the grid's distances, a page's head, explanations that fold."""
import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402
from kitemobile.widgets import _SectionName as SectionName  # noqa: E402


def note(text):
    """Words under a card."""
    return km.Label(text, lines=12, use="second")


class Body(Gtk.Box):
    """The parts of a page, one under the other, with the grid's distances between those that
    are to be seen: 8 under a section's name, 24 over one, 12 between cards, 16 round fields.
    (km.Column sets them once; here parts come and go.) The page gives the sides."""

    def __init__(self, *widgets):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.queued = 0
        for widget in widgets:
            if widget is not None:
                self.pack_start(widget, False, False, 0)

    def do_add(self, widget):
        Gtk.Box.do_add(self, widget)
        self._joined(widget)

    def pack_start(self, widget, *_how):
        Gtk.Box.pack_start(self, out(widget), False, False, 0)          # from where the laptop's page had put it
        self._joined(widget)

    def reorder_child(self, widget, place):
        Gtk.Box.reorder_child(self, widget, place)
        self.soon()

    def _joined(self, widget):
        widget.connect("notify::visible", self.soon)
        self.arrange()

    def soon(self, *_):
        if not self.queued:
            self.queued = GLib.idle_add(self.arrange, priority=GLib.PRIORITY_HIGH_IDLE)

    def arrange(self):
        self.queued, last = 0, None
        for widget in self.get_children():
            if not widget.get_visible() and widget.get_no_show_all():
                continue
            name = isinstance(widget, SectionName)
            if last is None:
                above = 0
            elif isinstance(last, SectionName):
                above = km.SMALL
            elif getattr(widget, "kite_of_field", False):
                above = km.MARGIN
            elif name or getattr(widget, "kite_section", False):
                above = km.WIDE
            elif isinstance(widget, km.Field) or isinstance(last, km.Field):
                above = km.MARGIN
            else:
                above = km.SMALL if getattr(widget, "kite_note", False) else km.GAP
            if widget.get_margin_top() != above:
                widget.set_margin_top(above)
            last = widget
        return False


def body(*widgets):
    return Body(*widgets)


def field_name(title):
    """The name over a choice in a form: as far from what is above it as a field is."""
    made = km.Section(title)
    made.kite_of_field = True
    return made


def section(title, *widgets):
    """A name over its card, as one part (it can be hidden as one)."""
    made = Body(km.Section(title), *widgets)
    made.kite_section = True
    return made


class Head(Gtk.Box):
    """What a page is about, over its cards: a picture, its name, a line or two under it."""

    def __init__(self, picture, name="", *lines, tile=None):
        super().__init__(spacing=km.MARGIN)
        self.picture = Gtk.Box()
        self.set_picture(picture)
        self.pack_start(self.picture, False, False, 0)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=km.HAIR)
        words.set_valign(Gtk.Align.CENTER)
        self.name = km.Label(name, lines=3, use="head")
        words.pack_start(self.name, False, False, 0)
        self.lines = [km.Label(line, lines=4, use="second") for line in lines]
        for label in self.lines:
            words.pack_start(label, False, False, 0)
        self.pack_start(words, True, True, 0)

    def set_picture(self, picture):
        for child in self.picture.get_children():
            self.picture.remove(child)
        if picture is not None:
            picture.set_valign(Gtk.Align.CENTER)
            self.picture.pack_start(picture, False, False, 0)
            picture.show_all()


def pair(first, second):
    """Two buttons that share the width evenly."""
    box = Gtk.Box(spacing=km.GAP, homogeneous=True)
    box.pack_start(first, True, True, 0)
    box.pack_start(second, True, True, 0)
    return box


def out(widget):
    """WIDGET taken out of where it is, to be put elsewhere."""
    parent = widget.get_parent()
    if parent is not None:
        parent.remove(widget)
    return widget


def show(widget, shown=True):
    """Show it with all that is in it, or hide it for good (show_all leaves it alone)."""
    widget.set_no_show_all(False)
    if shown:
        widget.show_all()
    else:
        widget.hide()
        widget.set_no_show_all(True)


def tick(chosen=True):
    """The mark of what is chosen in a list."""
    mark = kiteui.add_class(kiteui.icon_image("object-select-symbolic", km.MINOR), "km-tick")
    mark.set_opacity(1.0 if chosen else 0.0)
    return mark


def fold(title, text, *widgets):
    """A row that opens what is under it: explanations that few read."""
    holder = body(*widgets)
    holder.set_no_show_all(True)
    arrow = kiteui.icon_image("pan-down-symbolic", km.MINOR)
    row = km.Row(title, text, control=arrow, chevron=False, on_activate=lambda: turn())

    def turn():
        opening = not holder.get_visible()
        show(holder, opening)
        arrow.set_from_icon_name("pan-up-symbolic" if opening else "pan-down-symbolic", Gtk.IconSize.BUTTON)
        km.set_name(row, "%s, %s" % (title, "open" if opening else "closed"))
    km.set_name(row, title + ", closed")
    return body(km.Card(row), holder)
