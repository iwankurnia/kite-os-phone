"""KiteOS Notes dialogs: a new notebook (and its paper later), export, and
settings; and the round colour and width buttons of the tool bar."""
import math
import os

from gi.repository import Gdk, GLib, Gtk

import kiteui

from . import model, prefs, render

PATTERN_NAMES = (("blank", "Blank"), ("lined", "Lined"), ("grid", "Squared"), ("dotted", "Dotted"))
PAPER_COLOUR_NAMES = (("white", "White"), ("cream", "Cream"), ("grey", "Grey"), ("dark", "Dark"))


# ---------------------------------------------------------------- tool bar --
def colour_dot(colour, chosen, callback, size=26):
    """A round button showing COLOUR, ringed when CHOSEN."""
    button = Gtk.Button()
    kiteui.add_class(button, "kite-notes-dot", "flat")
    button.set_tooltip_text(prefs.COLOUR_NAMES.get(colour, colour))
    area = Gtk.DrawingArea()
    area.set_size_request(size, size)
    rgb = render.hex_rgb(colour)

    def draw(widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        cx, cy = w / 2, h / 2
        cr.set_source_rgb(*rgb)
        cr.arc(cx, cy, size / 2 - 5, 0, 2 * math.pi)
        cr.fill()
        # a faint ring in the text colour: black shows on a dark bar, white on a light one
        fg = widget.get_style_context().get_color(widget.get_state_flags())
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.28)
        cr.set_line_width(1)
        cr.arc(cx, cy, size / 2 - 5, 0, 2 * math.pi)
        cr.stroke()
        if chosen:
            accent = widget.get_style_context().lookup_color("theme_selected_bg_color")
            cr.set_source_rgba(*((accent[1].red, accent[1].green, accent[1].blue, 1) if accent[0] else (0.2, 0.45, 0.9, 1)))
            cr.set_line_width(2)
            cr.arc(cx, cy, size / 2 - 1.5, 0, 2 * math.pi)
            cr.stroke()
        return False
    area.connect("draw", draw)
    button.add(area)
    button.connect("clicked", lambda *_: callback())
    return button


# ---------------------------------------------------------------- helpers --
def _dialog(parent, title, width=460):
    dialog = Gtk.Dialog(transient_for=parent, modal=True, title=title)
    kiteui.add_class(dialog, "kite-notes-dialog")
    kiteui.dialog_look(dialog)
    dialog.set_default_size(width, -1)
    dialog.set_resizable(False)
    area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    for m in ("top", "bottom", "start", "end"):
        getattr(area, "set_margin_" + m)(20)
    # on a small screen, or with large text, the fields scroll and the buttons stay in sight
    room = kiteui.let_go(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER))
    room.set_propagate_natural_width(True)
    room.set_propagate_natural_height(True)
    room.set_max_content_height(max(200, kiteui.fit_to_screen(width, 2000, parent)[1] - 120))
    room.add(area)
    dialog.get_content_area().pack_start(room, True, True, 0)
    area.pack_start(kiteui.label(title, "kite-dialog-title"), False, False, 0)
    return dialog, area


def _field(label_text, widget):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.pack_start(kiteui.label(label_text, "kite-notes-field-label"), False, False, 0)
    widget.get_accessible().set_name(label_text)
    box.pack_start(widget, False, False, 0)
    return box


# ---------------------------------------------------------------- notebook --
def notebook_dialog(parent, nb):
    """A new notebook (NB None) or the paper and cover of NB. Returns
    {"title", "paper", "cover"} or None. The paper size and orientation are
    the whole notebook's; the pattern is every page's unless a page has its
    own (page menu)."""
    new = nb is None
    data = nb.data if nb else {"title": "", "paper": model.default_paper(), "cover": model.COVERS[0]}
    paper = dict(data.get("paper") or model.default_paper())
    is_pdf = bool(nb and nb.data.get("pdf"))
    dialog, area = _dialog(parent, "New notebook" if new else "Paper and cover")

    title = Gtk.Entry(text=nb.title if nb else "")      # (an encrypted notebook's name is not in data["title"])
    title.set_placeholder_text("Untitled")
    kiteui.add_class(title, "kite-field")
    title.set_activates_default(True)
    area.pack_start(_field("Name", title), False, False, 0)

    sizes = Gtk.ComboBoxText()
    for name in model.PAPER_NAMES:
        if name == "custom":
            sizes.append(name, "Custom size")
        else:
            w, h = model.PAPER_SIZES[name]
            sizes.append(name, "%s  (%s × %s mm)" % (name, ("%g" % w), ("%g" % h)))
    sizes.set_active_id(paper.get("size", "A4"))
    custom = Gtk.Box(spacing=8)
    cw, ch = model.paper_size_mm(dict(paper, orientation="portrait")) if paper.get("size") == "custom" else (210, 297)
    width_spin = Gtk.SpinButton.new_with_range(model.CUSTOM_MIN_MM, model.CUSTOM_MAX_MM, 1)
    height_spin = Gtk.SpinButton.new_with_range(model.CUSTOM_MIN_MM, model.CUSTOM_MAX_MM, 1)
    width_spin.set_value(round(cw))
    height_spin.set_value(round(ch))
    custom.pack_start(width_spin, False, False, 0)
    custom.pack_start(kiteui.label("×"), False, False, 0)
    custom.pack_start(height_spin, False, False, 0)
    custom.pack_start(kiteui.label("mm", "kite-muted"), False, False, 0)
    size_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    size_box.pack_start(sizes, False, False, 0)
    size_box.pack_start(custom, False, False, 0)
    orientation = kiteui.pill_group([("portrait", "Portrait"), ("landscape", "Landscape")],
                                    active=paper.get("orientation", "portrait"))
    orientation.set_halign(Gtk.Align.START)
    size_box.pack_start(orientation, False, False, 0)
    note = "Every page of the notebook has this size." if not is_pdf else \
        "The pages of the PDF keep their own size; pages you add take the first page's."
    size_box.pack_start(kiteui.label(note, "kite-muted", wrap=True), False, False, 0)
    size_field = _field("Paper size", size_box)
    area.pack_start(size_field, False, False, 0)
    size_field.set_sensitive(not is_pdf)

    pattern = kiteui.pill_group(list(PATTERN_NAMES), active=paper.get("pattern", "lined"))
    pattern.set_halign(Gtk.Align.START)
    area.pack_start(_field("Pattern", pattern), False, False, 0)
    colours = {v: k for k, v in model.PAPER_COLOURS.items()}
    paper_colour = kiteui.pill_group(list(PAPER_COLOUR_NAMES), active=colours.get(paper.get("colour"), "white"))
    paper_colour.set_halign(Gtk.Align.START)
    area.pack_start(_field("Paper colour", paper_colour), False, False, 0)

    chosen = {"cover": data.get("cover") or model.COVERS[0]}
    dots = Gtk.Box(spacing=4)

    def fill_dots():
        for child in dots.get_children():
            dots.remove(child)
        for colour in model.COVERS:
            dots.pack_start(colour_dot(colour, colour == chosen["cover"], lambda c=colour: pick(c)), False, False, 0)
        dots.show_all()

    def pick(colour):
        chosen["cover"] = colour
        fill_dots()
    fill_dots()
    area.pack_start(_field("Cover colour", dots), False, False, 0)

    def size_changed(*_a):
        custom.set_visible(sizes.get_active_id() == "custom")
    sizes.connect("changed", size_changed)

    password_value = None
    protect = None
    lock_box = None
    if new:
        from . import crypt
        protect = Gtk.CheckButton(label="Encrypt it with a password")
        area.pack_start(protect, False, False, 0)
        lock_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        password_value, _fields = _password_pair(lock_box)
        lock_box.pack_start(kiteui.label(FORGOTTEN, "kite-muted", wrap=True), False, False, 0)
        area.pack_start(lock_box, False, False, 0)
        if not crypt.available():
            protect.set_sensitive(False)
            protect.set_tooltip_text("Needs the python3-cryptography package")
        protect.connect("toggled", lambda b: lock_box.set_visible(b.get_active()))
    error = kiteui.label("", "kite-notes-error", wrap=True)
    area.pack_start(error, False, False, 0)

    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = dialog.add_button("Create" if new else "Save", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    size_changed()
    error.hide()
    if lock_box is not None:
        lock_box.hide()
    password = None
    while True:
        answer = dialog.run()
        if answer != Gtk.ResponseType.OK or protect is None or not protect.get_active():
            break
        password, problem = password_value()
        if not problem:
            break
        error.set_text(problem)
        error.show()
    result = None
    if answer == Gtk.ResponseType.OK:
        new_paper = dict(paper)
        new_paper.update({"size": sizes.get_active_id(), "orientation": orientation.get_active_id(),
                          "pattern": pattern.get_active_id(),
                          "colour": model.PAPER_COLOURS[paper_colour.get_active_id()]})
        if new_paper["size"] == "custom":
            new_paper["w"] = int(width_spin.get_value() * model.UNIT)
            new_paper["h"] = int(height_spin.get_value() * model.UNIT)
        result = {"title": title.get_text().strip() or "Untitled", "paper": model.check_paper(new_paper),
                  "cover": chosen["cover"], "password": password}
    dialog.destroy()
    return result


# ---------------------------------------------------------------- passwords --
MIN_PASSWORD = 8
PLACE = "this computer"                 # where the notes are, in words (a phone has its own: kitemedia/notes.py)
FORGOTTEN = ("If you forget the password, nobody can open this notebook again: "
             "there is no way to recover it.")


def _password_entry(placeholder):
    entry = Gtk.Entry(visibility=False, activates_default=True)
    entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
    entry.set_placeholder_text(placeholder)
    kiteui.add_class(entry, "kite-field")
    entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
    entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Show the password")

    def eye(e, _pos, _event):
        shown = not e.get_visibility()
        e.set_visibility(shown)
        e.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY,
                                  "view-conceal-symbolic" if shown else "view-reveal-symbolic")
    entry.connect("icon-press", eye)
    return entry


def ask_password(parent, title, error=None):
    """The password of an encrypted notebook, or None."""
    dialog, area = _dialog(parent, title, width=420)
    area.pack_start(kiteui.label("Type its password. It stays open until you close Notes or lock it.",
                                 "kite-muted", wrap=True), False, False, 0)
    entry = _password_entry("Password")
    area.pack_start(entry, False, False, 0)
    if error:
        area.pack_start(kiteui.label(error, "kite-notes-error", wrap=True), False, False, 0)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = dialog.add_button("Open", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    entry.grab_focus()
    answer = dialog.run()
    result = entry.get_text() if answer == Gtk.ResponseType.OK else None
    dialog.destroy()
    return result


def _password_pair(area):
    """Two password fields and their check; returns a function giving the
    password or an error text."""
    first = _password_entry("Password (at least %d characters)" % MIN_PASSWORD)
    second = _password_entry("The same password again")
    area.pack_start(first, False, False, 0)
    area.pack_start(second, False, False, 0)

    def value():
        a, b = first.get_text(), second.get_text()
        if len(a) < MIN_PASSWORD:
            return None, "The password needs at least %d characters." % MIN_PASSWORD
        if a != b:
            return None, "The two passwords are not the same."
        return a, None
    return value, (first, second)


def new_password(parent, title, change=False, synced=False):
    """A new password for a notebook (to encrypt it, or to change it), or None."""
    dialog, area = _dialog(parent, ("New password for “%s”" if change else "Encrypt “%s”") % title, width=460)
    words = ("Its pages, title, pictures and PDFs are encrypted with this password, on %s "
             "and in your repository." % PLACE if not change else
             "The notebook is encrypted again with the new password; the old one stops working.")
    area.pack_start(kiteui.label(words, wrap=True), False, False, 0)
    value, fields = _password_pair(area)
    area.pack_start(kiteui.label(FORGOTTEN, "kite-muted", wrap=True), False, False, 0)
    if synced and not change:
        area.pack_start(kiteui.label("Versions saved before now stay readable in the repository's history. "
                                     "To remove those, start a new repository.", "kite-muted", wrap=True),
                        False, False, 0)
    error = kiteui.label("", "kite-notes-error", wrap=True)
    area.pack_start(error, False, False, 0)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = dialog.add_button("Change password" if change else "Encrypt", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    error.hide()
    fields[0].grab_focus()
    while True:
        if dialog.run() != Gtk.ResponseType.OK:
            dialog.destroy()
            return None
        password, problem = value()
        if problem:
            error.set_text(problem)
            error.show()
            continue
        dialog.destroy()
        return password


# ---------------------------------------------------------------- export --
def export_dialog(parent, nb, chosen=None):
    """Export pages of NB as one PDF or PNG pictures: the page in view, the
    pages ticked here, or the whole notebook."""
    from . import export
    dialog, area = _dialog(parent, "Export “%s”" % nb.title, width=560)
    fmt = kiteui.pill_group([("pdf", "PDF"), ("png", "PNG pictures")], active="pdf")
    fmt.set_halign(Gtk.Align.START)
    area.pack_start(_field("Format", fmt), False, False, 0)

    which = kiteui.pill_group([("current", "This page"), ("pick", "Choose pages"), ("all", "Whole notebook")],
                              active="current" if chosen else "all")
    which.set_halign(Gtk.Align.START)
    area.pack_start(_field("Pages", which), False, False, 0)

    flow = Gtk.FlowBox()
    flow.set_selection_mode(Gtk.SelectionMode.NONE)
    flow.set_max_children_per_line(8)
    flow.set_column_spacing(8)
    flow.set_row_spacing(8)
    ticks = {}
    for number, pid in enumerate(nb.page_ids, 1):
        tick = Gtk.CheckButton(label=str(number))
        tick.set_active(bool(chosen) and pid in chosen)
        w_mm, h_mm = nb.size_mm(pid)
        area_thumb = Gtk.DrawingArea()
        area_thumb.set_size_request(60, int(60 * min(1.6, h_mm / w_mm)))

        def draw(widget, cr, pid=pid, w_mm=w_mm):
            render.draw_page(cr, nb, pid, 60 / w_mm)
            return False
        area_thumb.connect("draw", draw)
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        cell.pack_start(area_thumb, False, False, 0)
        cell.pack_start(tick, False, False, 0)
        ticks[pid] = tick
        flow.add(cell)
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroll.set_min_content_height(170)
    scroll.set_max_content_height(260)
    scroll.set_propagate_natural_height(True)
    kiteui.let_go(scroll).add(flow)
    area.pack_start(scroll, False, False, 0)

    pattern = Gtk.CheckButton(label="Include the paper's lines, squares or dots")
    pattern.set_active(True)
    area.pack_start(pattern, False, False, 0)
    dpi = kiteui.pill_group([("150", "Screen (150 dpi)"), ("300", "Print (300 dpi)")], active="150")
    dpi.set_halign(Gtk.Align.START)
    dpi_field = _field("Picture quality", dpi)
    area.pack_start(dpi_field, False, False, 0)
    error = kiteui.label("", "kite-notes-error", wrap=True)
    area.pack_start(error, False, False, 0)

    def refresh(*_a):
        scroll.set_visible(which.get_active_id() == "pick")
        dpi_field.set_visible(fmt.get_active_id() == "png")
        error.hide()
    for group in (fmt, which):
        for button in group.get_children():
            button.connect("toggled", refresh)

    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = dialog.add_button("Export…", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    refresh()
    while True:
        if dialog.run() != Gtk.ResponseType.OK:
            dialog.destroy()
            return None
        mode = which.get_active_id()
        if mode == "current":
            pages = [p for p in (chosen or [])[:1] if p in nb.page_ids] or nb.page_ids[:1]
        elif mode == "pick":
            pages = [p for p in nb.page_ids if ticks[p].get_active()]
        else:
            pages = list(nb.page_ids)
        if not pages:
            error.set_text("Tick at least one page.")
            error.show()
            continue
        break
    kind = fmt.get_active_id()
    with_pattern = pattern.get_active()
    resolution = int(dpi.get_active_id())
    dialog.destroy()

    safe = "".join(c if c not in '/\\:*?"<>|' else "-" for c in nb.title).strip() or "Notes"
    if kind == "png" and len(pages) > 1:
        chooser = Gtk.FileChooserNative.new("Choose a folder for the pictures", parent,
                                            Gtk.FileChooserAction.SELECT_FOLDER, "Export here", "Cancel")
    else:
        chooser = Gtk.FileChooserNative.new("Export", parent, Gtk.FileChooserAction.SAVE, "Export", "Cancel")
        chooser.set_do_overwrite_confirmation(True)
        if kind == "png":
            number = nb.page_ids.index(pages[0]) + 1
            chooser.set_current_name("%s - page %d.png" % (safe, number))
        else:
            chooser.set_current_name(safe + ".pdf")
    docs = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS)
    if docs and os.path.isdir(docs):
        chooser.set_current_folder(docs)
    if chooser.run() != Gtk.ResponseType.ACCEPT:
        chooser.destroy()
        return None
    target = chooser.get_filename()
    chooser.destroy()
    as_typed = target

    def chooser_named(path):
        return path == as_typed
    if kind == "pdf" and not target.lower().endswith(".pdf"):
        target += ".pdf"
    if kind == "png" and len(pages) == 1 and not target.lower().endswith(".png"):
        target += ".png"
    if (kind == "pdf" or len(pages) == 1) and not chooser_named(target) and os.path.exists(target):
        # the ending was added after the chooser's own overwrite question
        if not kiteui.confirm(parent, "Replace “%s”?" % os.path.basename(target), "A file with that name is already there.",
                              ok="Replace", destructive=True):
            return None

    # the export thread works on its own copy: Lock now, or the next stroke,
    # cannot change what it is drawing half-way
    import copy as _copy
    own = model.Notebook(nb.path, _copy.deepcopy(nb.data))
    own.codec = nb.codec
    own.moved = dict(nb.moved)
    own.pages = {pid: _copy.deepcopy(nb.page(pid)) for pid in pages}
    own.damaged = dict(nb.damaged)              # those say so, as on the screen

    def work():
        if kind == "pdf":
            export.export_pdf(own, pages, target, pattern=with_pattern)
            return [target]
        return export.export_png(own, pages, target, dpi=resolution, pattern=with_pattern)

    parent._say_working("Exporting…")

    def done(files):
        parent._show_sync()
        _notify_exported(parent, files, target)

    def failed(e):
        parent._show_sync()
        kiteui.message(parent, "Couldn't export", str(e), error=True)
    kiteui.run_async(work, done, failed)
    return target


def _notify_exported(parent, files, where):
    count = len(files)
    words = "Exported" if where.lower().endswith(".pdf") else "Exported %d page%s" % (count, "" if count == 1 else "s")
    from gi.repository import Gio, GLib
    note = Gio.Notification.new(words)
    note.set_body(GLib.markup_escape_text(os.path.basename(where.rstrip(os.sep)) or where))
    app = parent.get_application()
    if app is not None:
        app.send_notification("kite-notes-export", note)


# ---------------------------------------------------------------- settings --
def settings_dialog(parent, folder, sync_on, status):
    """Where notebooks are kept, and whether a git folder syncs. Returns
    (folder, sync_on) or None."""
    from . import sync
    dialog, area = _dialog(parent, "Notes settings", width=520)
    state = {"folder": folder}
    where = kiteui.label(folder, wrap=True, selectable=True)
    change = kiteui.pill_button("Change…")
    row = Gtk.Box(spacing=12)
    row.pack_start(where, True, True, 0)
    row.pack_end(change, False, False, 0)
    area.pack_start(_field("Notes folder", row), False, False, 0)
    explain = kiteui.label("", "kite-muted", wrap=True)
    area.pack_start(explain, False, False, 0)
    switch = Gtk.CheckButton(label="Commit every save and push it when you stop writing")
    switch.set_active(sync_on)
    area.pack_start(switch, False, False, 0)

    def describe():
        root = sync.repo_root(state["folder"])
        if root:
            remote = status.get("remote") if state["folder"] == folder else None
            text = ("This folder is in a git repository (%s). Every save is a commit; the push follows "
                    "30 seconds after you stop writing, and when you close a notebook. Git uses the "
                    "sign-in this computer already has (an SSH key, gh or a saved password)." % (remote or root))
        else:
            text = ("This folder is not in a git repository: notebooks are saved on this computer only. "
                    "To sync them, clone a private repository (GitHub, GitLab or any git server) and "
                    "choose that folder here.")
        explain.set_text(text)
        switch.set_visible(bool(root))
        where.set_text(state["folder"])

    def choose(*_a):
        chooser = Gtk.FileChooserNative.new("Choose the notes folder", dialog, Gtk.FileChooserAction.SELECT_FOLDER,
                                            "Choose", "Cancel")
        if os.path.isdir(state["folder"]):
            chooser.set_current_folder(state["folder"])
        if chooser.run() == Gtk.ResponseType.ACCEPT:
            state["folder"] = chooser.get_filename()
            describe()
        chooser.destroy()
    change.connect("clicked", choose)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = dialog.add_button("Save", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    dialog.show_all()
    describe()
    answer = dialog.run()
    result = (state["folder"], switch.get_active()) if answer == Gtk.ResponseType.OK else None
    dialog.destroy()
    return result
