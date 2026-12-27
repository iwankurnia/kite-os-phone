#!/usr/bin/env python3
"""Which icon names KiteOS can ask for, and whether the KiteOS theme has them.

    python3 artwork/icons/coverage.py              write artwork/icons/COVERAGE.md
    python3 artwork/icons/coverage.py --check      exit 1 if a wanted name is missing
    python3 artwork/icons/coverage.py --scan-system  (in the test rig) record the Icon= of
                                     the installed .desktop files and of the ISO's apps
                                     in artwork/icons/system-icons.txt (needs write access)

Sources: (a) icon names in KiteOS's own packages, (b) the Icon= of installed
.desktop files and of the apps on the ISO lists (recorded by --scan-system),
(c) the names GTK 3 itself uses for its widgets, (d) the freedesktop Icon Naming
Specification, (e) common file types. A name is wanted either as a coloured
icon ("name") or as a symbolic one ("name-symbolic"); third-party brands keep
their own icons and are listed as left to the app. Standard library only.
"""
import argparse
import glob
import importlib.util
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SYSTEM_FILE = os.environ.get("KITE_ICONS_SYSTEM_FILE") or os.path.join(HERE, "system-icons.txt")
OUT = os.environ.get("KITE_ICONS_COVERAGE_FILE") or os.path.join(HERE, "COVERAGE.md")

# Third-party apps the theme has no drawing for keep their own icons (the
# well-known ones are drawn since 2026-12-15: brand() in kite-icons.py).
LEFT_TO_APP_PREFIXES = ("brave", "onlyoffice", "code", "vscode", "com.visualstudio", "vlc", "firefox", "chromium",
                        "google-", "org.mozilla", "libreoffice", "gimp", "inkscape", "thunderbird", "steam",
                        "org.gnome.", "org.kde.", "pavucontrol", "calamares-", "io.", "com.", "net.", "debian-",
                        "display-im", "foot", "yad")

# Apps on the ISO lists that the rig image does not carry, with the Icon= their
# Debian 13 .desktop files use (checked against the packages' file lists).
KNOWN_ISO = {
    "brave-browser": "ISO list: brave-browser (brand)", "code": "ISO list: code (brand)",
    "vscode": "ISO list: code (brand)", "onlyoffice-desktopeditors": "ISO list: onlyoffice (brand)",
    "blueman": "ISO list: blueman", "blueman-device": "ISO list: blueman",
    "printer": "ISO list: system-config-printer", "org.gnome.SimpleScan": "ISO list: simple-scan (brand)",
    "calamares": "ISO list: calamares", "install-debian": "ISO list: calamares-settings-debian",
    "yad": "ISO list: yad (helper dialogs)", "fwupd": "ISO list: fwupd", "preferences-desktop-keyboard":
    "ISO list: keyboard-configuration", "system-config-printer": "ISO list: system-config-printer",
}
# Strings the scanner finds next to "icon" that are not icon names: CSS style classes
# ("active" in the Files tab strip, "kite-files-address-icon" on the address bar image)
# and other look-alikes. Deliberately not icons.
NOT_ICONS = {"tray", "endable", "distributor-logo-kite", "summary", "active", "kite-files-address-icon"}

# (c) what GTK 3 draws in its own widgets (dialogs, file chooser, entries, spin buttons, ...)
GTK3 = """pan-up pan-down pan-start pan-end window-close window-minimize window-maximize window-restore
list-add list-remove edit-clear edit-find edit-copy edit-cut edit-paste edit-delete edit-select-all edit-undo
edit-redo object-select process-working view-more view-list view-grid view-refresh go-up go-down go-next
go-previous go-home open-menu document-open document-save document-new document-open-recent folder-new
dialog-warning dialog-error dialog-information dialog-question dialog-password media-eject user-home
user-desktop user-trash drive-harddisk folder-remote network-workgroup starred non-starred
system-search zoom-in zoom-out zoom-original printer audio-volume-high audio-volume-medium audio-volume-low
audio-volume-muted changes-prevent changes-allow caps-lock folder folder-documents folder-download
folder-music folder-pictures folder-videos text-x-generic image-x-generic emoji-recent emoji-people
emoji-body emoji-nature emoji-food emoji-travel emoji-activities emoji-objects emoji-symbols emoji-flags
view-reveal view-conceal media-playback-start media-playback-pause""".split()
GTK3_COLOURED = ["image-missing", "dialog-warning", "dialog-error", "dialog-information", "dialog-question",
                 "dialog-password", "folder", "text-x-generic", "image-x-generic", "application-x-executable"]

# (d) the freedesktop Icon Naming Specification (0.8.90), by context
SPEC = {
    "actions": """address-book-new application-exit appointment-new call-start call-stop contact-new
document-new document-open document-open-recent document-page-setup document-print document-print-preview
document-properties document-revert document-save document-save-as document-send edit-clear edit-copy edit-cut
edit-delete edit-find edit-find-replace edit-paste edit-redo edit-select-all edit-undo folder-new
format-indent-less format-indent-more format-justify-center format-justify-fill format-justify-left
format-justify-right format-text-direction-ltr format-text-direction-rtl format-text-bold format-text-italic
format-text-underline format-text-strikethrough go-bottom go-down go-first go-home go-jump go-last go-next
go-previous go-top go-up help-about help-contents help-faq insert-image insert-link insert-object insert-text
list-add list-remove mail-forward mail-mark-important mail-mark-junk mail-mark-notjunk mail-mark-read
mail-mark-unread mail-message-new mail-reply-all mail-reply-sender mail-send mail-send-receive media-eject
media-playback-pause media-playback-start media-playback-stop media-record media-seek-backward
media-seek-forward media-skip-backward media-skip-forward object-flip-horizontal object-flip-vertical
object-rotate-left object-rotate-right process-stop system-lock-screen system-log-out system-run system-search
system-reboot system-shutdown tools-check-spelling view-fullscreen view-refresh view-restore
view-sort-ascending view-sort-descending window-close window-new zoom-fit-best zoom-in zoom-original
zoom-out""".split(),
    "apps": """accessories-calculator accessories-character-map accessories-dictionary accessories-text-editor
help-browser multimedia-volume-control preferences-desktop-accessibility preferences-desktop-font
preferences-desktop-keyboard preferences-desktop-locale preferences-desktop-multimedia
preferences-desktop-screensaver preferences-desktop-theme preferences-desktop-wallpaper system-file-manager
system-software-install system-software-update utilities-system-monitor utilities-terminal""".split(),
    "categories": """applications-accessories applications-development applications-engineering
applications-games applications-graphics applications-internet applications-multimedia applications-office
applications-other applications-science applications-system applications-utilities preferences-desktop
preferences-desktop-peripherals preferences-desktop-personal preferences-other preferences-system
preferences-system-network system-help""".split(),
    "devices": """audio-card audio-input-microphone battery camera-photo camera-video camera-web computer
drive-harddisk drive-optical drive-removable-media input-gaming input-keyboard input-mouse input-tablet
media-flash media-floppy media-optical media-tape modem multimedia-player network-wired network-wireless pda
phone printer scanner video-display""".split(),
    "emblems": """emblem-default emblem-documents emblem-downloads emblem-favorite emblem-important emblem-mail
emblem-photos emblem-readonly emblem-shared emblem-symbolic-link emblem-synchronized emblem-system
emblem-unreadable""".split(),
    "mimetypes": """application-x-executable audio-x-generic font-x-generic image-x-generic package-x-generic
text-html text-x-generic text-x-generic-template text-x-script video-x-generic x-office-address-book
x-office-calendar x-office-document x-office-presentation x-office-spreadsheet""".split(),
    "places": """folder folder-remote network-server network-workgroup start-here user-bookmarks user-desktop
user-home user-trash""".split(),
    "status": """appointment-missed appointment-soon audio-volume-high audio-volume-low audio-volume-medium
audio-volume-muted battery-caution battery-low dialog-error dialog-information dialog-password dialog-question
dialog-warning folder-drag-accept folder-open folder-visiting image-loading image-missing mail-attachment
mail-unread mail-read mail-replied mail-signed mail-signed-verified media-playlist-repeat media-playlist-shuffle
network-error network-idle network-offline network-receive network-transmit network-transmit-receive
printer-error printer-printing security-high security-medium security-low software-update-available
software-update-urgent sync-error sync-synchronizing task-due task-past-due user-available user-away user-idle
user-offline user-trash-full weather-clear weather-clear-night weather-few-clouds weather-few-clouds-night
weather-fog weather-overcast weather-severe-alert weather-showers weather-showers-scattered weather-snow
weather-storm""".split(),
}
# Which form KiteOS shows them in: bars and buttons use -symbolic; file managers,
# menus and dialogs use the coloured ones. Devices and places appear in both.
SPEC_FORMS = {"actions": ("symbolic",), "status": ("symbolic",), "emblems": ("coloured", "symbolic"),
              "apps": ("coloured",), "categories": ("coloured",), "devices": ("coloured", "symbolic"),
              "mimetypes": ("coloured",), "places": ("coloured", "symbolic")}
SPEC_STATUS_COLOURED = """dialog-error dialog-information dialog-password dialog-question dialog-warning
image-missing image-loading security-high security-medium security-low software-update-available
software-update-urgent user-trash-full folder-open folder-drag-accept printer-error""".split()

# (e) common file types: extension -> the icon name(s) shared-mime-info gives them in Debian 13
FILETYPES = {
    "odt": ["application-vnd.oasis.opendocument.text"], "ods": ["application-vnd.oasis.opendocument.spreadsheet"],
    "odp": ["application-vnd.oasis.opendocument.presentation"], "doc": ["application-msword"],
    "docx": ["application-vnd.openxmlformats-officedocument.wordprocessingml.document"],
    "xls": ["application-vnd.ms-excel"], "xlsx": ["application-vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
    "ppt": ["application-vnd.ms-powerpoint"],
    "pptx": ["application-vnd.openxmlformats-officedocument.presentationml.presentation"],
    "csv": ["text-csv"], "md": ["text-markdown"], "py": ["text-x-python3", "text-x-python"],
    "sh": ["application-x-shellscript"], "js": ["text-javascript", "application-javascript"],
    "json": ["application-json"], "xml": ["application-xml", "text-xml"], "svg": ["image-svg+xml"],
    "iso": ["application-x-cd-image", "application-vnd.efi.iso"], "deb": ["application-vnd.debian.binary-package"],
    "zip": ["application-zip"], "7z": ["application-x-7z-compressed"], "rar": ["application-vnd.rar"],
    "tar": ["application-x-tar"], "gz": ["application-gzip"], "xz": ["application-x-xz"],
    "zst": ["application-zstd"], "mp3": ["audio-mpeg"], "flac": ["audio-flac"],
    "ogg": ["audio-x-vorbis+ogg", "audio-ogg"], "wav": ["audio-x-wav"], "mp4": ["video-mp4"],
    "mkv": ["video-x-matroska"], "webm": ["video-webm"], "jpg": ["image-jpeg"], "png": ["image-png"],
    "gif": ["image-gif"], "webp": ["image-webp"], "heic": ["image-heif"], "ttf": ["font-ttf"], "otf": ["font-otf"],
    "txt": ["text-plain"], "log": ["text-x-log"], "desktop": ["application-x-desktop"], "html": ["text-html"],
    "css": ["text-css"], "pdf": ["application-pdf"],
}

NAME_RE = re.compile(r"""["']([a-z][a-z0-9+._-]*-symbolic)["']""")
ICON_ARG_RE = re.compile(r"""(?:icon_name|icon|ICON|Icon)[A-Za-z_]*\s*[=:(,]+\s*["']([a-z][a-z0-9+._-]+)["']""")


def scan_packages():
    """(a) every icon name string in KiteOS's own packages -> set of wanted names (exact form)."""
    found = {}
    for pkg in ("kite-shell", "kite-storage", "kite-system"):
        for path in glob.glob(os.path.join(ROOT, "packages", pkg, "**", "*"), recursive=True):
            if not os.path.isfile(path) or "/icons/KiteOS/" in path.replace(os.sep, "/"):
                continue
            try:
                text = open(path, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                continue
            names = set(NAME_RE.findall(text)) | set(ICON_ARG_RE.findall(text))
            names |= set(re.findall(r"^Icon=([A-Za-z0-9+._-]+)\s*$", text, re.M))
            for n in names:
                if n not in NOT_ICONS:
                    found.setdefault(n, set()).add(os.path.relpath(path, ROOT).replace(os.sep, "/").split("/")[1])
    return found


def read_system():
    """(b) as recorded by --scan-system, plus KNOWN_ISO: name -> source."""
    out = dict(KNOWN_ISO)
    if os.path.isfile(SYSTEM_FILE):
        for ln in open(SYSTEM_FILE, encoding="utf-8"):
            ln = ln.strip()
            if ln and not ln.startswith("#"):
                name, _, src = ln.partition("\t")
                out[name] = src
    return out


def scan_system():
    lists = sorted(glob.glob(os.path.join(ROOT, "live", "config", "package-lists", "*.list.chroot")))
    pkgs = []
    for lst in lists:
        if "firmware" in lst:
            continue
        for ln in open(lst, encoding="utf-8"):
            ln = ln.split("#")[0].strip()
            if ln:
                pkgs.append(ln.split()[0])
    rows = {}
    not_installed = []
    for p in pkgs:
        r = subprocess.run(["dpkg", "-L", p], capture_output=True, text=True)
        if r.returncode:
            not_installed.append(p)
            continue
        for f in r.stdout.split():
            if f.endswith(".desktop") and "/applications/" in f and os.path.isfile(f):
                m = re.search(r"^Icon=(\S+)", open(f, encoding="utf-8", errors="replace").read(), re.M)
                if m and "/" not in m.group(1):
                    rows.setdefault(m.group(1), f"ISO list: {p}")
    for f in sorted(glob.glob("/usr/share/applications/*.desktop")):
        m = re.search(r"^Icon=(\S+)", open(f, encoding="utf-8", errors="replace").read(), re.M)
        if m and "/" not in m.group(1):
            rows.setdefault(m.group(1), "rig image: " + os.path.basename(f))
    with open(SYSTEM_FILE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Icon= names of the .desktop files in the test rig image and of the ISO's apps\n"
                 "# (written by coverage.py --scan-system; name<TAB>source)\n")
        fh.write("# ISO packages not installed in the rig (their icons not checked): "
                 + " ".join(sorted(set(not_installed))) + "\n")
        for n in sorted(rows):
            fh.write(f"{n}\t{rows[n]}\n")
    print(f"{len(rows)} names, {len(set(not_installed))} ISO packages not in the rig -> {SYSTEM_FILE}")


def left_to_app(name):
    return name.startswith(LEFT_TO_APP_PREFIXES) or "." in name and not name.startswith(
        ("application-", "text-", "image-", "audio-", "video-", "font-", "org.xfce."))


def wanted():
    """All wanted names: {name: set of sources}; names are exact (coloured, or ending -symbolic)."""
    w = {}

    def add(name, src):
        w.setdefault(name, set()).add(src)
    for n, pkgs in scan_packages().items():
        for p in pkgs:
            add(n, f"(a) {p}")
    for n, src in read_system().items():
        add(n, "(b) " + src)
    for n in GTK3:
        add(n + "-symbolic", "(c) GTK 3")
    for n in GTK3_COLOURED:
        add(n, "(c) GTK 3")
    for ctx, names in SPEC.items():
        for n in names:
            forms = SPEC_FORMS[ctx]
            if ctx == "status" and n in SPEC_STATUS_COLOURED:
                forms = ("coloured", "symbolic")
            for form in forms:
                add(n + ("-symbolic" if form == "symbolic" else ""), f"(d) spec {ctx}")
    for ext, names in FILETYPES.items():
        for n in names:
            add(n, f"(e) .{ext}")
    return w


def theme_names():
    spec = importlib.util.spec_from_file_location("kite_icons", os.path.join(HERE, "kite-icons.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    drawn = {n for (_d, n) in mod.FILES}
    aliased = {n for (_d, n) in mod.ALIASES}
    return drawn, aliased


def classify():
    drawn, aliased = theme_names()
    rows = []
    for n, srcs in sorted(wanted().items()):
        if n in drawn:
            st = "present"
        elif n in aliased:
            st = "alias"
        elif left_to_app(n):
            st = "left to the app"
        else:
            st = "MISSING"
        rows.append((n, st, sorted(srcs)))
    return rows


def write_md(rows):
    counts = {}
    for _n, st, _s in rows:
        counts[st] = counts.get(st, 0) + 1
    out = ["# KiteOS icon theme: coverage", "",
           "Written by `artwork/icons/coverage.py`; do not edit by hand. Every name KiteOS can ask for,",
           "from (a) KiteOS's own packages, (b) installed and ISO `.desktop` files",
           "(`system-icons.txt`), (c) GTK 3's own widgets, (d) the freedesktop Icon Naming",
           "Specification and (e) common file types. *present* = drawn in the theme, *alias* = another",
           "name for a drawn icon, *left to the app* = a third-party brand keeps its own icon.", "",
           "Before the completeness pass (2026-12-01) the same audit found 192 present, 88 alias,",
           "9 left to the app and 202 MISSING. Now:", "",
           "| status | names |", "|---|---|"]
    out += [f"| {st} | {counts[st]} |" for st in sorted(counts)]
    out += ["", "| name | status | wanted by |", "|---|---|---|"]
    out += [f"| `{n}` | {st} | {', '.join(s)} |" for n, st, s in rows]
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out) + "\n")
    return counts


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--scan-system", action="store_true")
    ap.add_argument("--missing", action="store_true", help="print the missing names")
    a = ap.parse_args()
    if a.scan_system:
        scan_system()
        return 0
    rows = classify()
    if a.missing:
        for n, st, s in rows:
            if st == "MISSING":
                print(n, "\t", ", ".join(s))
        return 0
    if a.check:
        missing = [n for n, st, _ in rows if st == "MISSING"]
        print(f"{len(missing)} missing")
        return 1 if missing else 0
    print(write_md(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
