# Work package F2: Terminal, Text Editor, Image Viewer, Calculator, Screenshot

Container `kite2-f2`, port 6088, screenshot prefix `f2-`. Read `CLAUDE.md` and
all of `docs/DESKTOP2.md` first; its "Rules for an agent working on a package"
bind you.

Your files, all under `packages/kite-shell/`:
`usr/lib/kite/apps/{kite-terminal,kite-text,kite-images,kite-calc,kite-screenshot-app}`,
helper modules in `usr/lib/kite/apps/kiteapps/`, the launchers
`usr/bin/{kite-terminal,kite-text,kite-images,kite-calc}`,
`usr/share/kite/apps/apps.css`,
`usr/share/applications/{kite-terminal,kite-text,kite-images,kite-calc,kite-screenshot}.desktop`,
plus `tests/shell/test_apps_*.py`.

These are KiteOS's own basic apps, in place of XFCE's (xfce4-terminal,
Mousepad, Ristretto, xfce4-screenshooter), which are being removed. Small,
quick to start, one look.

**Use the shared toolkit** `/usr/lib/kite/ui/kiteui.py` and
`/usr/share/kite/ui/kite-ui.css` (worktree: `packages/kite-shell/usr/lib/kite/ui/`,
`usr/share/kite/ui/`; read both first): `kiteui.init(NAME)`, `kiteui.Window`,
its buttons, pill groups, cards, dialogs. You do not own those two files: work
around gaps in `apps.css` and report them. Each app: Python 3 + GTK 3,
`Gtk.Application` with id `org.kiteos.<Name>`, program name = launcher name
(`kiteui.init("kite-terminal")` and `kite-terminal.desktop`, so the taskbar
groups it), `Icon=` its own name (`kite-terminal`, ...; the icon theme is
being drawn by another package, until then a fallback icon shows), `--help`,
nothing left in memory after the last window closes.

1. **Terminal** (`kite-terminal`), on `gi.repository.Vte` 2.91: tabs (Ctrl+Shift+T,
   close with Ctrl+Shift+W, a tab bar only with more than one tab, "+" round
   button), copy and paste (Ctrl+Shift+C / V, also the context menu), zoom
   (Ctrl + / - / 0), find (Ctrl+Shift+F), new window (Ctrl+Shift+N), the
   shell from the user's passwd entry, the title from the terminal, a
   confirmation before closing a tab with a running program. Options:
   `--working-directory DIR`, `-e CMD ...` / `-x CMD ...` (run a command; this
   is how other KiteOS parts open "a terminal running X"), `--hold`. JetBrains
   Mono, a light and a dark palette (default dark text area with the window's
   light header), scrollback 10,000 lines, bell off, hyperlinks clickable with
   Ctrl+click. Preferences (font size, palette) in
   `~/.config/kite/terminal.json`, changed from a small menu. Register it as
   the terminal: `usr/share/applications/kite-terminal.desktop` with
   `Categories=System;TerminalEmulator;`.
2. **Text Editor** (`kite-text`), on `gi.repository.GtkSource` 4: open files
   from the command line and as the handler of `text/plain` (launcher
   `MimeType=text/plain;...`), tabs for several files, new / open / save /
   save as, the changed mark and "Save changes?" on close, find and replace
   (Ctrl+F / Ctrl+H), go to line (Ctrl+G), undo / redo, line numbers, syntax
   highlighting by file type, word wrap toggle, tab width and spaces choice,
   zoom, the encoding kept (UTF-8 default; a file that is not text is refused
   kindly), files changed on disk noticed (Gio monitor only for open files),
   safe save (write a temporary file, then rename; keep permissions). Opening
   a 5 MB file must not freeze the window.
3. **Image Viewer** (`kite-images`), GdkPixbuf: opens pictures from the
   command line and as the handler of `image/*`; shows the others in the same
   folder with Left / Right and the round buttons; fit to window, 100 %, zoom
   with the wheel and pinch, drag to pan, rotate left / right (and save the
   rotation on request), full screen (F11), a filmstrip pill at the bottom
   (thumbnails loaded off the main loop), Delete to trash (asks), "Set as
   wallpaper" (writes `~/.config/kite/desktop.json` key `wallpaper`, merging
   and renaming into place), Copy, Open with, picture details (size,
   dimensions, date). Follows the owner's Gallery viewer in spirit: the action
   pill sits in the true centre at the bottom, lone round buttons on the
   edges. Large pictures are decoded at screen size first, full size on zoom.
   Animated GIFs play.
4. **Calculator** (`kite-calc`): a compact window; keys as pills and circles;
   keyboard input; the expression and its live result; + - x / % and
   brackets, powers, square root, memory of the last answer, a history list
   that can be clicked; copy result. The evaluator is your own safe parser
   (never `eval`), with decimal arithmetic so 0.1 + 0.2 = 0.3, sensible
   rounding and clear errors ("Cannot divide by 0").
5. **Screenshot** (`kite-screenshot-app`, launcher `kite-screenshot.desktop`):
   a small window: Whole screen / Area / (Window if the compositor allows it
   through `kite-wf`), a delay choice (0 / 3 / 10 s), then the picture is
   shown with Save, Copy, and "Open in Images". It uses `grim` and `slurp`
   (and may call `/usr/lib/kite/shell/kite-screenshot` if it exists: package
   B's script for the Print key). Saves to `~/Pictures/Screenshots/`.

GTK-free logic (the calculator's parser and formatter, the editor's encoding
detection and safe save, the viewer's folder listing and ordering, the
terminal's argument parsing and preferences) goes in `kiteapps/` modules
without GTK and gets pytest tests.

Test each in the rig with screenshots at 1366x768 (and once at 1920x1080):
terminal with two tabs running commands, the editor with a Python file and
find/replace open, the viewer with a few generated pictures and the filmstrip,
the calculator after a few sums and an error, the screenshot window and its
result. Build them in this order (Terminal first: other parts need it).
