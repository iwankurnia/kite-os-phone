# The compositor's lessons (branch claude/lessons-compositor)

Ships in **kite-wayfire 0.9.0-5+kite3** (patches 16 to 23) and **kite-wayfire-plugins 0.5.43**; two small things in kite-shell (wayfire.ini, the
on-screen keyboard). Tried in two ways, both beside the installed 0.9.0-5+kite2 and 0.5.42:
- `desk up NAME --over DIR` (new): the real desktop in the sandbox, with packages just built and unpacked laid over the laptop's own;
- the films (`compositor/kite-wayfire/tests/film`, new): Wayfire headless with an account's settings, every frame checked by number.

| Lesson | State |
|---|---|
| shell 11, a dark screen that no key lights | done: patch 17, `kite-power-key` (`light()`, `screen-on`). Desk, a window that fills the screen in the dark: a key lit it 0 times of 5 before, 5 of 5 now; its end lit an empty room 5 of 5 before, 0 now |
| found with it | Wayfire lit every dark screen whenever its settings file was written (the charger, the colours at dusk): patch 21 |
| audit-kit 1, an X11 window that draws too soon | done: patch 16. The fault itself did not show here (12 of 12 windows seen before and after): taken over from the phone's evidence |
| audit-kit 2, copies wait for a frame | done: `kite-damage`. 400 pictures of a maximised window drawn in the dark, on the laptop's Intel chip: 170 to 818 MB before, 185 to 213 now |
| audit-kit table, Flatpaks and privileged protocols | done: patch 22, tried with a bubblewrap sandbox that has Flatpak's file. In Wayfire, not in a plug-in: a display has ONE filter for its globals and patch 01 (X11 apps at 125 %) has it. **The phone's kite-mobile-motion sets its own and so switches that part of patch 01 off: tell that project** |
| audit-kit table, X11 pop-ups and `close()` | was there: no plug-in closes a view that is no app window (read: kite-hang, kite-overview, kite-peek, kite-switcher take `wayfire_toplevel_view` only) |
| audit-kit table, an app's id is no file name | done: `kite-window-title.hpp`, `is_icon_name()` in `app_icon` and `find_app_info` |
| audit-kit table, a memory test until the caches are full | left to the tests' helper |
| motion 1, films in GitHub's build | done: `.github/workflows/films.yml`, 15 scenes at 100 % and 125 %, with the address sanitiser, and against Debian's own Wayfire, where six scenes must fail. With Task view's windows one pixel off at its beginning (tried by hand) the run failed. The compositor and the plug-ins with the sanitiser, all scenes, `hostile` with 8 seeds: nothing found |
| motion 2, Task view without a copy of every window | done for windows that are one surface at the screen's own resolution (KiteOS's apps at 100 %): eight maximised windows at 1366 x 768 took 64 MB while Task view was open, 13 now. Others (a title bar of ours, a video, GTK 3 at 125 %, what the graphics chip drew) are copied as before |
| motion 3, count late frames | done: `kite-wf call kite-overview/frames`, `kite-animate/frames` |
| found with it | the first Task view of a session showed 5 of its 15 frames (a shader compiled, fonts and the apps' index read in the middle): done once, 4 s after the desktop came up; 12 to 14 frames now |
| motion 4, whole refreshes | done: kite-animate and kite-overview (`kite-frame-clock.hpp`) |
| motion 5, the lock screen's first picture | done: patch 18. The suspicion was right on the desktop too: filmed, the first picture did not come, the screen stayed black until something moved |
| the yellow picture when a lock page dies | done: patch 19, the plain colour of the lock screen; no key, no click and no frame of the desktop gets through, until a new page has locked and unlocks. Desk: the real `kite-lock` killed three times |
| shell 6, what a field is for | done: patch 20 (one call), so `oskwl.py` needed no question of its own; a PIN, a date and a time get the numbers (`oskmodel.page_for`) |
| background 6, a minimised video | done: patch 23. Counts while its window can be seen; a surface without a window (kite-powerd's, for all who ask over D-Bus, Brave too) counts always, so a video in Brave is as before |
| mobile-kit 5, `transaction_timeout` | done: 500 ms in wayfire.ini. Filmed: a window that needs 0.3 s was sent back to its old size at 100 ms, not at 500 |
| previews without the app's own name | done: kite-peek ("usr", not "usr — Files"), seen in the desk |

## What it costs
Nothing runs that did not: patch 22 reads two small files for each program that connects; the late frames are counted by a listener that is
there only while something moves; the flush of kite-damage is one call for every eighth picture; the warming up is once a session (25 ms here, 90 when
the driver had never seen the shaders).

## What only a laptop can show
- shell 11: the lid closed with an external screen dark (a screen the lid switched off has the source NONE and is not touched, by the code);
  monitors that leave the cable as they sleep; that the computer still locks and sleeps in its time after a video ended in the dark.
- motion 2 to 4 on the Chromebook: `kite-wf call kite-overview/frames` after a few openings, with a build running.
- audit-kit 2 with a film in full screen (direct scan-out): the headless screen showed it with a dark screen only.
- background 6 with VLC or Firefox; a Flatpak from Flathub, and that its portals (screenshot, file chooser) still answer.

## For the main session
- kite-shell's Depends: `kite-wayfire-plugins (>= 0.5.43)`; its Recommends: `kite-wayfire (>= 0.9.0-5+kite3)`. Nothing breaks when only one of them is new.
- An updated computer needs a sign-out: the compositor and its plug-ins are loaded at the sign-in.
- After the merge take `claude/lessons-compositor` out of the branches in films.yml.
- **Found by the first auditor (patch 24):** while a screen was dark, any request of wlr-randr's kind (a turn, another screen's place) switched it off for good, in every KiteOS so far: a dark screen is told of as "off", and the tool gives that back. It stays dark now, and
  a key lights it. Asked "off" for a screen that is dark, it is therefore only dark until the next key.
- Known (patch 22): a program nobody may look into (file capabilities, `sudo -E grim` in Terminal) gets none of the shell's protocols, as a sandboxed one.
