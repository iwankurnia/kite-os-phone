"""Notes' settings on a phone: the folder, and sync with a git repository.

The laptop's words are "clone a repository and choose that folder": on a phone
that would mean git in Terminal. So a page asks for what git needs (address,
name, access token), fetches the repository into a folder of its own beside the
old one and moves the notebooks over. From then on it is kitenotes.sync's.

The token lies in a file only its owner can read (git's own "store" helper), in
the person's home, which is encrypted; the repository's settings name that file.
Addresses with ssh need a key; who has one uses Terminal, and chooses the folder.
"""
import os
import re
import shlex
from urllib.parse import quote, unquote

import kitemobile as km
import kiteui
from gi.repository import Gtk

from kitefiles import names
from kitenotes import model, prefs as prefs_mod, sync

from .files import data

CLONE_S = 600                   # a repository with many PDFs on a slow connection


# ---------------------------------------------------- without a screen --
def address(text):
    """What a person types as git's address; ValueError says what is wrong with it."""
    text = text.strip()
    if re.match(r"^(ssh://|git@|[^/\s]+@[^/\s]+:)", text):
        raise ValueError("Use the address that begins with https://. One with ssh needs a key, which Terminal can make.")
    if "://" in text and not text.startswith("https://"):
        raise ValueError("The address has to begin with https://, or everybody on the way could read the token.")
    rest = text[8:] if text.startswith("https://") else text
    host, _slash, path = rest.partition("/")
    host = host.rpartition("@")[2]              # (a name or token typed into the address stays out of it)
    if not re.match(r"^[A-Za-z0-9.-]+(:\d+)?$", host) or "." not in host or not path.strip("/"):
        raise ValueError("This is not the address of a repository. It looks like https://github.com/name/notes.")
    return "https://%s/%s" % (host, path.strip("/"))


def token_file():
    return os.path.join(os.path.dirname(prefs_mod.path()), "notes-git")


def keep_token(url, user, token):
    """The file with this host's sign-in in it; what it had for others stays. Returns what was in it before."""
    host, path = url[8:].split("/", 1)[0], token_file()
    try:
        with open(path, encoding="utf-8") as f:
            before = f.read()
    except OSError:
        before = ""
    others = [line for line in before.splitlines() if line.rpartition("@")[2] != host]
    write_token_file("\n".join(others + ["https://%s:%s@%s" % (quote(user, safe=""), quote(token, safe=""), host)]) + "\n")
    return before


def write_token_file(text):
    path = token_file()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".new", path)


def fetch(url, user, token, beside):
    """Clone URL into a new folder in BESIDE; its path. ValueError with words when it does not work."""
    before = keep_token(url, user, token)
    name = unquote(url.rstrip("/").rsplit("/", 1)[1])
    name = name[:-4] if name.endswith(".git") else name
    name = "Notes" if names.valid_name(name) or name.startswith((".", "-")) else name
    folder = os.path.join(beside, names.free_name(name, lambda n: os.path.lexists(os.path.join(beside, n)), is_dir=True))
    os.makedirs(beside, exist_ok=True)
    # an empty helper first: only this file is asked, whatever the system's settings name
    code, _out, err = sync._run(["clone", "-q", "-c", "credential.helper=", "-c", "credential.helper=store --file=%s" %
                                 shlex.quote(token_file()), "--", url, folder], cwd=beside, timeout=CLONE_S,
                                config=sync.SAFE_CONFIG)
    if code != 0:
        write_token_file(before)
        words = sync.explain("pull", err if code is not None else "timed out", sync.display_remote(url))
        if "refused the sign-in" in words or "can't find the repository" in words:
            words = "The server did not let the phone in, or has no such repository. Check the address, the name and the token."
        elif "Couldn't reach" in words:
            words = "The server could not be reached. Check the address and the connection."
        raise ValueError(words)
    return folder


def move_notebooks(old, new):
    """The notebooks of OLD go to NEW: [their new places]."""
    moved = []
    for nb in model.list_notebooks(old):
        name = names.free_name(os.path.basename(nb.path), lambda n: os.path.lexists(os.path.join(new, n)), is_dir=True)
        target = os.path.join(new, name)
        os.rename(nb.path, target)
        moved.append(target)
    return moved


# ------------------------------------------------------------ the pages --
class SettingsPage(km.Page):
    def __init__(self, win):
        super().__init__("Settings")
        self.win = win
        self.on_shown = self.fill_in

    def fill_in(self):
        folder = self.win.folder
        kiteui.run_async(lambda: sync.repo_root(folder), self.show)

    def show(self, root):
        win = self.win
        self.clear()
        self.add(km.Section("Notebooks are in"),
                 km.Card(km.Row(data.where(win.folder), win.folder.replace(data.HOME, "Phone storage", 1).replace("/", " › "),
                                icon="folder-symbolic", on_activate=self.choose_folder)))
        if not root:
            self.add(km.Section("Sync"),
                     km.Card(km.Row("Set up sync", "With a private git repository, for example at GitHub",
                                    icon="view-refresh-symbolic", on_activate=lambda: win.phone.push(SyncPage(win)))),
                     km.Label("Without it the notebooks are only on this phone. With it they are on your other computers, too: Notes "
                              "there opens the same repository.", use="second", lines=6))
            return
        where = win.sync_status.get("remote")
        self.add(km.Section("Sync"),
                 km.Card(km.SwitchRow("Sync", where or "No server: every save is kept in git on this phone",
                                      active=bool(win.prefs.get("sync", True)),
                                      on_change=lambda on: win.use_folder(win.folder, on))))
        wrong = win.sync_status.get("error")
        self.add(km.Label(wrong + "." if wrong else "What you write goes out half a minute after you stop, and when you close a "
                          "notebook.", use="second", lines=6))

    def choose_folder(self):
        chooser = Gtk.FileChooserNative.new("Where notebooks are kept", self.win, Gtk.FileChooserAction.SELECT_FOLDER, "Use", "Cancel")
        chooser.set_current_folder(self.win.folder)
        folder = chooser.get_filename() if chooser.run() == Gtk.ResponseType.ACCEPT else None
        chooser.destroy()
        if folder:
            self.win.use_folder(folder, self.win.prefs.get("sync", True))
            self.fill_in()


class SyncPage(km.Page):
    def __init__(self, win):
        self.button = km.BigButton("Connect", self.go)
        super().__init__("Set up sync", foot=self.button)
        self.win, self.running = win, False
        self.where = km.Field("Address of the repository", placeholder="https://github.com/name/notes", purpose="url",
                              on_change=self.typed)
        self.user = km.Field("User name", purpose="name", on_change=self.typed)
        self.token = km.Field("Access token", purpose="password", on_change=self.typed, on_done=lambda _t: self.go())
        self.add(self.where, self.user, self.token,
                 km.Label("GitHub, GitLab and others want an access token here, not your password: you make one on their website, "
                          "with the right to read and write this repository. It stays on this phone.\n\nMake the repository "
                          "private: who can open it can read your notes.", use="second", lines=14))
        self.button.set_sensitive(False)

    def typed(self, _text):
        self.where.set_problem("")
        self.button.set_sensitive(not self.running and all(f.get_text().strip() for f in (self.where, self.user, self.token)))

    def go(self):
        if self.running or not all(f.get_text().strip() for f in (self.where, self.user, self.token)):
            return
        try:
            url = address(self.where.get_text())
        except ValueError as e:
            self.where.set_problem(str(e))
            return
        win, old = self.win, self.win.folder
        user, token = self.user.get_text().strip(), self.token.get_text().strip()
        self.busy(True)

        def there(folder):
            self.busy(False)
            moved = []
            if win.nb is None or win.show_library():
                try:
                    moved = move_notebooks(old, folder)
                except OSError as e:
                    km.message(win, "Not every notebook was moved", "Those that are missing are still in “%s”. (%s)" % (
                        data.where(old), e.strerror or e))
            win.use_folder(folder, True)
            if moved and win.syncer:
                win.syncer.saved(moved, "Notebooks from a phone")
            win.phone.pop(win.library)
            win.phone.snack("Notes syncs with %s" % sync.display_remote(url))

        def failed(e):
            self.busy(False)
            self.where.set_problem(str(e))
        kiteui.run_async(lambda: fetch(url, user, token, os.path.dirname(prefs_mod.default_folder())), there, failed)

    def busy(self, on):
        self.running = on
        self.button.set_text("Connecting…" if on else "Connect")
        self.button.set_sensitive(not on)
