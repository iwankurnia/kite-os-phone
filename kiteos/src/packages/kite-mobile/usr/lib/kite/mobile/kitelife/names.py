"""One name for an app: its desktop file's, without .desktop. A window says its
own (its Wayland app id), which is often something else."""
import os
import re


def folders():
    data = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")]
    data += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    data += ["/var/lib/flatpak/exports/share"]
    return [os.path.join(d, "applications") for d in dict.fromkeys(data) if d]


class Names:
    """Looks in the launchers' folders once, and again when one of them changed
    and a name is asked for that is not known."""

    def __init__(self, where=None):
        self.where = where or folders
        self.stamp = None
        self.ids, self.classes, self.known, self.icons = {}, {}, {}, {}

    def _stamp(self):
        out = []
        for folder in self.where():
            try:
                out.append((folder, os.stat(folder).st_mtime_ns))
            except OSError:
                pass
        return out

    def _read(self, stamp):
        self.stamp, self.ids, self.classes, self.known, self.icons = stamp, {}, {}, {}, {}
        for folder, _time in stamp:
            for name in sorted(os.listdir(folder)):
                if not name.endswith(".desktop"):
                    continue
                app = name[:-8]
                if app.lower() in self.ids:
                    continue
                self.ids[app.lower()] = app
                try:
                    with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                        text = f.read(65536).split("\n[Desktop Action", 1)[0]
                except OSError:
                    continue
                m = re.search(r"^StartupWMClass=(.+)$", text, re.M)
                if m:
                    self.classes.setdefault(m.group(1).strip().lower(), app)
                m = re.search(r"^Icon=(.+)$", text, re.M)
                if m:
                    self.icons[app] = m.group(1).strip()

    def find(self, said):
        said = (said or "").strip()
        low = said.lower()
        if not said:
            return ""
        if low not in self.known:
            if low not in self.ids and low not in self.classes:
                stamp = self._stamp()
                if stamp != self.stamp:
                    self._read(stamp)
            found = self.ids.get(low) or self.classes.get(low) or self.ids.get(low.rsplit(".", 1)[-1])
            if not found:
                return said
            self.known[low] = found
        return self.known[low]

    def icon(self, app):
        """The icon's name or file for an id that find() gave, or ""."""
        return self.icons.get(app, "")
