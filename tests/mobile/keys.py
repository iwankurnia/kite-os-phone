#!/usr/bin/python3
"""A grey board where the keyboard will be: 268 high, and the app gets what is
left. Until the phone's own keyboard takes its place in the pictures."""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, GtkLayerShell as L  # noqa: E402

window = Gtk.Window()
L.init_for_window(window)
L.set_namespace(window, "kite-osk")
L.set_layer(window, L.Layer.OVERLAY)
for edge in (L.Edge.LEFT, L.Edge.RIGHT, L.Edge.BOTTOM):
    L.set_anchor(window, edge, True)
L.set_exclusive_zone(window, 268)
window.set_size_request(-1, 268)
grid = Gtk.Grid(row_homogeneous=True, column_homogeneous=True, row_spacing=6, column_spacing=4)
for i in range(40):
    grid.attach(Gtk.Label(label="qwertyuiopasdfghjkl zxcvbnm             "[i]), i % 10, i // 10, 1, 1)
window.add(grid)
window.show_all()
Gtk.main()
