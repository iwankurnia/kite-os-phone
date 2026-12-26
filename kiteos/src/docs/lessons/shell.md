# The shell's lessons: state

Branch `claude/lessons-shell`; the lessons' texts are in kite-os-phone's `docs/desktop-lessons` (numbers as there). One line a lesson: done (commit) / was there / left out and why.

- **shell 7, orders are not lost**: done. `kiteshell/wf.py` has `order` (nobody waits) and `ask` (an order with an answer) over one connection that stays; everything that changes something uses them, `call` is for questions
  (a test sees to that). Seen in the sandbox desktop with Wayfire stopped for 3.5 s: the old way was lost, the order done once when it went on. On the way: Ctrl+Super+Right on a busy computer went to desktop 2 from anywhere
  (no answer counted as "desktop 1"); "8 desktops at most" was shown when the compositor only was slow. Cost: one idle socket in the shell.
- **background 5, a cut connection opens again**: was there (`wf.Watch`, `AGAIN_MS`, `again`; tests/shell/test_wf_watch.py).
- **shell 5, the frost's dark foot**: done (`kiteshell/mica.py`, VERSION 2). Measured: it does happen on a laptop, a 1366 x 768 screen held upright (143 instead of 192 in the last row); the usual lying sizes round the right way. The login page's own frost (`kitelock/wallpaper.py`) is even in all of 63 picture and screen sizes.
- **shell 9, the administrator's question**: done: "Terminal wants to run the program “id” as an administrator".
- **shell 3 / mobile-kit 4, icons of one size to the eye**: done in the tablet layout's dock (`appicon.even`), for icons of the KiteOS theme only, at most 12 % larger or smaller and never cut off. Measured over 21 icons at 36 px: what an icon
  fills to the eye differs by 2 % now, 9 % before. The taskbar's 24 px icons are left alone: they are drawn on the pixel grid at that size, another size would blur them. Not in Start and Task view for the same reason (42 px).
- **shell 10a, an alarm's sound does not hold up its card**: done (`kiteapps/clockring.py`): the card is asked for first, the sound 0.25 s later, also when no shell is there. Tested on a private bus with a sound that takes half a second to
  make: the old order rang first. GStreamer's first start after a restart was not measured on a laptop.
- **shell 10b, a sign-in screen that goes dark**: done (`kitelock/dark.py`): after a minute without a key, a touch or the mouse the login page is black and the built-in screen's backlight goes off (logind's SetBrightness); what lights it does
  nothing else (seen in the sandbox: the key was not typed, a tap on Power did not press it). While dark the power button only lights it. The brightness is kept in a file, so a login screen that ends in the dark leaves the next one its light.
  Not on while a finger, face or password is looked at. **Only a laptop can show**: the backlight really going off and on, the power button in the dark. An external monitor stays on, black: cage has no way to switch a screen off
  (it would need `wlr-output-power-management` in kite-cage: compositor's).
- **image 1, buttons above the on-screen keyboard**: was there (302b936b; `Screen.fit_keyboard`, setup's `lift_corners`). Seen again: the login page with the keys up, scale changed to 1.5 and back while they show; the lock screen is the same class,
  setup's page was tested in the audit (`test_the_card_fits_every_screen`).
- **system 14, the hotspot beside a connected modem**: done (`kiteshell/hotspot.py`, "spare"), also for a phone's internet by Bluetooth. **Only a laptop with a modem can show it.**
- **audio 3, the charge limit is offered once**: done (`kiteshell/chargehint.py`): when the charger is plugged in, 200 charge cycles or 85 % of the design capacity, `kite-power charge-limit` says "off", never told before. No timer; the /sys
  files are read only until it was told. **Only a laptop with such a control can show it for real.**
- **shell 8, a short tap is no long press when something is busy**: done, in three places. (1) `kite-touchpad` (compositor plug-in, **needs the next kite-wayfire-plugins**): a finger held still is a right click in every app; its timer could run
  out before the lift was read. The lift's own time decides now (tests/touchpad-gesture.cpp; the plug-in compiled, not run: the desk uses the installed one). (2) `kitetouch.still_down`: Files, the desktop and other lists (hold selects), the long
  press on a tile of Quick settings, the on-screen keyboard's Backspace: the compositor is asked for all it has first, two round trips a long press. Seen in the desk with Wayfire stopped for 0.7 s between touch and lift: 4 of 4 taps were taps,
  0 of 4 before. (3) The power button's hold (`power.py`), as a hold may shut the computer down.
- **shell 4, permission questions as KiteOS's cards**: done (`kiteshell/access.py`, `kiteos-portals.conf` Access=kite;gtk). One card at a time, the keyboard is on "Don’t allow", a click beside the card is no answer (the portal keeps a "no" for good),
  an app can take its question back, the portal's extra choices show. Seen light and dark with questions made by hand over D-Bus; Debian's xdg-desktop-portal in the desk chose it ("Using kite.portal for ...Access"). **Not tried: a real Flatpak.**
  A question in the first seconds of a session, before the shell has its name on the bus, is refused, as the lesson says.
- **shell 2, guessing a password is slowed down**: done and switched on. `kite-password-guard` (a shell script) round pam_unix by three `pam-auth-update` profiles; four free, then 30 s, 1, 2, 5, at most 15 minutes, forgotten after a day.
  - The phone's version could lock somebody out: an error in the script (missing, not runnable, killed) refused. Here only the script's *success* means "wait", every other end lets PAM go on.
  - Counts: the lock screen's belongs to the person; root's programs keep one per service and per other account that asked. So nonsense at sudo, su, ssh or in somebody else's administrator question holds up neither the lock nor the login screen.
  - Ctrl+C or Escape while the password is asked is not counted (pam_userdb without a database tells a typed password from none), nor is a name that does not exist.
  - Screens: lock, login and the administrator's question count down; other people can be chosen on the login page meanwhile. **Found on the way**: the login page and the administrator's question began again at once at every "no"; with any PAM that refuses
    before it asks, that was a loop at full speed. They wait 3 s now (seen in the desk).
  - Proved: `tests/test-password-guard.sh`, real PAM and real accounts in a container, 68 checks, in `tests/run-all.sh` (among them the script gone, broken, killed, not runnable, no clock, full disk, junk in its files; removal puts common-auth back
    byte for byte). By hand in a clean Debian 13: real `sudo` (three tries are three, Ctrl+C six times is none) and `sshd`. The package itself, installed over 2026.12.19 in a container: PAM's files as meant with KiteOS's own greetd service,
    a second install changes nothing, removal restores them. Seen in the desk: the three screens. **Not tried**: greetd and polkit's helper as running programs, a laptop. An older kite-shell put back (`kite-update --previous`) leaves the lines in
    common-auth without their script: PAM goes on, nothing is slowed down.
  - Limits, said in the script: it slows a person at a keyboard, not a program that already runs as the owner; tries made at the same moment are all let in. Each password check logs one line "must-wait failed: exit code 1" (that is pam_exec's way to say "go on").
  - Not a fault: a PAM configuration changed by hand is left alone by pam-auth-update, and then nothing is slowed down.
- **shell 1, answer a message from its notification**: done (`kiteshell/notify.py`, `replybox.py`, `clock.py`): a Reply button on the card and, an hour later, in the list; the capability `inline-reply` and the signal `NotificationReplied` (KDE's; Chromium and Telegram use them).
  - `NotificationClosed`: only a message that takes an answer stays alive for its sender when its card goes; it hears the end when it is answered, opened, deleted or withdrawn. Every other sender hears it as before (tested on a private bus), an alarm rings and falls
    silent as before (seen with Clock's own ring).
  - Keyboard: the card asks for it firmly once and gives it up at a click elsewhere; a card never takes it by itself. Enter sends, Escape gives up, a message that changes meanwhile keeps what was typed, what was begun on a card goes on in the list.
  - When the app ends, Reply goes from the list. After a restart of the shell too (the sender does not know the new server).
  - Seen in the desk, light and dark, desktop and tablet layout, with the keyboard and with the on-screen keyboard's keys, with a made-up chat app. **Not tried: Telegram, a web app in Brave** (no network and no accounts in the desk). WhatsApp's web page asks for no answer
    field, so its notifications do not get one; that is the page's choice.
  - **Found on the way**: a click on any button of a card also counted as a click on the card: "Mute" also opened the app (seen with the old code: ActionInvoked "mute", then "default"). Mended, test_a_buttons_click_is_not_a_click_on_the_card_too.

## Run at the end
`tests/local/run.sh`: lint, package build, tests/test-shell.sh (4,135 passed, 2 failed), setup, howdy, password guard. The two: `test_a_guard_started_from_an_app_becomes_part_of_the_desktop` (known without real root) and
`test_start_is_frosted_too` (it looks for a comment in start.py that went with the new Start on claude/interrupted-copies; nothing of this branch).
For the next kite-wayfire-plugins' changelog: `kite-touchpad: a short tap is no right click because the compositor was busy`.

- **shell 15 (26 December, 09:40), a compositor that is busy at the sign-in is no compositor without plug-ins**: done. `wf.methods()` waits up to 15 s more, once in the shell's life (all who ask at the start go through it); a queue that is full is
  waited at (`wf.knock`); the power key is asked for again every 5 s, also after a cut connection (`PowerButton.take_key`); the taskbar's previews and vibration ask again; the login page's scale goes on beside it. `tests/shell/test_wf_busy.py`.
