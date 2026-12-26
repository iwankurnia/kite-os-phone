"""Dialogs: Open with, Rename, Compress, the contents of an
archive (Properties: properties.py). Each fits a 1366 x 768 screen with room to
spare."""
import os
import threading

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

from . import archive, engine, names  # noqa: E402


def _dialog(parent, title, width=460):
    d = Gtk.Dialog(transient_for=parent, modal=True, title=title)
    kiteui.add_class(d, "kite-files-dialog")
    kiteui.dialog_look(d)       # its title is the first line inside, as every KiteOS dialog
    d.set_default_size(width, -1)
    d.set_resizable(False)          # its own height, not the parent's
    return d, column(d, width, 12)


def column(dialog, width, spacing):
    """What DIALOG holds, WIDTH px wide with its margins (more with larger
    text): a long name makes the dialog taller, not wider."""
    area = dialog.get_content_area()
    for m in ("top", "bottom", "start", "end"):
        getattr(area, "set_margin_" + m)(18)
    inner = kiteui._PageColumn(round((width - 36) * kiteui.text_scale()), orientation=Gtk.Orientation.VERTICAL,
                               spacing=spacing)
    area.pack_start(inner, True, True, 0)
    return inner


def _enter_submits(entry, dialog, ok):
    """Enter in the field answers OK (also where an input method keeps
    the entry from emitting "activate"), unless OK is greyed out."""
    def key(_w, ev):
        if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and ok.get_sensitive():
            dialog.response(Gtk.ResponseType.OK)
            return True
        return False
    entry.connect("key-press-event", key)


# -------------------------------------------------------------- rename ---

def rename(parent, path):
    """Ask for a new name for PATH (the name without its extension chosen);
    returns the new name, or None."""
    name = names.base(path)             # (left as it is, the file keeps the name it has)
    is_dir = os.path.isdir(path) and not os.path.islink(path)
    d, area = _dialog(parent, "Rename", 420)
    area.pack_start(kiteui.label("Rename “%s”" % name, "kite-title", "small", wrap=True), False, False, 0)
    entry = Gtk.Entry(text=name, activates_default=True)
    kiteui.add_class(entry, "kite-field")
    area.pack_start(entry, False, False, 0)
    hint = kiteui.label("", "kite-muted", "kite-small", wrap=True)
    area.pack_start(hint, False, False, 0)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = d.add_button("Rename", Gtk.ResponseType.OK)
    _enter_submits(entry, d, ok)
    kiteui.add_class(ok, "suggested-action")
    d.set_default_response(Gtk.ResponseType.OK)
    folder = os.path.dirname(path)

    def check(*_):
        new = entry.get_text()
        why = names.valid_name(new)
        if why is None and new != name and os.path.lexists(os.path.join(folder, new)) \
                and not engine.same_entry(path, os.path.join(folder, new)):
            why = "There is already something called “%s” here." % new
        hint.set_text(why or "")
        ok.set_sensitive(why is None)
    entry.connect("changed", check)
    d.show_all()
    stem, _ext = names.split_ext(name, is_dir)
    entry.grab_focus()
    entry.select_region(0, len(stem))
    while True:
        r = d.run()
        new = entry.get_text()
        if r != Gtk.ResponseType.OK or new == name:
            d.destroy()
            return None
        if names.valid_name(new) is None:
            d.destroy()
            return new


def new_folder(parent, folder, title="New folder", default="New folder", is_dir=True):
    """Ask for the name of a new folder (or, with IS_DIR False, a new file)
    in FOLDER; returns the name, or None."""
    d, area = _dialog(parent, title, 420)
    area.pack_start(kiteui.label(title, "kite-title", "small"), False, False, 0)
    default = names.free_name(default, lambda n: os.path.lexists(os.path.join(folder, n)), is_dir=is_dir)
    entry = Gtk.Entry(text=default, activates_default=True)
    kiteui.add_class(entry, "kite-field")
    area.pack_start(entry, False, False, 0)
    hint = kiteui.label("", "kite-muted", "kite-small", wrap=True)
    area.pack_start(hint, False, False, 0)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = d.add_button("Create", Gtk.ResponseType.OK)
    _enter_submits(entry, d, ok)
    kiteui.add_class(ok, "suggested-action")
    d.set_default_response(Gtk.ResponseType.OK)

    def check(*_):
        new = entry.get_text()
        why = names.valid_name(new)
        if why is None and os.path.lexists(os.path.join(folder, new)):
            why = "There is already something called “%s” here." % new
        hint.set_text(why or "")
        ok.set_sensitive(why is None)
    entry.connect("changed", check)
    d.show_all()
    entry.grab_focus()
    if not is_dir:
        entry.select_region(0, len(names.split_ext(default)[0]))
    r = d.run()
    new = entry.get_text()
    d.destroy()
    return new if r == Gtk.ResponseType.OK and names.valid_name(new) is None else None


# ------------------------------------------------- open a folder with ---

def choose_folder_app(parent, folder_name, choices):
    """"Choose another app…" for a folder. CHOICES(show_all) returns
    [(kind, Gio.AppInfo)], kind "app" or "terminal". Returns (kind, app,
    always) or None."""
    d, area = _dialog(parent, "Open with", 440)
    area.pack_start(kiteui.label("Open “%s” with" % folder_name, "kite-title", "small", wrap=True),
                    False, False, 0)
    listbox = Gtk.ListBox()
    listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
    kiteui.add_class(listbox, "kite-sidebar", "kite-files-apps")
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.set_size_request(-1, 300)
    kiteui.let_go(scroller).add(listbox)
    frame = Gtk.Box()
    kiteui.add_class(frame, "kite-card", "kite-files-chooser")
    frame.pack_start(scroller, True, True, 0)
    area.pack_start(frame, True, True, 0)
    always = Gtk.CheckButton(label="Always use it for folders")
    row = Gtk.Box(spacing=8)
    row.pack_start(always, True, True, 0)
    show_all = kiteui.pill_button("Show all apps", flat=True, compact=True)
    row.pack_end(show_all, False, False, 0)
    area.pack_start(row, False, False, 0)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = d.add_button("Open", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    d.set_default_response(Gtk.ResponseType.OK)

    def fill(every):
        for child in listbox.get_children():
            child.destroy()
        for kind, app in choices(every):
            r = Gtk.ListBoxRow()
            r.choice = (kind, app)
            box = Gtk.Box(spacing=12)
            icon = app.get_icon()
            image = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.LARGE_TOOLBAR) if icon else \
                kiteui.icon_image("application-x-executable-symbolic", 24)
            image.set_pixel_size(24)
            box.pack_start(image, False, False, 0)
            name = app.get_display_name() + (" (in this folder)" if kind == "terminal" else "")
            box.pack_start(kiteui.label(name, ellipsize=True), True, True, 0)
            r.add(box)
            listbox.add(r)
        listbox.show_all()
        first = listbox.get_row_at_index(0)
        if first is not None:
            listbox.select_row(first)
        ok.set_sensitive(first is not None)

    def selected(_l, r):
        ok.set_sensitive(r is not None)
        kind = r.choice[0] if r is not None else None
        app = r.choice[1] if r is not None else None
        can_default = kind == "app" and app is not None and "inode/directory" in (app.get_supported_types() or [])
        always.set_sensitive(can_default)
        if not can_default:
            always.set_active(False)
    listbox.connect("row-selected", selected)
    listbox.connect("row-activated", lambda *_: d.response(Gtk.ResponseType.OK))
    show_all.connect("clicked", lambda b: (fill(True), b.hide()))
    fill(False)
    d.show_all()
    r = d.run()
    row_ = listbox.get_selected_row()
    keep = always.get_active()
    d.destroy()
    if r != Gtk.ResponseType.OK or row_ is None:
        return None
    kind, app = row_.choice
    return kind, app, keep


# ------------------------------------------------------------- open with ---

def open_with(parent, entry, launch):
    """Choose an app for ENTRY; LAUNCH(app_info) opens it."""
    chosen = _choose_app(parent, entry, "Open “%s” with" % entry.name, "Open", True)
    if chosen is None:
        return
    app, keep = chosen
    if keep and entry.content_type:
        _make_default(parent, app, entry.content_type)
    launch(app)


def choose_default_app(parent, entry):
    """Properties' Change...: the app that opens every file of ENTRY's kind,
    made the default at once. Returns the app, or None."""
    kind = Gio.content_type_get_description(entry.content_type) if entry.content_type else "this kind of file"
    chosen = _choose_app(parent, entry, "Open every %s with" % kind, "OK", False)
    if chosen is None or not entry.content_type:
        return None
    return chosen[0] if _make_default(parent, chosen[0], entry.content_type) else None


def _make_default(parent, app, content_type):
    try:
        app.set_as_default_for_type(content_type)
    except GLib.Error as e:
        kiteui.message(parent, "Could not make it the default", e.message, error=True)
        return False
    return True


def _choose_app(parent, entry, title, ok_label, offer_always):
    """The app chooser of Open with: (app, always) or None."""
    d, area = _dialog(parent, "Open with", 440)
    area.pack_start(kiteui.label(title, "kite-title", "small", wrap=True), False, False, 0)
    chooser = Gtk.AppChooserWidget(content_type=entry.content_type or "application/octet-stream")
    chooser.set_show_default(True)
    chooser.set_show_recommended(True)
    chooser.set_show_fallback(True)
    ct = entry.content_type or "application/octet-stream"
    # The apps that say they handle this kind first; every app on request.
    chooser.set_show_other(not Gio.AppInfo.get_recommended_for_type(ct))
    chooser.set_size_request(-1, 300)
    frame = Gtk.Box()
    kiteui.add_class(frame, "kite-card", "kite-files-chooser")
    frame.pack_start(chooser, True, True, 0)
    area.pack_start(frame, True, True, 0)
    kind = Gio.content_type_get_description(entry.content_type) if entry.content_type else "this kind of file"
    always = Gtk.CheckButton(label="Always use it for %s" % kind)
    row = Gtk.Box(spacing=8)
    row.pack_start(always, True, True, 0)
    always.set_no_show_all(not offer_always)
    show_all = kiteui.pill_button("Show all apps", flat=True, compact=True)
    show_all.connect("clicked", lambda b: (chooser.set_show_other(True), b.hide()))
    row.pack_end(show_all, False, False, 0)
    area.pack_start(row, False, False, 0)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = d.add_button(ok_label, Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    d.set_default_response(Gtk.ResponseType.OK)
    ok.set_sensitive(chooser.get_app_info() is not None)
    chooser.connect("application-selected", lambda *_: ok.set_sensitive(True))
    chooser.connect("application-activated", lambda *_: d.response(Gtk.ResponseType.OK))
    d.show_all()
    show_all.set_visible(not chooser.get_show_other())
    r = d.run()
    app = chooser.get_app_info()
    keep = always.get_active()
    d.destroy()
    if r != Gtk.ResponseType.OK or app is None:
        return None
    return app, keep


# -------------------------------------------------------------- compress ---

def compress(parent, paths):
    """Ask name and kind; returns (out_path, fmt) or None."""
    folder = os.path.dirname(os.path.abspath(paths[0]))
    d, area = _dialog(parent, "Compress", 440)
    area.pack_start(kiteui.label("Make an archive", "kite-title", "small"), False, False, 0)
    items = "1 item" if len(paths) == 1 else "%d items" % len(paths)
    where = "saved in %s" % (names.base(folder) or names.shown(folder))
    facts = kiteui.label("%s · %s" % (items, where), "kite-muted", wrap=True)
    area.pack_start(facts, False, False, 0)
    closed = threading.Event()
    d.connect("destroy", lambda *_: closed.set())

    def count():                # a folder can hold a hundred thousand files: the dialog does not wait
        total = 0
        for p in paths:
            try:
                total += engine.count_tree(p, closed)[0]
            except OSError:
                pass
        return total
    kiteui.run_async(count, lambda total: closed.is_set() or facts.set_text(
        "%s · %s · %s" % (items, names.format_size(total), where)), lambda _e: None)
    area.pack_start(kiteui.section_label("Name"), False, False, 0)
    state = {"fmt": "zip"}
    entry = Gtk.Entry(text=names.shown(archive.default_archive_name(paths, "zip")), activates_default=True)
    kiteui.add_class(entry, "kite-field")
    area.pack_start(entry, False, False, 0)
    area.pack_start(kiteui.section_label("Kind"), False, False, 0)

    def changed(fmt):
        old_ext = dict((f, e) for f, e, _l in archive.FORMATS)[state["fmt"]]
        new_ext = dict((f, e) for f, e, _l in archive.FORMATS)[fmt]
        text = entry.get_text()
        if text.endswith(old_ext):
            entry.set_text(text[:-len(old_ext)] + new_ext)
        state["fmt"] = fmt
    pills = kiteui.pill_group([(f, l) for f, _e, l in archive.FORMATS], changed, "zip")
    pills.set_halign(Gtk.Align.START)
    area.pack_start(pills, False, False, 0)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = d.add_button("Compress", Gtk.ResponseType.OK)
    _enter_submits(entry, d, ok)
    kiteui.add_class(ok, "suggested-action")
    d.set_default_response(Gtk.ResponseType.OK)
    entry.connect("changed", lambda *_: ok.set_sensitive(names.valid_name(entry.get_text()) is None))
    d.show_all()
    entry.grab_focus()
    entry.select_region(0, len(archive.archive_stem(entry.get_text())))
    r = d.run()
    name = entry.get_text()
    d.destroy()
    if r != Gtk.ResponseType.OK or names.valid_name(name) is not None:
        return None
    ext = dict((f, e) for f, e, _l in archive.FORMATS)[state["fmt"]]
    if not name.lower().endswith(ext) and names.valid_name(name + ext) is None:
        name += ext             # without it nothing would know the file for an archive
    return os.path.join(folder, name), state["fmt"]


# ------------------------------------------------------- archive contents ---

def _entry_icon(name, is_dir):
    if is_dir:
        return "folder"
    try:
        guessed, _uncertain = Gio.content_type_guess(name, None)
        return Gio.content_type_get_generic_icon_name(guessed) or "text-x-generic"
    except (GLib.Error, TypeError):
        return "text-x-generic"


def archive_contents(parent, path, entries, extract_here, extract_to):
    """What is inside an archive, read-only, as Explorer opens a zip: folders
    that open, each file's icon, size and date (A4-30); Extract here and
    Extract to. ENTRIES is archive.list_details() (or plain names)."""
    if entries and isinstance(entries[0], str):
        entries = [{"name": e, "size": 0, "dir": e.endswith("/"), "mtime": 0.0} for e in entries]
    d, area = _dialog(parent, "Archive", 600)
    area.pack_start(kiteui.label(names.base(path), "kite-title", "small", wrap=True), False, False, 0)
    files, folders, size = archive.summary(entries)
    words = "%d file%s" % (files, "" if files == 1 else "s")
    if folders:
        words += " in %d folder%s" % (folders, "" if folders == 1 else "s")
    if size:
        words += " · %s unpacked" % names.format_size(size)
    area.pack_start(kiteui.label(words, "kite-muted"), False, False, 0)
    # icon name, name, size text, date text, size (for sorting), is a folder
    store = Gtk.TreeStore(str, str, str, str, GObject.TYPE_INT64, bool)

    budget = [5000]                                 # rows at most: a huge archive stays quick

    def add(parent_iter, nodes):
        for node in nodes:
            if budget[0] <= 0:
                return
            budget[0] -= 1
            it = store.append(parent_iter, [_entry_icon(node["name"], node["dir"]), names.shown(node["name"]),
                                            names.format_size(node["size"]) if (node["size"] or not node["dir"])
                                            else "", names.format_date(node["mtime"]) if node["mtime"] else "",
                                            int(node["size"]), node["dir"]])
            add(it, node["children"])
    add(None, archive.build_tree(entries))
    tree = Gtk.TreeView(model=store, headers_visible=True, enable_tree_lines=False)
    kiteui.add_class(tree, "kite-files-list")
    name_col = Gtk.TreeViewColumn("Name")
    picture = Gtk.CellRendererPixbuf(stock_size=Gtk.IconSize.LARGE_TOOLBAR)
    name_col.pack_start(picture, False)
    name_col.add_attribute(picture, "icon-name", 0)       # column 0: a themed name
    cell = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.MIDDLE)
    name_col.pack_start(cell, True)
    name_col.add_attribute(cell, "text", 1)
    name_col.set_expand(True)
    name_col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)     # or a long name pushes the dates out of sight
    name_col.set_fixed_width(160)
    name_col.set_sort_column_id(1)
    tree.append_column(name_col)
    for title, column, sort in (("Size", 2, 4), ("Modified", 3, 3)):
        right = Gtk.CellRendererText(xalign=1.0 if column == 2 else 0.0, xpad=10)
        col = Gtk.TreeViewColumn(title, right, text=column)
        col.set_sort_column_id(sort)
        tree.append_column(col)
    tree.set_expander_column(name_col)
    if store.iter_n_children(None) == 1:            # one folder at the top: open it
        tree.expand_row(Gtk.TreePath.new_first(), False)
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.set_size_request(-1, 320)
    scroller.add(tree)
    frame = Gtk.Box()
    kiteui.add_class(frame, "kite-card", "kite-files-chooser")
    frame.pack_start(scroller, True, True, 0)
    area.pack_start(frame, True, True, 0)
    d.add_button("Close", 0)
    d.add_button("Extract to…", 1)
    kiteui.add_class(d.add_button("Extract here", 2), "suggested-action")
    d.set_default_response(2)
    d.show_all()
    # the dates are measured after the names have taken their room: share it out again
    GLib.idle_add(lambda: (tree.columns_autosize(), False)[1])
    r = d.run()
    d.destroy()
    if r == 2:
        extract_here()
    elif r == 1:
        extract_to()
