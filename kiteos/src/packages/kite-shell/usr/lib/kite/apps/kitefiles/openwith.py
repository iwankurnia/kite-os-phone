"""Which apps can open a folder, without GTK: the "Open with" submenu of a
folder and the list in "Choose another app…".

The window turns each installed app (Gio.DesktopAppInfo) into an `App` and
hands the list here. A folder can be opened by:
- the apps that say they handle folders (MimeType inode/directory), KiteOS
  Files first;
- a terminal, started in that folder ("Open in Terminal");
- code editors that take a folder on their command line (VS Code and its
  relatives), even when they do not declare inode/directory.
"""
import os
import shlex

FOLDER_TYPE = "inode/directory"
OWN_ID = "kite-files.desktop"
# Editors that open a folder as a project when given one (executable names).
FOLDER_EDITORS = {"code", "code-oss", "codium", "vscodium", "code-insiders", "subl", "sublime_text",
                  "zed", "zeditor", "kate", "gnome-builder", "lapce", "pulsar", "geany"}
VS_CODE = ("code", "code-oss", "codium", "vscodium", "code-insiders")
# How each terminal is told where to start (any other: started in the folder
# as its working directory, which every terminal follows).
TERMINAL_DIR_FLAGS = {
    "kite-terminal": "--working-directory", "xfce4-terminal": "--working-directory",
    "gnome-terminal": "--working-directory", "mate-terminal": "--working-directory",
    "foot": "--working-directory", "alacritty": "--working-directory", "wezterm": "--cwd",
    "konsole": "--workdir", "kitty": "--directory", "tilix": "--working-directory",
    "terminator": "--working-directory", "qterminal": "--workdir", "lxterminal": "--working-directory",
}
TERMINAL_ORDER = ("kite-terminal", "x-terminal-emulator", "foot", "xfce4-terminal", "gnome-terminal",
                  "konsole", "alacritty", "kitty", "xterm")


class App:
    """What we need to know about one installed app."""
    __slots__ = ("id", "name", "exec", "mime_types", "categories", "hidden")

    def __init__(self, app_id, name, exec_line="", mime_types=(), categories=(), hidden=False):
        self.id = app_id
        self.name = name
        self.exec = exec_line or ""
        self.mime_types = tuple(mime_types or ())
        self.categories = tuple(categories or ())
        self.hidden = hidden

    def __repr__(self):
        return "App(%r)" % self.id

    @property
    def executable(self):
        try:
            argv = shlex.split(self.exec)
        except ValueError:
            argv = self.exec.split()
        while argv and (argv[0] == "env" or "=" in argv[0]):     # env FOO=1 code %F
            argv = argv[1:]
        return os.path.basename(argv[0]) if argv else ""

    @property
    def takes_paths(self):
        """Its command line has a place for files or URIs (%f %F %u %U)."""
        return any(code in self.exec for code in ("%f", "%F", "%u", "%U"))

    @property
    def handles_folders(self):
        return FOLDER_TYPE in self.mime_types

    @property
    def is_terminal(self):
        return "TerminalEmulator" in self.categories

    @property
    def is_vs_code(self):
        return self.executable in VS_CODE or self.id in tuple(c + ".desktop" for c in VS_CODE)

    @property
    def opens_folders(self):
        """Gives a sensible result when handed a folder."""
        return self.takes_paths and (self.handles_folders or self.executable in FOLDER_EDITORS)


def _visible(apps):
    return [a for a in apps if not a.hidden]


def _by_name(apps):
    return sorted(apps, key=lambda a: (a.name or a.id or "").casefold())


def _unique(apps):
    seen, out = set(), []
    for a in apps:
        if a.id in seen:
            continue
        seen.add(a.id)
        out.append(a)
    return out


def folder_handlers(apps, own=OWN_ID):
    """The apps that handle folders, ours first, the rest by name. VS Code
    and terminals are left out: the menu names them in its own words."""
    handlers = [a for a in _visible(apps) if a.handles_folders and a.takes_paths
                and not a.is_terminal and not a.is_vs_code]
    mine = [a for a in handlers if a.id == own]
    return _unique(mine + _by_name([a for a in handlers if a.id != own]))


def vs_code(apps):
    """The installed VS Code (or a relative), or None."""
    for name in VS_CODE:
        for a in _visible(apps):
            if a.takes_paths and (a.id == name + ".desktop" or a.executable == name):
                return a
    return None


def folder_menu(apps, own=OWN_ID, has_terminal=True):
    """The "Open with" submenu of a folder, as sections of (kind, app_id, label):
    kind "app" (launch app_id with the folder), "terminal" or "choose"."""
    sections = []
    first = [("app", a.id, a.name) for a in folder_handlers(apps, own)]
    if first:
        sections.append(first)
    second = []
    if has_terminal:
        second.append(("terminal", None, "Open in Terminal"))
    code = vs_code(apps)
    if code is not None:
        second.append(("app", code.id, "Open with Code"))
    if second:
        sections.append(second)
    sections.append([("choose", None, "Choose another app…")])
    return sections


def folder_choices(apps, own=OWN_ID, show_all=False):
    """The list in "Choose another app…" for a folder: the folder handlers,
    the editors that open a folder, then terminals; with SHOW_ALL every other
    app that takes files on its command line too. [(kind, app)], kind "app"
    or "terminal"."""
    visible = _visible(apps)
    out = [("app", a) for a in folder_handlers(visible, own)]
    editors = _by_name([a for a in visible if a.opens_folders and not a.is_terminal
                        and a.id not in {x.id for _k, x in out}])
    out += [("app", a) for a in editors]
    out += [("terminal", a) for a in _by_name([a for a in visible if a.is_terminal])]
    if show_all:
        taken = {a.id for _k, a in out}
        out += [("app", a) for a in _by_name([a for a in visible if a.takes_paths and a.id not in taken])]
    return out


def terminal_argv(executable, folder):
    """The command that starts the terminal EXECUTABLE (a name or a path) in
    FOLDER. It is also started with FOLDER as its working directory."""
    flag = TERMINAL_DIR_FLAGS.get(os.path.basename(executable))
    return [executable, flag, folder] if flag else [executable]


def pick_terminal(which):
    """The first terminal that is installed: WHICH(name) returns its full
    path or None (shutil.which). Returns the path or None."""
    for name in TERMINAL_ORDER:
        full = which(name)
        if full:
            return full
    return None
