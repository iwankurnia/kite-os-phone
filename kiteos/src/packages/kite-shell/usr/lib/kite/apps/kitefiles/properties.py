"""Files > Properties, as Windows 11's File Explorer has it: tabs, and most
of what they show can be changed, kept until OK or Apply.

  General    icon, name (renames), type, Opens with + Change..., location,
             size, size on disk, what a folder holds, created / modified /
             opened, Read-only and Hidden (tri-state for several items)
  Security   owner and group, access for owner / group / everyone else,
             Allow running as a program, Apply to everything inside;
             an item that is not yours asks for an administrator's password
             (pkexec /usr/lib/kite/kite-file-access, one question per Apply)
  Details    a picture's size and camera, a song's or video's tags and
             streams, a PDF's title and pages; music tags can be changed
  Shortcut   a link's target; an app launcher's name, command, icon...
  Customise  a folder's icon (GIO metadata, as other Linux file managers)

Several items get General alone, as on Windows. What is slow (sizes, the
details of a media file, the changes themselves) runs off the main loop."""
import grp
import hashlib
import json
import os
import pwd
import stat
import subprocess
import threading

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

import kitepic  # noqa: E402
import kiteui  # noqa: E402

from . import attrs, engine, mediainfo, names, places  # noqa: E402

HELPER = os.environ.get("KITE_FILE_ACCESS", "/usr/lib/kite/kite-file-access")
WIDTH = 470
PAGE_HEIGHT = 500               # the tallest page scrolls past this: fits 1366 x 768
CUSTOM_ICON = "metadata::custom-icon"
CUSTOM_ICON_NAME = "metadata::custom-icon-name"


def custom_icon(path):
    """A folder's own icon (Customise), or None."""
    try:
        info = Gio.File.new_for_path(path).query_info(CUSTOM_ICON + "," + CUSTOM_ICON_NAME,
                                                     Gio.FileQueryInfoFlags.NONE, None)
    except GLib.Error:
        return None
    return kiteui.custom_folder_icon(info)


def _user_name(uid):
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def _group_name(gid):
    try:
        return grp.getgrgid(gid).gr_name
    except KeyError:
        return str(gid)


def _people():
    """The accounts a file can be given to: people (uid 1000-59999), then
    root."""
    out = sorted((p.pw_name for p in pwd.getpwall() if 1000 <= p.pw_uid < 60000), key=str.casefold)
    return out + ["root"]


def _my_groups():
    return sorted({_group_name(g) for g in os.getgroups()} | {_group_name(os.getegid())}, key=str.casefold)


def _all_groups():
    mine = _my_groups()
    rest = sorted((g.gr_name for g in grp.getgrall() if g.gr_name not in mine), key=str.casefold)
    return mine + rest


def _combo(items, active, sensitive=True):
    """A drop-down of (id, words); ACTIVE chosen."""
    combo = Gtk.ComboBoxText()
    kiteui.add_class(combo, "kite-drop")
    for item_id, words in items:
        combo.append(item_id, words)
    combo.set_active_id(active)
    combo.set_sensitive(sensitive)
    combo.set_halign(Gtk.Align.START)
    combo.set_size_request(210, -1)
    return combo


def _field(text, sensitive=True, width=24):
    entry = Gtk.Entry(text=text or "")
    kiteui.add_class(entry, "kite-field")
    entry.set_width_chars(width)
    entry.set_sensitive(sensitive)
    return entry


def _tri_check(label, states):
    """A tick for several items: ticked, clear, or a dash when they differ
    (Windows' third state; a click makes it ticked or clear for all)."""
    check = Gtk.CheckButton(label=label)
    on = [s for s in states if s]
    check.set_active(bool(on))
    check.set_inconsistent(0 < len(on) < len(states))
    check.start = None if check.get_inconsistent() else bool(on)

    def toggled(c):
        if c.get_inconsistent():                 # mixed, clicked: ticked for all, as Windows
            c.set_inconsistent(False)
            if not c.get_active():
                c.set_active(True)               # toggles again; the handler above runs once more
    check.connect("toggled", toggled)
    return check


def _tri_value(check):
    """None (left mixed) or True/False."""
    return None if check.get_inconsistent() else check.get_active()


class Row:
    """One line of an InfoCard: TITLE on the left, and on the right the text
    SUBTITLE or the widget CONTROL (with NOTE under it)."""

    def __init__(self, title, subtitle=None, control=None, note=None):
        self.title, self.subtitle, self.control, self.note = title, subtitle, control, note
        self.parts = []
        self.value = None

    def set_subtitle(self, text):
        if self.value is not None:
            self.value.set_text(names.shown(text or ""))

    def set_visible(self, on):
        for w in self.parts:
            w.set_visible(on)

    def hide(self):
        self.set_visible(False)


class InfoCard(Gtk.Grid):
    """Windows' Properties look in a KiteOS card: each fact on one line, its
    name in the left column, the value (or what changes it) on the right."""

    def __init__(self, keys=None):
        super().__init__(column_spacing=18, row_spacing=10)
        self.n = 0
        self.keys = keys                       # a SizeGroup: one left column across a page's cards
        self.frame = kiteui.card_box(self, 14)

    def add_row(self, row):
        key = kiteui.label(row.title, "kite-muted")
        if self.keys is not None:
            self.keys.add_widget(key)
        if row.control is None:
            value = kiteui.label(names.shown(row.subtitle or ""), wrap=True, selectable=True)
            value.set_max_width_chars(40)       # a long path wraps, the dialog keeps its width
            value.set_can_focus(False)          # selectable with the pointer, no tab stop
            row.value = value
            key.set_valign(Gtk.Align.START)
        else:
            value = row.control
            if isinstance(value, (Gtk.ComboBox, Gtk.Entry)):
                value.get_accessible().set_name(row.title)
            key.set_valign(Gtk.Align.CENTER if row.note is None else Gtk.Align.START)
            if row.note:
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                col.pack_start(value, False, False, 0)
                col.pack_start(kiteui.label(row.note, "kite-muted", "kite-small", wrap=True), False, False, 0)
                value = col
        value.set_hexpand(True)
        self.attach(key, 0, self.n, 1, 1)
        self.attach(value, 1, self.n, 1, 1)
        self.n += 1
        row.parts = [key, value]
        return row


class Plan:
    """What one Apply does. USER: [(what, fn)] run as you, off the main loop;
    ROOT: changes for kite-file-access (one password); RENAME: (old, new)
    done last; RELOAD: the folder view shows something new."""

    def __init__(self):
        self.user = []
        self.root = []
        self.rename = None
        self.reload = False

    def __bool__(self):
        return bool(self.user or self.root or self.rename)


# ================================================================= dialog ===

class Properties(Gtk.Dialog):
    def __init__(self, parent, entries, renamed=None):
        super().__init__(transient_for=parent, modal=False, title="Properties")
        kiteui.add_class(self, "kite-files-dialog", "kite-files-properties")
        kiteui.dialog_look(self)
        self.set_default_size(WIDTH, -1)
        self.set_resizable(False)
        self.files_window = parent
        self.renamed = renamed
        self.entries = entries
        self.cancel = threading.Event()
        self.busy = False
        self.pages = []
        area = self.get_content_area()
        area.set_spacing(12)
        for m in ("top", "bottom", "start", "end"):
            getattr(area, "set_margin_" + m)(18)
        self.tab_slot = Gtk.Box()
        self.tab_slot.set_halign(Gtk.Align.CENTER)
        area.pack_start(self.tab_slot, False, False, 0)
        self.stack = Gtk.Stack(homogeneous=True, transition_type=Gtk.StackTransitionType.NONE)
        area.pack_start(self.stack, True, True, 0)

        ok = self.add_button("OK", Gtk.ResponseType.OK)
        kiteui.add_class(ok, "suggested-action")
        self.cancel_button = self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.apply_button = self.add_button("Apply", Gtk.ResponseType.APPLY)
        self.ok_button = ok
        self.connect("response", self._response)
        self.connect("destroy", lambda *_: self.cancel.set())
        self.connect("key-press-event", self._key)
        first = entries[0] if len(entries) == 1 else None
        shortcut = first is not None and os.path.isabs(first.path) and \
            (first.is_link or attrs.is_launcher(first.path))
        self._build("shortcut" if shortcut else "general")      # a shortcut opens on its own tab, as there
        ok.grab_focus()
        self.present()

    # ------------------------------------------------------------ pages --
    @property
    def editable(self):
        """Changes are offered only for items on this computer's own disks
        (not the Trash, a network place or /proc)."""
        return all(os.path.isabs(e.path) and e.trash_item is None and not places.on_pseudo(e.path)
                   and os.path.lexists(e.path) for e in self.entries)

    def _build(self, tab):
        for child in self.tab_slot.get_children() + self.stack.get_children():
            child.destroy()
        self.cancel.set()
        self.cancel = threading.Event()
        self.pages = [GeneralPage(self)]
        if len(self.entries) == 1:
            e = self.entries[0]
            local = os.path.isabs(e.path) and e.trash_item is None
            if local and not places.on_pseudo(e.path):
                if e.is_link or attrs.is_launcher(e.path):
                    self.pages.append(ShortcutPage(self))      # Windows' order: General, Shortcut, ...
                self.pages.append(SecurityPage(self))
                if e.is_dir:
                    self.pages.append(CustomisePage(self))
                else:
                    self.pages.append(DetailsPage(self))
        for p in self.pages:
            scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          propagate_natural_height=True, max_content_height=PAGE_HEIGHT)
            p.box.set_margin_end(4)
            kiteui.let_go(scroller).add(p.box)
            self.stack.add_named(scroller, p.id)
        if len(self.pages) > 1:
            tabs = kiteui.pill_group([(p.id, p.title) for p in self.pages], self.stack.set_visible_child_name,
                                     tab if any(p.id == tab for p in self.pages) else "general")
            self.tab_slot.add(tabs)
            self.tabs = tabs
        self.show_all()
        names_ = [p.id for p in self.pages]
        self.stack.set_visible_child_name(tab if tab in names_ else "general")
        self.apply_button.set_visible(self.editable)
        self.cancel_button.set_visible(self.editable)
        self.apply_button.set_sensitive(False)
        for p in self.pages:
            p.shown()

    def changed(self, *_):
        if not self.busy:
            self.apply_button.set_sensitive(self.editable and self.valid())

    def valid(self):
        return all(p.valid() for p in self.pages)

    # ------------------------------------------------------------ apply --
    def _key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape and not self.busy:
            self.destroy()
            return True
        return False

    def _response(self, _d, response):
        if self.busy:
            return
        if response == Gtk.ResponseType.APPLY:
            self.apply(close=False)
        elif response == Gtk.ResponseType.OK:
            if self.editable and self.apply_button.get_sensitive():
                self.apply(close=True)
            else:
                self.destroy()
        else:
            self.destroy()

    def apply(self, close):
        if not self.valid():
            return
        plan = Plan()
        for p in self.pages:
            p.collect(plan)
        if not plan:
            if close:
                self.destroy()
            return
        self.busy = True
        for b in (self.ok_button, self.apply_button, self.cancel_button):
            b.set_sensitive(False)
        current = self.stack.get_visible_child_name()

        def work():
            errors = []
            for what, fn in plan.user:
                try:
                    fn()
                except Exception as e:      # noqa: BLE001 - every failure is told, none stops the rest
                    errors.append("%s: %s" % (what, getattr(e, "strerror", None) or str(e)))
            if plan.root:
                errors += _run_helper(plan.root)
            if plan.rename:
                old, new = plan.rename
                try:
                    engine.rename_item(old, new)
                    try:
                        attrs.rename_in_hidden_list(old, new)
                    except OSError:
                        pass
                except OSError as e:
                    errors.append("Rename: %s" % engine._message(e))
                    plan.rename = None
            return errors

        def done(errors):
            self.busy = False
            if plan.rename and self.renamed is not None:
                self.renamed(*plan.rename)
            if (plan.reload or plan.rename) and hasattr(self.files_window, "reload"):
                self.files_window.reload()
            if errors:
                kiteui.message(self, "Some changes could not be made", "\n".join(errors[:8]), error=True)
            if close and not errors:
                self.destroy()
                return
            if plan.rename:
                self.entries = [_entry(plan.rename[1])]
            else:
                self.entries = [_entry(e.path) for e in self.entries]
            for b in (self.ok_button, self.cancel_button):
                b.set_sensitive(True)
            self._build(current)

        kiteui.run_async(work, done, lambda e: done(["%s" % e]))


def _entry(path):
    from .view import Entry
    return Entry(path)


def _run_helper(changes):
    """Run the changes that need an administrator; [] or what went wrong."""
    if os.geteuid() == 0:
        cmd = [HELPER]
    else:
        cmd = ["pkexec", HELPER]
    try:
        r = subprocess.run(cmd, input=json.dumps(changes), capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return ["Owner and access: %s" % e]
    if r.returncode in (126, 127) and cmd[0] == "pkexec":
        return ["Owner and access: not changed (no administrator's password was given)"]
    if r.returncode != 0:
        return [line for line in r.stderr.splitlines() if line.strip()][:6] or \
            ["Owner and access: could not be changed"]
    return []


# ================================================================== pages ===

class Page:
    id = ""
    title = ""

    def __init__(self, dialog):
        self.d = dialog
        self.entries = dialog.entries
        self.entry = dialog.entries[0]
        self.can_edit = dialog.editable
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.keys = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self.build()

    def build(self):
        pass

    def shown(self):
        """After show_all: hide what starts hidden, start slow work."""

    def valid(self):
        return True

    def collect(self, plan):
        pass

    def changed(self, *_):
        self.d.changed()

    def card(self, heading=None):
        if heading:
            self.box.pack_start(kiteui.section_label(heading), False, False, 0)
        c = InfoCard(self.keys)
        self.box.pack_start(c.frame, False, False, 0)
        return c

    def mine(self, path):
        try:
            return os.geteuid() in (0, os.lstat(path).st_uid)
        except OSError:
            return False


def _head_icon(entry, size=48):
    from . import thumbs, view
    pix = None
    if entry.is_picture:
        thumb = thumbs.load(entry.path, size * kitepic.scale_of())
        pix = kitepic.surface(thumb, size) if thumb is not None else None
    if pix is None and entry.is_dir and os.path.isabs(entry.path):
        icon = custom_icon(entry.path)
        if icon is not None:
            pix = view.icons().get(icon, size)
    return Gtk.Image.new_from_surface(pix or view.icons().get(entry.gicon, size))


# ---------------------------------------------------------------- General --

class GeneralPage(Page):
    id, title = "general", "General"

    def build(self):
        many = len(self.entries) > 1
        head = Gtk.Box(spacing=14)
        self.name = None
        if many:
            head.pack_start(kiteui.icon_image("edit-select-all-symbolic", 40), False, False, 0)
            folders = sum(1 for e in self.entries if e.is_dir)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            col.set_valign(Gtk.Align.CENTER)
            col.pack_start(kiteui.label("%d items" % len(self.entries), "kite-title", "small"), False, False, 0)
            col.pack_start(kiteui.label(names.format_count(folders, len(self.entries) - folders), "kite-muted"),
                           False, False, 0)
            head.pack_start(col, True, True, 0)
        else:
            e = self.entry
            head.pack_start(_head_icon(e), False, False, 0)
            folder = os.path.dirname(e.path)
            renamable = self.can_edit and os.access(folder, os.W_OK | os.X_OK)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            col.set_valign(Gtk.Align.CENTER)
            self.name = _field(names.base(e.path) if os.path.isabs(e.path) else e.name, renamable, 28)
            self.name.set_hexpand(True)
            if not renamable:
                self.name.set_tooltip_text("You cannot rename it here")
            self.name.connect("changed", self._name_changed)
            self.name_hint = kiteui.label("", "kite-muted", "kite-small", wrap=True)
            col.pack_start(self.name, False, False, 0)
            col.pack_start(self.name_hint, False, False, 0)
            head.pack_start(col, True, True, 0)
        self.box.pack_start(head, False, False, 0)

        card = self.card()
        if many:
            kinds = {e.type_name for e in self.entries}
            card.add_row(Row("Type", ("All of type %s" % kinds.pop()) if len(kinds) == 1
                                    else "Multiple types"))
            folders_ = {os.path.dirname(e.path) for e in self.entries}
            card.add_row(Row("Location", ("All in %s" % folders_.pop()) if len(folders_) == 1
                                    else "Various folders"))
        else:
            e = self.entry
            if e.is_dir:
                kind = "Folder"
            else:
                ext = names.split_ext(e.name)[1]
                kind = "%s (%s)" % (e.type_name, ext) if ext else e.type_name
            if e.is_link:
                kind = "Link to a %s%s" % (kind[:1].lower(), kind[1:])
            card.add_row(Row("Type of file" if not e.is_dir else "Type", kind))
            if not e.is_dir and e.content_type:
                change = kiteui.pill_button("Change…", compact=True)
                change.set_sensitive(self.can_edit)
                change.connect("clicked", self._change_app)
                self.opens = kiteui.label(self._app_name(), ellipsize=True)
                line = Gtk.Box(spacing=10)
                line.pack_start(self.opens, True, True, 0)
                line.pack_end(change, False, False, 0)
                card.add_row(Row("Opens with", control=line))
            card.add_row(Row("Location", os.path.dirname(e.path) or e.path))
        self.size_row = card.add_row(Row("Size", "Counting…"))
        self.disk_row = card.add_row(Row("Size on disk", "Counting…"))
        self.contains_row = None
        if many or self.entry.is_dir:
            self.contains_row = card.add_row(Row("Contains", "Counting…"))

        if not many:
            times = self.card()
            created, modified, accessed = self._times(self.entry.path)
            times.add_row(Row("Created", created))
            times.add_row(Row("Modified", modified))
            times.add_row(Row("Accessed", accessed))

        # Attributes: Read-only and Hidden, as Windows' General tab
        stats = []
        for e in self.entries:
            try:
                stats.append(os.stat(e.path))
            except OSError:
                stats.append(None)
        self.ro = _tri_check("Read-only", [st is not None and attrs.read_only(stat.S_IMODE(st.st_mode))
                                           for st in stats])
        self.hidden = _tri_check("Hidden", [attrs.is_hidden(e.path) for e in self.entries])
        dot = [attrs.hidden_by_name(os.path.basename(e.path)) for e in self.entries]
        if all(dot):
            self.hidden.set_sensitive(False)
            self.hidden.set_tooltip_text("Hidden: its name starts with a dot")
        elif any(dot):
            self.hidden.set_tooltip_text("Names that start with a dot stay hidden")
        if not all(os.access(os.path.dirname(e.path), os.W_OK) for e in self.entries):
            self.hidden.set_sensitive(False)
            self.hidden.set_tooltip_text("Its folder cannot be changed")
        for c in (self.ro, self.hidden):
            if not self.can_edit:
                c.set_sensitive(False)
            c.connect("toggled", self._ticked)
        ticks = Gtk.Box(spacing=18)
        ticks.pack_start(self.ro, False, False, 0)
        ticks.pack_start(self.hidden, False, False, 0)
        attributes = self.card()
        attributes.add_row(Row("Attributes", control=ticks))
        # a folder's Read-only, as Windows asks: this folder only, or all inside
        self.scope = kiteui.pill_group([("one", "This folder only"), ("all", "And everything inside")],
                                       lambda _i: self.changed(), "one")
        self.scope.set_halign(Gtk.Align.START)
        self.scope_row = attributes.add_row(Row("Apply Read-only to", control=self.scope))

    def shown(self):
        self.scope_row.hide()
        if self.name is not None:
            self.name_hint.hide()
            name = self.name.get_text()
            if not self.entry.is_dir:
                self.name.select_region(0, len(names.split_ext(name)[0]))
        self._count()

    def _ticked(self, *_):
        any_dir = any(e.is_dir for e in self.entries)
        self.scope_row.set_visible(any_dir and _tri_value(self.ro) is not None
                                   and _tri_value(self.ro) != self.ro.start)
        self.changed()

    def _name_changed(self, *_):
        why = self._name_problem()
        self.name_hint.set_text(why or "")
        self.name_hint.set_visible(bool(why))
        self.changed()

    def _name_problem(self):
        if self.name is None:
            return None
        new = self.name.get_text()
        old = names.base(self.entry.path)
        why = names.valid_name(new)
        target = os.path.join(os.path.dirname(self.entry.path), new)
        if why is None and new != old and os.path.lexists(target) and not engine.same_entry(self.entry.path, target):
            why = "There is already something called “%s” here." % new
        return why

    def valid(self):
        return self._name_problem() is None

    def _app_name(self):
        ct = self.entry.content_type
        app = Gio.AppInfo.get_default_for_type(ct, False) if ct else None
        return app.get_display_name() if app else "No app chosen yet"

    def _change_app(self, _b):
        """Windows' Change...: choose the app for every file of this kind;
        it takes effect at once, as there."""
        from . import dialogs
        app = dialogs.choose_default_app(self.d, self.entry)
        if app is not None:
            self.opens.set_text(app.get_display_name())

    @staticmethod
    def _times(path):
        try:
            info = Gio.File.new_for_path(path).query_info("time::created,time::modified,time::access",
                                                          Gio.FileQueryInfoFlags.NONE, None)
        except GLib.Error:
            return "Unknown", "Unknown", "Unknown"

        def one(attr):
            return names.format_date_long(info.get_attribute_uint64(attr)) if info.has_attribute(attr) \
                else "Unknown"
        return one("time::created"), one("time::modified"), one("time::access")

    def _count(self):
        paths = [e.path for e in self.entries]
        cancel = self.d.cancel
        tops = len(paths)

        def done(result):
            if cancel.is_set():
                return
            files, folders, size, on_disk = result
            self.size_row.set_subtitle(names.format_bytes_exact(size))
            self.disk_row.set_subtitle(names.format_bytes_exact(on_disk))
            if self.contains_row is not None:
                if tops == 1:             # one folder: what is inside it, not itself
                    folders -= 1
                self.contains_row.set_subtitle(attrs.contains_words(files, folders))

        kiteui.run_async(lambda: attrs.tree_stats(paths, cancel), done, lambda e: None)

    def collect(self, plan):
        ro, hidden = _tri_value(self.ro), _tri_value(self.hidden)
        deep = self.scope.get_active_id() == "all"
        if ro is not None and ro != self.ro.start:
            for e in self.entries:
                recursive = e.is_dir and deep
                if self.mine(e.path) and not recursive:
                    plan.user.append(("Read-only “%s”" % e.name, _readonly_fn(e.path, ro, False)))
                elif self.mine(e.path):
                    plan.user.append(("Read-only “%s”" % e.name, _readonly_fn(e.path, ro, True)))
                else:
                    plan.root.append({"op": "readonly", "path": e.path, "on": ro, "recursive": recursive})
        if hidden is not None and hidden != self.hidden.start:
            for e in self.entries:
                plan.user.append(("Hidden “%s”" % e.name, lambda p=e.path: attrs.set_hidden(p, hidden)))
            plan.reload = True
        if self.name is not None:
            new = self.name.get_text()
            if new != names.base(self.entry.path):
                plan.rename = (self.entry.path, os.path.join(os.path.dirname(self.entry.path), new))


def _readonly_fn(path, on, recursive):
    def run():
        failed = attrs.change_modes(path, lambda old, _d: attrs.set_read_only(old, on), recursive=recursive)
        if failed:
            raise OSError("%d item%s could not be changed" % (failed, "" if failed == 1 else "s"))
    return run


# --------------------------------------------------------------- Security --

class SecurityPage(Page):
    id, title = "security", "Security"

    def build(self):
        e = self.entry
        try:
            self.st = os.stat(e.path)
        except OSError:
            self.st = None
            self.box.pack_start(kiteui.label("Its access cannot be read.", "kite-muted"), False, False, 0)
            return
        st = self.st
        self.mode = stat.S_IMODE(st.st_mode)
        self.is_dir = stat.S_ISDIR(st.st_mode)
        self.owner_was, self.group_was = _user_name(st.st_uid), _group_name(st.st_gid)
        obj = kiteui.label("Object name: %s" % names.shown(e.path), "kite-muted", wrap=True, selectable=True)
        obj.set_max_width_chars(50)
        obj.set_can_focus(False)
        self.box.pack_start(obj, False, False, 0)
        if e.is_link:
            self.box.pack_start(kiteui.banner("These belong to the item the link leads to."), False, False, 0)
        if not self.mine(e.path):
            self.box.pack_start(kiteui.banner("It belongs to %s. Changing it asks for an administrator's "
                                              "password." % self.owner_was), False, False, 0)
        who = self.card("Ownership")
        people = _people()
        if self.owner_was not in people:
            people.append(self.owner_was)
        me = _user_name(os.geteuid())
        self.owner = _combo([(p, p + (" (you)" if p == me else "")) for p in people], self.owner_was,
                            self.can_edit)
        who.add_row(Row("Owner", control=self.owner))
        groups = _all_groups()
        if self.group_was not in groups:
            groups.append(self.group_was)
        self.group = _combo([(g, g) for g in groups], self.group_was, self.can_edit)
        who.add_row(Row("Group", control=self.group))

        levels = attrs.FOLDER_LEVELS if self.is_dir else attrs.FILE_LEVELS
        access = self.card("Access")
        self.levels = []
        for (whose, shift), words in zip(attrs.WHO, ("Owner", "Group", "Everyone else")):
            now = attrs.level(self.mode, shift, self.is_dir)
            items = list(levels)
            if now == "special":
                items.append(("special", "Special (%s)" % names.format_mode(self.mode)[(6 - shift) // 3 * 3:
                                                                                         (6 - shift) // 3 * 3 + 3]))
            combo = _combo(items, now, self.can_edit)
            combo.connect("changed", self._access_changed)
            self.levels.append(combo)
            access.add_row(Row(words, control=combo))
        self.run = None
        if not self.is_dir:
            self.run = Gtk.CheckButton(label="Allow running as a program", active=attrs.runnable(self.mode),
                                       sensitive=self.can_edit)
            self.run.connect("toggled", self._access_changed)
            access.add_row(Row("Running", control=self.run))
        self.inside = None
        if self.is_dir:
            self.inside = Gtk.CheckButton(label="Apply to everything inside", active=False,
                                          sensitive=self.can_edit)
            self.inside.connect("toggled", self._access_changed)
            access.add_row(Row("Inside", control=self.inside,
                               note="Folders inside get the same owner, group and access; files the matching "
                                    "read or read-and-write access"))
        self.text = access.add_row(Row("Permissions", attrs.mode_text(self.mode)))
        self.owner.connect("changed", self._access_changed)
        self.group.connect("changed", self._access_changed)

    def new_mode(self):
        mode = self.mode
        for (_who, shift), combo in zip(attrs.WHO, self.levels):
            mode = attrs.set_level(mode, shift, combo.get_active_id(), self.is_dir)
        if self.run is not None and self.run.get_active() != attrs.runnable(self.mode):
            mode = attrs.set_runnable(mode, self.run.get_active())
        return mode

    def _access_changed(self, *_):
        self.text.set_subtitle(attrs.mode_text(self.new_mode()))
        self.changed()

    def collect(self, plan):
        if self.st is None:
            return
        path = self.entry.path
        mode = self.new_mode()
        owner, group = self.owner.get_active_id(), self.group.get_active_id()
        deep = self.inside is not None and self.inside.get_active()
        owner_changed, group_changed = owner != self.owner_was, group != self.group_was
        if not (mode != self.mode or owner_changed or group_changed or deep):
            return
        levels = [c.get_active_id() for c in self.levels]
        as_me = os.geteuid() == 0 or (self.mine(path) and not owner_changed
                                     and (not group_changed or group in _my_groups()))
        if as_me:
            def run():
                if owner_changed or group_changed:
                    uid = pwd.getpwnam(owner).pw_uid if owner_changed else -1
                    gid = grp.getgrnam(group).gr_gid if group_changed else -1
                    if deep:
                        for p, _st in attrs.walk(path):
                            os.lchown(p, uid, gid)
                    else:
                        os.chown(path, uid, gid)
                failed = 0
                if mode != self.mode:
                    failed += attrs.change_modes(path, lambda _old, _d: mode)
                if deep:
                    failed += attrs.change_modes(path, lambda old, is_dir: attrs.inside_mode(old, levels, is_dir),
                                                 recursive=True)
                if failed:
                    raise OSError("%d item%s inside could not be changed (not yours)" %
                                  (failed, "" if failed == 1 else "s"))
            plan.user.append(("Owner and access", run))
            return
        if owner_changed or group_changed:
            plan.root.append({"op": "owner", "path": path, "user": owner if owner_changed else None,
                              "group": group if group_changed else None, "recursive": deep})
        if mode != self.mode:
            plan.root.append({"op": "mode", "path": path, "mode": mode})
        if deep:
            plan.root.append({"op": "inside", "path": path, "levels": levels})


# ---------------------------------------------------------------- Details --

class DetailsPage(Page):
    id, title = "details", "Details"

    def build(self):
        self.reading = kiteui.label("Reading…", "kite-muted")
        self.box.pack_start(self.reading, False, False, 0)
        self.slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.box.pack_start(self.slot, False, False, 0)
        self.tag_fields = {}
        self.tags_were = None

    def shown(self):
        e = self.entry
        cancel = self.d.cancel
        editable = self.can_edit and mediainfo.kind(e.content_type) == "music" and os.access(e.path, os.W_OK)

        def work():
            sections = mediainfo.read(e.path, e.content_type)
            tags = mediainfo.read_tags(e.path) if editable else None
            return sections, tags

        def done(result):
            if cancel.is_set():
                return
            self.reading.destroy()
            self._fill(*result)

        kiteui.run_async(work, done, lambda _e: done(([], None)))

    def _fill(self, sections, tags):
        self.tags_were = tags
        shown_tags = {"Title", "Contributing artists", "Album artist", "Album", "Year", "#", "Genre"}
        if tags is not None:
            self.slot.pack_start(kiteui.section_label("Description"), False, False, 0)
            card = InfoCard(self.keys)
            for key, words in mediainfo.TAG_FIELDS:
                field = _field(tags.get(key, ""), True, 22 if key != "tracknumber" else 6)
                field.connect("changed", self.changed)
                self.tag_fields[key] = field
                card.add_row(Row(words, control=field))
            self.slot.pack_start(card.frame, False, False, 0)
        for heading, rows in sections:
            if tags is not None and heading == "Media":
                rows = [r for r in rows if r[0] not in shown_tags]
            if not rows:
                continue
            self.slot.pack_start(kiteui.section_label(heading), False, False, 0)
            card = InfoCard(self.keys)
            for words, value in rows:
                card.add_row(Row(words, value))
            self.slot.pack_start(card.frame, False, False, 0)
        # File, as the foot of Windows' Details
        e = self.entry
        self.slot.pack_start(kiteui.section_label("File"), False, False, 0)
        card = InfoCard(self.keys)
        try:
            st = os.stat(e.path)
            owner = _user_name(st.st_uid)
            ro = attrs.read_only(stat.S_IMODE(st.st_mode))
        except OSError:
            owner, ro = "Unknown", False
        flags = [w for w, on in (("Read-only", ro), ("Hidden", attrs.is_hidden(e.path))) if on]
        for words, value in (("Name", e.name), ("Item type", e.type_name),
                             ("Folder path", os.path.dirname(e.path)), ("Size", names.format_size(e.size)),
                             ("Attributes", ", ".join(flags) or "None"), ("Owner", owner)):
            card.add_row(Row(words, value))
        self.slot.pack_start(card.frame, False, False, 0)
        self.slot.show_all()

    def collect(self, plan):
        if self.tags_were is None:
            return
        new = {k: f.get_text() for k, f in self.tag_fields.items()}
        changed = {k: v for k, v in new.items() if v.strip() != (self.tags_were.get(k) or "").strip()}
        if changed:
            path = self.entry.path
            plan.user.append(("Details", lambda: mediainfo.write_tags(path, changed)))


# --------------------------------------------------------------- Shortcut --

class ShortcutPage(Page):
    id, title = "shortcut", "Shortcut"

    def build(self):
        e = self.entry
        self.link = e.is_link
        self.keyfile = None
        self.fields = {}
        writable = self.can_edit and (os.access(os.path.dirname(e.path), os.W_OK) if self.link
                                      else os.access(e.path, os.W_OK))
        head = Gtk.Box(spacing=14)
        self.head_image = _head_icon(e, 32)
        head.pack_start(self.head_image, False, False, 0)
        head.pack_start(kiteui.label(e.name, "kite-title", "small", wrap=True, selectable=True), True, True, 0)
        self.box.pack_start(head, False, False, 0)
        card = self.card()
        if self.link:
            self.target_was = os.readlink(e.path)
            dest = attrs.link_destination(e.path)
            if not os.path.lexists(dest):
                missing = kiteui.banner("The item it leads to is missing.", "warning")
                self.box.pack_start(missing, False, False, 0)
                self.box.reorder_child(missing, 1)
            card.add_row(Row("Target type", "Folder" if os.path.isdir(dest) else e.type_name))
            card.add_row(Row("Target location", os.path.basename(os.path.dirname(dest)) or "/"))
            self.target_was = names.shown(self.target_was)      # (left as it is, the link stays)
            self.target = _field(self.target_was, writable, 28)
            self.target.connect("changed", self.changed)
            card.add_row(Row("Target", control=self.target))
            self.open_at = dest
        else:
            self.keyfile = GLib.KeyFile()
            try:
                self.keyfile.load_from_file(e.path, GLib.KeyFileFlags.KEEP_COMMENTS |
                                            GLib.KeyFileFlags.KEEP_TRANSLATIONS)
            except GLib.Error:
                self.keyfile = None
                card.add_row(Row("Launcher", "It cannot be read"))
                self.open_at = None
                return
            g = "Desktop Entry"
            for key, words, localised in (("Name", "Name", True), ("Comment", "Comment", True),
                                          ("Exec", "Command", False), ("Path", "Start in", False)):
                value = self._get(key, localised)
                field = _field(value, writable, 26)
                field.connect("changed", self.changed)
                self.fields[key] = (field, value, localised)
                card.add_row(Row(words, control=field))
            try:
                term = self.keyfile.get_boolean(g, "Terminal")
            except GLib.Error:
                term = False
            self.terminal_was = term
            self.terminal = Gtk.CheckButton(label="Run in a terminal", active=term, sensitive=writable)
            self.terminal.connect("toggled", self.changed)
            card.add_row(Row("Terminal", control=self.terminal))
            self.icon_was = self._get("Icon", False)
            self.icon = self.icon_was
            self.icon_image = Gtk.Image()
            self._show_icon()
            if self.icon_was:
                self.head_image.set_from_gicon(self.icon_image.get_gicon()[0], Gtk.IconSize.DND)
                self.head_image.set_pixel_size(32)
            pick = kiteui.pill_button("Change icon…", compact=True)
            pick.set_sensitive(writable)
            pick.connect("clicked", self._pick_icon)
            row = Gtk.Box(spacing=10)
            row.pack_start(self.icon_image, False, False, 0)
            row.pack_start(pick, False, False, 0)
            card.add_row(Row("Icon", control=row))
            cmd = self._get("Exec", False)
            prog = None
            if cmd:
                try:
                    prog = GLib.find_program_in_path(GLib.shell_parse_argv(cmd)[1][0])
                except (GLib.Error, IndexError):
                    prog = None
            self.open_at = os.path.realpath(prog) if prog else None
        if self.open_at:
            go = kiteui.pill_button("Open file location", icon="folder-open-symbolic")
            go.set_halign(Gtk.Align.START)
            go.connect("clicked", self._open_location)
            self.box.pack_start(go, False, False, 0)

    def _get(self, key, localised):
        try:
            if localised:
                return self.keyfile.get_locale_string("Desktop Entry", key, None)
            return self.keyfile.get_string("Desktop Entry", key)
        except GLib.Error:
            return ""

    def _show_icon(self):
        icon = self.icon or "application-x-executable"
        if icon.startswith("/"):
            gicon = Gio.FileIcon.new(Gio.File.new_for_path(icon))
        else:
            gicon = Gio.ThemedIcon.new_from_names([icon, "application-x-executable"])
        self.icon_image.set_from_gicon(gicon, Gtk.IconSize.LARGE_TOOLBAR)
        self.icon_image.set_pixel_size(24)

    def _pick_icon(self, _b):
        choice = pick_icon(self.d, "Applications", self.icon)
        if choice is None:
            return
        kind, value = choice
        self.icon = value if kind == "name" else Gio.File.new_for_uri(value).get_path()
        self._show_icon()
        self.changed()

    def _open_location(self, _b):
        target = self.open_at
        win = self.d.files_window
        if win is not None and hasattr(win, "go"):
            win.go(os.path.dirname(target), select=[target])
            win.present()
        else:
            try:
                subprocess.Popen(["kite-files", target], start_new_session=True)
            except OSError:
                pass

    def collect(self, plan):
        path = self.entry.path
        if self.link:
            new = self.target.get_text().strip()
            if new and new != self.target_was:
                plan.user.append(("Target", lambda: attrs.retarget_link(path, new)))
                plan.reload = True
            return
        if self.keyfile is None:
            return
        g, kf = "Desktop Entry", self.keyfile
        dirty = False
        for key, (field, was, localised) in self.fields.items():
            new = field.get_text()
            if new == was:
                continue
            dirty = True
            if localised and "%s[%s]" % (key, _locale()) in kf.get_keys(g)[0]:
                kf.set_locale_string(g, key, _locale(), new)
            elif new:
                kf.set_string(g, key, new)
            else:
                try:
                    kf.remove_key(g, key)
                except GLib.Error:
                    pass
        if self.terminal.get_active() != self.terminal_was:
            kf.set_boolean(g, "Terminal", self.terminal.get_active())
            dirty = True
        if self.icon != self.icon_was:
            kf.set_string(g, "Icon", self.icon)
            dirty = True
        if dirty:
            plan.user.append(("Launcher", lambda: kf.save_to_file(path)))
            plan.reload = True


def _locale():
    for lang in GLib.get_language_names():
        if lang != "C":
            return lang
    return "C"


# -------------------------------------------------------------- Customise --

class CustomisePage(Page):
    id, title = "customise", "Customise"

    def build(self):
        self.choice = None              # None: unchanged; ("name"|"file", value) or ("reset", None)
        self.box.pack_start(kiteui.section_label("Folder icon"), False, False, 0)
        inner = Gtk.Box(spacing=16)
        self.image = Gtk.Image()
        self.image.set_pixel_size(64)
        inner.pack_start(self.image, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        col.set_valign(Gtk.Align.CENTER)
        col.pack_start(kiteui.label("The icon Files and the desktop show for this folder.", "kite-muted",
                                   wrap=True), False, False, 0)
        buttons = Gtk.Box(spacing=8)
        change = kiteui.pill_button("Change icon…", compact=True)
        self.reset = kiteui.pill_button("Restore default", compact=True, flat=True)
        for b in (change, self.reset):
            b.set_sensitive(self.can_edit)
            buttons.pack_start(b, False, False, 0)
        change.connect("clicked", self._change)
        self.reset.connect("clicked", self._reset)
        col.pack_start(buttons, False, False, 0)
        inner.pack_start(col, True, True, 0)
        self.box.pack_start(kiteui.card_box(inner), False, False, 0)
        self.had_own = custom_icon(self.entry.path) is not None
        self._show()

    def _show(self):
        from . import view
        if self.choice is None:
            icon = custom_icon(self.entry.path) or self.entry.gicon
        elif self.choice[0] == "reset":
            icon = Gio.ThemedIcon.new("folder")
        elif self.choice[0] == "name":
            icon = Gio.ThemedIcon.new_from_names([self.choice[1], "folder"])
        else:
            icon = Gio.FileIcon.new(Gio.File.new_for_uri(self.choice[1]))
        self.image.set_from_surface(view.icons().get(icon, 64))
        self.reset.set_sensitive(self.can_edit and (self.choice not in (None, ("reset", None)) or
                                                    (self.choice is None and self.had_own)))

    def _change(self, _b):
        choice = pick_icon(self.d, "Places", None)
        if choice is not None:
            self.choice = choice
            self._show()
            self.changed()

    def _reset(self, _b):
        self.choice = ("reset", None) if self.had_own else None
        self._show()
        self.changed()

    def collect(self, plan):
        if self.choice is None:
            return
        path = self.entry.path
        kind, value = self.choice

        def run():
            f = Gio.File.new_for_path(path)
            none = Gio.FileQueryInfoFlags.NONE
            for attr in (CUSTOM_ICON, CUSTOM_ICON_NAME):
                f.set_attribute(attr, Gio.FileAttributeType.INVALID, None, none, None)
            if kind == "name":
                f.set_attribute_string(CUSTOM_ICON_NAME, value, none, None)
            elif kind == "file":
                f.set_attribute_string(CUSTOM_ICON, value, none, None)
        plan.user.append(("Folder icon", run))
        plan.reload = True


# ------------------------------------------------------------ icon picker ---

def theme_icons(context):
    """The full-colour icons of the theme in CONTEXT ("Places",
    "Applications"...), sorted, without symbolic ones."""
    theme = Gtk.IconTheme.get_default()
    found = sorted({n for n in (theme.list_icons(context) or []) if not n.endswith("-symbolic")})
    if context == "Places":
        first = [n for n in ("folder", "folder-documents", "folder-download", "folder-music", "folder-pictures",
                             "folder-videos", "folder-publicshare", "folder-templates", "folder-remote",
                             "user-home", "user-desktop") if n in found or theme.has_icon(n)]
        found = first + [n for n in found if n not in first]
    return found


# the whole library, as Windows' Change Icon shows it: these folders of the theme one
# after another, the one that fits (folders, or apps) first
CONTEXTS = ("Places", "Devices", "Applications", "MimeTypes", "Emblems", "Status", "Categories")


def library_icons(context):
    """Every full-colour icon of the theme, those of CONTEXT first, each picture
    once: {its name: all its names, for the search} (a theme has many pictures
    under several names: links, or copies)."""
    theme = Gtk.IconTheme.get_default()
    out, seen = {}, {}
    for c in (context,) + tuple(c for c in CONTEXTS if c != context):
        for n in theme_icons(c):
            info = theme.lookup_icon(n, 48, 0)
            path = info.get_filename() if info is not None else None
            if not path or "-symbolic" in n or 0 < info.get_base_size() < 32:
                continue                       # nothing there, or too small to look good on a folder
            key = os.path.realpath(path)
            if key not in seen:
                try:
                    with open(path, "rb") as icon_file:
                        picture = hashlib.sha1(icon_file.read()).hexdigest()
                except OSError:
                    continue
                seen[key] = seen.setdefault(picture, n)
            first = seen[key]
            out[first] = f"{out[first]} {n}" if first in out else n
    return out


def search_words(text):
    """What was typed in the icon search, as lower-case words."""
    return text.lower().replace("-", " ").replace("_", " ").split()


def icon_matches(name, words):
    """Every word is somewhere in the icon's name, or names ("whats app" finds
    "whatsapp", "doc fold" finds "folder-documents"); no words: all."""
    flat = name.lower()
    return all(w in flat for w in words)


def pick_icon(parent, context, current):
    """Windows' Change Icon: a grid of the theme's icons, those of CONTEXT
    first, or a picture of your own. Returns ("name", icon name), ("file", uri) or
    None."""
    d = Gtk.Dialog(transient_for=parent, modal=True, title="Change icon")
    kiteui.add_class(d, "kite-files-dialog")
    kiteui.dialog_look(d)
    d.set_default_size(440, -1)
    d.set_resizable(False)
    area = d.get_content_area()
    area.set_spacing(12)
    for m in ("top", "bottom", "start", "end"):
        getattr(area, "set_margin_" + m)(18)
    area.pack_start(kiteui.label("Change icon", "kite-title", "small"), False, False, 0)
    area.pack_start(kiteui.label("Choose an icon from the list, or a picture of your own.", "kite-muted",
                                 wrap=True), False, False, 0)
    grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.SINGLE, homogeneous=True, max_children_per_line=6,
                       min_children_per_line=6, row_spacing=4, column_spacing=4, activate_on_single_click=False)
    kiteui.add_class(grid, "kite-files-icon-grid")
    words = []                                 # what is being searched for
    library = library_icons(context)
    names = [n for n in library if n != current]
    if current and Gtk.IconTheme.get_default().has_icon(current):
        names.insert(0, current)               # what it has now is in sight, and chosen
        library.setdefault(current, current)
    place = {n: i for i, n in enumerate(names)}
    waiting = list(names)                      # not in the grid yet: drawing them all takes seconds on a slow computer
    grid.set_sort_func(lambda a, b: place[a.icon_name] - place[b.icon_name])

    def add_icons(count):
        """The next COUNT icons, those that are being searched for first."""
        batch = [n for n in waiting if icon_matches(library[n], words)][:count] if words else waiting[:count]
        batch = batch or waiting[:count]
        for name in batch:
            waiting.remove(name)
            image = kiteui.icon_image(name, 40)
            image.set_tooltip_text(name)
            image.set_size_request(56, 56)
            child = Gtk.FlowBoxChild()
            child.add(image)
            child.icon_name = name
            child.show_all()
            grid.add(child)

    def add_more():
        add_icons(6)
        return bool(waiting)
    search = kiteui.search_entry("Search icons")
    area.pack_start(search, False, False, 0)
    none = kiteui.label("No icons match.", "kite-muted", xalign=0.5)
    none.set_no_show_all(True)
    none.set_vexpand(True)

    def visible(child):
        return icon_matches(library[child.icon_name], words)

    def refilter(_entry):
        words[:] = search_words(search.get_text())
        grid.invalidate_filter()
        none.set_visible(not any(icon_matches(library[n], words) for n in names))
        for c in grid.get_selected_children():     # a hidden icon can't stay the choice
            if not visible(c):
                grid.unselect_child(c)

    def first(_entry):
        """Enter in the search: the icon already chosen, or else the first
        one the search shows."""
        if not grid.get_selected_children():
            found = [n for n in names if icon_matches(library[n], words)]
            if not found:
                return
            if found[0] in waiting:
                add_icons(1)
            grid.select_child(next(c for c in grid.get_children() if c.icon_name == found[0]))
        d.response(Gtk.ResponseType.OK)
    grid.set_filter_func(visible)
    search.connect("search-changed", refilter)
    search.connect("activate", first)
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.set_size_request(-1, 280)
    stack = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    stack.pack_start(grid, False, False, 0)
    stack.pack_start(none, True, True, 0)
    kiteui.let_go(scroller).add(stack)
    area.pack_start(kiteui.card_box(scroller, 4), True, True, 0)
    picture = kiteui.pill_button("Choose a picture…", icon="image-x-generic-symbolic", flat=True)
    picture.set_halign(Gtk.Align.START)
    area.pack_start(picture, False, False, 0)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = d.add_button("OK", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    d.set_default_response(Gtk.ResponseType.OK)
    ok.set_sensitive(False)
    grid.connect("selected-children-changed", lambda g: ok.set_sensitive(bool(g.get_selected_children())))
    grid.connect("child-activated", lambda *_: d.response(Gtk.ResponseType.OK))
    result = {}

    def browse(_b):
        chooser = Gtk.FileChooserNative.new("Choose a picture", d, Gtk.FileChooserAction.OPEN, "Choose", "Cancel")
        pictures = Gtk.FileFilter()
        pictures.set_name("Pictures")
        for ct in ("image/png", "image/svg+xml", "image/jpeg", "image/webp", "image/gif"):
            pictures.add_mime_type(ct)
        chooser.add_filter(pictures)
        if chooser.run() == Gtk.ResponseType.ACCEPT:
            result["file"] = chooser.get_uri()
            d.response(Gtk.ResponseType.OK)
        chooser.destroy()
    picture.connect("clicked", browse)
    add_icons(48)                              # what fits in the window, and a bit
    d.show_all()
    if current and names and names[0] == current:
        grid.select_child(grid.get_child_at_index(0))
    search.grab_focus()
    filling = GLib.idle_add(add_more)
    r = d.run()
    if waiting:
        GLib.source_remove(filling)
    selected = grid.get_selected_children()
    d.destroy()
    if r != Gtk.ResponseType.OK:
        return None
    if "file" in result:
        return "file", result["file"]
    if selected:
        return "name", selected[0].icon_name
    return None
