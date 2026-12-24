# Work package F1b: Files, round two: Explorer's layout, tabs, Open with on folders

Container `kite2-f1b`, port 6095, screenshot prefix `f1b-`. Read `CLAUDE.md`,
all of `docs/DESKTOP2.md` (the design language, now with squircles instead of
pills and Windows 11 as the reference; "Rules for an agent working on a
package" bind you), and `docs/desktop2-briefs/F1-files.md` (the first round).
Files exists: `packages/kite-shell/usr/lib/kite/apps/kite-files`,
`kitefiles/**`, `usr/share/kite/apps/files.css`, its tests in
`tests/shell/test_files_*.py`. You own those files now.

The owner, on the current Files window (screenshot of its header): "dont you
think it's looks weird?", then "tab support in explorer, also open with in
directory context menu". The reference is Windows 11's File Explorer,
improved where it clearly helps.

What was wrong with the header (fix all of it):
1. One crowded row: navigation, a full-width path bar, a search magnifier,
   the grid/list switch, the menu button and the window controls all in one
   line, with a separator line before the window controls.
2. The path bar a huge pill, the view switch a pill (squircles now: another
   agent changed the shared shapes; check what `kite-ui.css` gives you).
3. Search only an icon.
4. Mixed icon weights.

## Build

1. **Tabs, as in Windows 11 Explorer.** The title-bar row holds the tabs
   (each: folder icon, folder name, close button on hover and on the active
   tab; a "+" after the last tab), the window controls at its right end. A
   tab per folder, each with its own history, view, selection and
   scroll position. Ctrl+T new tab (home), Ctrl+W close tab (the last one
   closes the window), Ctrl+Tab / Ctrl+Shift+Tab and Ctrl+1..9 switch, middle
   click on a folder or "Open in new tab" in its menu opens it in a new tab,
   middle click on a tab closes it, drag a tab to reorder, drag files onto a
   tab to copy or move into its folder (if the rig cannot drag, implement and
   say it is untested). Tabs restored? No: a new window opens one tab.
   Tabs shrink before they scroll; at 1366 x 768 eight tabs must still show
   their names shortened.
2. **Command row below**, Explorer's: back, forward, up, refresh as one
   group of compact buttons; the path bar (a squircle field with clickable
   segments and "›" separators, editable on click or Ctrl+L) taking the
   flexible width; a real search field (squircle, placeholder "Search Home"
   with the folder's name) of about a quarter of the width at its right.
3. **Action row** (Explorer's command bar): New (menu: Folder, Text file),
   Cut, Copy, Paste, Rename, Share is out, Delete as icon buttons with
   tooltips (labels where there is room), then Sort (menu) and View (menu:
   Large icons, Icons, List, Details, Show hidden files, Preview off) and "…"
   for the rest (Select all, Properties, Open in Terminal). Disabled when
   nothing is selected, as Explorer does. Replace the grid/list pill.
4. **Folder context menu gets "Open with"**: a submenu listing the apps
   that handle `inode/directory` (KiteOS Files first), plus apps that take a
   folder: the terminal ("Open in Terminal"), VS Code ("Open with Code" when
   installed), and "Choose another app…" (the existing Open-with dialog,
   which must list apps that accept a folder). Also on the empty-space menu
   for the current folder. "Open in new tab" and "Open in new window" in the
   folder menu.
5. Icons: one consistent symbolic set from the KiteOS icon theme at 16 px
   in every row (the theme is complete; if a name is missing, the icon test
   tells you: ask in the report, do not use another theme's icon).
6. Everything fits 1366 x 768 with the default window size; the three rows
   together no taller than about 120 px.

Keep everything from round one working (copy engine, conflicts, trash,
archives, search, keyboard). pytest for the tab model (open, close, switch,
per-tab history) and the Open-with app list (GTK-free parts).

Test in the rig at 1366 x 768, with screenshots you look at critically: one
tab, four tabs, nine tabs; the action row with and without a selection; the
folder context menu with Open with open; the empty-space menu; search typed
in the field; the path bar in edit mode; a hovered close caption button. Then
refresh the owner's live view: `bash tests/rig/rig.sh sh kite2-rig
'rig-sync >/dev/null 2>&1; rig-session kite >/dev/null 2>&1; sleep 6;
(rig-env sh -c "kite-files >/dev/null 2>&1 &")'` (only that command in that
container; it belongs to the main session; if `/rig/rig-laptop` exists there,
run `rig-laptop` before `rig-session` so the laptop stand-ins stay).

Report (up to 350 words): what changed, the screenshots to look at, what is
untested, choices that differ from Windows 11 for the owner to veto.
