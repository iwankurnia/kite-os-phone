# Hand-over: the phone's shell (branch `wip/mobile-shell`, paused 25 December 2026)

Read `docs/MOBILE-SHELL.md` first (what there is, how it is built, "Proven, and not"), then this page.

## Done
- Home, Start, status bar, both shades, Task view, volume, power, share, permission, hang and screenshot cards, too-wide
  apps, lock screen, sign-in and the first start in ten steps: `kiteos/src/packages/kite-mobile/usr/lib/kite/mobile/`
  `{phoneshell,phonelock,phonesetup}`. Two rounds of audit are in `docs/AUDITS.md`.
- main is merged up to 61a463d8; no conflicts are left. The branch is not merged into main.

## Written on the last day, pushed, and not yet run anywhere (commit 6dda258)
Only unit tests ran, on the laptop; `tests/mobile/test_keys.py` did not (no pytest there).
- `phoneshell/keys.py`: the shell starts `kite-mobile-keyboard`, restarts it (three times a minute at most), and shows the
  gesture bar's button when the keyboard says `Deaf` or "Open it by itself" is off. kite-shell's service `osk` is no longer started.
- `phoneshell/cards.py`: a question with a field brings the keyboard; where the password is a PIN, the number pad (`ask_for_pin`).
- `phonelock/screen.py`, `phonesetup/app.py`: the kit's `EntryKeyboard` in place of the laptop's `kitelock.keyboard.Panel`.
- `kitemobile/keymodel.py`, `osk.py`: `Wish.auto` follows the setting `osk_auto`. These two files are the kit's.
- Image: `devices/samsung-jackpotlte/package/usr/share/kite/hardware/screen-scales` and `tests/vm/prepare.sh` say 3, not 2.5.
  Nothing else was needed to start the phone's shell: `packages/kite-device-phone` has `/usr/share/kite/device/chassis` = handset.
- `tests/vm/phonevm.py`: walks the first start by touch, signs in with PIN 204118 (a made-up one), looks at Home, Start, shades,
  search with the keyboard, Task view, lock screen and a `pkexec` question. `walk`, `motion`, `questions` are new.
- `shell.yml` and `together.yml` use the checkout's plug-ins, as `mobile.yml` does. So the shell's pictures are taken with
  the gestures plug-in for the first time: positions and findings may change for that reason alone.

## Open
- "Phone screens" 51676126050, part 2/4, was red. Not looked at. The run before (51673981953) failed only on `app-chooser-save`
  and `set-search`: the window did not make room for the keyboard. The kit now on main may have cured it.
- `docs/MOBILE-SHELL.md` and the line "scale 2.5, tablet layout" in `docs/IMAGE.md` do not yet say what is above.
- Missing: double tap to wake; nobody writes the weather and event lines on Home yet; `tests/mobile/data/phone.py` still says
  `org.kiteos.Phone1` (the service is `org.kiteos.Calls1`).
- Never tried: the real phone, 60 pictures a second, power key, torch, vibration, a SIM card's words, the real greetd.

## Found out, not written down elsewhere
- `phonevm.py` knows where buttons are by numbers (logical 360 x 740): main button (180, 672), second (180, 616); PIN pad of the
  first start x 92/180/268, y 361/441/521/601; of the lock screen and sign-in x 84/180/276, y 319/407/495/583. It reads the step from
  `page` in `/var/lib/kite/setup/state.json`. A moved button makes it stay on a page ("stays at ...").
- QEMU's network counts as wired, so the first start is online there: "Next" works on the Wi-Fi page and the apps page shows.
- `pkexec` in the VM is started with `systemd-run --user`, so that polkit finds the person's session; not proven to work.
- GTK's own scroll indicator wakes a program every 0.5 s; the shell avoids it (`look.scroller()`). The apps would gain from it in the kit.
- `kite-phone-pam` puts the PIN's rules (six digits) in place on phones only; a laptop with the package keeps its own.

## Runs
- Green, at 1a5ae8a (before all of the above): "Shell screens" 51676126021, "Shell and motion" 51676126062 (112 MB, 3 wake-ups in 20 s).
  "KiteOS tests" 51673981941 at dd3c057.
- Red: "Phone screens" 51676126050 at 1a5ae8a.
- Queued when this was written, result unknown: "Image" 51730367128 and "KiteOS tests" 51730366980 at bc89428; "Shell and motion"
  51730297773, "Shell screens" 51730297836, "Phone screens" 51730297825 at 6dda258.

## Next three steps
1. Look at those runs. Pictures of the Image run: `gh run view ID --log | tests/vm/pictures-from-log.py FOLDER`. Mend until the shell is in them.
2. Look at "Shell screens" and "Shell and motion" for what the gestures plug-in and the new keyboard changed.
3. Bring the two docs up to date, then hand the branch over for the merge into main.
