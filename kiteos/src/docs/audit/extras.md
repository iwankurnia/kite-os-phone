# Audit: extras (App Centre and kite-storage, Notes, Machines, KiteOS Phone, Firewall, kite-update's words)

Worktree `../audit-extras`, branch `claude/audit-extras`. Each fault in one line with its fix. State of each part at the end of its heading.

## Rig
- The bare desk (`--app`) showed Adwaita's icons and letters: it now runs `kite-shell-init` as a login does.

## Shared toolkit (kite-shell; the main session's file)
- `kiteui.SideList`: the list of pages beside a window's content is one stop for Tab. In a `Gtk.ListBox` Tab went from row to row and opened each
  page, so the keyboard never got into any page but the last. Used by Firewall, Machines, Notes, App Centre. Test: tests/shell/test_card_focus.py.
  These packages then need the kite-shell that has it.

## Firewall (kite-firewall): done
- Two changes at once (NetworkManager and the person) could lose one or load the rules of a moment ago: the lock comes before the settings are read.
- A line end in an access point's name could read as one more, trusted, connection: names are asked for apart.
- `$` in the checks of UUIDs, ports and interface names let a line end through: fullmatch.
- At start-up the login waited for nmcli, which nobody can answer yet: not asked before NetworkManager has run (`/run/NetworkManager`). nmcli costs 0.18 s
  warm here; the gain at start-up itself is not measured.
- Settings are on the disk (fsync) before they take the old ones' name.
- "Clear the list" hid new entries after a restart; the empty list then said "nothing since it started", which was not true.
- Every blocked connection made the page anew: the keyboard's place, a click in that moment and the drop-down were lost, and the page blinked at its top.
  Now only when what it shows has changed, with the same place and focus and no fade.
- Networks: "Looking for your networks…" for ever when NetworkManager did not answer: says so, with Try again. A network joined while the window is open appears.
- pkexec missing or failing: a message, and the switch goes back. The Overview's switch had no name. Enter in the Add dialog's fields adds.
- Narrow with large text: the trust question's and the allowed list's buttons go on a second line.

## App Centre, kite-storage, kite-update: done
- An installation died with App Centre (nobody read what apt printed) and with signing out: `kite-storage` and `kite-update` as root now go on in a systemd scope of their own
  with a reader that stays (`keep_going`). Tests: tests/test-storage.sh, with the reader gone after one line.
- A .deb could be exchanged between the question and the installation: `--expect-sha256`, all read from root's own copy; the package's name is checked before it is a path.
- An external disk could bring setuid programs: `nosuid,nodev`; disks set up before get it once, at the next apt run, unless an app moved there needs a setuid helper; such apps
  (VirtualBox) are no longer offered for moving.
- /etc/fstab and the list of moved folders were written in place: a power cut could leave half a file. Now in one step.
- Moving an app or folder deleted the original before the copy was on the disk (`sync -f` first); a failed copy left its half behind.
- `verify --repair` deleted the external copy of a person's folder when the folder was a real one again: kept beside it.
- Updating one package from the list marked libraries as wanted for good; another installation that runs is now waited for (5 minutes) instead of failing.
- "Check for updates" did not ask Debian: it does (own polkit action without a password, as PackageKit has), says so when the lists did not come, and the note says how old they are.
- Keyboard: app pages could be opened with the mouse only; Tab in the side bar; Escape clears a search.
- A slow answer to an earlier search replaced the newer one. Messages in the progress area were cut ("Update all" partly done). Long names wrap within a word.
- Setting up a disk looked for disks on the main loop; Home and large categories were built in one go (100 ms here, several times that on the Chromebook).
- The first sight of a page sometimes showed the page before: a relayout is asked for.
- "(status 0)" in kite-update's failures. "gimp" where the app is called GIMP.

## Notes (kite-notes): done
- Typed words reached the disk only when the text box was closed: a second after the last letter now, one undo step. Writes are on the disk before they take a name.
- Signing out lost the last 1.5 s of writing (the window was asked to close on a main loop that had ended): saved at once.
- A notes folder on a disk that is not connected kept Notes from starting: it opens with the folder on this computer for that time and says why.
- A full or read-only disk: new notebook, add, duplicate, move, delete page, paper, rename and pictures failed silently (a traceback in the log); each says so.
- Importing a PDF and exporting showed nothing while they ran; a PDF that was ready later took the place of the notebook being written in.
- Keyboard: Tab went through every page picture before "Add page"; menu key and Shift+F10 on covers and pages; the tool bar kept no focus after each choice; Escape in search.
- Colours were called "#1d3a8a" by tooltips and screen readers: they have names. "Its 1 pages go to the Bin".
- The library drew each notebook's first page anew at every scroll step: once.
- Dialogs were taller than a small screen with large text: their fields scroll. The pen's note wraps.
- A picture in a notebook from somebody else that says it is 60,000 px across is not opened (all memory otherwise).
- Menus opened with the keyboard stood at the pointer (`kiteui.popup_menu`, shared).
- The library could not get narrower than about 580 px (search field, "New notebook"): 360 now. Its first pages are drawn beside the main loop: 41 full ones held it up 5.1 s in all, now 54 ms at most.

## Machines (kite-machines): done but for the screen of a machine
- Switches in Settings stayed on when systemd or the docker command refused; 3D acceleration too: they go back, with the reason.
- After every change lists, buttons and settings were made anew and the keyboard's place was lost (Containers, Images, Volumes, a machine's buttons and settings, Overview).
- Start, Pause and the others took a second click while the first still ran ("already running"): they wait.
- The screen window said "Starting…" for ever when the machine could not start.
- Reasons vanished after 4 seconds however long: up to 20 by length.
- A log without line ends grew in memory without bound: 2 million characters at most.
- "Clean up" had no title and no margins; its long lines, the Overview's four buttons, empty pages' buttons and a job's page held a narrow window wide.
- The Virtual machines page was blank when there were none, and its warning about slow machines never showed (`show_all()` does nothing on a widget with no_show_all).
- "Open in terminal", "Stats" and a link to a container's tab came out at Logs (a stack ignores a child that is not shown yet).
- A search in the log went to the wrong lines. One machine with a long name made every tile as wide as the page; a long installer name pushed the facts under the screen.
- The screen window has "Try again" when the screen does not open.
- Settings stayed marked in the side bar beside the page opened next.
- "Timestamps" and "Wrap lines" are tool bar toggles with one name for both states: right as they are (rule 6). The log and the details have names for a screen reader.

## KiteOS Phone (kite-phone): done without a phone
- "Reconnect" became "Turn on" when the link was off: the link is a switch now (the one Quick settings has), shown while the phone is away; Reconnect keeps its name.
- When the phone service did not come back the window asked it every 2 s for ever, and showed a spinner for ever: half a minute, then the reason and "Restart the phone link".
- A setting that was refused left its switch where it was put.
- The "More" buttons of files and apps answered to the mouse only; menu key and Shift+F10 on photos, files and apps.
- A folder with thousands of files, the list of all apps and 120 photos' pictures were built or decoded in one go on the main loop: in steps, pictures in the background. A search in
  the apps made every tile anew at each letter: the tiles stay.
- **No message of the app was seen since 12 December** ("Sent to the phone", "could not be connected"): the box for them shows itself on "add", which `pack_start()` does not emit.
  And its errors began with "GDBus.Error:org.kiteos.Phone1.Failed:" (`strip_remote_error` changes a copy; `kitelock/system.py` has the same line).
- Measured with 2,500 files and 300 apps: the main loop held up 769 ms before, 141 ms now; 120 photos 159 ms, now 72 ms. Long lists come 200 rows at a time as they are scrolled.
- "..." is "…" as elsewhere. The path under Files has a tooltip when it is cut.

## Not looked at, and why
- A real machine's screen (SPICE), a real phone, real containers, an external disk, a real installation through pkexec, signing out during one: nothing here may touch
  them. The scope call was tried on a process of this account; keep_going, the .deb checks, fstab and the rest ran as root in a user namespace (tests/test-storage.sh).
- The gain of not asking nmcli at start-up: only `systemd-analyze critical-chain` on a computer with the Firewall tells.
- Text at 150 % (125 % was looked at); high contrast.

## Asked of the main session (shared toolkit)
- The wheel over a number box, a drop-down or a slider in a scrolled page changes it instead of scrolling (GTK 3's way; read in the code, not provoked): a machine's memory, the
  engine, Settings' rows. For Gtk.SpinButton and Gtk.Scale a "scroll-event" handler that hands the event to `get_ancestor(Gtk.ScrolledWindow)` and returns True; for
  Gtk.ComboBox the button inside must lose its scroll mask before it is realised. `kiteui.Row` is the place for all of them.
- kite-firewall, kite-notes and kite-machines need the kite-shell that has `SideList`, `focus_place` and `focus_at` (Depends); App Centre does without.
- `kitelock/system.py`: the D-Bus prefix in its errors (see Phone).

## Proposals (owner's taste)
- App Centre asks "No external disk is set up, so X will be installed on the internal disk" at every installation: only when a disk is set up but not connected? (So since 2026.12.20.)
- Phone settings could have the Phone link switch as well (now: Quick settings, and the Phone app while the phone is away).
- A copy, import or download of a machine is lost from sight when another page of machines is opened; a line in the list would keep it. (There since 2026.12.20; on every page, in the side bar, since 27 December 2026.)
- The Firewall's switch is on two pages (Overview and Settings). (On Overview alone since 2026.12.20.)
