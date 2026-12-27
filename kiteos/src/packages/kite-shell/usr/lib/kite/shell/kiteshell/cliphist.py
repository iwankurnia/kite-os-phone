"""Clipboard history (Super+V), as Windows 11's: the last 25 things you
copied, text and pictures, to paste again.

Off by default, as on Windows. The choice is one key of shell.ini:

    [kite-shell] clipboard_history   true | false    (missing: off)

written by Settings > Keyboard > Clipboard history or by the switch in the
pop-up's head (`kite-shell-config set kite-shell clipboard_history true`); the shell
follows it through its one watch on shell.ini. Turning it off clears it.

While it is on, the shell runs one `wl-paste --watch kite-clipboard-hook`
(wl-clipboard's watch over wlroots' data-control, which Wayfire offers): for
every new clipboard it runs the hook, which keeps text and PNG pictures as
files in $XDG_RUNTIME_DIR/kite/clipboard/items (memory only, gone at
sign-out), one file per content named by its hash, the newest 25; a
password manager's copy (CLIPBOARD_STATE=sensitive) is never kept. The
pop-up reads that folder when it opens; nothing else reads it.

Super+V (`kite-shell-action clipboard`) opens the card above the taskbar in
the middle: the items, newest first, text as its first lines and pictures as
thumbnails. Click one (or Enter) to paste it: it goes on the clipboard with
its type (wl-copy), the card closes, and once the window that had the focus
has the keyboard again it gets Ctrl+V (Ctrl+Shift+V in a terminal) from the
shell's own virtual keyboard (kiteshell/insert.py). Each item has a Delete
button (or the Delete key); "Clear all" empties the list.

Costs: nothing while off. While on: one sleeping wl-paste process (about
2 MB of memory), woken only when something is copied; each copy then costs a
few short processes (the hook) and the copy's size in memory, at most 25
items of 1 MB text or 5 MB pictures. The pop-up reads only what it shows.
"""
import hashlib
import os
import signal

KEY = "clipboard_history"
KEEP = 25
TEXT_MAX = 1024 * 1024
IMAGE_MAX = 5 * 1024 * 1024
HOOK = os.environ.get("KITE_CLIPBOARD_HOOK", "/usr/lib/kite/shell/kite-clipboard-hook")
WL_PASTE = os.environ.get("KITE_WL_PASTE", "wl-paste")
WL_COPY = os.environ.get("KITE_WL_COPY", "wl-copy")
SHELL_CONFIG = os.environ.get("KITE_SHELL_CONFIG_BIN", "kite-shell-config")
MIMES = {"txt": "text/plain;charset=utf-8", "png": "image/png"}
PREVIEW_BYTES = 2048
PREVIEW_LINES = 3
PREVIEW_CHARS = 240
THUMB_W, THUMB_H = 300, 120


# ------------------------------------------------------------ the store --
def store_dir(env=None):
    env = os.environ if env is None else env
    base = env.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    return os.path.join(base.rstrip("/"), "kite", "clipboard")


def items_dir(env=None):
    return os.path.join(store_dir(env), "items")


def content_hash(data):
    """The name the hook gives DATA (bytes): sha256sum's first 32 hex digits."""
    return hashlib.sha256(data).hexdigest()[:32]


def items(folder=None):
    """The kept items, newest first: [{"path", "name", "hash", "kind", "mime",
    "time", "size"}]. Files the hook would not have written are left out."""
    folder = folder or items_dir()
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        stem, _dot, kind = name.rpartition(".")
        if kind not in MIMES or len(stem) != 32 or any(c not in "0123456789abcdef" for c in stem):
            continue
        path = os.path.join(folder, name)
        try:
            st = os.stat(path)
        except OSError:
            continue
        out.append({"path": path, "name": name, "hash": stem, "kind": kind, "mime": MIMES[kind],
                    "time": st.st_mtime_ns, "size": st.st_size})
    out.sort(key=lambda i: (i["time"], i["name"]), reverse=True)
    return out


def delete(item_or_path):
    path = item_or_path["path"] if isinstance(item_or_path, dict) else item_or_path
    try:
        os.unlink(path)
        return True
    except OSError:
        return False


def clear(folder=None):
    """Remove every item; the number removed."""
    return sum(1 for item in items(folder) if delete(item))


def preview(path, lines=PREVIEW_LINES, max_bytes=PREVIEW_BYTES, max_chars=PREVIEW_CHARS):
    """The first LINES non-empty lines of a text item, for the list (tabs as
    spaces, cut at MAX_CHARS with an ellipsis)."""
    try:
        with open(path, "rb") as f:
            data = f.read(max_bytes + 1)
    except OSError:
        return ""
    cut = len(data) > max_bytes
    text = data[:max_bytes].decode("utf-8", "replace").replace("\t", "    ").replace("\r", "")
    shown = [ln.rstrip() for ln in text.split("\n") if ln.strip()]
    more = cut or len(shown) > lines
    text = "\n".join(shown[:lines])
    if len(text) > max_chars:
        text, more = text[:max_chars].rstrip(), True
    return text + ("…" if more and text else "")


def chosen(values):
    """Whether clipboard history is on, from the shell.ini section VALUES (missing: off)."""
    return str((values or {}).get(KEY, "")).strip().lower() in ("true", "1", "yes", "on")


# ------------------------------------------------------------ the watch --
def watcher_argv():
    return [WL_PASTE, "--watch", HOOK]


def pid_path(env=None):
    return os.path.join(store_dir(env), "watch.pid")


def is_watcher(pid, proc="/proc"):
    """Whether PID is a clipboard watch of ours (its command line names the
    hook after --watch)."""
    try:
        with open(os.path.join(proc, str(int(pid)), "cmdline"), "rb") as f:
            args = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
    except (OSError, ValueError):
        return False
    return "--watch" in args and HOOK in args and os.path.basename(args[0]) == os.path.basename(WL_PASTE)


def end_leftover(env=None, proc="/proc", kill=os.kill):
    """A watch left by a shell that ended without stopping it (a crash):
    ended, so there is never more than one. True when one was ended."""
    path = pid_path(env)
    try:
        with open(path, encoding="ascii") as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        return False
    try:
        os.unlink(path)
    except OSError:
        pass
    if pid == os.getpid() or not is_watcher(pid, proc):
        return False
    try:
        kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


class Watcher:
    """The one wl-paste --watch while clipboard history is on."""

    def __init__(self):
        self.proc = None

    def running(self):
        return self.proc is not None

    def start(self):
        if self.proc is not None:
            return True
        from gi.repository import Gio, GLib
        end_leftover()
        if not os.access(HOOK, os.X_OK):
            print("kiteshell.cliphist: %s is missing" % HOOK, flush=True)
            return False
        try:
            os.makedirs(items_dir(), mode=0o700, exist_ok=True)
            self.proc = Gio.Subprocess.new(watcher_argv(), Gio.SubprocessFlags.NONE)
        except (GLib.Error, OSError) as e:
            print("kiteshell.cliphist: %s" % e, flush=True)
            self.proc = None
            return False
        proc = self.proc
        try:
            with open(pid_path(), "w", encoding="ascii") as f:
                f.write("%s\n" % proc.get_identifier())
        except OSError:
            pass
        proc.wait_async(None, lambda p, r: self.on_exit(p, r))
        return True

    def on_exit(self, proc, result):
        try:
            proc.wait_finish(result)
        except Exception:
            pass
        if proc is self.proc:
            self.proc = None                 # it ended by itself (no data-control?): left off until switched again
            print("kiteshell.cliphist: the clipboard watch ended", flush=True)

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                proc.send_signal(int(signal.SIGTERM))
            except Exception:
                pass
        try:
            os.unlink(pid_path())
        except OSError:
            pass


_watcher = None
_card = None
_app = None


def is_on():
    from . import shellconf
    return chosen(shellconf.values())


def apply():
    """Start or stop the watch as the choice says; off clears the history."""
    if _watcher is None:
        return
    if is_on():
        _watcher.start()
    else:
        _watcher.stop()
        clear()
    if _card is not None and _card.is_open:
        _card.refresh()


def choose(on, done):
    """Write the choice (kite-shell-config), without blocking the shell;
    done(whether it was written)."""
    from gi.repository import Gio, GLib
    try:
        proc = Gio.Subprocess.new([SHELL_CONFIG, "set", "kite-shell", KEY, "true" if on else "false"],
                                  Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error as e:
        print("kiteshell.cliphist: %s" % e.message, flush=True)
        done(False)
        return
    proc.wait_async(None, lambda *_a: done(proc.get_if_exited() and proc.get_exit_status() == 0))


def paste_item(item):
    """Put ITEM on the clipboard with its type, then (once wl-copy holds it)
    paste it into the window that had the focus. The card is closed first."""
    from gi.repository import Gio, GLib
    from . import insert
    try:
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_SILENCE |
                                              Gio.SubprocessFlags.STDERR_SILENCE)
        launcher.set_stdin_file_path(item["path"])
        proc = launcher.spawnv([WL_COPY, "--type", item["mime"]])
    except GLib.Error as e:
        print("kiteshell.cliphist: %s" % e.message, flush=True)
        return False

    def copied(p, result):
        # wl-copy's first process ends once the clipboard is set (its copy
        # in the background then serves it): only then is Ctrl+V right
        try:
            ok = p.wait_check_finish(result)
        except GLib.Error:
            ok = False
        if ok:
            insert.when_focus_returns(insert.paste)
    proc.wait_check_async(None, copied)
    return True


# ------------------------------------------------------------ the card --
def _make_card(app):
    import threading

    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango
    from . import appicon, popup, tips

    class History(popup.Popup):
        name = "clipboard"
        centred = True

        def __init__(self, app):
            super().__init__(app)
            self.showing = False             # the switch follows the choice, it is not being moved
            self.thumbs = {}                 # item name -> surface (names are content hashes: never stale)
            self.loading = set()

        def build(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            box.set_size_request(360, -1)
            head = Gtk.Box(spacing=6)
            head.get_style_context().add_class("clip-head")
            title = Gtk.Label(label="Clipboard history", xalign=0)
            title.get_style_context().add_class("clip-title")
            head.pack_start(title, True, True, 0)
            self.clear_button = Gtk.Button(label="Clear all")
            self.clear_button.get_style_context().add_class("pill")
            self.clear_button.connect("clicked", self.on_clear)
            self.switch = Gtk.Switch(valign=Gtk.Align.CENTER)       # as in the heads of Quick settings' pages
            self.switch.get_accessible().set_name("Clipboard history")
            self.switch.connect("state-set", self.on_switch)
            head.pack_end(self.switch, False, False, 0)
            head.pack_end(self.clear_button, False, False, 0)
            box.pack_start(head, False, False, 0)

            self.stack = Gtk.Stack()
            self.stack.set_vhomogeneous(False)
            self.stack.set_interpolate_size(False)
            words = Gtk.Label(label="Copy several things and paste any of them later: clipboard history keeps "
                                    "the last %d texts and pictures you copied. They stay in memory only and "
                                    "are gone when you sign out. Passwords copied from a password manager are "
                                    "never kept." % KEEP, xalign=0)
            words.set_line_wrap(True)
            words.set_max_width_chars(44)
            words.get_style_context().add_class("clip-off")
            self.stack.add_named(words, "off")
            empty = Gtk.Label(label="Nothing copied yet. What you copy shows here.", xalign=0)
            empty.set_line_wrap(True)
            empty.get_style_context().add_class("clip-empty")
            self.stack.add_named(empty, "empty")
            self.scroller = Gtk.ScrolledWindow()
            self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.scroller.set_propagate_natural_height(True)
            self.scroller.set_max_content_height(440)
            self.list = Gtk.ListBox()
            self.list.get_style_context().add_class("clip-list")
            self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
            self.list.set_activate_on_single_click(True)
            self.list.connect("row-activated", lambda _l, row: self.pick(row.kite_item))
            self.list.connect("key-press-event", self.on_list_key)
            self.scroller.add(self.list)
            self.stack.add_named(self.scroller, "list")
            box.pack_start(self.stack, True, True, 0)
            box.show_all()
            return box

        def shown(self):
            self.refresh()

        def refresh(self):
            for row in self.list.get_children():
                self.list.remove(row)
            on = is_on()
            self.show_switch(on)
            if not on:
                self.clear_button.hide()
                self.stack.set_visible_child_name("off")
                self.switch.grab_focus()
                return
            found = items()
            self.clear_button.set_visible(bool(found))
            if not found:
                self.stack.set_visible_child_name("empty")
                return
            for item in found:
                self.list.add(self.make_row(item))
            self.list.show_all()
            self.stack.set_visible_child_name("list")
            first = self.list.get_row_at_index(0)
            self.list.select_row(first)
            first.grab_focus()
            names = {i["name"] for i in found}
            for name in list(self.thumbs):
                if name not in names:
                    del self.thumbs[name]

        def make_row(self, item):
            row = Gtk.ListBoxRow()
            row.kite_item = item
            row.get_style_context().add_class("clip-row")
            box = Gtk.Box(spacing=8)
            if item["kind"] == "png":
                body = Gtk.Image()
                body.set_halign(Gtk.Align.START)
                body.set_size_request(-1, 48)
                self.show_thumb(item, body)
                row.set_tooltip_text("Picture")
            else:
                text = preview(item["path"])
                body = Gtk.Label(label=text or "(spaces only)", xalign=0)
                tips.long_words(body)
                body.set_lines(PREVIEW_LINES)
                body.set_ellipsize(Pango.EllipsizeMode.END)
                body.set_max_width_chars(40)
                body.get_style_context().add_class("clip-text")
            box.pack_start(body, True, True, 0)
            remove = Gtk.Button()
            remove.get_style_context().add_class("round")
            remove.get_style_context().add_class("flat-round")
            remove.add(Gtk.Image.new_from_icon_name("user-trash-symbolic", Gtk.IconSize.MENU))
            remove.set_tooltip_text("Delete")
            remove.set_valign(Gtk.Align.START)
            remove.set_can_focus(False)
            remove.connect("clicked", lambda _b: self.remove(row))
            box.pack_end(remove, False, False, 0)
            row.add(box)
            return row

        def show_thumb(self, item, image):
            """The picture, small and sharp at the screen's scale (kitepic):
            read in a thread (a 5 MB PNG takes a while on a small
            computer), kept while the item is."""
            name = item["name"]
            if name in self.thumbs:
                image.set_from_surface(self.thumbs[name])
                return
            image.set_from_icon_name("image-x-generic-symbolic", Gtk.IconSize.DIALOG)
            scale = appicon.pictures().scale_of()

            def work():
                try:
                    _kind, wide, high = GdkPixbuf.Pixbuf.get_file_info(item["path"])
                    small = 0 < wide <= THUMB_W and 0 < high <= THUMB_H       # shown as large as it is
                    pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        item["path"], (wide if small else THUMB_W) * scale, (high if small else THUMB_H) * scale, True)
                except GLib.Error:
                    pix = None
                GLib.idle_add(done, pix)

            def done(pix):
                self.loading.discard(name)
                if pix is not None:
                    longest = max(pix.get_width(), pix.get_height())
                    surface = appicon.pictures().surface(pix, max(1, longest // scale))
                    self.thumbs[name] = surface
                    if image.get_parent() is not None:
                        image.set_from_surface(surface)
                return False
            if name not in self.loading:
                self.loading.add(name)
                threading.Thread(target=work, daemon=True).start()

        def remove(self, row):
            delete(row.kite_item)
            index = row.get_index()
            self.list.remove(row)
            rest = self.list.get_children()
            if not rest:
                self.clear_button.hide()
                self.stack.set_visible_child_name("empty")
                return
            nxt = self.list.get_row_at_index(min(index, len(rest) - 1))
            self.list.select_row(nxt)
            nxt.grab_focus()

        def on_list_key(self, _list, event):
            if event.keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
                row = self.list.get_selected_row()
                if row is not None:
                    self.remove(row)
                return True
            return False

        def on_clear(self, _button):
            clear()
            self.refresh()

        def show_switch(self, on):
            self.showing = True
            self.switch.set_active(on)
            self.switch.set_state(on)
            self.showing = False

        def on_switch(self, _switch, on):
            if self.showing:
                return False

            def done(written):
                if not written:               # written: the shell's watch on shell.ini does the rest
                    self.show_switch(is_on())
            choose(on, done)
            return True                       # it moves for good once the choice is written

        def pick(self, item):
            self.close(animate=False)
            paste_item(item)

    return History(app)


def card(app):
    global _card
    if _card is None:
        _card = _make_card(app)
    return _card


def toggle(app):
    """Open or close the card (never as a tablet-layout shade: it is a small card)."""
    history = card(app)
    if history.is_open:
        history.close()
    else:
        history.open(None, shade=False)


def start(app):
    """The shell's action `clipboard` (Super+V), and the watch while it is on."""
    global _watcher, _app
    from gi.repository import Gio
    from . import shellconf
    _app = app
    _watcher = Watcher()

    def on_keys(keys):
        if KEY in keys:
            apply()
    shellconf.watch(on_keys)
    action = Gio.SimpleAction.new("clipboard", None)

    def activate(*_a):
        try:
            toggle(app)
        except Exception as e:
            print("kiteshell.cliphist: %s: %s" % (type(e).__name__, e), flush=True)
    action.connect("activate", activate)
    app.add_action(action)
    if is_on():
        _watcher.start()
    else:
        end_leftover()
    return _watcher


def stop(_app):
    if _watcher is not None:
        _watcher.stop()


if __name__ == "__main__":
    import sys
    from kiteshell import app as _shell
    sys.exit(_shell.run_alone("cliphist"))
