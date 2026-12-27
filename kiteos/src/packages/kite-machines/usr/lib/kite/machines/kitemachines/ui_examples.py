"""Something to begin with: ready containers whose Run dialog is filled in (details.EXAMPLES), as
Docker Desktop's first page has. On the Overview, and on the empty Containers page."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import details  # noqa: E402

ICONS = {"nginx": "web-browser-symbolic", "postgres": "kite-machines-volume-symbolic", "redis": "kite-machines-memory-symbolic",
         "mariadb": "kite-machines-volume-symbolic", "adminer": "system-search-symbolic", "python": "utilities-terminal-symbolic"}


def examples(on_pick, most=3):
    """A button for each example; ON_PICK(example)."""
    flow = Gtk.FlowBox(homogeneous=True, min_children_per_line=1, max_children_per_line=most,
                       selection_mode=Gtk.SelectionMode.NONE, column_spacing=12, row_spacing=12)
    kiteui.add_class(flow, "kite-machines-tiles-row")
    for e in details.EXAMPLES:
        button = Gtk.Button()
        kiteui.add_class(button, "kite-card", "kite-machines-example")
        box = Gtk.Box(spacing=12)
        icon = kiteui.icon_image(ICONS.get(e["id"], "kite-machines-container-symbolic"), 20)
        icon.set_valign(Gtk.Align.CENTER)
        box.pack_start(icon, False, False, 0)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        words.pack_start(kiteui.label(e["title"], "kite-machines-card-title", ellipsize=True), False, False, 0)
        words.pack_start(kiteui.label(e["text"], "kite-muted", "kite-small", ellipsize=True), False, False, 0)
        box.pack_start(words, True, True, 0)
        button.add(box)
        button.set_size_request(200, -1)
        button.connect("clicked", lambda _b, e=e: on_pick(e))
        flow.add(button)
        button.get_parent().set_can_focus(False)
    return flow


def start_here(_ctx, icon, title, text, on_pick, others=()):
    """A page with nothing on it yet: what it is for, the examples, and OTHERS (words, callback)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    buttons = kiteui.Wrap(spacing=8)
    for words, callback in others:
        button = kiteui.pill_button(words)
        button.connect("clicked", lambda _b, c=callback: c())
        buttons.add(button)
    state = kiteui.empty_state(icon, title, text)
    state.set_margin_bottom(0)
    box.pack_start(state, False, False, 0)
    box.pack_start(examples(on_pick), False, False, 0)
    buttons.set_halign(Gtk.Align.CENTER)
    box.pack_start(buttons, False, False, 0)
    return box


def explain(icon, title, text, others=()):
    """The same without examples: OTHERS (words, callback[, suggested])."""
    buttons = kiteui.Wrap(spacing=8)
    for words, callback, *more in others:
        button = kiteui.pill_button(words, suggested=bool(more and more[0]))
        button.connect("clicked", lambda _b, c=callback: c())
        buttons.add(button)
    return kiteui.empty_state(icon, title, text, buttons if others else None)
