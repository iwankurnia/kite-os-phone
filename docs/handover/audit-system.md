# Hand-over: independent audit of the system's apps (branch `wip/audit-system`)

Paused 25 December 2026, unfinished. Area: Settings, App Centre, Task Manager, Firewall, Drivers on the phone, and what they changed in
kite-settings, kite-tasks, kite-app-centre, kite-firewall, kite-storage. Nothing was tried on a phone. Not to be merged before "Next", 1 to 3.
The branch holds `origin/main` eb53c5e6 and `wip/mobile-kit` a5fd7dc1 (that one goes to main first). **The merged state has not been through CI.**

Commits: A = "rounds 1 to 3", B = c211f08f "second page rests ...", C = "record, lessons ...", D = "the page under a form keeps ...".
Details of the fixed findings: `docs/MOBILE-SYSTEM.md`, "Audits"; lessons for laptops: `docs/desktop-lessons/system.md`, 8 to 15.

## Findings
**High**
- OPEN: a page that is left stays in the memory, with all its widgets: 16 of 16 openings on nearly every page of Settings, App Centre's app page and the Firewall's "Add
  a port"; 0.01 to 3.1 MB each time (Appearance most). Cause not found. See "The leak".
- Settings: from the second opened page on an exception kept Back from the compositor and the page from resting (B).
- Settings: a page with a form over it let go of the network service; the answer (hotspot's name, hidden network) was dropped without a word. It came up by B, before that on the first page only (D).
- Apps kept off mobile data were let through: started before `user.slice` existed, after dropped events, after five changes in 10 s, or through a VPN over the modem (A).
- App info offered a mobile data switch for apps that nothing can keep off it (A).

**Medium**
- Firewall helper read its settings before taking its lock: changes at once were lost, or old rules loaded (A). A network's name with a line end could read as another connection (B).
- A .deb could be exchanged between question and installation; its package name was part of a path as root (A, C). The eMMC and its boot areas were kept out of "Set up a card" only by `lsblk`'s word (A).
- Jobs: "installing" for ever when the log could not be written; phone kept awake for ever by a late answer (A). A page whose question fails stayed empty (A).
- End task could reach another program with the same number (A). Tabs of App Centre showed the state of before an installation (A).
- Untrue words: Flatpak's box and the microphone, what Battery saver does, "Often: every 15 minutes" in Battery saver, "Part of KiteOS", advice in Drivers, hotspot (A); "Others can find this phone" (B).
- Bluetooth: spinner drew 60 pictures a second also behind another app; rows were remade under the finger (B).

**Low** (A, B): names with "computer" or "laptop" were translated; two sizes for one storage; cleared list after a restart; bounds for pictures; double taps; catalogue opened on the main loop; long title; and more.

## What each question still lacks
1. **Security:** a second look at the changes to `kite-storage` and `kite-firewall-helper`. The card's `nosuid,nodev` reaches only cards set up from now on.
2. **Reliability:** the leak. A real installation that is interrupted, a real full disk, a service that restarts: not tried.
3. **Truth:** `tests/mobile/does.py` covers 11 controls of Settings; none of App Centre, Firewall, Task Manager.
4. **Use:** pictures of the first run after A were looked at; those after B, C, D and with the kit's new version were not. Landscape has 10 pictures now. Screen-reader names only as far as the harness checks them.
5. **Speed and power:** at rest is good (0 wake-ups a second in front, 0.17 behind; Task Manager 2 to 3). Start times unchanged. Memory over time: the leak.

## The leak
`tests/mobile/soak.py` shows it in CI (fails on purpose). `tests/mobile/tools/leak.py` shows it with the kit alone, in any Wayland session with `REPO=` set: `leak.py btn -v`. Known so far:
a page without content, with a foot or with a plain label goes; one goes no more as soon as a widget on it holds the page in a Python attribute or closure (`button.kite_s = page` is enough) while the page
holds the widget. Python's collector should free that, so something in C or in the kit still holds a reference: compare `__grefcount__` of the page and the widget after `pop()`. Candidates: `Card`'s
`set_header_func(self._line)`, `Page`/`PageStack` signals, `motion.page()`. Probably the kit's (`kitemobile`): tell its track.

## Runs
- Green: "KiteOS tests" 51677345939 and "Mobile data by app" 51677346157 (B); both also on A.
- Red: "Phone screens" 51729278391 on 77552d77 (D with main). Parts: 1 green; 3 pictures without a finding, `does.py` 10 of 11: Bluetooth's case fails because the made-up adapter in
  `data/phone.py` is `Discoverable` from the start (set it to False there); 4 pictures without a finding, soak red by the leak; 2 red and not looked into (before: `app-chooser-save` with the keyboard, the kit's).
- Red: "Phone screens" 51677345937 on B: `app-chooser-save` (kit) and Wayfire's socket refused at the start (harness; mended in `inside.py`, not run yet).
- "KiteOS tests" 51729278386 on 77552d77: not waited for. Locally, with a stand-in for pytest: 65 tests of `test_system.py` pass on the merged state, one is skipped (needs root).

## Next three steps
1. Find the leak with `tools/leak.py`, mend it where it is (the kit, or on leaving a page in `phonesettings/host.py`), until `soak.py` is green.
2. Set the made-up adapter's `Discoverable` to False, push without `[skip ci]`, get "Phone screens", "KiteOS tests", "Mobile data by app" and one "Image" green on the merged state.
3. Look at all pictures of that run, read the diff `git diff origin/main` once more as somebody new (round two), then update `AUDITS.md` and merge.

## For the main session
- Kit: with the keyboard up in landscape no room is left for a field (seen before its new version); a sheet at 160 % does not count wrapped lines.
- Owner's choice: `kite-power` takes Battery saver whenever the phone is unplugged, so check-ins are hourly unless Balanced is chosen. TLP switches Bluetooth off at unplugging when nothing is connected.
- A six-digit PIN needs `kite-phone-pam` of `wip/mobile-shell`.
