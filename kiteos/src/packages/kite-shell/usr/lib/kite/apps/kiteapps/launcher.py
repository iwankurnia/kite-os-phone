"""What Edit launcher does to an app's .desktop file (no GTK here; tested by
tests/shell/test_launcher_editor.py).

An app's own file belongs to its package: it is never changed. Your version
is a copy with the same name in ~/.local/share/applications, which every
launcher (Start, the taskbar, the desktop) prefers; taking the copy away
brings the original back. A launcher that is only in your folder (a web app,
one you made) is changed where it is.

An app on the dedicated graphics chip already has a copy there, written by
kite-gpu around the original (or around your version, which it keeps in
~/.local/share/kite/gpu). That inner version is what is edited; kite-gpu
then wraps it again."""
import glob
import hashlib
import os
import shutil
import subprocess

from gi.repository import GLib

GROUP = "Desktop Entry"
GPU_MARK = "X-KiteOS-GPU"
FULL_NAME = "X-GNOME-FullName"          # GLib shows it in place of Name
FIELD_CODES = set("fFuUickdDnNvm%")     # the Desktop Entry specification's, old ones too
FLAGS = GLib.KeyFileFlags.KEEP_COMMENTS | GLib.KeyFileFlags.KEEP_TRANSLATIONS
TEXTS = ("Name", "Comment")             # keys with translations
FIELDS = ("Name", "Comment", "Exec", "Path", "Icon", "Keywords", "Terminal")


class Problem(Exception):
    """What is wrong, in words for the person. FIELD: the key it is about."""

    def __init__(self, text, field=None):
        super().__init__(text)
        self.field = field


# ------------------------------------------------------------- the files --
def data_home():
    return os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


def own_dir():
    return os.path.join(data_home(), "applications")


def system_dirs():
    mine = os.path.realpath(data_home())
    bases = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return [os.path.join(b, "applications") for b in bases if b and os.path.realpath(b) != mine]


def find(app_id, folder):
    """The file in FOLDER with this desktop id, or None. A "-" in an id may
    stand for a folder: kde-foo.desktop is also kde/foo.desktop."""
    path = os.path.join(folder, app_id)
    if os.path.isfile(path):
        return path
    for at, c in enumerate(app_id):
        if c == "-" and at and os.path.isdir(os.path.join(folder, app_id[:at])):
            found = find(app_id[at + 1:], os.path.join(folder, app_id[:at]))
            if found:
                return found
    return None


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def write_text(path, text):
    """Written beside PATH and renamed into place; a file that was there
    keeps its permissions (a launcher may be marked as a program)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".kite-new"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    try:
        shutil.copymode(path, tmp)
    except OSError:
        pass
    os.replace(tmp, path)


class Launcher:
    """One app's launcher: what is edited, and where it is saved."""

    def __init__(self, app_id):
        if "/" in app_id:
            raise Problem("%s is not an app's name." % app_id)
        self.id = app_id if app_id.endswith(".desktop") else app_id + ".desktop"
        self.load()

    def load(self):
        self.system = next((p for p in (find(self.id, d) for d in system_dirs()) if p), None)
        self.own = find(self.id, own_dir())
        kept = os.path.join(data_home(), "kite", "gpu", self.id)
        self.kept = kept if os.path.isfile(kept) else None
        self.gpu = bool(self.own) and value(parse(read_text(self.own), check=False), GPU_MARK) != ""
        source = (self.kept or self.system) if self.gpu else self.own or self.system
        if source is None:
            raise Problem("There is no app called %s on this computer." % self.id)
        self.text = read_text(source)

    @property
    def changed(self):
        """Your own version is in use and there is an original to go back to."""
        return self.system is not None and (self.kept if self.gpu else self.own) is not None

    def save(self, text, picture=None):
        """Put TEXT in place. PICTURE: the icon just chosen from a file, which
        is copied so that it stays when the file is moved or deleted."""
        if picture and value(parse(text), "Icon") == picture:
            text = put(text, {"Icon": self.keep_picture(picture)})
        if self.system is not None:
            text = go_with_the_app(text, read_text(self.system))
        gpu = self.gpu
        write_text(self.own or os.path.join(own_dir(), self.id), text)
        if gpu:
            self.wrap_again()
        self.load()
        self.tidy_pictures(value(parse(self.text, check=False), "Icon"))

    def restore(self):
        """The app's original again."""
        if not self.changed:
            return
        gpu = self.gpu
        for path in (self.own, self.kept):
            if path:
                os.remove(path)
        if gpu:
            self.wrap_again()
        self.load()
        self.tidy_pictures(None)

    def wrap_again(self):
        """kite-gpu takes the file that is there now (or the original) and
        puts its copy, on the dedicated chip, in place."""
        try:
            subprocess.run([os.environ.get("KITE_GPU", "kite-gpu"), "apps", "add", self.id],
                           stdout=subprocess.DEVNULL, check=True, timeout=20)
        except (OSError, subprocess.SubprocessError) as e:
            print("kite-launcher-editor: kite-gpu: %s" % e)

    # ---- a picture of your own as the icon ----
    def picture_stem(self):
        return os.path.join(data_home(), "kite", "launchers", self.id[:-len(".desktop")])

    def keep_picture(self, path):
        with open(path, "rb") as f:
            digest = hashlib.sha1(f.read()).hexdigest()[:10]     # a new picture is a new name: no old copy is shown
        kept = "%s@%s%s" % (self.picture_stem(), digest, os.path.splitext(path)[1].lower())
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        if not os.path.exists(kept):
            shutil.copyfile(path, kept)
        return kept

    def tidy_pictures(self, in_use):
        for path in glob.glob(glob.escape(self.picture_stem()) + "@*"):
            if path != in_use:
                os.remove(path)


# ---------------------------------------------------------- the contents --
def parse(text, check=True):
    """TEXT as a GLib.KeyFile. CHECK: raise Problem when it is no launcher."""
    kf = GLib.KeyFile()
    try:
        kf.load_from_data(text, len(text.encode("utf-8")), FLAGS)
    except GLib.Error as e:
        if check:
            raise Problem("The text cannot be read as a launcher: %s." % e.message.rstrip("."))
        return GLib.KeyFile()
    if check and not kf.has_group(GROUP):
        raise Problem("The text needs a line that says [Desktop Entry].")
    return kf


def value(kf, key, group=GROUP, localised=False):
    try:
        return (kf.get_locale_string(group, key, None) if localised else kf.get_string(group, key)) or ""
    except GLib.Error:
        pass
    try:                                        # not there, or with an escape GLib does not know
        return kf.get_value(group, key) or ""
    except GLib.Error:
        return ""


def words(text):
    """"maths, sum; add" -> ["maths", "sum", "add"]."""
    return [w.strip() for w in text.replace(";", ",").split(",") if w.strip()]


def fields(text):
    """What the form shows, in the person's language."""
    kf = parse(text)
    out = {key: value(kf, key, localised=key in TEXTS) for key in FIELDS}
    out["Name"] = value(kf, FULL_NAME, localised=True) or out["Name"]
    try:
        out["Keywords"] = ", ".join(w for w in kf.get_locale_string_list(GROUP, "Keywords", None) if w)
    except GLib.Error:
        out["Keywords"] = ""
    out["Terminal"] = out["Terminal"] in ("true", "1")
    return out


def put(text, new):
    """TEXT with the fields of NEW that differ from it changed; everything
    else stays as it is. A changed name, description or word list is the
    same in every language (a translation would hide it)."""
    was = fields(text)
    kf = parse(text)
    changed = {k for k, v in new.items() if v != was[k]}
    for key in changed:
        for name in [key] + ([FULL_NAME] if key == "Name" else []):
            for k in kf.get_keys(GROUP)[0]:
                if k == name or k.startswith(name + "["):
                    kf.remove_key(GROUP, k)
        if key == "Terminal":
            kf.set_boolean(GROUP, key, new[key])
        elif key == "Keywords":
            if words(new[key]):
                kf.set_string_list(GROUP, key, words(new[key]))
        elif new[key]:
            kf.set_string(GROUP, key, new[key])
    if changed & {"Exec", "Path", "Terminal"} and value(kf, "DBusActivatable"):
        # the app would be started over D-Bus, past the command
        kf.remove_key(GROUP, "DBusActivatable")
    if "Exec" in changed:
        actions_follow(kf, was["Exec"], new["Exec"])
    return kf.to_data()[0] if changed else text


def bare(command):
    """A command without the places for files and links at its end."""
    parts = command.split()
    while parts and len(parts[-1]) == 2 and parts[-1][0] == "%" and parts[-1] != "%%":
        command = command.rstrip()[:-2].rstrip()
        parts.pop()
    return command.strip()


def actions_follow(kf, old, new):
    """The launcher's other commands (New window, New private window) that
    begin with the old command begin with the new one: an option added to
    the app counts for its new windows too."""
    old, new = bare(old), bare(new)
    if not old or not new:
        return
    for group in kf.get_groups()[0]:
        if not group.startswith("Desktop Action "):
            continue
        command = value(kf, "Exec", group)
        if command == old or command.startswith(old + " "):
            kf.set_string(group, "Exec", new + command[len(old):])


def program(command):
    """The program COMMAND runs (past "env A=1"), or ""."""
    try:
        argv = GLib.shell_parse_argv(command)[1]
    except GLib.Error:
        return ""
    if argv and os.path.basename(argv[0]) == "env":
        argv = argv[1:]
        while argv and ("=" in argv[0] or argv[0].startswith("-")):
            argv = argv[1:]
    return argv[0] if argv else ""


def go_with_the_app(text, original):
    """A copy disappears from Start with its app, instead of staying behind
    broken when the app is removed (GLib hides a launcher whose TryExec
    program is gone)."""
    kf = parse(text)
    name = program(value(parse(original, check=False), "Exec"))
    if not name or value(kf, "TryExec") or not GLib.find_program_in_path(name):
        return text
    kf.set_string(GROUP, "TryExec", name)
    return kf.to_data()[0]


# ------------------------------------------------------------- the checks --
def check_command(command):
    """Raise Problem when COMMAND cannot start anything. It matters: an app
    whose program is not found is not shown in Start at all."""
    if not command.strip():
        raise Problem("Type the command that starts the app.", "Exec")
    try:
        argv = GLib.shell_parse_argv(command)[1]
    except GLib.Error:
        raise Problem("A quotation mark in the command is not closed.", "Exec")
    codes = iter(command)
    for c in codes:
        if c == "%" and next(codes, "") not in FIELD_CODES:
            raise Problem("Write %% for a % sign in the command.", "Exec")
    if "=" in argv[0] and "/" not in argv[0].split("=")[0]:
        raise Problem("Put env before %s in the command." % argv[0], "Exec")
    for name in (argv[0], program(command)):
        if name.startswith("~"):
            raise Problem("Write the whole path in the command: ~ does not work here.", "Exec")
        if not name or not GLib.find_program_in_path(name):
            raise Problem("There is no program called %s on this computer." % (name or argv[0]), "Exec")


def check(text, before):
    """Raise Problem when TEXT would not work in place of BEFORE (the text
    as it was: what was odd already and is left alone is no problem)."""
    new = fields(text)
    try:
        old = fields(before)
    except Problem:
        old = {}
    if not new["Name"].strip():
        raise Problem("Type a name for the app.", "Name")
    if value(parse(text), "Type") != "Application":
        raise Problem("The text needs a line that says Type=Application.")
    if new["Exec"] != old.get("Exec"):
        check_command(new["Exec"])
    if new["Path"] and new["Path"] != old.get("Path") and not os.path.isdir(new["Path"]):
        raise Problem("There is no folder %s." % new["Path"], "Path")


def hides(text):
    """True when TEXT keeps the app out of Start."""
    kf = parse(text)
    return any(value(kf, key) in ("true", "1") for key in ("NoDisplay", "Hidden"))
