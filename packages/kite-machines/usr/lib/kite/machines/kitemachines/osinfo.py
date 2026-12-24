"""Operating systems for new virtual machines (libosinfo through GObject
introspection; no GTK). Works without libosinfo too, with a small table.

    available()                  -> bool   libosinfo and its database are here
    identify(iso_path)           -> entry or None   what is on an ISO
    get(os_id)                   -> entry or None   by id or short id
    known(search="")             -> [entry]         for the picker (popular first)
    generic(kind)                -> entry  "linux", "windows" or "other"
    defaults(entry, host)        -> {memory_mib, vcpus, disk_gib, firmware,
                                     secure_boot, tpm, warnings: [str],
                                     notes: [str]}
    volume_id(iso_path)          -> str    the ISO 9660 volume label
    DOWNLOADS, resolve_download(item) -> (url, sha256 or None, file name)
    download(url, dest, progress=None, cancel=None, sha256=None)

An entry is a dict: id (libosinfo's URL id), short_id, name, family
("linux", "windows", "bsd", "other"), version, windows (bool), ram_min,
ram_rec (bytes), cpus_rec, disk_rec (bytes), efi ("yes", "no" or "any":
whether UEFI is supported), virtio (the installer has virtio drivers),
tpm (needs TPM 2.0), secure_boot (needs it), release (YYYY-MM-DD or "").

libosinfo's database in Debian 13 is from June 2025: newer systems are not
known (identify() then guesses from the volume label, or returns None and
the person chooses).
"""
import hashlib
import os
import re
import threading
import urllib.request

GiB = 1024 ** 3
MiB = 1024 ** 2

_db = {"loaded": False, "db": None, "lock": threading.Lock(), "O": None}

POPULAR = ("debian13", "debian12", "ubuntu24.04", "ubuntu22.04", "fedora42", "win11", "win10",
           "linux2024", "rhel9.6", "almalinux9", "rocky9", "opensuse15.6", "freebsd14.3")

GENERIC = {
    "linux": {"id": "http://libosinfo.org/linux/2024", "short_id": "linux2024", "name": "Other Linux",
              "family": "linux", "version": "", "windows": False, "ram_min": 512 * MiB, "ram_rec": 2 * GiB,
              "cpus_rec": 2, "disk_rec": 20 * GiB, "efi": "any", "virtio": True, "tpm": False,
              "secure_boot": False, "release": ""},
    "windows": {"id": "http://microsoft.com/win/11", "short_id": "win11", "name": "Windows 11",
                "family": "windows", "version": "11", "windows": True, "ram_min": 4 * GiB, "ram_rec": 4 * GiB,
                "cpus_rec": 2, "disk_rec": 64 * GiB, "efi": "yes", "virtio": False, "tpm": True,
                "secure_boot": True, "release": "2021-10-05"},
    "other": {"id": "", "short_id": "unknown", "name": "Other system", "family": "other", "version": "",
              "windows": False, "ram_min": 256 * MiB, "ram_rec": 1 * GiB, "cpus_rec": 1, "disk_rec": 16 * GiB,
              "efi": "any", "virtio": False, "tpm": False, "secure_boot": False, "release": ""},
}

# used when libosinfo is missing: (short id, name, family, version, windows,
# ram_min, ram_rec, disk_rec, efi, tpm)
_TABLE = (
    ("debian13", "Debian 13", "linux", "13", False, 1, 2, 20, "any", False),
    ("debian12", "Debian 12", "linux", "12", False, 1, 2, 20, "any", False),
    ("ubuntu24.04", "Ubuntu 24.04 LTS", "linux", "24.04", False, 2, 4, 25, "any", False),
    ("ubuntu22.04", "Ubuntu 22.04 LTS", "linux", "22.04", False, 2, 4, 25, "any", False),
    ("fedora42", "Fedora Linux 42", "linux", "42", False, 2, 4, 20, "any", False),
    ("win11", "Microsoft Windows 11", "windows", "11", True, 4, 4, 64, "yes", True),
    ("win10", "Microsoft Windows 10", "windows", "10", True, 2, 4, 64, "any", False),
)
_TABLE_IDS = {"debian13": "http://debian.org/debian/13", "debian12": "http://debian.org/debian/12",
              "ubuntu24.04": "http://ubuntu.com/ubuntu/24.04", "ubuntu22.04": "http://ubuntu.com/ubuntu/22.04",
              "fedora42": "http://fedoraproject.org/fedora/42", "win11": "http://microsoft.com/win/11",
              "win10": "http://microsoft.com/win/10"}

# volume label -> short id, when libosinfo cannot tell (first match wins)
_VOLUME_GUESSES = (
    (r"^Debian 13", "debian13"), (r"^Debian 12", "debian12"),
    (r"^Ubuntu(-Server)? 24\.04", "ubuntu24.04"), (r"^Ubuntu(-Server)? 22\.04", "ubuntu22.04"),
    (r"^Fedora-.*-42", "fedora42"),
    (r"^(CCCOMA|CCSA|CPBA|CENA)_X64FRE", "win11"), (r"^Win11|^WIN11", "win11"),
    (r"^Win10|^WIN10|^ESD-ISO", "win10"),
)


def _load():
    with _db["lock"]:
        if _db["loaded"]:
            return _db["db"]
        _db["loaded"] = True
        try:
            import gi
            gi.require_version("Libosinfo", "1.0")
            from gi.repository import Libosinfo
            loader = Libosinfo.Loader()
            loader.process_default_path()
            db = loader.get_db()
            if len(db.get_os_list().get_elements()):
                _db["db"], _db["O"] = db, Libosinfo
        except (ImportError, ValueError, AttributeError) as e:
            print("kite-machines: no libosinfo (%s)" % e)
        except Exception as e:                # GLib.Error from a broken database
            print("kite-machines: libosinfo database: %s" % e)
        return _db["db"]


def available():
    return _load() is not None


def _family(os_obj):
    fam = (os_obj.get_family() or "").lower()
    if fam.startswith("win"):
        return "windows"
    if fam == "linux":
        return "linux"
    if "bsd" in fam:
        return "bsd"
    return "other"


def _resources(rlist):
    for r in rlist.get_elements():
        if r.get_architecture() in ("x86_64", "all", None, ""):
            return r
    return None


def _entry(os_obj):
    fam = _family(os_obj)
    rec = _resources(os_obj.get_recommended_resources())
    mini = _resources(os_obj.get_minimum_resources())

    def val(r, getter, default):
        if r is None:
            return default
        v = getattr(r, getter)()
        return v if v and v > 0 else default
    efi = "any"
    try:
        kinds = {}
        for fw in os_obj.get_complete_firmware_list(None).get_elements():
            if fw.get_architecture() in ("x86_64", "all"):
                kinds[fw.get_firmware_type()] = fw.is_supported()
        if kinds.get("efi") and kinds.get("bios") is False:
            efi = "yes"
        elif kinds.get("efi") is False or (kinds and "efi" not in kinds):
            efi = "no"
    except Exception:                          # older libosinfo
        pass
    devices = set()
    try:
        devices = {d.get_name() for d in os_obj.get_all_devices(None).get_elements()}
    except Exception:
        pass
    short = os_obj.get_short_id() or ""
    windows = fam == "windows"
    win11 = windows and (short.startswith("win11") or short.startswith("win2k22") or short.startswith("win2k25"))
    status = ""
    try:
        status = os_obj.get_release_status().value_nick
    except Exception:
        status = "released"
    return {
        "id": os_obj.get_id(), "short_id": short, "name": os_obj.get_name() or short,
        "family": fam, "version": os_obj.get_version() or "", "windows": windows,
        # some entries (Windows 11) give only minimums: they are the floor
        "ram_min": val(mini, "get_ram", 512 * MiB),
        "ram_rec": max(val(rec, "get_ram", 2 * GiB), val(mini, "get_ram", 0)),
        "cpus_rec": max(val(rec, "get_n_cpus", 2), val(mini, "get_n_cpus", 1)),
        "disk_rec": max(val(rec, "get_storage", 20 * GiB), val(mini, "get_storage", 0)),
        "efi": efi, "virtio": not windows and bool(devices & {"virtio-block", "virtio1.0-block"}),
        "tpm": win11, "secure_boot": win11, "release": os_obj.get_release_date_string() or "",
        "status": status,
    }


def _from_table(short):
    for row in _TABLE:
        if row[0] == short:
            sid, name, fam, ver, win, rmin, rrec, disk, efi, tpm = row
            return {"id": _TABLE_IDS.get(sid, ""), "short_id": sid, "name": name, "family": fam, "version": ver,
                    "windows": win, "ram_min": rmin * GiB, "ram_rec": rrec * GiB, "cpus_rec": 2,
                    "disk_rec": disk * GiB, "efi": efi, "virtio": not win, "tpm": tpm, "secure_boot": tpm,
                    "release": "", "status": "released"}
    return None


def get(os_id):
    """The entry for a libosinfo id or short id, or None."""
    if not os_id:
        return None
    db = _load()
    if db is not None:
        os_obj = db.get_os(os_id) if "://" in os_id else None
        if os_obj is None:
            for o in db.get_os_list().get_elements():
                if os_id == o.get_short_id() or os_id in (o.get_short_id_list() or []):
                    os_obj = o
                    break
        if os_obj is not None:
            return _entry(os_obj)
    for short, full in _TABLE_IDS.items():
        if os_id in (short, full):
            return _from_table(short)
    return None


def generic(kind):
    entry = dict(GENERIC.get(kind) or GENERIC["other"])
    if kind == "windows":
        found = get("win11")
        if found:
            return found
    return entry


def volume_id(path):
    """The ISO 9660 volume label (bytes 40-72 of the primary volume
    descriptor at sector 16), '' when it is not an ISO."""
    try:
        with open(path, "rb") as f:
            f.seek(16 * 2048)
            pvd = f.read(2048)
    except OSError:
        return ""
    if len(pvd) < 72 or pvd[1:6] != b"CD001":
        return ""
    return pvd[40:72].decode("ascii", "replace").strip()


def guess_from_label(label):
    for pattern, short in _VOLUME_GUESSES:
        if re.search(pattern, label or ""):
            return get(short) or _from_table(short)
    return None


def identify(path):
    """What is on the ISO at PATH: an entry, or None when nobody can tell."""
    db = _load()
    if db is not None:
        O = _db["O"]
        try:
            media = O.Media.create_from_location(path, None)
            if db.identify_media(media) and media.get_os() is not None:
                entry = _entry(media.get_os())
                entry["volume_id"] = media.get_volume_id() or ""
                return entry
        except Exception as e:                  # GLib.Error: not an ISO
            print("kite-machines: %s: %s" % (os.path.basename(path), getattr(e, "message", e)))
    return guess_from_label(volume_id(path))


_known_cache = []


def known(search=""):
    """Systems for the picker: popular first, then the rest by name; only
    released ones; SEARCH filters by name or short id."""
    db = _load()
    entries = []
    if db is not None and _known_cache:
        entries = list(_known_cache)
    elif db is not None:
        for o in db.get_os_list().get_elements():
            try:
                e = _entry(o)
            except Exception:
                continue
            # "prerelease" too: the June 2025 database has Debian 13 as one
            if e["status"] not in ("released", "rolling", "prerelease") or \
                    (e["family"] == "other" and "linux" not in e["short_id"]):
                continue
            entries.append(e)
        _known_cache.extend(entries)
    else:
        entries = [_from_table(row[0]) for row in _TABLE]
    words = (search or "").lower().split()
    if words:
        entries = [e for e in entries if all(w in (e["name"] + " " + e["short_id"]).lower() for w in words)]
    rank = {s: i for i, s in enumerate(POPULAR)}
    entries.sort(key=lambda e: (rank.get(e["short_id"], len(rank)), e["name"].lower()))
    return entries


# --------------------------------------------------------------- defaults --
def defaults(entry, host):
    """Sensible settings for ENTRY on this computer (virt.host()), and the
    warnings to show beside them."""
    entry = entry or GENERIC["other"]
    host_mem = host.get("memory_bytes") or 4 * GiB
    host_cpus = host.get("cpus") or 2
    warnings = []
    want = max(entry["ram_rec"], entry["ram_min"])
    cap = max(512 * MiB, host_mem // 2)
    memory = min(want, cap)
    memory = max(256 * MiB, memory // (256 * MiB) * (256 * MiB))
    if memory < entry["ram_min"] and host_mem - entry["ram_min"] >= 2 * GiB:
        # an installer below its minimum refuses to go on (Windows 11): give
        # it the minimum while the computer keeps 2 GB for itself
        memory = entry["ram_min"]
    if host_mem < entry["ram_min"] * 2:
        warnings.append("This computer has %s of memory, and %s needs %s for itself: it will be slow, and "
                        "this computer too while it runs." % (_gb(host_mem), entry["name"], _gb(entry["ram_min"])))
    vcpus = max(1, min(entry["cpus_rec"] or 2, max(1, host_cpus // 2)))
    disk = max(entry["disk_rec"], 8 * GiB)
    disk_gib = int((disk + GiB - 1) // GiB)
    firmware = "bios" if entry.get("efi") == "no" else "uefi"
    secure = bool(entry.get("secure_boot")) or (entry.get("windows") and firmware == "uefi"
                                                and entry.get("version", "") not in ("7", "xp", "vista"))
    tpm = bool(entry.get("tpm"))
    notes = []
    if entry.get("tpm"):
        notes.append("%s needs UEFI, Secure Boot and a TPM 2.0 chip: the machine gets all three." % entry["name"])
    if not host.get("kvm", True):
        warnings.append("This computer cannot run virtual machines at full speed. %s The machine will be "
                        "very slow%s." % (host.get("kvm_reason", ""),
                                          "; Windows is not usable like this" if entry.get("windows") else ""))
    return {"memory_mib": int(memory // MiB), "vcpus": int(vcpus), "disk_gib": disk_gib, "firmware": firmware,
            "secure_boot": bool(secure and firmware == "uefi"), "tpm": tpm, "warnings": warnings, "notes": notes,
            "windows": bool(entry.get("windows"))}


def _gb(n):
    return ("%.1f GB" % (n / GiB)).replace(".0 ", " ")


# -------------------------------------------------------------- downloads --
DOWNLOADS = (
    {"key": "debian13", "name": "Debian 13", "detail": "Network installer, about 750 MB",
     "os_id": "http://debian.org/debian/13",
     "folder": "https://cdimage.debian.org/debian-cd/current/amd64/iso-cd/", "sums": "SHA256SUMS",
     "pattern": r"debian-13[0-9.]*-amd64-netinst\.iso"},
    {"key": "ubuntu24.04", "name": "Ubuntu 24.04 LTS", "detail": "Desktop, about 6 GB",
     "os_id": "http://ubuntu.com/ubuntu/24.04",
     "folder": "https://releases.ubuntu.com/24.04/", "sums": "SHA256SUMS",
     "pattern": r"ubuntu-24\.04[0-9.]*-desktop-amd64\.iso"},
    {"key": "ubuntu24.04-server", "name": "Ubuntu Server 24.04 LTS", "detail": "Server, about 3 GB",
     "os_id": "http://ubuntu.com/ubuntu/24.04",
     "folder": "https://releases.ubuntu.com/24.04/", "sums": "SHA256SUMS",
     "pattern": r"ubuntu-24\.04[0-9.]*-live-server-amd64\.iso"},
)
VIRTIO_WIN_URL = "https://fedorapeople.org/groups/virt/virtio-win/direct-downloads/stable-virtio/virtio-win.iso"
USER_AGENT = "KiteOS-Machines/1.0"


def _fetch_text(url, limit=1 << 20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(limit).decode("utf-8", "replace")


def pick_from_sums(text, pattern):
    """(file name, sha256) of the newest file matching PATTERN in a
    SHA256SUMS listing, or None."""
    found = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            fname = parts[-1].lstrip("*")
            if re.fullmatch(pattern, fname):
                found.append((fname, parts[0].lower()))
    if not found:
        return None

    def version_key(item):
        return [int(n) for n in re.findall(r"\d+", item[0])]
    found.sort(key=version_key)
    return found[-1]


def resolve_download(item):
    """The current file of a DOWNLOADS item: (url, sha256, file name)."""
    text = _fetch_text(item["folder"] + item["sums"])
    picked = pick_from_sums(text, item["pattern"])
    if picked is None:
        raise OSError("%s is not on %s any more." % (item["name"], item["folder"]))
    fname, digest = picked
    return item["folder"] + fname, digest, fname


def download(url, dest, progress=None, cancel=None, sha256=None):
    """Fetch URL to DEST (a .part file first), PROGRESS(done, total) as it
    goes; checks SHA256 when given. Returns DEST."""
    part = dest + ".part"
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    digest = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as out:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if cancel is not None and cancel.is_set():
                    raise InterruptedError("Cancelled.")
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    if sha256 and digest.hexdigest() != sha256.lower():
        os.remove(part)
        raise OSError("The download is damaged (its checksum does not match). Try again.")
    os.replace(part, dest)
    return dest
