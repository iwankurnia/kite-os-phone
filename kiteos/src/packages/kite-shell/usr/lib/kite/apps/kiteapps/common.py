"""Small things every app needs: the JSON settings file (written whole, then
renamed into place) and the import path of the shared toolkit."""
import errno
import json
import os
import sys
import tempfile

UI_DIR = os.environ.get("KITE_UI_DIR", "/usr/lib/kite/ui")
APPS_CSS = os.environ.get("KITE_APPS_CSS", "/usr/share/kite/apps/apps.css")
_UI = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "ui")
if _UI not in sys.path:
    sys.path.append(_UI)         # the toolkit beside these apps; use_toolkit() puts the chosen one first

import kitedate  # noqa: E402, F401  (common.kitedate: dates as the region writes them)
import kitetime  # noqa: E402, F401  (common.kitetime: the clock of 12 or 24 hours for every app)


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "kite")


def use_toolkit():
    """Put the shared toolkit on the import path (call before `import kiteui`)."""
    if UI_DIR not in sys.path:
        sys.path.insert(0, UI_DIR)


def on_phone():
    """kitemobile.active(), where the phone's package is installed."""
    folder = os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile")
    if not os.path.isdir(folder):
        return False
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        import kitemobile
        return kitemobile.active()
    except ImportError:
        return False


def phone(module):
    """On a phone (package kite-mobile) the module kitemedia.MODULE, which has
    this app's screens for one; None on every other computer, and when it
    cannot be loaded (the app then shows its own window, in kiteui's phone form)."""
    folder = os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile")
    if not os.path.isdir(os.path.join(folder, "kitemedia")):
        return None
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        import kitemobile
        if not kitemobile.active():
            return None
        import importlib
        use_toolkit()
        return importlib.import_module("kitemedia." + module)
    except Exception as e:                      # noqa: BLE001 - an app without its phone screens still runs
        import traceback
        traceback.print_exc()
        print("%s: no phone screens: %s" % (module, e))
        return None


def launch_context(widget):
    """kiteui.launch_context: an app that is opened gets a scope of its own."""
    import kiteui
    return kiteui.launch_context(widget)


def own_scope(pid, app):
    """The same for process PID, started without Gio; APP names it."""
    import kiteui
    scope = kiteui.appscope()
    return scope.move(pid, app) if scope is not None else False


def write_new(choose, write):
    """A new file that is whole and on the disk before it has its name: a full
    disk leaves no half photo, and a battery that dies a second later still
    leaves this one. CHOOSE() gives a free path (asked again when somebody
    took that name meanwhile: nothing is written over); WRITE(tmp) writes it.
    Returns the path."""
    from kitefiles import engine
    path = choose()
    folder = os.path.dirname(path)
    tmp = engine.temp_name(folder, os.path.basename(path))
    try:
        write(tmp)
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        while True:
            try:
                engine.place_noreplace(tmp, path)
                break
            except FileExistsError:
                path = choose()
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    except OSError:
        pass                        # a drive that cannot do this for a folder
    finally:
        os.close(fd)
    return path


SAFE_S = 5                      # what is recorded is on the disk after so many seconds


def is_a_list(path):
    """Words in place of a film or a song. A playlist may be called "film.mp4"
    and name addresses in the internet; GStreamer goes by what is inside, and
    would fetch them because somebody tapped a file, or because a folder is
    looked through. No film and no song begins like one of these."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return False
    if head[:2] in (b"\xff\xfe", b"\xfe\xff") and b"\0" in head[2:6]:
        head = head.decode("utf-16", "ignore").encode()
    head = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith((b"#", b"<", b"[", b"v=0", b"http:", b"https:", b"rtsp", b"rtp", b"mms", b"ftp", b"file:")) and \
        not head.startswith(b"#!amr")


def hosts_in(path, most=3):
    """The first computers a list names: ["example.org"]."""
    import re
    try:
        with open(path, "rb") as f:
            words = f.read(65536).replace(b"\0", b"")
    except OSError:
        return []
    found = re.findall(rb"[a-z]{3,5}://(?:[^/\s@\"'<>]*@)?([a-z0-9.\-]+)", words, re.IGNORECASE)
    skip = ("www.w3.org", "schemas.microsoft.com")
    return [name for name in dict.fromkeys(host.decode("ascii").lower() for host in found) if name not in skip][:most]


def written_out(path, after=None):
    """PATH's bytes to the disk, on another thread; then AFTER(), there."""
    import threading

    def work():
        try:
            fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
            try:
                os.fdatasync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass                        # it is gone, or its disk is
        finally:
            if after is not None:
                after()
    threading.Thread(target=work, daemon=True).start()


def safe_meanwhile(path_now):
    """While something is recorded: every SAFE_S seconds the file PATH_NOW()
    names is written out, so that a power cut costs seconds and not the half
    minute that Linux may keep it in memory. PATH_NOW() is None: a pause.
    Returns a function that ends it. For as long as a recording runs only."""
    import threading
    from gi.repository import GLib
    busy = threading.Lock()

    def due():
        path = path_now()
        if path and busy.acquire(blocking=False):
            written_out(path, busy.release)
        return True
    source = [GLib.timeout_add_seconds(SAFE_S, due)]

    def end():
        if source:
            GLib.source_remove(source.pop())
    return end


def began(pid):
    """The moment process PID began (in ticks since the computer's start, as words), None when there is none: with its
    number a sure sign of it, as numbers are used again."""
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            return f.read().rsplit(b")", 1)[1].split()[19].decode()
    except (OSError, IndexError):
        return None


def write_over(path, write):
    """WRITE(tmp) a file next to PATH, then rename it over PATH (keeping PATH's
    permissions), so a failed write never leaves half a file, nor a power cut
    none (it is on the disk before it takes the old one's place). A link stays
    one: what it leads to is written. A file marked read-only stays as it is:
    the rename would not have asked."""
    path = os.path.realpath(path)
    if os.path.exists(path) and not os.access(path, os.W_OK):
        raise PermissionError(errno.EACCES, "The file is protected (read-only). Save it as a copy, or take the protection off in "
                              "Files." if on_phone() else "The file is read-only. Save it as a copy, or change that in its "
                              "Properties in Files.", path)
    fd, tmp = tempfile.mkstemp(prefix=".kite-save-%d-%s-" % (os.getpid(), began(os.getpid())), suffix=os.path.splitext(path)[1], dir=os.path.dirname(path) or ".")
    os.close(fd)
    try:
        write(tmp)
        try:
            os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        except OSError:
            os.chmod(tmp, 0o644)
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data
    except (OSError, ValueError):
        return {} if default is None else default


def save_json(path, data, sync=False):
    """Write DATA to PATH by writing a temporary file next to it and renaming.
    SYNC: on the disk before the old one goes (a power cut leaves one of them)."""
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kite-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
            if sync:
                f.flush()
                os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def to_trash(window, path, what, failed="It could not be moved to the Trash"):
    """Move PATH to the Trash, or, where there is none or the drive is too full for it, delete it for ever once
    the person says so. WHAT: its name in the question. True when it has gone."""
    import shutil

    from gi.repository import Gio, GLib

    import kiteui
    try:
        Gio.File.new_for_path(path).trash(None)
        return True
    except GLib.Error as e:
        # (the note of where it came from is written with GLib's own file functions, which have errors of their own)
        full = e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NO_SPACE) or e.matches(GLib.file_error_quark(), GLib.FileError.NOSPC)
        if not full and not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED):
            kiteui.message(window, failed, e.message, error=True)
            return False
    if not kiteui.confirm(window, "Delete “%s” for ever?" % what,
                          ("The drive is full, so nothing can go to its Trash." if full else "This drive has no Trash.") + " This cannot be undone.",
                          ok="Delete for ever", destructive=True):
        return False
    try:
        shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.unlink(path)
        return True
    except OSError as e:
        kiteui.message(window, "It could not be deleted", e.strerror or str(e), error=True)
        return False


LARGE_COPY = 2_000_000          # pixels: GTK makes a PNG of a picture on the main loop, and of a photo that takes a second
_copies = [0]


def is_large(width, height):
    return width * height > LARGE_COPY


def copy_now(px):
    from gi.repository import Gdk, Gtk
    _copies[0] += 1
    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_image(px)


def copy_picture(make, done, failed):
    """MAKE() a pixbuf on a thread and put it on the clipboard; DONE() or FAILED(error). A large one is made a PNG on
    that thread and handed over by wl-copy (GTK does it when somebody asks for the picture, and the clipboard's
    history asks at once). Of two at a time the later one stays."""
    import shutil
    import subprocess

    import kiteui
    _copies[0] += 1
    turn = _copies[0]

    def work():
        px = make()
        tool = shutil.which("wl-copy")
        if tool is None or not is_large(px.get_width(), px.get_height()):
            return px
        fd, path = tempfile.mkstemp(prefix="kite-copy-", suffix=".png", dir=os.environ.get("XDG_RUNTIME_DIR") or None)
        try:
            with os.fdopen(fd, "rb") as f:
                px.savev(path, "png", ["compression"], ["1"])
                if turn == _copies[0]:
                    subprocess.run([tool, "--type", "image/png"], stdin=f, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   check=True, timeout=20)
            return None
        except Exception as e:                  # noqa: BLE001 - no Wayland, no room: GTK's way
            print("copy_picture: %s" % e, file=sys.stderr)
            return px
        finally:
            os.unlink(path)

    def made(px):
        if px is not None and turn == _copies[0]:
            copy_now(px)
        done()
    kiteui.run_async(work, made, failed)
