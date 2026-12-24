# Work package F1: KiteOS Files (the file manager)

Container `kite2-f1`, port 6087, screenshot prefix `f1-`. Read `CLAUDE.md` and
all of `docs/DESKTOP2.md` first; its "Rules for an agent working on a package"
bind you.

Your files, all under `packages/kite-shell/`: `usr/lib/kite/apps/kite-files`,
`usr/lib/kite/apps/kitefiles/**`, `usr/bin/kite-files`,
`usr/share/kite/apps/files.css`, `usr/share/applications/kite-files.desktop`,
plus `tests/shell/test_files_*.py`.

KiteOS Files replaces Thunar (XFCE is being removed). It is the desktop
sibling of the owner's Android Files app: read
`C:\Users\IwanKurnia\Code\Personal\files-android\docs\design\README.md` and
look through `Main.dc.html`, `Browse.dc.html`, `Details.dc.html`,
`Select.dc.html`, `Search.dc.html`, `Archive.dc.html`, `Compress.dc.html`,
`Conflict.dc.html`, `Trash.dc.html` there (read-only; never change that
repository) for wording, the shape of things and behaviour. Keep its spirit
(pills and circles, cards, a centred pill for view choice, calm and roomy) in a
desktop window with a side bar; do not copy a phone layout.

**Use the shared toolkit** `/usr/lib/kite/ui/kiteui.py` and
`/usr/share/kite/ui/kite-ui.css` (worktree: `packages/kite-shell/usr/lib/kite/ui/`,
`usr/share/kite/ui/`; read both first). `kiteui.init("kite-files")`,
`kiteui.Window`, and its buttons, cards, rows, dialogs and `run_async`. You do
not own those two files: work around gaps in `files.css` and report them.

Python 3 + GTK 3 + Gio (GVfs), nothing else. `Gtk.Application` id
`org.kiteos.Files`; `kite-files [FOLDER|URI ...]` opens a window on a folder
(home by default); it is the handler for `inode/directory` (launcher with
`MimeType=inode/directory;`, `Icon=kite-files`, app id `kite-files` so the
taskbar groups it).

What it must do:

1. **Window**: header bar with Back, Forward, Up round buttons, a path bar of
   chips (click a part to go there; click the empty part or Ctrl+L to type a
   path), Search, a centred or right-hand view pill (Grid / List), a "more"
   menu (New folder, Show hidden files, Sort by, Open in Terminal,
   Properties). Side bar (`kite-sidebar`): Home, Desktop, Documents,
   Downloads, Music, Pictures, Videos (XDG user dirs that exist), Recent,
   Trash, then Devices (Gio.VolumeMonitor: internal volumes, USB sticks, SD
   cards, phones; mount on click, an eject button on removable ones; live
   updates), then Network when GVfs has bookmarks, and GTK bookmarks
   (`~/.config/gtk-3.0/bookmarks`).
2. **Views**: icon grid and detailed list (name, size, type, modified), sort
   by name, size, type or date, folders first, hidden files off by default,
   thumbnails for pictures (GdkPixbuf at the cell size, loaded off the main
   loop, cached under `~/.cache/thumbnails` in the freedesktop layout), file
   type icons from the icon theme. Large folders stay responsive (load in
   batches; a folder with 5,000 files must open without freezing). The view
   follows changes on disk (Gio.FileMonitor on the shown folder only).
3. **Actions**: open (default app through Gio), Open with (choose app, "always
   use"), New folder, Rename (F2), Copy / Cut / Paste (the clipboard format
   other file managers understand: `x-special/gnome-copied-files` and
   `text/uri-list`), Duplicate, Move to Trash (Delete), Delete for ever
   (Shift+Delete, asks), Restore from Trash, Empty Trash, drag and drop
   between folders and to and from other apps, Select all, Properties (size
   counted off the main loop, type, dates, permissions), Copy path, Open in
   Terminal (`kite-terminal --working-directory`, else another terminal),
   Set as wallpaper for pictures (writes `~/.config/kite/desktop.json`).
   Copy and move run in the background with a progress card at the bottom
   (speed, cancel), handle name conflicts (Replace / Keep both / Skip, "apply
   to all") and errors per file, and never block the window.
4. **Search**: type to filter the current folder at once; Enter searches
   below the current folder (names; stop when the folder is left).
5. **Archives**: Extract here / Extract to..., and Compress to .zip / .tar.gz,
   through `bsdtar` (libarchive-tools); listing an archive's contents before
   extracting is a bonus.
6. **Keys and mouse** as people expect: Backspace/Alt+Left back, Alt+Up up,
   Ctrl+H hidden, Ctrl+N new window, Ctrl+Shift+N new folder, Ctrl+F search,
   F5 reload, Enter open, type-ahead select, rubber-band selection, context
   menu on right click (on a file, on several, on empty space).
7. **Safe**: never follow a symlink when deleting; refuse to move a folder
   into itself; trash first, real deletion only when asked; a failed copy
   leaves no half-written file with the final name (write to a temporary name,
   rename at the end).
8. Light: nothing stays in memory after the last window closes; no background
   service; monitors only on what is shown.

GTK-free logic (sorting, conflict naming "name (2).ext", the copy engine on a
temp tree, path-bar splitting, bookmark parsing, clipboard text format, size
formatting, trash info) goes in modules without GTK and gets pytest tests.

Test in the rig with a tree you make yourself (many files, long names,
non-ASCII names, a symlink loop, a read-only folder, pictures, an archive):
screenshots of the grid, the list, the context menu, a copy in progress, a
conflict dialog, Properties, Trash, search, at 1366x768 and once at
1920x1080.
