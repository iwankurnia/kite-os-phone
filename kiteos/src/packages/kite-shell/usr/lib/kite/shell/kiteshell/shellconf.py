"""The shell's own choices: the `[kite-shell]` section of
~/.config/kite/shell.ini, which `kite-shell-config set kite-shell KEY VALUE`
writes (Settings, kite-shell-action) and keeps out of the file Wayfire reads.

    shellconf.get("main_output")             the value, or None
    shellconf.get_bool("reduce_motion")       "true"/"1"/"yes"/"on" -> True
    shellconf.get_int("slideshow_minutes", 0)
    shellconf.watch(callback)                 CALLBACK(changed keys: a set)
                                              after the section changed
    shellconf.unwatch(callback)

Keys in use (docs/DESKTOP2.md, "Files of the account"): main_output,
flight_mode, flight_restore, reduce_motion, taskbar_autohide, dock_autohide, taskbar_size, dock_size,
layout, taskbar_all_desktops, battery_percentage,
wallpaper_<OUTPUT>, slideshow_folder, slideshow_minutes, search_index (kiteshell/indexer.py).

Costs while idle: one Gio file monitor (inotify) on shell.ini for the whole
shell, made by the first watch(); the file is read when it changes and when
a part asks before any watch exists.
"""
import os

SECTION = "kite-shell"
TRUE = ("true", "1", "yes", "on")


def path():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "kite", "shell.ini")


def parse(text, section=SECTION):
    """The keys of SECTION in an ini text (kite-shell-config's format:
    '[section]', 'key = value', '#' comments)."""
    out, current = {}, None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip()
        elif current == section and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def read(file=None):
    try:
        with open(file or path(), encoding="utf-8") as f:
            return parse(f.read())
    except (OSError, UnicodeDecodeError):
        return {}


def is_true(value):
    return str(value or "").strip().lower() in TRUE


def changed_keys(old, new):
    return {k for k in set(old) | set(new) if old.get(k) != new.get(k)}


class _Watch:
    def __init__(self):
        from gi.repository import Gio, GLib
        self.values = read()
        self.callbacks = []
        self.monitor = None
        try:
            folder = os.path.dirname(path())
            os.makedirs(folder, exist_ok=True)
            self.monitor = Gio.File.new_for_path(path()).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.monitor.set_rate_limit(200)
            self.monitor.connect("changed", self.on_changed)
        except (OSError, GLib.Error) as e:
            print("kiteshell.shellconf: %s" % e)

    def on_changed(self, _monitor, _file, _other, event):
        from gi.repository import Gio
        if event not in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
                         Gio.FileMonitorEvent.DELETED, Gio.FileMonitorEvent.MOVED_IN,
                         Gio.FileMonitorEvent.RENAMED):
            return
        new = read()
        keys = changed_keys(self.values, new)
        self.values = new
        if not keys:
            return
        for callback in list(self.callbacks):
            try:
                callback(keys)
            except Exception as e:                  # one part must not stop the others
                print("kiteshell.shellconf: %s" % e)


_watch = None


def values():
    """The section as it is now (the watched copy once a part watches)."""
    return dict(_watch.values) if _watch is not None else read()


def get(key, default=None):
    value = values().get(key)
    return default if value is None or value == "" else value


def get_bool(key, default=False):
    value = values().get(key)
    return default if value is None or value == "" else is_true(value)


def get_int(key, default=0):
    try:
        return int(float(values().get(key)))
    except (TypeError, ValueError):
        return default


def watch(callback):
    global _watch
    if _watch is None:
        _watch = _Watch()
    if callback not in _watch.callbacks:
        _watch.callbacks.append(callback)


def unwatch(callback):
    if _watch is not None and callback in _watch.callbacks:
        _watch.callbacks.remove(callback)
