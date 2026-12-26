# First auditor (data, lock-out, secrets), 26 December 2026: 11 findings on what was merged at edc9fa03, all but one mended

1. **The clock went back after a wrong password: the right one was refused for hours** (login, lock, administrator's question): `tries.left()` takes a wait longer than that count's own for none; PAM and its guard judge.
2. **A password typed elsewhere went to a chat**: the next message rebuilt the reply card, which took the keyboard. It takes it only if it had it.
3. **An old draft over a newer file** (Text Editor): the draft knows the file's time and size; the bar says so, and saving asks before it writes over what another program wrote, also when that happens while the file is open.
4. Continue replaced an edited copy that kept its date: only a copy that is whole, cut short or hollow is replaced unasked.
5. The place in a moving photo's film or second picture stayed: the copy that is sent ends with the first picture; HEIC, TIFF, RAW, and PNG or WebP with such words say in their row that they cannot be checked.
6. NotificationReplied went to the whole bus: to the sender only.
7. A failed undo drops the steps before it. 8. No message over ssh. 9. A guard file that cannot be written refuses nobody. 11. `1e999` in a note; a source's empty mount point is not the drive.
10. **Left:** a computer whose PAM has no "unix" profile but sss alone (company accounts set up by hand): the wait's profile makes sss the second one, which does not ask. Not tried with a login; no KiteOS computer is set up so. If one ever is: `pam-auth-update --disable kite-password-wait`.

## Second round (at 722d1bc0)
The mends of 1, 2, 4, 5, 6 held; patch 19 and the rest of the compositor held. Mended after it: Text Editor compares the file itself at each save (it forgot its warning when closed without an answer, and noticed nothing behind a link or within 0.6 s of
its own saving); photos with fill bytes; a hand-made note; patch 24, a dark screen that a screen tool switched off for good.

## Third round (updates, start, firewall, memory), mended 26 December, 11:00
1. Going back that a power cut broke off opened the sign-in in the middle, and could leave the start-up picture for good: the finishing service works from copies in /run (`kite-finish-picture begin`), which the old kite-system does not take away.
2. A set-up that hangs cost ten minutes at every start: after two failures the service leaves it to "Repair updates" (`pending/gave-up`; a power cut is no failure).
3. A KiteOS package that cannot be set up, or is half unpacked with nothing on the disk to go on with: `--previous` lays the earlier ones over it with dpkg, `--repair` and the next update fetch the newest release's (`rescue()`). Six cases in tests/update/made_up.py.
   What stays: cut while 2026.12.19 itself unpacks the new kite-system or kite-shell, a computer has that one's kite-update. The release notes say: plug in.
4. A pending list that is no text; 5. ModemManager stays where a modem's connection is set up; 6. kite-powerd knows after a restart what scores it gave; 7. `"allowed": true` in firewall.json; 9. what is pending is kept when its rest cannot be installed. All done.
8. (a signed release's key and older unsigned releases): only once there is a key; in docs/SIGNED-RELEASES.md's hands.

Looked at again at 2086e359: the mends hold, nothing left that must be mended. Two more done: switching off properly in the middle is no failure (only a time-out or an error is counted); the start-up image with the new picture is made by a
service of its own after the installation (`kite-start-picture`): inside dpkg one that cannot be made blocked every update. May wait: `--previous` beside a Debian package that cannot be set up says it did not work, though KiteOS's own went back;
`rescue()` does not look at holds; a release that lacks one of its own files needs a second `--repair`.

# The safety audit of 2026.12.21 (26 December 2026, evening)
A fresh auditor, at 9b14bc10, everything made to happen. All mended, and the auditor's scripts run again on the mended code:
- **A double click on "Move to Trash" deleted a picture for ever** where the Trash was refused: the second question's button came up under the pointer. A destructive button takes no press for 0.7 s (`kiteui.confirm`, desktop.py).
- **A folder move that was broken off left the folder nowhere:** each move is written down first (`moving.tsv`), and the next kite-storage undoes or finishes it (`heal`). Cut at eleven moments in tests/test-storage.sh, also with the disk taken away meanwhile. One at a time (a lock),
  and no shutdown in the last steps (logind's block; Restart says why).
- **"In use" was not seen through a link in the path;** nor files that are only mapped. **Backup called a part of a folder "as it was before":** the state knows when each folder was last whole.
- The copy is on the disk before the original goes; times to the nanosecond; Cancel and the guard for a full drive work while an archive complains without a pause; chown follows no link; a backup shares no file with a folder that had been a link; Undo of something new takes only that very
  thing; a proxy's address is matched whole; going back to an older kite-system, or without it, takes apt's proxy away; a log that is a link is left alone; a lock screen that starts again opens no waiting stick.
- May wait: a folder that was written to late is kept, but App Centre says "moved" (the words are in its log); links deeper in the home are not named by Backup; "not connected" is also said when the disk is there and the folder is not; an absolute link ~/.config with an older backup;
  06_kite_black cannot see GRUB_COLOR_*, which grub-mkconfig does not hand on (it never did).

**The second look, at the mends** (same auditor): the first `heal` lost files in five ways as soon as somebody had touched the link, the folder or the disk between the cut and the repair, because it went by names. Written anew:
- nothing is deleted unless each file of it is in the copy that stays, and never when both names lead to one folder; the journal says when deleting has begun, and which disk it was; the record is written in one step.
- 224 cuts times meddlings in tests/test-storage-cuts.sh, and 177 random double cuts of the auditor's: nothing lost. The repair runs at the start of the computer (tried in a container that starts with systemd).
- Backup's "copied whole" is remembered for each place it backs up to, and forgotten before a drive with a single copy is changed.
- May wait: `NAME.kept-DATE` and `NAME.new-DATE` are told in the log only; a folder deeper in the home that was a link in the last backup still shares its files on the backup's own drive; files that vanish during a run count as copied.
