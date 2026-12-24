#!/usr/bin/python3 -I
"""The icon theme KiteOS-Qt: icon names Qt apps ask for, as links to the
one-colour ("symbolic") icons KiteOS draws them with.

    icons.py OUT_DIR [ICONS_DIR...]     (default /usr/share/icons)

An app asks for "document-save". GTK, finding only "document-save-symbolic",
uses that; Qt does not look for it and shows no picture at all. This theme
has a link for every such name (no pictures of its own), and for the names
KDE's apps use that KiteOS has under another one. libkiteicon.so draws what a
link leads to in the text's colour. Only Qt apps are told of this theme
(kitestyle.cpp), so GTK's own look-up is as it was.
"""
import os
import sys

OTHER = {       # a KDE or older name: the freedesktop / Adwaita one
    "application-exit": "window-close", "dialog-cancel": "window-close", "dialog-close": "window-close",
    "dialog-ok": "object-select", "dialog-ok-apply": "object-select", "checkmark": "object-select",
    "configure": "emblem-system", "settings-configure": "emblem-system", "preferences-other": "emblem-system",
    "document-edit": "document-edit", "edit-rename": "document-edit", "document-export": "document-send",
    "document-import": "document-save", "document-preview": "view-reveal", "document-close": "window-close",
    "document-save-all": "document-save", "document-open-folder": "folder-open", "archive-insert": "list-add",
    "edit-reset": "edit-undo", "edit-clear-all": "edit-clear-all", "edit-clear-history": "edit-clear-all",
    "edit-clear-locationbar-rtl": "edit-clear", "edit-clear-locationbar-ltr": "edit-clear", "edit-delete-remove": "edit-delete",
    "entry-delete": "edit-delete", "entry-edit": "document-edit", "entry-new": "list-add",
    "go-parent-folder": "go-up", "arrow-up": "go-up", "arrow-down": "go-down", "arrow-left": "go-previous",
    "arrow-right": "go-next", "go-up-search": "go-up", "go-down-search": "go-down",
    "help-contextual": "help-browser", "help-hint": "help-browser", "help-contents": "help-browser", "help-faq": "help-browser",
    "view-list-details": "view-list", "view-list-icons": "view-grid", "view-list-tree": "view-list", "view-filter": "edit-find",
    "view-preview": "view-reveal", "view-visible": "view-reveal", "view-hidden": "view-conceal", "visibility": "view-reveal",
    "hint": "view-conceal", "view-left-close": "sidebar-show", "view-sidetree": "sidebar-show", "view-split-left-right": "view-dual",
    "zoom-fit-page": "zoom-fit-best", "zoom-fit-width": "zoom-fit-best", "zoom": "system-search", "search": "system-search",
    "bookmarks": "user-bookmarks", "bookmark-new": "bookmark-new", "favorite": "starred", "rating": "starred",
    "tools-report-bug": "dialog-warning", "run-build": "system-run", "document-properties": "document-properties",
    "media-playlist-append": "list-add", "media-show-subtitles": "media-view-subtitles", "player-volume": "audio-volume-high",
    "player-volume-muted": "audio-volume-muted", "media-playback-playing": "media-playback-start",
    "object-locked": "changes-prevent", "object-unlocked": "changes-allow", "document-encrypt": "changes-prevent",
    "document-decrypt": "changes-allow", "password-generate": "view-refresh", "password-copy": "edit-copy",
    "username-copy": "edit-copy", "window-new": "window-new", "tab-duplicate": "edit-copy", "tab-close": "window-close",
    "view-fullscreen": "view-fullscreen", "gtk-preferences": "emblem-system", "gtk-ok": "object-select", "stock_new": "document-new",
}
EXT = (".svg", ".png")


def names(theme):
    """(icons in colour, {name: path} of symbolic ones) of the theme at THEME."""
    colour, symbolic = set(), {}
    for folder, _dirs, files in os.walk(theme):
        for f in files:
            base, ext = os.path.splitext(f)
            if ext not in EXT:
                continue
            if base.endswith("-symbolic"):
                # KiteOS also has some for one size only (symbolic-16/status): sharp() asks for those
                if ext == ".svg" and (base[:-9] not in symbolic or os.path.basename(os.path.dirname(folder)) == "symbolic"):
                    symbolic[base[:-9]] = os.path.join(folder, f)
            elif not base.endswith("-rtl"):
                colour.add(base)
    return colour, symbolic


def links(roots):
    """{name: the symbolic icon it shows}; KiteOS's own before Adwaita's."""
    colour, symbolic = set(), {}
    for theme in ("KiteOS", "Adwaita"):
        for root in roots:
            c, s = names(os.path.join(root, theme))
            colour |= c
            for k, v in s.items():
                symbolic.setdefault(k, v)
    out = {k: v for k, v in symbolic.items() if k not in colour}
    for k, v in OTHER.items():
        if k not in colour and k not in out and v in symbolic:
            out[k] = symbolic[v]
    return out


def sharp(path):
    """KiteOS's form of a symbol for 16 px at 100 %, where it has one: its lines are on whole pixels."""
    folder, name = os.path.split(path)
    kind, context = os.path.split(folder)
    other = os.path.join(kind + "-16", context, name)
    return other if os.path.isfile(other) else path


def main(args):
    if not args:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    roots = args[1:] or ["/usr/share/icons"]
    os.makedirs(os.path.join(args[0], "actions"), exist_ok=True)
    os.makedirs(os.path.join(args[0], "actions16"), exist_ok=True)
    found = links(roots)
    # through a short link to each theme, so every name's own link fits in its
    # directory entry (under 60 bytes) and takes no room on the disk
    for short, theme in (("a", "Adwaita"), ("k", "KiteOS"), ("s", "KiteOS/symbolic-16")):
        os.symlink("../" + theme, os.path.join(args[0], short))
    for name, path in sorted(found.items()):
        root = next(r for r in roots if path.startswith(r + os.sep))
        for folder, file in (("actions", path), ("actions16", sharp(path))):
            if folder == "actions" or file != path:
                theme, rest = os.path.relpath(file, root).split(os.sep, 1)
                to = "../%s/%s" % (theme[0].lower(), rest)
                os.symlink(to.replace("../k/symbolic-16/", "../s/"), os.path.join(args[0], folder, name + ".svg"))
    with open(os.path.join(args[0], "index.theme"), "w") as f:
        f.write("[Icon Theme]\nName=KiteOS-Qt\nComment=KiteOS's icons under the names Qt apps ask for\n"
                "Inherits=KiteOS,Adwaita,hicolor\nHidden=true\nDirectories=actions16,actions\n\n"
                "[actions16]\nContext=Actions\nSize=16\nType=Fixed\n\n"
                "[actions]\nContext=Actions\nSize=16\nMinSize=8\nMaxSize=512\nType=Scalable\n")
    print("KiteOS-Qt: %d names" % len(found))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
