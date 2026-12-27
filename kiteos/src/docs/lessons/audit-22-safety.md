# The safety audit of 2026.12.22 (27 December 2026)

A fresh auditor, `git diff 1a8cb2ee..HEAD`. Everything below was made to happen, in containers; nothing is mended here. Order: weight.
(OLD) = it was there in 2026.12.21 too.

## Findings

**S1. HIGH (OLD, but the start of the computer does it since .21): an ordinary account becomes root through a folder it had moved.**
kite-storage works as root on names in the person's home and looks at their words only (`realpath -s`, `packages/kite-storage/usr/sbin/kite-storage:1149`; `cmd_verify:1224`; `heal_out:467`; `heal_back:510`; `relocate_dir`, `unrelocate_dir`).
A folder above may be a link by then.
- Proof 1: an administrator once lets `mal` move `~/a/greetd.service.d` to the external disk. `mal` takes the link away and makes `~/a` a link to `/etc/systemd/system`. The next `verify --repair` (every uninstallation in App Centre ends with it,
  `cmd_remove:1394`) moves root's own `/etc/systemd/system/greetd.service.d` into `mal`'s folder on the disk and leaves a link: `mal` writes `ExecStartPre=` there, and root runs it at the next start.
- Proof 2: the power goes in a move (the person pulls the plug), `~/a` becomes the link before the next start: `heal`, at the start of the computer, makes `/etc/systemd/system/getty@.service.d` a link to a folder of `mal`'s. Nobody is asked anything.
- Proof 3 (same cause): `move-dir /home/mal/a/kite` with `~/a -> /etc` passes `dir_is_protected`; the administrator reads “a” in the question.
- Mend: what belongs to a person is done as that person (`setpriv --reuid … --regid … --init-groups` for every mv, ln, rm, rmdir, mktemp in their home, in heal and verify too): the kernel then says no. At the least: refuse, in each of those functions, when `realpath` of the
  folder above differs from its name, or when it is not the person's; the record then keeps the real path. A test with these three cases.

**U2. MEDIUM (OLD, since the releases are numbered by year): “go back” without a kept update never works.** `kite-update:1521`, `release_before()` takes only releases whose first number is the line's (`key[0] != major`): the line is 2 (kite-shell 2.*), the tags are v2026.*. With GitHub's real list: “Cannot tell which KiteOS release is installed: no 2.x release on GitHub has
kite-shell 2.1.90”, for 2.1.72, 2.1.88 and 2.1.90 alike. It meets who installed from the USB stick and has not updated since, and whoever goes back a second time. (With undo.json of the last update it works.) Mend: `key[0] < major`, as `newest_of_line`; a test with calendar tags.

**S2. MEDIUM: an own “no” to the internet check is not heard.** Debian's documented way to switch it off is an empty `/etc/NetworkManager/conf.d/20-connectivity-debian.conf`. KiteOS's file has another name (21-kite-connectivity.conf), so the update switches
the hourly request on again for whoever did that (`NetworkManager --print-config`: uri, interval=3600). `enabled=false` or `uri=` in any file of theirs are heard. Mend: kite-shell's postinst, when that file exists and is empty and there is no 21-… in /etc, makes an empty
/etc/NetworkManager/conf.d/21-kite-connectivity.conf; or name the file 20-connectivity-debian.conf's way (same name, so the same mask covers both).

**S3. MEDIUM: a hotel's page puts a file into Downloads unasked.** `kite-wifi-signin:46` (PREFERENCES): in the real window (Chromium, the program as it is) a page that opens by itself saved `x.deb` to ~/Downloads without a click or a question, and the file stays when the profile is thrown away.
Mend: `"download_restrictions": 3` and `"download": {"prompt_for_download": True}` in PREFERENCES (Firefox: `browser.download.useDownloadDir: False`, `browser.download.always_ask_before_handling_new_types: True`).

**S4. SMALL: a network's name is taken for markup.** `netsignin.py:84` puts the SSID into the notification's *body*, which is markup: the network `<a href="http://x.io">OK</a>` (28 of 32 bytes) makes a link of its own in KiteOS's “You are online”; `</b>&<b` makes the words end. Mend: `html.escape(ssid, quote=False)`.

**S5. SMALL: the page opens again and again.** “Once for each connection”, but a network that drops the computer makes a new connection each time: 20 drops within the two minutes after joining by hand opened 20 windows (each takes the keyboard). `netsignin.py:71`, `netcheck.joined_by_hand`.
Mend: take the note away when it has been used (`joined_by_hand` true once), so once for each time a person joined.

**S6. SMALL: the sign-in page can fill /run/user/UID.** Its profile is there (memory): a page put 422 MB of 700 there by itself (Cache API; the browser's quota stopped it). On 4 GB of memory the whole folder is about 380 MB, and dconf, PipeWire and the lock file live in it.
Mend: `--incognito`/`--guest` for the profile (its quota is then a share of the memory), or a scope of its own with `MemoryMax=`, and `--disk-cache-dir`.

**S7. SMALL: a file without a language beats one with it.** kite-shell's postinst: “the newer of the two counts”, also when the newer /etc/default/locale is empty or only Debian's comment line: /etc/locale.conf with `LANG=de_DE.UTF-8` is then written over, and login is in English. Mend: only where `grep -q '^\(export \)\?LANG=..' "$old"`.
Also: where /etc/locale.conf is a link to default/locale (older Debian) `mv` refuses (“are the same file”), nothing is lost, but /etc/default/locale.kite-new stays; the same with a full disk (an empty /etc/locale.conf.kite-new). Mend: `rm -f` of both names at the end.

**S8. SMALL: with the guard gone there are two questions, and the right password at the second is refused.** kite-password-ask: guard missing, not executable or crashing: unix asks, the password is wrong, pam_userdb asks again; the right one there goes to sss, ldap and the counter, none of which lets a local person in. A right one at the first question
works in each case. Not worth a change of the stack (pam_exec cannot tell “no” from “not there”); it needs a damaged KiteOS. Say it in the profile.

**S9. SMALL: notes are a way to ask root whether a file exists.** The note belongs to the person (`note()`, chown), so they can write another path into it, `/root/x`: `notes_heal` lets the note stay when that exists and deletes it when not. Mend: leave it root's and give the person's group/an ACL the reading, or `chown root:"$(id -g)"` with 440 where the
group is the person's own; else take only an `other` that lies beside the folder or on the external disk.

**S10. SMALL: lacking() does not see what an installed package provides.** `kite-update:1974` collects Provides of the new files only. A new package with `Depends: kite-desktop` (virtual, from kite-shell) in a release that has no new kite-shell would refuse the whole update for everybody, with “not complete on GitHub”. No package of today
does that: every one of the 512 sets of optional packages, and 2026.12.18 to .21 to the coming one, pass. Mend: `dpkg-query -W -f '${Package}\t${Provides}\n' 'kite-*'` into `provided`. A Conflicts with a name a *new* package provides is not seen either (apt then refuses: harmless).

**T1. HIGH for the release: `tests/test-storage.sh` kills itself, so 113 of its 143 checks, all 224 cuts among them, do not run, and `tests/run-all.sh` ends there with 137.** Line 74 loads kite-storage into a sub-shell with KITE_TEST_CUT set; `cut_here` (kite-storage:207) kills `$$`, which in a
sub-shell is the test script itself. The last line it prints is “... and told once, to the administrators”; started by name or by `bash`, the same. With `$BASHPID` in that place all 143 pass (142 when started as `bash tests/…`: one looks for its own name). Mend: `kill -KILL $BASHPID`, or `bash -c` for the sub-shell.

**G1. HIGH (new): Files crashes when a screen reader, or anything else on the accessibility bus, still holds an item of a window or tab that was closed.** `kitefiles/grid.py:884` gives its own `do_get_accessible`, so GTK does not know the object and never tells it that the view is gone (`gtk_accessible_set_widget(NULL)`): `Spoken` keeps
a pointer to freed memory, and `do_get_name:977`, `get_n_children`, `ref_state_set` read it. Shown: window with 30 items, `ref_accessible_child(3)`, window destroyed, `get_name()`: segmentation fault each time (at-spi2-atk keeps each object it handed out for some seconds). All windows of Files are one program: they all go, a copy that runs too.
Mend, tried: `view.connect("destroy", lambda v: v._spoken and v._spoken.set_widget(None))`: 101 windows, 70,000 children asked for, garbage collection, freed memory filled with junk: nothing. The function that is put into the class by hand held in all of it. A test of this belongs in test_files_grid.py.

**K1. MEDIUM (new): what was cut off or made unreadable can stay in the saved photo.** `kiteapps/keepinfo.py`, `_Tiff.empty:91`: a range that runs past the end of the Exif block is left alone altogether. A small picture whose length is written 10 bytes too long, or a maker's block that says it is longer than it is (both are found in real
files), stays in the new file, whole: only the way to it is gone. Proved with `_right()`: `b"TTTT" in out`, `b"SECRET" in out`. Mend: cut the range at the end of the block (`stop = min(start + size, len)`); and where a length makes no sense, raise ValueError (no Exif at all). The third and later lists (IFD2, behind the small picture's) are not emptied either.
20,000 damaged Exif blocks otherwise: no exception, no picture that cannot be opened, 11 ms at the worst.

**V1. MEDIUM (OLD): the cast stands still for good when its sound does not come, comes later or stops.** `kiteshell/cast/media.py:211`: the muxer waits for each place that is taken. Fed with real MPEG-TS: sound in the list of contents but never sent: 0 packets; sound from the middle on: 0 packets, also after it has begun (the picture's queue is full, tsdemux
stands, the sound cannot pass); sound that stops after a third: the picture stops with it. No error, no end: `on_error` is never called. The version before this change does the same. New is one case only: sound without any picture (a PMT with the sound alone) sent the sound before, now nothing, and nobody is told.
The change itself holds: picture alone with sound promised goes out (`no-more-pads` gives the place back), stopping never hangs. Mend: a picture's queue without a limit of time (`max-size-time=0 max-size-buffers=0`, some MB), and a watch: no packet for 2 s while the picture comes: give the sound's place back; no picture at all for 5 s: `on_error`.

**J1. SMALL: Redo can take another file out of the Trash.** `kitefiles/undo.py`, `Again._restore`: it looks at the *name* in the Trash only. Copy a.txt, Undo, empty the Trash, delete another a.txt on the desktop: it gets the same name there, and Redo puts “somebody's other file” where the copy was. Mend: keep `_which()` (or the info file's text) of the item in the step.

**B1. SMALL: two loops of Backup grow with the square.** `turned_real` (backupengine.py:835): 16,000 folders that were links in the last backup: 37 s, before the caller sees that they are more than 200 and lets it be; `links_out:762` asks `realpath(home)` and all of NOT_FILES for each link: 30,000 links out of the home: 25 s, and 8 s in `not_excluded`. Neither hears “Stop”.
Mend: end `turned_real` at 201; compare the start of a path once.
The usual: 300,000 files in 3,300 folders: `find` takes 4 to 5 s (this laptop, busy; at its lowest priority), `turned_real` 0.02 s; with 100,000 folders more 11 s and 1.1 s; 44 MB of memory.

**L1. SMALL: words of kite-language on a full disk** are localedef's (“cannot add to locale archive: No such file or directory”, “error -7”): “The disk is full” is only said for files of its own. The languages that were there go on working.

**U1. SMALL: “Updates are ready” for what cannot be installed.** `--check --json` does not ask lacking(): with kite-shell kept back (apt-mark hold) and kite-notes, kite-machines or kite-phone there, the whole update is refused each time (said plainly), and the notification comes back all the same.

**A1. SMALL: Screenshot forgets a save that waits.** `kite-screenshot-app`, `end()`: of the saves that came in while one was being written, those of an earlier picture are dropped without a word (Save, “Save as…”, take another, on a slow card).

## Tests that do not notice when a mend is undone (asked for by the coordinator)
Each mend taken out alone in a copy; the files that belong to it run (kite-tests image, with a display).
- **C13** (App Centre at the app): the test knows `app_of_launcher` and that the words `--app` stand in two files. Not noticed: the open App Centre does not go to Installed or to the app (`go`), the menu does not open (`point_at`), “is not in this list” is never said.
- **C1**: not noticed: the shell does not start `storagenotes` (taken out of app.py), no watch on the folder (only told at the next sign-in), App Centre's “Kept twice” is empty.
- **C10**: not noticed: colours that are not wanted any more stay in grub.cfg (postinst, `return 1`). The other four are.
- **C14**: nothing is noticed in the run that counts: `tests/test-machines.sh` starts no display, and the one test of the side bar's line returns without a word where there is none (with Xvfb it notices). Also with a display not noticed: closing asks nothing, the line is not in the window, the page tells nobody of its jobs, stopped jobs are not waited for; and C16's number in overview.py.
  Mend: xvfb-run as in test-shell.sh, and a skipped test should say so.
- **C1 and C2 in kite-storage** (note given out, for whom, healed, thrown away, the line for App Centre, the folder's name): each is noticed, but only once T1 is mended. As it is now the checks of “written to late” (C2) never run.

## What was tried and held
- **PAM**, real pam-auth-update and real logins: unix alone, unix + sss + ldap, sss + ldap without unix (asked once, the counter works), fprintd without a reader, a stand-in for a good and a bad face before the password, both with unix off; guard missing, not executable, crashing, a folder: a right password always gets in (guard that always says 0:
  nobody, as before); sudo in a terminal; five wrong at sudo do not close login; from 2026.12.21 up, down (common-auth to the letter as before), up again, purge (Debian's own lines). An own word in the managed block survives.
- **The update**, real packages of 2026.12.21 to this checkout's with raised versions, by the kite-update that is out there: without and with notes, machines, phone, firewall, wifi-channels, git-credentials; `--previous`, forward, `--repair`. Cut with kill -9 at 14 moments (first unpacking to the last trigger), then `--finish` or `--previous` without
  the internet, `--repair`, or a new update: each time in order, a second update to the newest, and `--previous` to exactly what was there. Login had its language and password at each cut.
- **lacking()**: all 512 sets of optional packages; 2026.12.18, .19, .20 and .21 to the next; odd Depends (no blanks, `:any`, alternatives with Debian's, virtual names with versions, epochs, own Breaks/Provides, held): no false alarm but S10. **drop_never_set_up()**: took only the package that could not be set up; an upgraded one, one that others need, one removed before
  and there again, all stayed.
- **Backup**: 400 random homes, four runs each (0 to 2 of them with 2026.12.21's engine): folders to and from the external disk, folders that become links and back, files that become folders, hard links, names with line breaks, wildcards, bytes that are no letters, the backup inside the home, on the external disk, elsewhere, that disk away: each backup equals the home (content, mode,
  time, links), no file shared with one in use, the home untouched.
- **Continue, Undo, Redo** in Files: 1,800 random copies and moves (half on a stand-in for FAT: 2 s times, no links), killed at a random step, meddled with (new, edited with the old time, deleted, source edited), gone on with (some killed again), Undo/Redo/Undo with new files put in between: nothing of the person's gone.
- **kite-language**: stopped and killed at 14 moments, read-only /etc, full disk, odd words: never without a language. **06_kite_black**: 17 odd /etc/default/grub: it ends well, and no words that are no colours get into the menu (`exec sleep` or `kill $$` there stop grub-mkconfig itself before).
- **The sign-in window** in a real Chromium: no file:// page, no windows of its own opening, no program for mailto:, vscode:, kite:, no full screen, gone with its profile when ended; nothing of the everyday profile. **Preview** while it saves: next picture, closing, saving twice, Trash and PDF edits all wait (read, not run).
- **kite-power wake**: only keys of devices that are there; the kernel's names cleaned.

Only hardware can show: a reader or camera with a face, a hotel, the cast to a display.

The attack scripts (none in the repository) are in ~/.cache/audit22/t on the Linux laptop: link.sh S1, a11y2.py G1, misc2.py K1 and J1, cast2.py V1, hostile.sh S3 and S6, flap.py S5, lack.py, cut.sh, bfuzz.py, jfuzz.py, pam.sh, mut.sh.

# Second look (28 December 2026), at the mends on claude/next-release

Each finding of the first look attacked again on the merged code; and what the mends themselves may have broken.

**S1 HOLDS (the worst one).** kite-storage now does everything in a person's home AS that person (`own`, setpriv), and root touches only folders nobody but root can change (`roots_way`, `roots_folder`). All three first-look proofs refuse now (`link.sh`): verify --repair and heal both say "the folder it is in is not one mal may change; left alone" and leave /etc/systemd/system untouched; move-dir of a name under a planted link is refused. The new `tests/test-storage-owner.sh` (66 checks) holds: a parent that becomes a link after a move; the same cut at all 14 moments; a name never the person's; a planted link on the external-disk end; `renameat2(RENAME_EXCHANGE)` racing root for `$rounds` turns on both ends — the system's files stay as they were and no root-only file (mode 600) ever reaches the account; kite-file-access and kite-login-theme the same. Nothing of the person's lost: move, restore, verify, heal still work (the owner suite restores and reads every folder back).

**S9 HOLDS.** The note is the person's; `notes_heal` reads what it points at as that person (`is -e`), so a note that names `/root/x` is answered the same whether the file exists or not (owner suite "a note is no question to root").

**T1 HOLDS.** `tests/test-storage.sh` now runs to the end: 146 passed, 1 failed, and that one ("says which program it is") is a container-only process-name quirk, present before the mends too. The self-killing late-cut was moved into its own `bash -c`, with a new check that the cut really happened.

**U2 HOLDS.** `release_before` now uses `key[0] < major`: against GitHub's real calendar-tagged list, kite-shell 2.1.91 → current v2026.12.22, back to v2026.12.21; 2.1.90 → v2026.12.21/.20; 2.1.72 → v2026.12.3/.2. A USB-installed machine with no undo.json can go back again.

**S10 HOLDS.** `lacking()` reads Provides of installed kite-* packages too: the coming release's real debs over a 2026.12.22 set give no gap, and the first-look false alarm (`Depends: kite-desktop`, virtual, from an installed kite-shell) now returns none.

**Update round-trips hold.** Real v2026.12.21 → the coming build → `--previous`, by the kite-update that is out there: upgrades 7 packages, dpkg --audit clean, dpkg --verify of every kite-* clean, a second --check says up to date, and --previous returns to exactly the installed set ("as before"). The same from v2026.12.22. The big kite-storage change (S1) carries a version bump (1.3.21 → 1.3.22) and differs from the released file, so it reaches installed machines.

**Shell findings all hold (re-run of the first-look scripts on the merged code).**
- **G1**: `a11y2.py` — close a window while a screen reader holds item 3, then read it: now returns "" / DEFUNCT, no segfault; 120-window fuzz with garbage collection and held items runs clean, memory steady at ~108 MB (first look: a segfault every time). Files connects `destroy` to drop the widget. 59 shell tests (cast, keepinfo, undo, markup, netsignin, save-aside) pass.
- **V1**: picture now flows when the sound is only promised (845 packets, the place given back after 2 s), comes in the middle (895) or stops after a third (877); no picture at all now calls `on_error` ("the screen capture sent no picture"). First look: 0 packets, no word.
- **K1**: a small picture or maker block whose length runs past the Exif block is no longer left whole in the saved photo (K2, K3 now false); 20,000 damaged blocks: no exception, slowest 0 ms.
- **J1**: Redo after the Trash was emptied says "It is no longer there" and takes nothing; the wrong file stays.
- **S2**: the postinst writes an empty 21-kite-connectivity.conf only when Debian's 20- is an empty mask (check off); a real 20-, an own 21-, or nothing: left as they are.
- **S3**: a hotel page can no longer save a .deb to Downloads (download_restrictions 3; a Save-File prompt instead); no mailto/vscode/kite handler runs; no file:// page.
- **S5**: a network that drops the computer 20 times opens the page once, not 20 times.
- **S6**: the sign-in profile is --incognito; a page that tried to fill the disk hit the quota at once (first look: 422 MB).
- **S7**: an empty or comment-only /etc/default/locale no longer overwrites a good /etc/locale.conf; login keeps its language (15 odd cases).
- **S8**: kite-password-ask now runs pam_userdb on a guard error so a right password at the first prompt gets in; needs a damaged KiteOS to matter.
- **B1**: `turned_real` ends at 201 (16,000 link-folders: 0.0 s, was 37 s); `links_out` uses cached matchers (30,000 links: 11 s, was 25); 300,000 files scanned in ~1.3 s.
- **S4, L1, U1, A1**: mended in the merge (markup escaped, full-disk words, --check that does not promise the impossible, the dropped save) and covered by the new tests.

**What the mends may have broken — checked, nothing lost.**
- Ordinary move / restore / verify / heal / uninstall still work: the owner suite (66 checks) moves a folder, brings it back, reads every file back, with odd names (spaces, line breaks, wildcards), and under a racing `renameat2`. test-storage.sh runs to the end (146 passed; the one fail is the container-only process-name quirk, there before the mends). Backup fuzz 400 homes and Files continue/undo/redo 1,400 cases (ext4 and a FAT stand-in): nothing of the person's lost.
- Encrypted home and NFS root-squash reasoned, not run on real such mounts: at run time an encrypted home is an ordinary directory the person owns, so `own`/setpriv and `roots_folder` behave normally; the external disk and its chown are local. Where a home is not owned as expected, `whose` fails safe ("left alone"), refusing rather than acting as root. Only real such mounts can prove it.
- **The compositor crash record (patch 33) holds on review** (not compiled here): the log is opened `O_CREAT|O_EXCL|O_CLOEXEC|O_NOFOLLOW`, mode 0600, so a link in the crash folder is not followed and nothing is clobbered; events carry `get_app_id()`, with an in-code note "never the title … the record is for sending on", and IPC by name — nothing private; every line is bounded by `snprintf(…, sizeof …)`, the folder is validated (stat, S_ISDIR, length), and a full disk only truncates (raw `write()` in the signal handler). kite-session keeps the newest five, appends the session tail once (guarded), and the files are the person's own.
- **kite-session holds**: the locale check is unchanged; its new part only manages the user's own crash logs.

## Verdict
Everything the first look found is mended and holds under the same attacks, the worst (S1) most thoroughly. The round-trip updates from the real v2026.12.21 and v2026.12.22 are clean, and the S1 fix carries a version bump so it reaches machines. **Nothing found must hold the release.** Smaller things that only a fuller setup can settle, none a blocker: the 30,000-links-out backup still takes ~11 s (halved, one-off per run, pathological); encrypted-home and NFS-root-squash reasoned only; the crash record read, not compiled; the one container-only test-name failure in test-storage.sh.
