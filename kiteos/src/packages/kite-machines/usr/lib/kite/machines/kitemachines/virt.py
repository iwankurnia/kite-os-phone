"""Virtual machines for KiteOS Machines: a GTK-free manager over python3-libvirt.

    m = Manager()                 qemu:///session (the person's own libvirt,
                                  no root); Manager(uri) for another one.
                                  KITE_MACHINES_NO_ENGINES=1 (the tests)
                                  refuses the default URI. Raises Unavailable
                                  (its str() says why, in words for people).

Nothing here connects until it is asked something, and every call blocks:
call it from a thread (ctx.run), never from the main loop.

For the rest of the app (Overview, Settings, session end, Battery saver):

    m.list(start_service=True) -> [vm dict]   every machine (see below); with
                                  start_service=False and libvirt not running,
                                  read from the definitions on disk (states
                                  "off"/"suspended"), without starting libvirtd
    m.disk_usage()             -> int bytes   VM disks + NVRAM + saved states +
                                  snapshots; reads the files only, never starts
                                  libvirtd (session URI)
    m.save_running()           -> [names]     managed save ("Suspend") of every
                                  running or paused machine; nothing (and no
                                  libvirtd started) when libvirt is not running.
                                  kite-machines-save (the libvirtd unit's
                                  ExecStop) calls it
    m.pause_all()              -> [names]     pause the running machines and
                                  remember them in
                                  $XDG_RUNTIME_DIR/kite/machines-paused.json
    m.resume_paused_by_us()    -> [names]     resume those still paused; forget
    m.service_running()        -> bool        is libvirtd up for this account
    m.host()                   -> {"kvm", "kvm_reason", "memory_bytes", "cpus"}
    m.kvm_available()          -> (bool, reason in words); also virt.kvm_available()

A vm dict: name, uuid, title, state, state_text, ... The state is exactly one
of: "running", "paused", "off" (shut off), "suspended" (shut off with its
memory saved to disk: libvirt's managed save, VMware's Suspend), "stopping"
(shutting down), "crashed", "sleeping" (the guest suspended itself),
"saving" (memory being written), "starting". state_text is the same for
people ("Running", "Paused", "Off", "Suspended", "Shutting down", ...);
os_id, os_name, windows, memory_mib, vcpus, firmware, secure_boot, tpm, kvm,
has_saved_state, disks [{target, path, format, capacity, allocation}],
disk_capacity, disk_allocation, iso, forwards, shared_folder, accel3d.

The machines themselves (NAME is the libvirt name):

    info(name), xml(name), spec(name)     (spec: vmxml.parse of the config)
    create(spec)  -> name                 disks made with qemu-img, defined
    start, shutdown (ACPI or the guest agent), force_off, reboot, pause,
    resume, suspend (managed save), discard_saved_state
    delete(name, delete_disks=True)       with its NVRAM, TPM, saved state,
                                          snapshots and (asked) disks
    clone(name, new_name, progress=None)  full copy: qemu-img convert, new
                                          UUID, MAC and NVRAM
    rename(name, new_name)
    set_vcpus, set_memory, add_disk(name, size_gib), resize_disk(name,
    target, size_gib), set_media(name, iso_or_None), set_forwards(name,
    forwards), set_shared_folder(name, path_or_None), set_3d(name, on)
                                          each returns True when the change
                                          waits for the machine's next start
    screenshot(name, max_width=None) -> PNG bytes (None when it is not running)
    open_graphics_fd(name) -> fd          for SPICE (Spice.Session.open_fd)
    snapshots(name) -> snapshots.Store    our own snapshots (snapshots.py)

Events: m.watch(callback) -> token; callback(name, state) on the GLib main
loop for every lifecycle change (defined, started, paused, saved, stopped,
undefined), callback(None, "disconnected") when libvirtd went away.
m.unwatch(token).

How events reach the main loop: libvirt-glib's event implementation
(gir1.2-libvirt-glib-1.0, LibvirtGLib.event_register(), as GNOME Boxes does)
makes libvirt's sockets and timers GLib sources on the default main context,
so lifecycle callbacks run on the main loop with no thread of ours and no
polling: the app sleeps in GLib's poll until libvirtd writes. The client's
own keepalive is switched off (setKeepAlive(-1)), so an idle connection does
not wake every 5 s from our side. When the typelib is missing, libvirt's
default implementation runs in one daemon thread and callbacks are handed to
the main loop with GLib.idle_add.

qemu-img helpers (used by snapshots.py and vmimport.py too): img_info,
img_create, img_convert (with progress), img_resize, have_qemu_img.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid as uuid_mod
import xml.etree.ElementTree as ET
import zlib
import struct

from . import vmxml

SESSION_URI = "qemu:///session"
# At session end, seconds a machine that cannot be saved gets to shut down
# (inside the unit's TimeoutStopSec and user@.service's own stop time).
SHUTDOWN_WAIT = 60
STATE_TEXT = {
    "running": "Running", "paused": "Paused", "off": "Off", "suspended": "Suspended",
    "stopping": "Shutting down", "crashed": "Stopped unexpectedly", "sleeping": "Sleeping",
    "saving": "Saving", "starting": "Starting",
}


class Unavailable(Exception):
    """The virtual machine engine cannot be used; str() says why."""


class Error(Exception):
    """Something a person asked for could not be done; str() says why."""


# ------------------------------------------------------------------ paths --
def _xdg(var, default):
    return os.environ.get(var) or os.path.expanduser(default)


def config_dir():
    """libvirt's session configuration (domain XML, NVRAM, saved states)."""
    return os.path.join(_xdg("XDG_CONFIG_HOME", "~/.config"), "libvirt", "qemu")


def default_images_dir():
    return os.path.join(_xdg("XDG_DATA_HOME", "~/.local/share"), "libvirt", "images")


def data_dir():
    return os.path.join(_xdg("XDG_DATA_HOME", "~/.local/share"), "kite", "machines")


def runtime_dir():
    return os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()


def paused_file():
    return os.path.join(runtime_dir(), "kite", "machines-paused.json")


def managed_save_path(name):
    return os.path.join(config_dir(), "save", name + ".save")


def _log(text):
    print("kite-machines: %s" % text, file=sys.stderr)


# ------------------------------------------------------------- qemu-img --
class QemuImgError(Error):
    pass


def have_qemu_img():
    return shutil.which("qemu-img") is not None


def _qemu_img(*args, timeout=None):
    if not have_qemu_img():
        raise QemuImgError("qemu-img is not installed (package qemu-utils).")
    proc = subprocess.run(["qemu-img"] + [str(a) for a in args], capture_output=True, text=True,
                          timeout=timeout)
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise QemuImgError(message[-1] if message else "qemu-img failed (%d)" % proc.returncode)
    return proc.stdout


def img_info(path, force_share=True):
    """qemu-img info as a dict (format, virtual-size, actual-size, snapshots)."""
    args = ["info", "--output=json"] + (["-U"] if force_share else []) + [path]
    return json.loads(_qemu_img(*args))


def img_create(path, size_bytes, fmt="qcow2"):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    _qemu_img("create", "-q", "-f", fmt, path, int(size_bytes))


def img_resize(path, size_bytes):
    _qemu_img("resize", "-q", path, int(size_bytes))


PROGRESS_RE = re.compile(r"\((\d+(?:\.\d+)?)/100%\)")


def parse_progress(text):
    """The last fraction (0..1) in qemu-img -p output, or None."""
    found = PROGRESS_RE.findall(text or "")
    return float(found[-1]) / 100.0 if found else None


def img_convert(src, dst, src_fmt=None, dst_fmt="qcow2", progress=None, cancel=None):
    """qemu-img convert SRC to DST (DST_FMT), calling PROGRESS(fraction) as
    it goes; CANCEL a threading.Event that stops it (DST is removed)."""
    if not have_qemu_img():
        raise QemuImgError("qemu-img is not installed (package qemu-utils).")
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    args = ["qemu-img", "convert", "-p", "-O", dst_fmt]
    if src_fmt:
        args[3:3] = ["-f", src_fmt]
    args += [src, dst]
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    err = []
    t = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
    t.start()
    buf = b""
    last = -1.0
    while True:
        if cancel is not None and cancel.is_set():
            proc.kill()
            proc.wait()
            _remove_quietly(dst)
            raise Error("Cancelled.")
        chunk = proc.stdout.read1(256) if hasattr(proc.stdout, "read1") else proc.stdout.read(64)
        if not chunk:
            break
        buf = (buf + chunk)[-256:]
        fraction = parse_progress(buf.decode("ascii", "replace"))
        if fraction is not None and progress is not None and fraction - last >= 0.005:
            last = fraction
            progress(fraction)
    code = proc.wait()
    t.join(5)
    if code != 0:
        _remove_quietly(dst)
        message = (err[0] if err else b"").decode("utf-8", "replace").strip().splitlines()
        raise QemuImgError(message[-1] if message else "qemu-img convert failed (%d)" % code)
    if progress is not None:
        progress(1.0)


def backing_file(path):
    """The file the qcow2 disk PATH is made on top of, or None (read from its
    head, as qemu-img may not open a disk that is in use)."""
    try:
        with open(path, "rb") as f:
            head = f.read(20)
            if head[:4] != b"QFI\xfb":
                return None
            offset, size = int.from_bytes(head[8:16], "big"), int.from_bytes(head[16:20], "big")
            if not offset or not 0 < size <= 1023:
                return None
            f.seek(offset)
            name = f.read(size).decode("utf-8", "replace")
    except OSError:
        return None
    if name.startswith("file:"):
        name = name[5:]
    return os.path.join(os.path.dirname(path), name)


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


def file_allocation(path):
    """Bytes a file really takes on disk (sparse files count what is used)."""
    try:
        st = os.stat(path)
    except OSError:
        return 0
    return st.st_blocks * 512 if hasattr(st, "st_blocks") else st.st_size


def unique_path(folder, stem, ext=".qcow2"):
    path = os.path.join(folder, stem + ext)
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, "%s-%d%s" % (stem, n, ext))
        n += 1
    return path


# ------------------------------------------------------------------- host --
def kvm_usable():
    return os.access("/dev/kvm", os.R_OK | os.W_OK)


def kvm_available():
    """(True, "") when /dev/kvm can be used, else (False, why in words)."""
    info = host()
    return info["kvm"], info["kvm_reason"]


def host():
    """What this computer offers virtual machines."""
    memory = 0
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    memory = int(line.split()[1]) * 1024
                    break
    except OSError:
        pass
    reason = ""
    kvm = kvm_usable()
    if not kvm:
        flags = ""
        try:
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.startswith("flags"):
                        flags = line
                        break
        except OSError:
            pass
        if os.path.exists("/dev/kvm"):
            reason = "This account may not use /dev/kvm (it is not in the kvm group)."
        elif re.search(r"\b(vmx|svm)\b", flags):
            reason = ("Hardware virtualisation is switched off. Switch on Intel VT-x or AMD-V "
                      "in the computer's firmware settings (UEFI/BIOS).")
        else:
            reason = "This processor cannot run virtual machines at full speed."
    return {"kvm": kvm, "kvm_reason": reason, "memory_bytes": memory, "cpus": os.cpu_count() or 1}


# ----------------------------------------------------------------- events --
_events = {"mode": None, "lock": threading.Lock()}


def _register_events(libvirt):
    """Give libvirt an event loop, once per process (see the docstring)."""
    with _events["lock"]:
        if _events["mode"]:
            return _events["mode"]
        try:
            import gi
            gi.require_version("LibvirtGLib", "1.0")
            from gi.repository import LibvirtGLib
            LibvirtGLib.init(None)
            LibvirtGLib.event_register()
            _events["mode"] = "glib"
        except (ImportError, ValueError, AttributeError) as e:
            _log("libvirt-glib not available (%s): events through a thread" % e)
            libvirt.virEventRegisterDefaultImpl()

            def loop():
                while True:
                    try:
                        libvirt.virEventRunDefaultImpl()
                    except Exception as err:          # noqa: BLE001
                        _log("event loop: %s" % err)
                        time.sleep(1)
            threading.Thread(target=loop, name="libvirt-events", daemon=True).start()
            _events["mode"] = "thread"
        return _events["mode"]


def _on_main(func, *args):
    if _events["mode"] == "glib":
        func(*args)
        return
    try:
        from gi.repository import GLib
        GLib.idle_add(lambda: (func(*args), False)[1])
    except ImportError:
        func(*args)


# ---------------------------------------------------------------- manager --
class Manager:
    def __init__(self, uri=None, events=True, images_dir=None):
        if uri is None and os.environ.get("KITE_MACHINES_NO_ENGINES") == "1":
            raise Unavailable("Virtual machines are switched off here (KITE_MACHINES_NO_ENGINES).")
        try:
            import libvirt
        except ImportError:
            raise Unavailable("The virtual machine engine is not installed (python3-libvirt).")
        self.libvirt = libvirt
        libvirt.registerErrorHandler(lambda *_a: None, None)   # no stray prints
        self.uri = uri or SESSION_URI
        self.images_dir = images_dir or default_images_dir()
        self.events = bool(events)
        if self.events:
            _register_events(libvirt)
        self._conn = None
        self._lock = threading.RLock()
        self._watchers = {}
        self._next_token = 1
        self._event_ids = []

    # ---- the connection ----
    @property
    def session(self):
        return self.uri == SESSION_URI

    def service_running(self):
        """True when libvirtd runs for this account (session URI): its pid
        file names a live process. Other URIs: True."""
        if not self.session:
            return True
        if self._conn is not None:
            return True
        try:
            with open(os.path.join(runtime_dir(), "libvirt", "libvirtd.pid")) as f:
                pid = int(f.read().strip() or 0)
        except (OSError, ValueError):
            return False
        return pid > 0 and os.path.exists("/proc/%d" % pid)

    def conn(self):
        with self._lock:
            if self._conn is not None:
                try:
                    if self._conn.isAlive():
                        return self._conn
                except self.libvirt.libvirtError:
                    pass
                self._conn = None
            try:
                conn = self.libvirt.open(self.uri)
            except self.libvirt.libvirtError as e:
                raise Unavailable("The virtual machine service could not start: %s" % _msg(e))
            if conn is None:
                raise Unavailable("The virtual machine service could not start.")
            self._conn = conn
            if self.events:
                try:
                    conn.setKeepAlive(-1, 0)
                except self.libvirt.libvirtError:
                    pass
                try:
                    conn.registerCloseCallback(self._closed, None)
                except self.libvirt.libvirtError:
                    pass
                try:
                    self._event_ids = [conn.domainEventRegisterAny(
                        None, self.libvirt.VIR_DOMAIN_EVENT_ID_LIFECYCLE, self._lifecycle, None)]
                except self.libvirt.libvirtError as e:
                    _log("no lifecycle events: %s" % _msg(e))
            return conn

    def close(self):
        with self._lock:
            conn, self._conn = self._conn, None
            if conn is None:
                return
            for eid in self._event_ids:
                try:
                    conn.domainEventDeregisterAny(eid)
                except self.libvirt.libvirtError:
                    pass
            self._event_ids = []
            try:
                conn.unregisterCloseCallback()
            except self.libvirt.libvirtError:
                pass
            try:
                conn.close()
            except self.libvirt.libvirtError:
                pass

    def _closed(self, _conn, _reason, _opaque):
        with self._lock:
            self._conn = None
            self._event_ids = []
        self._emit(None, "disconnected")

    # ---- events ----
    def watch(self, callback):
        token = self._next_token
        self._next_token += 1
        self._watchers[token] = callback
        return token

    def unwatch(self, token):
        self._watchers.pop(token, None)

    def _emit(self, name, state):
        for callback in list(self._watchers.values()):
            try:
                _on_main(callback, name, state)
            except Exception as e:            # noqa: BLE001
                _log("watcher: %s" % e)

    def _lifecycle(self, _conn, dom, event, _detail, _opaque):
        lv = self.libvirt
        state = {lv.VIR_DOMAIN_EVENT_DEFINED: "defined", lv.VIR_DOMAIN_EVENT_UNDEFINED: "undefined",
                 lv.VIR_DOMAIN_EVENT_STARTED: "running", lv.VIR_DOMAIN_EVENT_SUSPENDED: "paused",
                 lv.VIR_DOMAIN_EVENT_RESUMED: "running", lv.VIR_DOMAIN_EVENT_STOPPED: "off",
                 lv.VIR_DOMAIN_EVENT_SHUTDOWN: "stopping",
                 lv.VIR_DOMAIN_EVENT_PMSUSPENDED: "sleeping",
                 lv.VIR_DOMAIN_EVENT_CRASHED: "crashed"}.get(event, "changed")
        try:
            name = dom.name()
        except lv.libvirtError:
            name = None
        self._emit(name, state)

    # ---- lookups ----
    def _dom(self, name):
        try:
            return self.conn().lookupByName(name)
        except self.libvirt.libvirtError as e:
            if e.get_error_code() == self.libvirt.VIR_ERR_NO_DOMAIN:
                raise Error("There is no virtual machine called %s." % name)
            raise Error(_msg(e))

    def exists(self, name):
        try:
            self.conn().lookupByName(name)
            return True
        except self.libvirt.libvirtError:
            return False

    def xml(self, name, inactive=True):
        flags = self.libvirt.VIR_DOMAIN_XML_SECURE
        if inactive:
            flags |= self.libvirt.VIR_DOMAIN_XML_INACTIVE
        return self._dom(name).XMLDesc(flags)

    def spec(self, name):
        return vmxml.parse(self.xml(name))

    def state_of(self, dom):
        lv = self.libvirt
        state, reason = dom.state()
        if state in (lv.VIR_DOMAIN_RUNNING, lv.VIR_DOMAIN_BLOCKED):
            return "running"
        if state == lv.VIR_DOMAIN_PAUSED:
            if reason in (lv.VIR_DOMAIN_PAUSED_SAVE, lv.VIR_DOMAIN_PAUSED_SNAPSHOT,
                          getattr(lv, "VIR_DOMAIN_PAUSED_STARTING_UP", -1)):
                return "saving" if reason != getattr(lv, "VIR_DOMAIN_PAUSED_STARTING_UP", -1) else "starting"
            return "paused"
        if state == lv.VIR_DOMAIN_SHUTDOWN:
            return "stopping"
        if state == lv.VIR_DOMAIN_CRASHED:
            return "crashed"
        if state == lv.VIR_DOMAIN_PMSUSPENDED:
            return "sleeping"
        try:
            if dom.hasManagedSaveImage(0):
                return "suspended"
        except lv.libvirtError:
            pass
        return "off"

    def state(self, name):
        return self.state_of(self._dom(name))

    def _describe(self, spec, state, dom=None):
        disks = []
        for d in spec["disks"]:
            path = d.get("path")
            capacity = allocation = 0
            if dom is not None and d.get("target"):
                try:
                    capacity, allocation, _phys = dom.blockInfo(d["target"], 0)
                except self.libvirt.libvirtError:
                    pass
            if path and not allocation:
                allocation = file_allocation(path)
            if path and not capacity and os.path.exists(path):
                capacity = _virtual_size(path)
            disks.append({"target": d.get("target"), "path": path, "format": d.get("format"),
                          "bus": d.get("bus"), "capacity": capacity, "allocation": allocation})
        os_name = spec.get("os_name") or _os_name_from_id(spec.get("os_id")) or "Unknown system"
        return {
            "name": spec["name"], "uuid": spec.get("uuid", ""), "title": spec.get("title") or spec["name"],
            "state": state, "state_text": STATE_TEXT.get(state, state.capitalize()),
            "os_id": spec.get("os_id", ""), "os_name": os_name, "windows": spec.get("windows", False),
            "memory_mib": spec["memory_mib"], "vcpus": spec["vcpus"], "firmware": spec["firmware"],
            "secure_boot": spec["secure_boot"], "tpm": spec["tpm"], "kvm": spec["kvm"],
            "has_saved_state": state == "suspended", "disks": disks,
            "disk_capacity": sum(d["capacity"] for d in disks),
            "disk_allocation": sum(d["allocation"] for d in disks),
            "iso": spec.get("iso"), "forwards": spec.get("forwards", []),
            "shared_folder": spec.get("shared_folder"), "accel3d": spec.get("accel3d", False),
            "network": spec.get("network"), "nvram": spec.get("nvram"),
        }

    def info(self, name):
        dom = self._dom(name)
        spec = vmxml.parse(dom.XMLDesc(self.libvirt.VIR_DOMAIN_XML_INACTIVE))
        return self._describe(spec, self.state_of(dom), dom)

    def list(self, start_service=True):
        if not start_service and self.session and not self.service_running():
            return self._list_from_disk()
        conn = self.conn()
        out = []
        for dom in conn.listAllDomains(0):
            try:
                spec = vmxml.parse(dom.XMLDesc(self.libvirt.VIR_DOMAIN_XML_INACTIVE))
                out.append(self._describe(spec, self.state_of(dom), dom))
            except (self.libvirt.libvirtError, ET.ParseError) as e:
                _log("skipping a machine: %s" % e)
        out.sort(key=lambda v: v["title"].lower())
        return out

    def _definitions(self):
        """(spec, xml path) of every machine defined in the session config."""
        folder = config_dir()
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return []
        out = []
        for fname in names:
            if not fname.endswith(".xml"):
                continue
            try:
                with open(os.path.join(folder, fname), encoding="utf-8") as f:
                    out.append(vmxml.parse(f.read()))
            except (OSError, ET.ParseError, ValueError, AttributeError):
                continue
        return out

    def _list_from_disk(self):
        out = []
        for spec in self._definitions():
            state = "suspended" if os.path.exists(managed_save_path(spec["name"])) else "off"
            out.append(self._describe(spec, state))
        out.sort(key=lambda v: v["title"].lower())
        return out

    # ---- for the Overview ----
    def disk_usage(self):
        """Bytes used by virtual machines: their disks (what they really take,
        sparse files counted by use), NVRAM, saved states and snapshots."""
        if self.session:
            specs = self._definitions()
        else:
            specs = [vmxml.parse(d.XMLDesc(self.libvirt.VIR_DOMAIN_XML_INACTIVE))
                     for d in self.conn().listAllDomains(0)]
        seen = set()
        total = 0
        for spec in specs:
            paths = [d["path"] for d in spec["disks"] if d.get("path") and not d.get("readonly")]
            if spec.get("nvram"):
                paths.append(spec["nvram"])
            if self.session:
                paths.append(managed_save_path(spec["name"]))
            for path in paths:
                real = os.path.realpath(path)
                if real not in seen:
                    seen.add(real)
                    total += file_allocation(real)
        total += _tree_size(os.path.join(data_dir(), "snapshots"))
        return total

    # ---- life ----
    def _call(self, name, what, *args):
        dom = self._dom(name)
        try:
            return getattr(dom, what)(*args)
        except self.libvirt.libvirtError as e:
            raise Error(_msg(e))

    def start(self, name):
        dom = self._dom(name)
        spec = vmxml.parse(dom.XMLDesc(self.libvirt.VIR_DOMAIN_XML_INACTIVE))
        if spec["kvm"] and not kvm_usable():
            raise Error("This machine was made for fast hardware virtualisation (KVM), which "
                        "is not available now. %s" % host()["kvm_reason"])
        if spec.get("shared_folder") and not os.path.isdir(spec["shared_folder"]):
            raise Error("The shared folder %s is missing. Choose another one in the machine's "
                        "settings, or stop sharing." % spec["shared_folder"])
        self.snapshots(name).before_start()
        try:
            if not dom.isActive():              # a finished revert may have brought it back running
                dom.create()
        except self.libvirt.libvirtError as e:
            raise Error(_msg(e))

    def shutdown(self, name):
        self._call(name, "shutdownFlags", 0)

    def force_off(self, name):
        self._call(name, "destroy")

    def reboot(self, name):
        self._call(name, "reboot", 0)

    def reset(self, name):
        self._call(name, "reset", 0)

    def pause(self, name):
        self._call(name, "suspend")

    def resume(self, name):
        self._call(name, "resume")

    def suspend(self, name):
        """Save the machine's memory to disk and stop it (VMware's Suspend);
        it carries on from there at its next start."""
        self._call(name, "managedSave", 0)

    def discard_saved_state(self, name):
        self._call(name, "managedSaveRemove", 0)

    def send_keys(self, name, keycodes):
        """Press KEYCODES (Linux input codes) together in the guest."""
        self._call(name, "sendKey", self.libvirt.VIR_KEYCODE_SET_LINUX, 0, list(keycodes), len(keycodes), 0)

    def open_graphics_fd(self, name):
        """A socket to the machine's SPICE server (no port, no password)."""
        return self._call(name, "openGraphicsFD", 0, self.libvirt.VIR_DOMAIN_OPEN_GRAPHICS_SKIPAUTH)

    # ---- make, copy, remove ----
    def unique_name(self, base):
        base = vmxml.safe_name(base)
        try:
            taken = {d.name() for d in self.conn().listAllDomains(0)}
        except self.libvirt.libvirtError:
            taken = set()
        if base not in taken:
            return base
        n = 2
        while "%s %d" % (base, n) in taken:
            n += 1
        return "%s %d" % (base, n)

    def create(self, spec):
        """Define a new machine from SPEC (vmxml); disks without a path but
        with size_gib are made in the images folder. Returns its name."""
        spec = dict(spec)
        spec["name"] = self.unique_name(spec.get("name") or "Virtual machine")
        # KVM only where /dev/kvm can be used: spec_defaults() asks for it,
        # and a KVM machine on a computer without it fails with libvirt's
        # misleading "Unable to find 'efi' firmware" (seen on a KiteOS VM).
        if spec.get("kvm") is None or (spec.get("kvm") and not kvm_usable()):
            spec["kvm"] = kvm_usable()
        if spec.get("tpm") or spec.get("secure_boot"):
            spec["firmware"] = "uefi"
        made = []
        disks = []
        try:
            for disk in spec.get("disks") or []:
                disk = dict(disk)
                if not disk.get("path"):
                    disk["path"] = unique_path(self.images_dir, vmxml.file_stem(spec["name"]))
                if not os.path.exists(disk["path"]):
                    img_create(disk["path"], int(float(disk.get("size_gib") or 20) * 1024 ** 3),
                               disk.get("format") or "qcow2")
                    made.append(disk["path"])
                disks.append(disk)
            spec["disks"] = disks
            xml = vmxml.build(spec)
            self.conn().defineXML(xml)
        except self.libvirt.libvirtError as e:
            for path in made:
                _remove_quietly(path)
            raise Error(_msg(e))
        except Exception:
            for path in made:
                _remove_quietly(path)
            raise
        return spec["name"]

    def define_xml(self, xml):
        try:
            return self.conn().defineXML(xml).name()
        except self.libvirt.libvirtError as e:
            raise Error(_msg(e))

    def owned_files(self, name):
        """The files Delete removes with the machine: its writable disks,
        but for those another machine has too."""
        spec = self.spec(name)
        others = self._disks_of_others(name)
        return [d["path"] for d in spec["disks"]
                if d.get("path") and not d.get("readonly") and not d.get("shareable")
                and os.path.isfile(d["path"]) and os.path.realpath(d["path"]) not in others]

    def _disks_of_others(self, name):
        """Every file another machine of this account reads or writes (a disk
        made on top of another one needs that one too)."""
        used = set()
        for dom in self.conn().listAllDomains(0):
            if dom.name() == name:
                continue
            for d in vmxml.parse(dom.XMLDesc(self.libvirt.VIR_DOMAIN_XML_INACTIVE))["disks"]:
                path = d.get("path")
                for _ in range(16):             # its backing files
                    if not path or os.path.realpath(path) in used:
                        break
                    used.add(os.path.realpath(path))
                    path = backing_file(path)
        return used

    def delete(self, name, delete_disks=True):
        dom = self._dom(name)
        lv = self.libvirt
        files = self.owned_files(name) if delete_disks else []
        uuid = dom.UUIDString()
        try:
            if dom.isActive():
                dom.destroy()
        except lv.libvirtError as e:
            raise Error(_msg(e))
        flags = 0
        for flag in ("VIR_DOMAIN_UNDEFINE_MANAGED_SAVE", "VIR_DOMAIN_UNDEFINE_SNAPSHOTS_METADATA",
                     "VIR_DOMAIN_UNDEFINE_NVRAM", "VIR_DOMAIN_UNDEFINE_CHECKPOINTS_METADATA",
                     "VIR_DOMAIN_UNDEFINE_TPM"):
            flags |= getattr(lv, flag, 0)
        for attempt in (flags, flags & (lv.VIR_DOMAIN_UNDEFINE_MANAGED_SAVE |
                                         lv.VIR_DOMAIN_UNDEFINE_SNAPSHOTS_METADATA), 0):
            try:
                dom.undefineFlags(attempt)
                break
            except lv.libvirtError as e:
                if attempt == 0 or e.get_error_code() not in (lv.VIR_ERR_INVALID_ARG, lv.VIR_ERR_NO_SUPPORT):
                    raise Error(_msg(e))
        for path in files:
            _remove_quietly(path)
        shutil.rmtree(os.path.join(data_dir(), "snapshots", uuid), ignore_errors=True)
        left = [p for p in files if os.path.exists(p)]
        if left:
            raise Error("The machine is deleted, but %s could not be." % ", ".join(left))
        return files

    def clone(self, name, new_name=None, progress=None, cancel=None):
        """A full copy of NAME (off, no saved state) as NEW_NAME. PROGRESS
        (fraction) is called while the disks are copied."""
        dom = self._dom(name)
        state = self.state_of(dom)
        if state != "off":
            raise Error("Shut the machine down before you copy it%s." %
                        (" (it has a saved state: start it and shut it down, or discard the state)"
                         if state == "suspended" else ""))
        xml = dom.XMLDesc(self.libvirt.VIR_DOMAIN_XML_INACTIVE | self.libvirt.VIR_DOMAIN_XML_SECURE)
        spec = vmxml.parse(xml)
        new_name = self.unique_name(new_name or "%s copy" % name)
        stem = vmxml.file_stem(new_name)
        sources = [d for d in spec["disks"] if d.get("path") and not d.get("readonly")
                   and not d.get("shareable") and os.path.isfile(d["path"])]
        sizes = [max(1, file_allocation(d["path"])) for d in sources]
        total = float(sum(sizes)) or 1.0
        disk_map, made = {}, []
        done = 0.0
        try:
            for i, d in enumerate(sources):
                folder = self.images_dir
                dst = unique_path(folder, stem if i == 0 else "%s-%d" % (stem, i + 1))

                def step(fraction, base=done, share=sizes[i] / total):
                    if progress:
                        progress(base + fraction * share)
                img_convert(d["path"], dst, src_fmt=d.get("format"), dst_fmt="qcow2",
                            progress=step, cancel=cancel)
                made.append(dst)
                disk_map[d["path"]] = (dst, "qcow2")
                done += sizes[i] / total
            nvram = None
            if spec.get("nvram") and os.path.isfile(spec["nvram"]):
                # never libvirt's own default name (<name>_VARS.fd): a later
                # machine given that name would share, and on delete remove,
                # this one's UEFI variables (review 2026-12-21)
                nvram = os.path.join(config_dir(), "nvram", "%s-clone-%s_VARS.fd" % (stem, uuid_mod.uuid4().hex[:8]))
                while os.path.exists(nvram):
                    nvram = os.path.join(config_dir(), "nvram", "%s-clone-%s_VARS.fd" % (stem, uuid_mod.uuid4().hex[:8]))
                os.makedirs(os.path.dirname(nvram), exist_ok=True)
                shutil.copyfile(spec["nvram"], nvram)
                made.append(nvram)
            new_xml = vmxml.clone(xml, new_name, disk_map, nvram)
            self.conn().defineXML(new_xml)
        except self.libvirt.libvirtError as e:
            for path in made:
                _remove_quietly(path)
            raise Error(_msg(e))
        except Exception:
            for path in made:
                _remove_quietly(path)
            raise
        return new_name

    def rename(self, name, new_name):
        new_name = vmxml.safe_name(new_name)
        if new_name == name:
            return name
        if self.exists(new_name):
            raise Error("There is already a machine called %s." % new_name)
        dom = self._dom(name)
        if dom.isActive():
            raise Error("Shut the machine down before you rename it.")
        if self.state_of(dom) == "suspended":
            raise Error("The machine has a saved state: start it and shut it down before you rename it.")
        try:
            dom.rename(new_name, 0)
        except self.libvirt.libvirtError as e:
            raise Error(_msg(e))
        return new_name

    # ---- settings ----
    def _redefine(self, name, change):
        dom = self._dom(name)
        xml = dom.XMLDesc(self.libvirt.VIR_DOMAIN_XML_INACTIVE | self.libvirt.VIR_DOMAIN_XML_SECURE)
        try:
            new = change(xml)
        except ValueError as e:
            raise Error(str(e))
        try:
            self.conn().defineXML(new)
        except self.libvirt.libvirtError as e:
            raise Error(_msg(e))
        return bool(dom.isActive()) or self.state_of(dom) == "suspended"

    def set_vcpus(self, name, n):
        n = max(1, int(n))
        return self._redefine(name, lambda xml: vmxml.set_vcpus(xml, n))

    def set_memory(self, name, mib):
        mib = max(128, int(mib))
        return self._redefine(name, lambda xml: vmxml.set_memory(xml, mib))

    def add_disk(self, name, size_gib):
        spec = self.spec(name)
        path = unique_path(self.images_dir, vmxml.file_stem(name) + "-disk%d" % (len(spec["disks"]) + 1))
        img_create(path, int(float(size_gib) * 1024 ** 3))
        try:
            return self._redefine(name, lambda xml: vmxml.add_disk(xml, path)[0])
        except Exception:
            _remove_quietly(path)
            raise

    def resize_disk(self, name, target, size_gib):
        dom = self._dom(name)
        spec = vmxml.parse(dom.XMLDesc(self.libvirt.VIR_DOMAIN_XML_INACTIVE))
        disk = next((d for d in spec["disks"] if d.get("target") == target), None)
        if disk is None or not disk.get("path"):
            raise Error("The machine has no disk %s." % target)
        size = int(float(size_gib) * 1024 ** 3)
        current = _virtual_size(disk["path"])
        if current and size < current:
            raise Error("A disk can only grow (it is %s now)." % _gib(current))
        if dom.isActive():
            try:
                dom.blockResize(target, size, self.libvirt.VIR_DOMAIN_BLOCK_RESIZE_BYTES)
            except self.libvirt.libvirtError as e:
                raise Error(_msg(e))
        else:
            if self.state_of(dom) == "suspended":
                raise Error("The machine has a saved state: start it first (the disk can grow while it runs).")
            img_resize(disk["path"], size)
        return False

    def set_media(self, name, iso):
        """ISO in the machine's CD/DVD drive (None: eject). Live when it runs."""
        dom = self._dom(name)
        lv = self.libvirt
        xml = dom.XMLDesc(lv.VIR_DOMAIN_XML_INACTIVE | lv.VIR_DOMAIN_XML_SECURE)
        device, existed = vmxml.cdrom_device(xml, iso)
        if not existed:
            self.conn().defineXML(vmxml.set_cdrom(xml, iso))
            return bool(dom.isActive())
        flags = lv.VIR_DOMAIN_AFFECT_CONFIG
        if dom.isActive():
            flags |= lv.VIR_DOMAIN_AFFECT_LIVE
        try:
            dom.updateDeviceFlags(device, flags | getattr(lv, "VIR_DOMAIN_DEVICE_MODIFY_FORCE", 0))
        except lv.libvirtError as e:
            raise Error(_msg(e))
        return False

    def set_forwards(self, name, forwards):
        clean = []
        for f in forwards:
            host_port, guest = int(f["host"]), int(f.get("guest") or f["host"])
            if not (0 < host_port < 65536 and 0 < guest < 65536):
                raise Error("Ports go from 1 to 65535.")
            proto = (f.get("proto") or "tcp").lower()
            if proto not in ("tcp", "udp"):
                raise Error("A forward is TCP or UDP.")
            clean.append({"proto": proto, "host": host_port, "guest": guest})
        seen = set()
        for f in clean:
            key = (f["proto"], f["host"])
            if key in seen:
                raise Error("Host port %d (%s) is forwarded twice." % (f["host"], f["proto"].upper()))
            seen.add(key)
        return self._redefine(name, lambda xml: vmxml.set_forwards(xml, clean))

    def set_shared_folder(self, name, path):
        if path and not os.path.isdir(path):
            raise Error("%s is not a folder." % path)
        return self._redefine(name, lambda xml: vmxml.set_shared_folder(xml, path))

    def set_3d(self, name, on):
        return self._redefine(name, lambda xml: vmxml.set_3d(xml, on))

    # ---- screen ----
    def screenshot(self, name, max_width=None):
        """The machine's screen as PNG bytes (scaled to at most MAX_WIDTH
        pixels wide), or None when it is not running."""
        dom = self._dom(name)
        lv = self.libvirt
        if not dom.isActive() or self.state_of(dom) not in ("running", "paused"):
            return None
        stream = self.conn().newStream(0)
        try:
            mime = dom.screenshot(stream, 0, 0)
            data = bytearray()
            while True:
                got = stream.recv(256 * 1024)
                if got == -2:
                    continue
                if not got:
                    break
                data.extend(got)
            stream.finish()
        except lv.libvirtError as e:
            try:
                stream.abort()
            except lv.libvirtError:
                pass
            raise Error(_msg(e))
        data = bytes(data)
        if mime == "image/png" and not max_width:
            return data
        if mime in ("image/x-portable-pixmap", "image/x-portable-anymap") or data[:2] == b"P6":
            width, height, pixels = parse_ppm(data)
            return png_rgb(width, height, pixels, max_width)
        return data

    # ---- snapshots ----
    def snapshots(self, name):
        from . import snapshots
        return snapshots.Store(self, name)

    # ---- session end, Battery saver ----
    def _active_doms(self):
        if self.session and not self.service_running():
            return []
        try:
            return self.conn().listAllDomains(self.libvirt.VIR_CONNECT_LIST_DOMAINS_ACTIVE)
        except (self.libvirt.libvirtError, Unavailable) as e:
            _log("cannot list the running machines: %s" % e)
            return []

    def save_running(self, shutdown_wait=SHUTDOWN_WAIT):
        """At session end: suspend every running machine to disk. One that
        cannot be saved (libvirt refuses a machine with a shared folder,
        virtiofs) is shut down as its own power button would, and only
        switched off when it has not stopped after SHUTDOWN_WAIT seconds:
        never a pulled plug while there is time."""
        lv = self.libvirt
        ours = set(_read_paused().get("uuids", []))
        saved, refused = [], []
        for dom in self._active_doms():
            try:
                name = dom.name()
                flags = 0
                if dom.UUIDString() in ours:
                    flags = lv.VIR_DOMAIN_SAVE_RUNNING      # Battery saver paused it, not the person
                dom.managedSave(flags)
                saved.append(name)
                _log("saved %s" % name)
            except lv.libvirtError as e:
                _log("could not save %s (%s): shutting it down" % (dom.name(), _msg(e)))
                refused.append(dom)
        for dom in refused:
            try:
                if dom.info()[0] == lv.VIR_DOMAIN_PAUSED:
                    dom.resume()                    # a paused guest cannot hear its power button
                dom.shutdown()
            except lv.libvirtError as e:
                _log("could not ask %s to shut down: %s" % (dom.name(), _msg(e)))
        deadline = time.monotonic() + shutdown_wait
        while refused and time.monotonic() < deadline:
            time.sleep(1)
            still = []
            for dom in refused:
                try:
                    if dom.isActive():
                        still.append(dom)
                except lv.libvirtError:
                    pass
            refused = still
        for dom in refused:
            try:
                _log("%s did not shut down in %d s: switched off" % (dom.name(), shutdown_wait))
                dom.destroy()
            except lv.libvirtError as e:
                _log("could not switch %s off: %s" % (dom.name(), _msg(e)))
        return saved

    def pause_all(self):
        lv = self.libvirt
        paused, uuids = [], []
        for dom in self._active_doms():
            try:
                if self.state_of(dom) != "running":
                    continue
                dom.suspend()
                paused.append(dom.name())
                uuids.append(dom.UUIDString())
            except lv.libvirtError as e:
                _log("could not pause a machine: %s" % _msg(e))
        if uuids:
            data = _read_paused()
            data["uuids"] = sorted(set(data.get("uuids", [])) | set(uuids))
            data["uri"] = self.uri
            _write_paused(data)
        return paused

    def resume_paused_by_us(self):
        lv = self.libvirt
        data = _read_paused()
        uuids = data.get("uuids", [])
        resumed = []
        if uuids and (not self.session or self.service_running()):
            for uuid in uuids:
                try:
                    dom = self.conn().lookupByUUIDString(uuid)
                    if self.state_of(dom) == "paused":
                        dom.resume()
                        resumed.append(dom.name())
                except (lv.libvirtError, Unavailable):
                    continue
        _remove_quietly(paused_file())
        return resumed

    def host(self):
        return host()

    def kvm_available(self):
        return kvm_available()


# ---------------------------------------------------------------- helpers --
def _msg(e):
    text = e.get_error_message() if hasattr(e, "get_error_message") else str(e)
    return (text or str(e)).strip()


def _gib(n):
    return "%.0f GB" % (n / 1e9) if n >= 1e9 else "%.0f MB" % (n / 1e6)


def _virtual_size(path):
    if path.endswith(".iso") or not have_qemu_img():
        try:
            return os.path.getsize(path)
        except OSError:
            return 0
    try:
        return int(img_info(path).get("virtual-size") or 0)
    except (Error, ValueError, OSError, subprocess.SubprocessError):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0


def _tree_size(folder):
    total = 0
    for root, _dirs, files in os.walk(folder):
        for f in files:
            total += file_allocation(os.path.join(root, f))
    return total


_OS_NAMES = {"microsoft.com/win/11": "Windows 11", "microsoft.com/win/10": "Windows 10"}


def _os_name_from_id(os_id):
    if not os_id:
        return ""
    for key, name in _OS_NAMES.items():
        if key in os_id:
            return name
    tail = os_id.rstrip("/").split("/")
    if len(tail) >= 2 and tail[-2] and tail[-1]:
        return ("%s %s" % (tail[-2], tail[-1])).capitalize() if not tail[-2][0].isupper() else "%s %s" % (tail[-2], tail[-1])
    return ""


def _read_paused():
    try:
        with open(paused_file(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_paused(data):
    path = paused_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def parse_ppm(data):
    """(width, height, RGB bytes) of a binary PPM (P6, maxval 255)."""
    if data[:2] != b"P6":
        raise ValueError("not a PPM picture")
    fields, pos = [], 2
    while len(fields) < 3:
        while data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b"#":
            while data[pos:pos + 1] not in (b"\n", b""):
                pos += 1
            continue
        start = pos
        while not data[pos:pos + 1].isspace():
            pos += 1
        fields.append(int(data[start:pos]))
    pos += 1                                   # one whitespace after maxval
    width, height, maxval = fields
    if maxval != 255:
        raise ValueError("PPM with maxval %d" % maxval)
    return width, height, data[pos:pos + width * height * 3]


def png_rgb(width, height, pixels, max_width=None):
    """PNG bytes of RGB PIXELS, scaled down (nearest pixel) to MAX_WIDTH."""
    if max_width and width > max_width:
        step = width / float(max_width)
        new_w = int(max_width)
        new_h = max(1, int(height / step))
        cols = [int(x * step) * 3 for x in range(new_w)]
        rows = []
        stride = width * 3
        for y in range(new_h):
            row = pixels[int(y * step) * stride:(int(y * step) + 1) * stride]
            out = bytearray(new_w * 3)
            for i, c in enumerate(cols):
                out[i * 3:i * 3 + 3] = row[c:c + 3]
            rows.append(bytes(out))
        width, height = new_w, new_h
    else:
        stride = width * 3
        rows = [pixels[y * stride:(y + 1) * stride] for y in range(height)]
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(kind, body):
        return (struct.pack(">I", len(body)) + kind + body +
                struct.pack(">I", zlib.crc32(kind + body) & 0xffffffff))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b""))
