#!/usr/bin/python3
"""The toolkit gallery for GTK: the same controls as gallery_qt.py.

    gallery_gtk.py 3|4|kite [--menu] [--dialog] [--file]

kite: GTK 3 with KiteOS's own app look (kiteui): what the others aim at.
"""
import os
import sys

import gi

V = sys.argv[1] if len(sys.argv) > 1 else "3"
gi.require_version("Gtk", "4.0" if V == "4" else "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

KITE, FOUR = V == "kite", V == "4"
if KITE:
    sys.path.insert(0, os.environ.get("KITE_UI", "/usr/lib/kite/ui"))
    import kiteui  # noqa: E402


def add(box, child, grow=False):
    if FOUR:
        if grow:
            child.set_hexpand(True)
            child.set_vexpand(box.get_orientation() == Gtk.Orientation.VERTICAL)
        box.append(child)
    else:
        box.pack_start(child, grow, grow, 0)
    return child


def into(parent, child):
    (parent.set_child if FOUR else parent.add)(child)
    return parent


def cls(widget, *names):
    for n in names:
        widget.get_style_context().add_class(n)
    return widget


def hbox(*widgets):
    b = Gtk.Box(spacing=6)
    for w in widgets:
        add(b, w)
    return b


def button(label, *names):
    b = Gtk.Button(label=label)
    return cls(b, *(("kite-pill", "compact") if KITE else ()), *names)


def icon(name):
    return Gtk.Image.new_from_icon_name(name) if FOUR else Gtk.Image.new_from_icon_name(name, Gtk.IconSize.LARGE_TOOLBAR)


def build(win):
    win.set_title("GTK %s gallery" % V)
    win.set_default_size(760, 560)
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    into(win, outer)
    if FOUR:
        menu = Gio.Menu()
        for name in ("File", "Edit", "View", "Help"):
            m = Gio.Menu()
            for t in ("New", "Open...", "Save"):
                m.append(t, "app.x")
            menu.append_submenu(name, m)
        add(outer, Gtk.PopoverMenuBar.new_from_model(menu))
    else:
        bar = Gtk.MenuBar()
        for name in ("_File", "_Edit", "_View", "_Help"):
            top = Gtk.MenuItem.new_with_mnemonic(name)
            m = Gtk.Menu()
            group = Gtk.AccelGroup()
            for t, k in (("_New", "<Primary>n"), ("_Open...", "<Primary>o"), ("_Save", "<Primary>s")):
                it = Gtk.MenuItem.new_with_mnemonic(t)
                key, mod = Gtk.accelerator_parse(k)
                it.add_accelerator("activate", group, key, mod, Gtk.AccelFlags.VISIBLE)
                it.set_sensitive(t != "_Save")
                m.append(it)
            m.append(Gtk.SeparatorMenuItem())
            it = Gtk.CheckMenuItem.new_with_mnemonic("Word _wrap")
            it.set_active(True)
            m.append(it)
            m.append(Gtk.CheckMenuItem.new_with_mnemonic("Status _bar"))
            it = Gtk.MenuItem.new_with_mnemonic("Recent _files")
            sub = Gtk.Menu()
            sub.append(Gtk.MenuItem(label="None"))
            it.set_submenu(sub)
            m.append(it)
            m.append(Gtk.SeparatorMenuItem())
            m.append(Gtk.MenuItem.new_with_mnemonic("_Quit"))
            top.set_submenu(m)
            bar.append(top)
            win.menu = getattr(win, "menu", None) or (top, m)
        add(outer, bar)
    tools = hbox()
    cls(tools, "toolbar")
    for n in ("document-new", "document-open", "document-save"):
        b = Gtk.Button()
        add(tools, cls(into(b, icon(n)), "flat", *(("kite-round", "compact") if KITE else ("image-button",))))
    b = Gtk.ToggleButton()
    b.set_active(True)
    add(tools, cls(into(b, icon("format-text-bold")), "flat", *(("kite-round", "compact") if KITE else ("image-button",))))
    add(outer, tools)

    tabs = Gtk.Notebook()
    for side in ("start", "end", "top", "bottom"):
        getattr(tabs, "set_margin_" + side)(9)
    add(outer, tabs, True)
    page = Gtk.Box(spacing=12)
    for side in ("start", "end", "top", "bottom"):
        getattr(page, "set_margin_" + side)(9)
    tabs.append_page(page, Gtk.Label(label="Controls"))
    tabs.append_page(Gtk.Box(), Gtk.Label(label="Second"))
    tabs.append_page(Gtk.Box(), Gtk.Label(label="Third"))
    left, right = (Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8) for _ in range(2))
    add(page, left, True)
    add(page, right, True)

    off = button("Disabled")
    off.set_sensitive(False)
    on = Gtk.ToggleButton(label="On")
    on.set_active(True)
    cls(on, *(("kite-pill", "compact") if KITE else ()))
    add(left, hbox(button("Button"), button("Default", "suggested-action"), off, on))
    entry, ghost = Gtk.Entry(), Gtk.Entry()
    entry.set_text("Text field")
    ghost.set_placeholder_text("Placeholder")
    for e in (entry, ghost):
        e.set_width_chars(14)
        cls(e, *(("kite-pill",) if KITE else ()))
    add(left, hbox(entry, ghost))
    combo, ecombo = Gtk.ComboBoxText(), Gtk.ComboBoxText.new_with_entry()
    for c, words in ((combo, ("Combo box", "Second", "Third")), (ecombo, ("Editable", "Second"))):
        for w in words:
            c.append_text(w)
        c.set_active(0)
    ecombo.get_child().set_width_chars(8)
    spin = Gtk.SpinButton.new_with_range(0, 99, 1)
    spin.set_value(42)
    add(left, hbox(combo, ecombo, spin))
    c1, c2, c3, c4 = (Gtk.CheckButton(label=t) for t in ("Ticked", "Clear", "Partly", "Disabled"))
    c1.set_active(True)
    c3.set_inconsistent(True)
    c4.set_active(True)
    c4.set_sensitive(False)
    add(left, hbox(c1, c2, c3, c4))
    if FOUR:
        r1, r2, r3 = (Gtk.CheckButton(label=t) for t in ("Chosen", "Not chosen", "Disabled"))
        r2.set_group(r1)
        r3.set_group(r1)
    else:
        r1 = Gtk.RadioButton(label="Chosen")
        r2 = Gtk.RadioButton(label="Not chosen", group=r1)
        r3 = Gtk.RadioButton(label="Disabled", group=r1)
    r1.set_active(True)
    r3.set_sensitive(False)
    add(left, hbox(r1, r2, r3))
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 99, 1)
    scale.set_value(40)
    scale.set_draw_value(False)
    add(left, scale)
    prog = Gtk.ProgressBar()
    prog.set_fraction(0.6)
    add(left, prog)
    frame = Gtk.Frame(label="Group")
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    for side in ("start", "end", "top", "bottom"):
        getattr(inner, "set_margin_" + side)(9)
    add(inner, Gtk.Label(label="A label in a group", xalign=0))
    link = Gtk.Label(xalign=0)
    link.set_markup('<a href="x">A link</a>')
    add(inner, link)
    add(left, into(frame, inner))

    store = Gtk.TreeStore(str, str)
    for i in range(3):
        it = store.append(None, ["Folder %d" % (i + 1), ""])
        for j in range(3):
            store.append(it, ["File %d" % (j + 1), "%d KB" % (12 * (j + 1))])
    tree = Gtk.TreeView(model=store)
    for n, t in enumerate(("Name", "Size")):
        c = Gtk.TreeViewColumn(t, Gtk.CellRendererText(), text=n)
        c.set_min_width(100)
        tree.append_column(c)
    tree.expand_row(Gtk.TreePath.new_from_string("0"), False)
    tree.get_selection().select_path(Gtk.TreePath.new_from_string("0:1"))
    text = Gtk.TextView()
    text.get_buffer().set_text("\n".join("Line %d of a longer text" % i for i in range(1, 25)))
    for w in (tree, text):
        s = Gtk.ScrolledWindow()
        (s.set_has_frame if FOUR else lambda _v: s.set_shadow_type(Gtk.ShadowType.IN))(True)
        s.set_overlay_scrolling(False)
        add(right, into(s, w), True)
    if not FOUR:
        status = Gtk.Statusbar()
        status.push(0, "Status bar")
        add(outer, status)
        win.show_all()
        if "--menu" in sys.argv:
            GLib.timeout_add(500, lambda: (win.menu[1].popup_at_widget(win.menu[0], 7, 1, None), False)[1])
        if "--dialog" in sys.argv:
            d = Gtk.MessageDialog(transient_for=win, modal=True, message_type=Gtk.MessageType.WARNING, text="Save your changes?",
                                  secondary_text="If you don't, they are lost.")
            for n, words in enumerate(("Close without Saving", "Cancel", "Save")):
                b = d.add_button(words, n)
            b.get_style_context().add_class("suggested-action")
            GLib.timeout_add(500, lambda: (d.show(), False)[1])
        if "--file" in sys.argv:
            f = Gtk.FileChooserDialog(title="Open a file", transient_for=win, action=Gtk.FileChooserAction.OPEN)
            f.add_buttons("_Cancel", 0, "_Open", 1)
            f.set_default_response(1)
            GLib.timeout_add(500, lambda: (f.show(), False)[1])
    else:
        win.present()


if FOUR:
    app = Gtk.Application(application_id="org.kiteos.gallery4")
    act = Gio.SimpleAction.new("x", None)
    app.add_action(act)
    app.connect("activate", lambda a: build(Gtk.ApplicationWindow(application=a)))
    app.run([])
else:
    if KITE:
        kiteui.init("gallery-kite")
        w = Gtk.Window()
        cls(w, "kite-window")
    else:
        w = Gtk.Window()
    w.connect("destroy", Gtk.main_quit)
    build(w)
    Gtk.main()
