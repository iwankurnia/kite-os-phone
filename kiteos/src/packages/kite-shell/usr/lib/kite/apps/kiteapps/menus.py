"""The items of a pop-over made of Gtk.ModelButton (Video, Camera): names of
any length, and the keyboard on them."""
from gi.repository import Gtk, Pango


def shorten(widget, chars=40):
    """The words of a ModelButton (a subtitle file's, a camera's name) keep to
    CHARS letters, cut in the middle: they often differ at the end only."""
    import kiteui
    if isinstance(widget, Gtk.Label):
        kiteui.short_words(widget, chars)
        if widget.get_ellipsize() != Pango.EllipsizeMode.NONE:
            widget.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    elif isinstance(widget, Gtk.Container):
        widget.forall(shorten, chars)


def items(widget):
    """The buttons in WIDGET (scrollers and boxes looked through) that can be pressed."""
    if isinstance(widget, Gtk.ModelButton):
        return [widget] if widget.get_sensitive() and widget.get_visible() else []
    return [b for child in widget.get_children() for b in items(child)] if isinstance(widget, Gtk.Container) else []


def focus_first(widget):
    """The keyboard goes to what is chosen, else to the first item."""
    found = items(widget)
    if found:
        next((b for b in found if b.get_property("active")), found[0]).grab_focus()
    return False
