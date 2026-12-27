# Audit: Settings

Area: `kitesettings/` (25 pages, dialogs), `settings.css`, search field and side bar. Read all of it; looked at every page
light at 1.0 and dark at 1.25, wide and at 360 px.

## Faults and what was done

Everywhere
- A page whose work failed kept its spinner for ever: `BasePage.later()` shows an error card with Try again (`extra=True` for a part the page can do without).
- A switch, slider or list kept showing a change that had failed, in silence (most pages ignored the answer of kite-shell-config): `BasePage.save()` says why and shows what is set.
- One wide page made the whole window wide (the stack took the widest page ever opened): each page counts only while it is on show.
- Lists were made again at every signal; clicks, open drop-downs and the keyboard's focus were lost: `widgets.sync_rows()`, `keep_focus()`.
- A row that had been the last of its card could lose the line under it (`measure_rows`).
- Sliders and drop-downs beside a value, form fields, ticks and pictures had no name for a screen reader.
- Mouse and touchpad was blank for one to two and a half seconds (14 programs, one for each setting): `kite-shell-config get` answers several at once (`util.wf_read`).
- A list to choose from with 3,970 rows held the window up for three seconds: rows are made as they are scrolled to.
- `Gtk.Button.set_label()` dropped the icon and the limit on long words (a folder's, a font's, a language's name): `button_words`, `shrinkable`.
- What a closed dialog or page held in a scroller stayed in memory, passwords too: `kiteui.let_go`.
- Pages asked their service twice when left and opened again at once, and kept both answers (two scan timers in Network).

By page
- Network: rows no longer rebuilt at each scan; signals of devices are really let go; "Connecting…" ends when stopped from Quick settings; "The new IP settings are in use" only when they are; a long proxy address is cut.
- VPN: a connection that failed after it began stayed at "Connecting…" for ever; now it says that it could not connect. "Importing…" stayed when the page was left.
- Bluetooth: the computer is really made visible while the page is open, and put back; the words follow what BlueZ says; the spinner stops with the page; a number too large for a code no longer leaves the device without an answer.
- Send/Receive files: many files scroll instead of making the dialog taller than the screen; a long device name is cut.
- Sound: every microphone waits for Test (then Stop); kite-headphones is asked once for each output, not at each step of the volume; the model list is read off the main loop.
- Display: the light sensor's settings are read off the main loop; Calibrate and Reset are off while automatic brightness is; an arrangement that fails says so.
- Graphics, Firmware: a job that could not start left the page busy for ever; long headings wrap; an fwupd error is a sentence, not JSON.
- Notifications: an empty card (a line) with no apps; a switch lost its movement and focus because the list was rebuilt.
- Appearance: the wallpaper in use was there twice; a large photograph is read off the main loop.
- Battery: an empty line under "Balanced".
- Storage: a folder that cannot be measured no longer says "Measuring…" for ever; the packages of Installed apps could land in the list of a folder opened meanwhile; Review could open twice.
- Drivers: while looking it showed an empty card and an "Install what is missing" that was not needed yet.
- Sign-in options: adding a finger can be cancelled, and ends when the page is left (the reader stayed awake for ever).
- Your account: a long name wraps; "Remove" no longer shows before there is a picture; hashing a new password off the main loop.
- Backup: a change during a refresh was missed.
- Date and time: minutes with two digits; "automatic" is not shown as on when nobody can say.
- About: goes down to 360 px.

## Shared changes asked for (the main session's files, not made here)

- `kitetheme.py`: with GTK's HighContrast theme in use the dark layers must come off, or High contrast in dark mode is black words on a dark page (seen; unreadable). In `Follower.apply()` treat the mode as light for scope "app" while `gtk-theme-name` is HighContrast, and follow `notify::gtk-theme-name`.
- `kiteui.banner()`: beside a long button the words get a column of a few letters in a narrow window (Settings > Troubleshoot > System log at 360 px): `Reflow` in place of the box.
- `kiteui.short_words()`: a pill button's limit is lost at the first `set_label()` (GTK makes a new label). Watch the button's `notify::label` and apply it again.

## Not checked, and why

- No real Wi-Fi, Bluetooth, VPN, printer, fingerprint reader, infrared camera, NVIDIA chip or second screen in the desk: joining with a wrong password, pairing, a VPN that fails, enrolling a finger and the arrangement picture were read, not run.
- The desk's sound devices take no volume or mute from pactl itself, so the sliders' effect was not seen; that nothing records before Test, and that it stops, was (`pactl list source-outputs`).
- Anything behind a password question (polkit): accounts, login background, firmware, drivers.

## Left

- A question from a Bluetooth device ("Pair with ...?") stays up when the device gives up; answering it then does nothing.
