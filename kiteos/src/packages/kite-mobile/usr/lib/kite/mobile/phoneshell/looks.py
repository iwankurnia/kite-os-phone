"""Tells those who cannot ask themselves of the text size, the letters and high contrast: the compositor, which
draws the names in Task view and reads its own file (kite-shell-config look), and Qt apps, which read another
(kite-accent --qt). On a laptop the taskbar does it. Both programs run once for a change; nothing runs at rest."""
import os

from gi.repository import Gio, GLib

ACCENT = os.environ.get("KITE_ACCENT", "/usr/lib/kite/desktop/kite-accent")
KEYS = ("text-scaling-factor", "font-name", "monospace-font-name", "icon-theme", "gtk-theme")
SCHEMA = "org.gnome.desktop.interface"


def told(path=None):
    """The text size the compositor was told last (look.ini), 1.0 without one."""
    path = path or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kite", "look.ini")
    inside = False
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    inside = line == "[kite-look]"
                elif inside and line.partition("=")[0].strip() == "scale":
                    return float(line.partition("=")[2])
    except (OSError, ValueError):
        pass
    return 1.0


class Looks:
    """COLOUR() -> "#rrggbb", the accent in use; RUN(argv) starts a program."""

    def __init__(self, colour, run):
        self.colour, self.run, self.due, self.settings = colour, run, 0, None
        source = Gio.SettingsSchemaSource.get_default()
        if source is None or source.lookup(SCHEMA, True) is None:
            return
        self.settings = Gio.Settings.new(SCHEMA)
        self.scale, self.letters = told(), self.now()
        for key in KEYS:
            self.settings.connect("changed::" + key, self.soon)
        self.tell()                                 # changed while no shell was there, at the first start for one

    def now(self):
        """What Qt apps want told; of the theme only whether it is the one for high contrast (the accent has its own way)."""
        return (round(self.settings.get_double("text-scaling-factor"), 2), "highcontrast" in self.settings.get_string("gtk-theme").lower(),
                *(self.settings.get_string(key) for key in KEYS[1:4]))

    def soon(self, *_args):
        if not self.due:
            self.due = GLib.timeout_add(300, self.tell)     # a slider passes several sizes

    def tell(self):
        self.due = 0
        letters = self.now()
        if abs(letters[0] - self.scale) > 0.005:
            self.scale = letters[0]
            self.run(["kite-shell-config", "look", self.colour(), "%g" % self.scale])
        if letters != self.letters:
            self.letters = letters
            if os.access(ACCENT, os.X_OK):
                self.run([ACCENT, "--qt"])
        return False
