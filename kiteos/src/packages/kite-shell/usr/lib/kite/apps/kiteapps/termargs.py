"""Terminal: command-line parsing and preferences (no GTK)."""
import argparse
import os
import pwd
import re

from . import common

PALETTES = ("dark", "light")
MIN_SIZE, MAX_SIZE, DEFAULT_SIZE = 6, 40, 11


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def build_parser():
    p = _Parser(prog="kite-terminal", add_help=True,
                description="KiteOS Terminal. With -e or -x the rest of the command line is "
                            "the command to run in the new window.")
    p.add_argument("--working-directory", "-w", metavar="DIR", help="start in DIR")
    p.add_argument("--hold", action="store_true", help="keep the window open when the command ends")
    p.add_argument("--title", "-T", metavar="TITLE", help="window title for a command")
    p.add_argument("-e", "-x", "--command", dest="command", nargs=argparse.REMAINDER, metavar="CMD",
                   help="run CMD (and its arguments) instead of the shell")
    return p


def parse_args(argv):
    """Return a dict: working_directory, hold, title, command (list or None).
    Raises ValueError on bad usage."""
    argv = list(argv)
    command = None
    for i, a in enumerate(argv):
        if a in ("-e", "-x", "--command"):
            command = argv[i + 1:]
            argv = argv[:i]
            if command and command[0] == "--":
                command = command[1:]
            if not command:
                raise ValueError("-e needs a command")
            break
    args = build_parser().parse_args(argv)
    wd = args.working_directory
    if wd:
        wd = os.path.expanduser(wd)
        if not os.path.isdir(wd):
            raise ValueError("not a directory: %s" % wd)
    return {"working_directory": wd, "hold": args.hold, "title": args.title, "command": command}


def user_shell():
    """The login shell from the passwd entry; $SHELL, then /bin/sh as fallbacks."""
    try:
        shell = pwd.getpwuid(os.getuid()).pw_shell
        if shell and os.path.exists(shell):
            return shell
    except KeyError:
        pass
    shell = os.environ.get("SHELL")
    return shell if shell and os.path.exists(shell) else "/bin/sh"


def hold_command(command):
    """Wrap COMMAND so that the window stays open when it ends."""
    script = '"$@"; s=$?; printf "\n[Command finished with status %s. Press Enter to close]" "$s"; read -r _; exit "$s"'
    return ["/bin/sh", "-c", script, "kite-hold"] + list(command)


def prefs_path():
    return os.path.join(common.config_dir(), "terminal.json")


def clamp_size(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return DEFAULT_SIZE
    return max(MIN_SIZE, min(MAX_SIZE, n))


def load_prefs(path=None, size=DEFAULT_SIZE):
    raw = common.load_json(path or prefs_path())
    if not isinstance(raw, dict):
        raw = {}
    palette = raw.get("palette")
    return {"font_size": clamp_size(raw.get("font_size", size)),
            "palette": palette if palette in PALETTES else "dark"}


def save_prefs(prefs, path=None):
    clean = {"font_size": clamp_size(prefs.get("font_size")),
             "palette": prefs.get("palette") if prefs.get("palette") in PALETTES else "dark"}
    common.save_json(path or prefs_path(), clean)
    return clean


# Palettes: foreground, background, 16 colours.
PALETTE_COLOURS = {
    "dark": {
        "fg": "#e6e9ee", "bg": "#1c1f26", "cursor": "#8ab4f8",
        "colours": ["#2b303b", "#e06c75", "#98c379", "#e5c07b", "#61afef", "#c678dd", "#56b6c2", "#abb2bf",
                    "#5c6370", "#ef8891", "#b1d58f", "#f0d08f", "#7fc0f6", "#d68ae8", "#70c9d4", "#ffffff"],
    },
    "light": {
        "fg": "#2b2f36", "bg": "#fafafa", "cursor": "#2f6fd6",
        "colours": ["#2b2f36", "#c0392b", "#2e8b57", "#a07a00", "#2563c4", "#8e44ad", "#1b8a94", "#d0d3d8",
                    "#6b7280", "#d9534f", "#3aa86a", "#b8860b", "#3b82f6", "#a855c7", "#22a2ad", "#f3f4f6"],
    },
}


_PROMPT_TITLE = re.compile(r"^[^@\s:]+@[^:\s]+:\s*(\S.*)$")


def tab_title(window_title):
    """A tab's name from the title the shell gives the terminal, as Files
    names its tabs: bash's "user@host: ~/notes" becomes "notes" ("~" at
    home, "/" at the top), since every tab of a window has the same user
    and host and only the folder tells them apart in a narrow tab (the
    whole title is the tab's tooltip); any other title (a program's own,
    "htop") is kept as it is."""
    if not window_title:
        return window_title
    m = _PROMPT_TITLE.match(window_title)
    if not m:
        return window_title
    folder = m.group(1).strip()
    if folder in ("~", "/"):
        return folder
    return os.path.basename(folder.rstrip("/")) or folder


# A mail address in the text; not the me@computer: of a prompt, nor git@example.org:a/path.
MAIL_RE = r"(mailto:)?[\w.+-]+@([\w-]+\.)+[A-Za-z]{2,}(?![\w:/@-])"


def address(text):
    """What was clicked, as an address to open: a mail address alone gets its "mailto:"."""
    return text if "://" in text or text.startswith("mailto:") else "mailto:" + text


def no_app_words(url, why):
    """(title, text) for an address that was clicked and that nothing opens. WHY: what GLib said."""
    scheme = url.split(":", 1)[0].lower() if ":" in url else ""
    shown = url if len(url) <= 80 else url[:79] + "…"
    if scheme == "mailto":
        return "No app for mail", "“%s” was not opened: install a mail app from App Centre, or a web app for your mail." % shown[7:]
    if scheme in ("http", "https", "file", ""):
        return "Could not open the address", "“%s” was not opened: %s" % (shown, why.rstrip(".") + ".")
    return "No app for this address", "No app on this computer opens addresses that begin with “%s:”." % scheme[:40]
