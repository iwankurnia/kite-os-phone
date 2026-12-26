# Hand-over: back from the laptops (`wip/from-laptops`), 26 December 2026

The session that works on KiteOS for laptops took code from here, audited it and found faults that we had too. Source: `kite-os`, branch
`claude/interrupted-copies` (its commits from v2026.12.18 to 12fda8d3 were gone through; none of the packages Machines, Chromebook and the new Start).

## Taken over
| What it did on the phone | Mended in | Test, seen failing before |
|---|---|---|
| Files, "Go on": put things into a folder that was there before without asking (the first answer may have been "Keep both"); overwrote a file of the person's with the same size and time | `kitemedia/files/journal.py` (the note says what was there) | `tests/media/test_journal.py` |
| It asked about links the copy itself had made; "skip all" left a hollow file of the copy's own; reading a large file could not be stopped | the same | the same |
| It was offered again while it ran (twice at once), and never again after "not enough room" | `take()`, `written()` | the same |
| Not offered at all: a card taken out during a copy, a restart of the phone while Files was open | the same; `Jobs.cancel_all` | the same |
| A Flatpak's filter (`kite-sandbox.hpp`) replaced the one of X11 scaling: every program was shown two lists of screens, Xwayland's own too, whose sizes are three times as large. X11 itself happened to stay sharp (measured, run 51877352865): it takes the later of the two | `patches/wayfire/22`: one place for both, in the compositor; the plug-in sets none. The list of what a sandbox is not shown is the one of our audit | scenes `x_sharp`, `sandboxed` (now a sandbox made by bubblewrap as Flatpak makes it) |
| A lock screen that died left Wayfire's yellow picture | `patches/wayfire/19`, with 18 under it. Nothing seen, no finger, no key, no gesture until the next one unlocks | scene `lock_dies` |
| A setting that is written lit a dark screen (the charger, dark mode at its hour, Battery saver) | `patches/wayfire/21` | scene `dark_stays` |
| The keyboard and the shell heard nothing more of the compositor after they had stood still for seconds (full socket): no keys until the next sign-in | `kiteshell/wf.py`: `Watch` opens again; the shell asks for the state anew | `test_wf_watch.py` |
| A damaged settings file, a full disk or a home that cannot be written: no compositor settings, no session, no shell; a `print` ended what was being done, the lock screen's unlocking too | `kite-shell-config`, `kite-session`, `kite-shell-guard`, `kite-shell-init`, `idlepolicy.py`, `quietlog.py` | `test_damaged_files.py` |
| Lock screen and its watcher both killed: locked, with nothing to type into | `kitelock/covered.py`, `powerd.py`. Theirs names the session by `XDG_SESSION_ID`, which kite-powerd does not know on a phone: `kite-session` takes an old note away instead | `test_lock_covered.py` |
| App Centre or Settings gone (crash, memory, sign-out) while root installs: apt and dpkg stopped in the middle of unpacking | `keep_going()` in `kite-storage` and `kite-update` | `test-storage.sh` |
| `fstab` and the list of moved folders half written after a power cut; a person's folder on the card deleted by "repair"; the original deleted before its copy was on the card | `kite-storage` | `test-storage.sh` (the folder; the power cut is not tested) |
| One thing in the trash that cannot be deleted: the rest stayed, and it lost where it came from | `kitefiles/trash.py` | `test_files_trash.py` |
| 128 file watchers for an account: programs fail at their start | `60-kite.conf`: 512 | `test-system.sh` |

kite-wayfire is **0.9.0-5+kite6** (24 came on 26 December, 09:15: a dark screen that anything asked about was switched off for good). The number of a patch is the same as on the laptops; 20 and 23 are left out on purpose:
- **20** (the keyboard hears at once what a field is for): ours asks the compositor with each field (`kite-keyboard/field`), which works with any Wayfire.
- **23** (only what is seen keeps the screen on): `kite-rest` does it, by the apps that kitelife says are away.

**Without KiteOS's own Wayfire nothing hides the protocols from a Flatpak any more.** The image has it; most of our tests run Debian's, so scenes that need ours say `OWN`, and run in
the job `kite-wayfire` of `motion.yml`.

**One journal for both later:** sensible. The two files differ in where the work's end is said (we raise `Gone` and `Trouble`, their engine has `Result.trouble` and `unplugged`) and in `places.mount_of`. When
our copy gets their `engine.py` and `places.py`, ours can go and `kitefiles/journal.py` be used, with two things of ours kept: a copy whose card is away is shown ("put it back in"), and `missing()`.

## Had been mended here already
Firewall (one run at a time, a line end in a network's name, the cleared list after a restart), Notes written through to the disk, alarms on a full disk and without the shell, orders to a busy
compositor (`wf.Line`), an exchanged `.deb`, `nosuid` on the card, graphics memory, a late lift of a finger.
On other branches: `safe_drag` and alarms' cards (`wip/audit-function`), a password in the clipboard's history (merged with `wip/passwords`).

## For the next regular update of our copy
Worth having, not urgent; none of it was tried on the phone's screens.
- `kitefiles/engine.py`: a copy that cannot fit is not begun, a file over 4 GB on FAT32 is refused before 4 GB are written, "copied" only when the stick has it. Our `Guard` does this for the phone's Files; the
  engine's way also covers Undo.
- `kitefiles/undo.py`: stopping an Undo keeps the rest of it; why something could not be put back.
- `kitefiles/archive.py`: an archive on a card is written out before "done" is said. `clipboard.py`: words from a web page are copied, never moved.
- `kitenotes/canvas.py`: typed words go on the page after a second. A power cut in the middle of a long text costs all of it today; the phone's page needs a look with it.
- `kiteapps/drafts.py` and Text Editor: unsaved text survives a crash. The phone's text app has its own page (`kitemedia/text.py`, `kept.py`): compare.
- `kiteapps/common.py`: `write_over`, `save_json(sync=)`. `clockdata.skipped`: the day on which summer time begins (none in Indonesia).
- `kitelock/tries.py`, `kite-password-guard`: wrong passwords in a row wait, in PAM. The phone's PIN has its own counter (`kite-pin`); passwords by `su` and polkit have none.
- `kiteui.py`: a closed window leaves the memory. The kit has its own windows; Settings' pages that we share would gain.
- `notify.py`: a text of a hundred lines stays a card, cards that are taller than the screen. (Answering from a card: the phone's shell has its own.)
- `screenrec.py`: the colours of a recording made without the chip. `kite-screenshot`: says when the disk is full. `greetd.py`: a wrong code is not called a wrong password.
- `hotspot.py`: shares the modem's internet when Wi-Fi has to be left: **look at this one early**, a phone's hotspot is mostly that (`spare` in `plan()`).

## State
Laptop: plug-ins, lint, unit (230), `kiteos shell` (3952), touch (148 checks), lock, locks, together, Files' 25 screens, no findings. GitHub: Motion 51877355923 (all five jobs), KiteOS tests
51875094932, Shell and motion 51875098209. The new scenes on the compositor as it was, each failing: 51877352865. After the last two a note of the lock screen's changed (`covered.py`, `kite-session`): laptop only.

Own round: the mend for a lock screen lost with its watcher would have done nothing on a phone (`XDG_SESSION_ID`); the check that said X11 was blurred was wrong, and is one that counts now;
the made-up note of the picture `files-interrupted` was an old one; `x_menu` expected a menu three times as large.

Nothing here was tried on the phone. For it: a copy to a card that is taken out half-way, then put back in; a restart during a copy.
