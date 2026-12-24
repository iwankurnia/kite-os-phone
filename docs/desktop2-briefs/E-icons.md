# Work package E: the KiteOS icon theme

Container `kite2-e`, port 6086, screenshot prefix `e-`. Read `CLAUDE.md`, then
in `docs/DESKTOP2.md` "Direction, second round", "Design language" and "Rules
for an agent working on a package" (they bind you).

Your files: `artwork/icons/**` (the generator and notes),
`packages/kite-shell/usr/share/icons/KiteOS/**` (its output, committed),
`tests/shell/test_icons_*.py`. Nothing else.

The owner asked for a "complete set of icon packs" and to "learn from other
design we have done". Build an icon theme named **KiteOS** in the family style
of his Android apps, complete for everything KiteOS itself shows, inheriting
`Papirus-Light` (then `Adwaita`, `hicolor`) only for the long tail of
third-party apps.

**Learn first** (read-only; never edit, pull, check out or commit there):

- The icon generator of his Android app family:
  `git -C "C:\Users\IwanKurnia\Code\Personal\files-android" show origin/main:docs/design/icon-2026-11/icons.py`
  (if not found, `git -C ... fetch` once, which only updates remote refs, and
  `git -C ... ls-tree -r --name-only origin/main docs/design` to find it).
  How it draws: a white circle, ONE bold glyph with a top-left to
  bottom-right gradient, a faint tinted shadow 1.6 units below the glyph,
  glyphs 60 to 73 % of the circle; palettes: Files amber folder #FFA90A to
  #E86A00 with front #FFD62E to #FF9F00 and a page peeking out; Gallery coral
  to pink #FF7A2E to #F5226E; Weather blue #6EC6FF to #1663EE over a 12-lobe
  cookie sun #FFD91A to #FF8500; Music violet to magenta #8B3DFF to #FF2E86;
  Video teal #19D3C5 to #0A8F6A film frame. Also `docs/design/Icon.dc.html`
  and `docs/design/README.md` in that repository's working tree.
- KiteOS's own artwork: `artwork/` (logo, wallpapers) and the three symbolic
  icons in `packages/kite-desktop/usr/share/icons/hicolor/scalable/actions/`.

**Build** `artwork/icons/kite-icons.py`: one Python 3 generator, standard
library only, writing every SVG and `index.theme` into a target directory
(`python3 artwork/icons/kite-icons.py packages/kite-shell/usr/share/icons/KiteOS`;
from the container write to a temp dir and copy out through the /out mount or
`docker cp`, since /src is read-only there). Icons are data plus small drawing
functions (shared primitives for the circle, gradients, shadow, folder, page,
symbolic strokes), so adding an icon is a few lines. Original drawings only.

Sets (scalable SVG; `index.theme` with proper `Directories`, `Context`,
`Type=Scalable`, sizes 16 to 512, `Inherits=Papirus-Light,Adwaita,hicolor`):

1. **apps** (64 x 64 viewBox, family style): `kite-files` (the amber folder),
   `kite-terminal`, `kite-text`, `kite-images` (the coral-to-pink print),
   `kite-calc`, `kite-screenshot`, `kite-settings`, `kite-tasks`, `kite-apps`
   (App Centre), `kite-drivers`, `kiteos-install`, `kiteos` (the KiteOS mark),
   `kite-lock`, `kite-power`, `kite-login-settings`, and a music, a video and
   a weather one in the family colours. Aliases so generic names resolve to
   them: `system-file-manager`, `utilities-terminal`,
   `accessories-text-editor`, `accessories-calculator`, `preferences-system`,
   `preferences-desktop`, `utilities-system-monitor`,
   `system-software-install`, `applets-screenshooter`, `image-viewer`,
   `multimedia-video-player`, `multimedia-audio-player`,
   `application-default-icon`. Do NOT redraw third-party brands (Brave,
   ONLYOFFICE, VS Code, VLC).
2. **places** (the amber folder family): `folder`, `folder-open`,
   `folder-documents`, `folder-download`, `folder-music`, `folder-pictures`,
   `folder-videos`, `folder-templates`, `folder-publicshare`, `folder-remote`,
   `user-home`, `user-desktop`, `user-trash`, `user-trash-full`,
   `network-workgroup`, `network-server`, `start-here`.
3. **devices**: `computer`, `drive-harddisk`, `drive-harddisk-solidstate`,
   `drive-removable-media`, `media-flash`, `media-optical`, `phone`,
   `printer`, `camera-photo`, `audio-headphones`, `input-keyboard`,
   `input-mouse`, `input-touchpad`, `video-display`, `network-wired`,
   `network-wireless`, `battery`.
4. **mimetypes** (a rounded page with a folded corner, a type colour and one
   glyph): `text-x-generic`, `text-plain`, `text-html`, `text-x-script`,
   `x-office-document`, `x-office-spreadsheet`, `x-office-presentation`,
   `application-pdf`, `image-x-generic`, `audio-x-generic`,
   `video-x-generic`, `package-x-generic`, `application-x-archive` (+ zip,
   tar, 7z aliases), `application-x-executable`,
   `application-vnd.debian.binary-package`, `application-json`,
   `application-x-cd-image`, `font-x-generic`, `application-x-desktop`,
   `inode-directory` (alias of folder), `unknown`.
5. **symbolic** (16 x 16, one colour, names ending `-symbolic`). GTK recolours
   only FILLS of symbolic SVGs, so draw filled shapes (thick strokes expressed
   as filled geometry), and prove it: render one in a GTK test window in the
   text colour, in the accent colour and inside a suggested button, and look
   at the screenshot. At least:
   - actions: `go-previous`, `go-next`, `go-up`, `go-down`, `go-home`,
     `list-add`, `list-remove`, `edit-copy`, `edit-cut`, `edit-paste`,
     `edit-delete`, `edit-find`, `edit-select-all`, `edit-undo`, `edit-redo`,
     `edit-clear`, `document-new`, `document-open`, `document-save`,
     `document-print`, `document-send`, `document-edit`, `folder-new`,
     `view-grid`, `view-list`, `view-refresh`, `view-more`,
     `view-sort-ascending`, `view-sort-descending`, `view-fullscreen`,
     `view-restore`, `window-close`, `window-minimize`, `window-maximize`,
     `window-restore`, `open-menu`, `system-search`, `zoom-in`, `zoom-out`,
     `zoom-fit-best`, `object-rotate-left`, `object-rotate-right`,
     `object-select`, `media-playback-start`, `media-playback-pause`,
     `media-playback-stop`, `media-skip-forward`, `media-skip-backward`,
     `pan-up`, `pan-down`, `pan-start`, `pan-end`, `emblem-ok`,
     `emblem-favorite`, `pin`, `system-shutdown`, `system-reboot`,
     `system-suspend`, `system-lock-screen`, `system-log-out`, `kite-start`,
     `kite-search`, `kite-taskview`;
   - status: `network-wireless-signal-none|weak|ok|good|excellent`,
     `network-wireless-offline`, `network-wireless-disabled`,
     `network-wireless-encrypted`, `network-wired`,
     `network-wired-disconnected`, `network-offline`, `network-vpn`,
     `airplane-mode`, `bluetooth-active`, `bluetooth-disabled`,
     `audio-volume-muted|low|medium|high`,
     `microphone-sensitivity-muted|high`, `battery-level-0` to `-100` in
     steps of 10, each also `-charging`, `battery-missing`,
     `display-brightness`, `night-light`, `notifications`,
     `notifications-disabled`,
     `power-profile-power-saver|balanced|performance`, `changes-prevent`,
     `changes-allow`, `dialog-warning`, `dialog-error`, `dialog-information`,
     `dialog-question`, `dialog-password`, `avatar-default`, `caps-lock`,
     `content-loading`, `software-update-available`;
   - places and devices: `folder`, `user-home`, `user-desktop`,
     `folder-documents`, `folder-download`, `folder-music`,
     `folder-pictures`, `folder-videos`, `user-trash`, `user-trash-full`,
     `network-server`, `drive-harddisk`, `drive-removable-media`,
     `media-eject`, `computer`, `phone`, `printer`, `input-keyboard`,
     `input-mouse`, `input-touchpad`, `video-display`, `audio-speakers`,
     `audio-headphones`, `camera`, `fingerprint`;
   - Settings pages: `preferences-system-network`,
     `preferences-system-bluetooth`, `preferences-desktop-display`,
     `preferences-desktop-sound`, `preferences-desktop-wallpaper`,
     `preferences-desktop-keyboard`, `preferences-system-time`,
     `preferences-system-users`, `preferences-desktop-apps`,
     `preferences-system-drivers`, `preferences-system-power`, `help-about`,
     `applications-system`, `utilities-terminal`, `accessories-text-editor`,
     `accessories-calculator`, `image-viewer`.

**Quality bar.** Render contact sheets (in the container: `rsvg-convert` plus
Pillow) of each set on light grey and on white at 16, 24, 48 and 96 px, write
them to `/out/e-*.png` and LOOK at them with the Read tool. Fix what is off
(optical centring, uneven weights, muddy shapes at 16 px, glyphs that do not
read, clashing colours) and render again; several rounds are expected. The app
icons should sit comfortably beside the Android family, and the symbolic set
should look like one hand drew it.

**Checks** in `tests/shell/test_icons_*.py`: the generator runs cleanly into a
temp dir; every listed name exists; every SVG parses as XML with the right
viewBox; symbolic icons use one colour and no strokes; `index.theme` lists
every directory; no dangling aliases; two runs give identical files (the
committed output equals a fresh run). Confirm `gtk-update-icon-cache` accepts
the theme and that `gsettings set org.gnome.desktop.interface icon-theme KiteOS`
makes a GTK app in the rig session use it (screenshot of a file manager).

Windows note: git here does not keep symlinks reliably. Keep aliases as data
in the generator and write small copies instead of symlinks when asked
(`--copies`), with a deterministic file list.

Weight: static files, each SVG small (no embedded bitmaps, no slow filters; a
soft shadow is a translucent offset copy of the glyph, as in his generator).
