# Using KiteOS

## The desktop

Since KiteOS 2.0 the desktop is KiteOS's own, on Wayland: the Wayfire
compositor and a shell written for KiteOS, in place of XFCE. Apps written for
X11 still run (through XWayland). A taskbar at the bottom has **Start**, Task
view and your apps in the middle; the tray, the quick settings (network,
volume, battery) and the clock on the right. Fluent theme, the KiteOS icons.

- **Start:** tap the **Search** key (Super + Space) or click Start. On top are your **Pinned** apps, under them the four
  you used last and **All Apps** by the alphabet (the letters beside it jump). Drag an app up to pin it, along
  the cards to arrange them, onto another app to make a folder of the two; a click on a folder opens it over Start:
  click its name to change it, click beside it to close it, **Launch All** opens everything in it. A right click has the rest (pin to Start or the
  taskbar, move into or out of a folder). Red numbers count an app's notifications. At the bottom: you (Your account),
  processor and memory (Task Manager), Settings and Power (lock, sleep, restart, shut down, sign out); a right click
  there chooses what is shown.
- **Search in Start:** just type. Enter opens the best match; under it are its own actions (New Window, files opened with
  it last), other apps, pages of Settings, your files and the web. While the app runs, `>kill …` ends it (asked once
  more). The arrow keys walk through everything, Tab from part to part, Esc closes a folder, then Start.
- **Commands in Start:** type `>` and a command: Enter runs it in Terminal, exactly as typed, Ctrl+Enter without a
  window; Tab writes out a program's name. The last 20 are kept on this computer (Clear the last commands empties the
  list); one that begins with a space is not kept.
- **Change an app's launcher:** right-click the app in Start, **Edit
  launcher…**: its name, icon, description, command, the folder it starts in,
  search words, and whether it runs in a terminal. **Text** shows the whole
  `.desktop` file. The app's own file is left alone: yours is a copy for your
  account, and **Restore the original** takes it away again.
- **Switching windows:** Alt+Tab shows your windows as live pictures.
- **Task view:** the button beside Start, Super+W or Super+Tab, or three fingers
  up on the touchpad (it follows them; so does a finger up from the bottom edge of a touch
  screen). The desktop shrinks to a card with every window side by side; click
  one to go to it, type to find one, close one with the X that shows under the
  pointer (always there while you use a finger). Escape or a click beside the
  windows goes back.
- **Several desktops:** Task view always shows them in a row of small pictures at the top, with their names. **New desktop** at
  the end of the row adds one, up to nine. A desktop stays until you remove it, also when it is empty, and they are all there
  again after signing out or restarting. Click a picture to go to that desktop; drag a window onto one to move it there, or onto
  New desktop, or between two, to give it a new one.
  - With two screens, drag a window from one screen's picture to the other's. You can also press Super+Tab while you are already
    dragging a window: it stays in your hand.
  - **Name:** click the name under the picture, or press F2 for the desktop you are on. A right click on the picture, or holding
    a finger or the pen on it, does the same. Leave the field empty to go back to "Desktop 2".
  - **Remove:** the X on the picture under the pointer (on every picture while you use a finger). The windows on it move to the
    desktop before it. The last desktop cannot be removed.
  - **Keys:** Ctrl+Super+D adds a desktop and goes there, Ctrl+Super+F4 removes the one you are on, Ctrl+Super+Left/Right goes to
    the one beside it. In Task view also Page Up and Page Down, the mouse wheel, two fingers sideways or a finger; outside it
    three fingers sideways.
  - Resting the pointer on the taskbar's Task view button shows the same row.
- **Pinned apps:** Brave, ONLYOFFICE, Files, Terminal, App Centre and
  Settings. Right-click an app on the taskbar to pin or unpin it, or to open
  a new window.
- **Quick settings** (click the network, volume and battery icons): Wi-Fi,
  Bluetooth, volume, brightness and the power mode, plus Settings, Lock and
  the power menu. **Notifications** pop up at the bottom right (messages of apps that offer it have a Reply button, there and later in the list); the calendar
  (click the clock) keeps the ones you have not read.
- **Keys:** Super+L locks the screen, Super+E opens Files, Super+I Settings,
  Ctrl+Shift+Esc Task Manager, Print Screen takes a screenshot (Shift+Print
  Screen an area).
- **Accent colour:** taken from your wallpaper: selections, buttons, switches
  and the mark under the active app on the taskbar use it. The lock screen
  follows your wallpaper too; the login screen takes its accent from its own
  background (Settings → Users).
- **Animations:** windows grow in and fade, shrink away when they close and
  fly to the taskbar when minimised; menus and pop-ups fade. They are short
  on purpose (150 ms or less).
- **Videos** open in **Video**, **music** in **Music**, folders in **Files**,
  text in **Text Editor**, pictures in **Image Viewer**. Video finds a
  subtitle file with the video's name beside it (`.srt`, `.ass`, `.vtt`,
  `.sup`, `.idx` with its `.sub` ...), shows the subtitles of films made from
  Blu-rays, DVDs and television too,
  lets you choose subtitles and the audio track, and starts where you left
  off. Space plays or pauses, Left/Right skip 5 s (Ctrl: 60 s), Up/Down
  change the volume, F or a double-click is full screen. VLC is in App
  Centre if you want it.
- **Passwords saved by apps** (VS Code, Brave, Git credential helpers) go into
  the GNOME keyring, which your login password unlocks when you log in; no
  extra password prompt. If you change your password with `passwd`, the
  keyring follows. VS Code does not know KiteOS by name, so KiteOS tells it
  once per account, in `~/.vscode/argv.json` (`"password-store":
  "gnome-libsecret"`); change it there if you want another store. After a
  sign-in with a finger or a face the keyring is still locked, and the first
  app that needs it asks for your password.
- **Signing in from git:** add **Git Credential Manager** from App Centre →
  KiteOS extras. The first `git clone`, `pull` or `push` over https then opens
  a window, and your browser signs you in (GitHub, Bitbucket, GitLab, Azure
  Repos; other servers get a user name and password). The sign-in goes into
  the same keyring. To sign out, or change account: `printf
  "url=https://HOST\n\n" | git credential reject`; for GitHub also
  `git-credential-manager github list` and `git-credential-manager github
  logout NAME`. Addresses that start with
  `git@` use SSH keys and never ask it. KiteOS's settings for it come from
  `/etc/gitconfig`; to use another helper instead, put an empty `helper =`
  line before it under `[credential]` in `~/.gitconfig`. Over SSH, without a
  desktop session, there is no keyring to ask: use SSH keys there.
- **Password prompts** for system tasks (installing, Settings pages that
  change the system) come from a small window that asks for your password.

### Moving from KiteOS 1.x (XFCE)

KiteOS 1.x and 2.x are separate release lines. The only way from 1.x to
2.0 is a new installation from the 2.0 ISO: `kite-update` on a 1.x computer
stays on 1.x, and installing the 2.0 packages on a 1.x system by hand is not
supported. Copy your files somewhere safe before installing.

**Wallpaper:** KiteOS ships twenty, all 1920 × 1200 (sharp on 16:10 and 16:9
screens): Bloom (the default), Aurora,
Waves, Dunes, Lagoon, Nightfall, Horizon, Mist, Mirror, Cabin, Meadow and
Coast, and Ripple, Pebbles, Peaks, Glass, Orbit, Folds, Kites and Contour,
each of these eight in a light and a dark version. Open
**Settings → Appearance** and pick one, or a picture of your own (the
desktop itself has no right-click menu).

**Task Manager** (Ctrl + Shift + Esc, or Task Manager in the menu): one list
of everything running, each app with everything it started on one row, with
CPU, memory, disk and network shaded by load; click a column to sort the whole
list by it; **End task** quits one. Containers and virtual machines are one row,
**Machines** (also found by searching docker or podman): open it for a row per container
and virtual machine, which can be ended one by one. (Network per
app counts TCP traffic: QUIC, which Brave uses for YouTube and Google, cannot
be counted per app on Linux; Performance > Wi-Fi shows all of it.)
**Performance** has live graphs for CPU, memory (with a swap graph and zswap's
compressed memory), every drive (a USB stick or SD card gets its own graph
while it is plugged in), Wi-Fi and the battery; **Startup apps** switches login apps on and off.
**Run as administrator** asks for your password and can then end system
processes too.

**Login and lock screen:** both show the same frosted card. Open
**Settings → Users** to pick your picture (one of eight KiteOS ones or
your own photo) and the login screen background (Frosted, Aurora, Dusk or
your own picture). The lock screen shows your desktop wallpaper. From a
terminal: `kite-login-theme` shows the current background;
`sudo kite-login-theme aurora` (or `frosted`, `dusk`, or a picture file)
changes it.

## Keyboard (ChromeOS habits)

| Keys | Does |
|---|---|
| Tap Search | Open/close the menu |
| Top row | Back, Refresh, Full screen, Overview, brightness, volume (as printed) |
| Search + top-row key | F1 … F10 |
| Search + Backspace (or Alt + Backspace) | Delete |
| Search + ← / → / ↑ / ↓ | Home / End / Page Up / Page Down |
| Search + L | Lock |
| Ctrl + Alt + T | Terminal |
| Ctrl + Shift + Esc | Task Manager |
| Super (Search) + P, or the key with two screens | How a second screen is used |
| Super (Search) + K | Cast to a wireless display |
| Print key (models that have one) | Screenshot |

The map is generated at every boot from the firmware's description of your top
row (`/etc/keyd/kite-chromebook.conf`). Put your own keyd rules in another file
in `/etc/keyd/`.

## Sleep and hibernation

- Closing the lid suspends. After **60 minutes** asleep (or when the battery
  runs low) it hibernates, so a flat battery never loses your work.
- On battery: after 2 minutes of inactivity the screen dims to 30 %, after 30
  minutes the laptop hibernates (sleeps where hibernation is not set up).
  Plugged in it never goes to sleep by itself. A playing video or song, or an
  app that asks to stay awake, keeps it awake; Settings > Battery lists those
  apps under "Keeping the computer awake" while they do. Your own times go in
  `~/.config/kite/idle.conf` (`SLEEP_ON_BATTERY=`, `SLEEP_PLUGGED_IN=`,
  `DIM_ON_BATTERY=`, `LOCK_AFTER=`, in seconds; 0 means never).
- At 10 % a notification offers Battery saver; at 5 % a second one says what
  happens next. At critical battery (UPower's level) → hibernate.
- **Power button:** a short press asks: Sleep, Hibernate (when set up), Shut
  down, Restart or Sign out (Esc cancels). Settings > Battery changes that;
  "Lock and switch the screen off" is one of the choices. **When I press it
  twice** (within half a second) appears there once the button has passed on
  two presses that fast, and **When I hold it** (1.5 s) once it has reported
  a press of any length. Not every button can: some send down and up at once,
  and some let only one press through every second or two.
  When the screen is dark a press only switches it on again, locked or not
  (any key or the touchpad does too, and that key does nothing else, but for
  volume, brightness and play); on the lock screen a press switches
  the screen off. While
  the screen is dark, however it went dark, the touchscreen and pen are off:
  a touch does nothing. Holding it down for several seconds still forces it
  off.
- **Lid closed with a monitor attached:** the laptop stays on and its own
  screen switches off; opening the lid brings it back.
- Change the delay: `sudo KITE_HIBERNATE_DELAY=30min kite-hibernate-setup`
- Status/diagnosis: `sudo kite-hibernate-setup --check`
- Hibernating and resuming takes roughly 10–30 s on eMMC.
- **At the login page** the screen goes dark after a minute without use, and a
  laptop on battery sleeps after five.
- A laptop that is warm in the bag has been woken by something: Settings > Battery (and `kite-power sleep`)
  says what ended the last sleep, where the computer tells (the lid, a button, a timer, a USB device by its name,
  the network). After deep sleep (S3) many do not.

## Battery

Three power modes: **Battery saver**, **Balanced** and **Best performance**.
By default the mode follows the charger: Battery saver unplugged, Best
performance plugged in. The **Power mode** slider (Batt / Bal / Pow) in the
battery pop-up on the taskbar and in **Settings → Battery** chooses another
one, for example Best performance for heavy work away from the charger, or
Battery saver while plugged in; the choice lasts until you plug in or unplug
the charger, or restart (no password needed).

**Balanced** is only ever chosen with the slider; the charger never selects
it. The devices and the screen save power as in Battery saver (drivers and
devices, Wi-Fi, idle devices and the screen in the list below), while the
processor and the graphics chip run at full speed (energy setting
"balance_performance", turbo on, graphics not capped, services on every
core). Use it when Battery saver feels slow but the battery should still
last.

In Battery saver:

- **Processor:** stays at its base speed (no turbo) and its own power
  management is set to save energy (EPP "power"). **Low-end processors**
  (no performance/efficiency split and 4 threads or fewer, like the
  Chromebook's Celeron N4020) keep their boost instead: at its 1.1 GHz base
  speed the web is too slow, so it may still reach 2.8 GHz for a moment and
  only leans towards saving energy (EPP "balance_power"). All cores stay on:
  idle cores sleep by themselves, and switching one off would only make busy
  moments slower.
- **Laptops with performance and efficiency cores** (Intel 12th generation
  and later): system services run on the efficiency cores; your apps may use
  every core, and the energy setting makes the processor prefer the
  efficiency cores anyway.
- **Graphics:** the Intel graphics chip's top speed is lowered to 60 % of its
  range (older and newer Intel chips alike); video decoding has its own
  hardware and still plays smoothly. On **AMD** laptops the panel's backlight
  is lowered a little with the contrast raised to match (`AMDGPU_ABM_LEVEL_ON_BAT`
  in `/etc/tlp.d/60-kite.conf`: 3, less if the picture looks washed out).
- **Drivers and devices:** PCI Express links use their deepest power states,
  every device's driver may power it down when idle (Wi-Fi, storage
  controllers, audio, USB controllers), idle USB devices (webcam, card
  reader, sticks) are suspended, keyboard, touchpad, mouse, audio devices and
  the Bluetooth adapter excepted, so nothing you touch or hear drops out.
- **Wi-Fi** sleeps between the access point's beacons. **Bluetooth** is
  switched off when you unplug if nothing is connected (switch it on in the
  tray when you need it). After you sign in, wake the computer or switch
  Bluetooth on, KiteOS connects to the speaker or headphones you used last;
  if they do not answer it tries your other paired ones. Phones are left alone.
- **Idle devices TLP does not reach** (I2C and SPI devices and their
  controllers: touchpad and sensor buses) may sleep when idle too. If one
  misbehaves, name it in `IDLE_DEVICES_SKIP` in `/etc/kite/power.conf`
  (`kite-power` lists the names), or set `IDLE_DEVICES=0`.
- **The screen** (Intel): where the panel offers **self refresh** but the
  laptop's firmware leaves it off, KiteOS switches it on: while the picture
  is still, the panel shows it from its own memory and the graphics chip
  rests. If the screen flickers or the pointer lags, set
  `PANEL_SELF_REFRESH=0` in `/etc/kite/display.conf`.
- **Fast screens** (a built-in screen above 65 Hz, such as 90 or 120 Hz)
  run at 60 Hz in Battery saver, and go back to their own rate in every other
  mode: drawing fewer pictures a second is one of the larger savings on such
  a laptop. Monitors you plug in are left alone. To keep the fast rate, set
  `REFRESH_RATE_SAVER=0` in `/etc/kite/display.conf`.
- **The keyboard's backlight** goes off when Battery saver or Balanced comes
  on, and back to the level it had afterwards. Its own key still switches it
  on, and then it stays on. `KEYBOARD_BACKLIGHT=0` in `/etc/kite/power.conf`
  leaves it alone.
- **Brave's energy saver** throttles background tabs and frame rates.
  Window animations stay on.
- Changed files are written to storage every 60 s instead of 15 s.

Change the details in `/etc/tlp.d/60-kite.conf` (TLP's settings; `sudo
tlp-stat` shows what is in force; on low-end processors kite-power adds
`/etc/tlp.d/61-kite-boost.conf`, and while Balanced is chosen
`/etc/tlp.d/62-kite-balanced.conf`). `kite-power` shows KiteOS's part; `sudo
kite-power` also shows the screen's power features (self refresh,
frame-buffer compression, the display's idle states).

**Heat and speed limits on Intel laptops.** Most Intel laptops since 2019
carry their maker's own table of power and temperature limits. On those,
Intel's thermal daemon (`thermald`) applies it, so the laptop behaves as its
maker meant, on battery too. On every other computer (AMD, the Chromebook)
it does not start at all.

**Battery health: a charge limit.** A battery kept at 100 % all day wears
out faster. Where the laptop's own controller can stop charging early,
**Settings → Battery** has a switch, *Stop charging at about 80 %*
(`sudo kite-power charge-limit on` / `off`; `kite-power` says whether this
laptop offers it). It works on ThinkPad, ASUS, Dell, Huawei, LG, MSI,
Toshiba, System76 and Fujitsu laptops and on Chromebooks whose controller
allows it (80 %, or `CHARGE_LIMIT_PERCENT` in `/etc/kite/power.conf`), and
on other Lenovo laptops and Samsung laptops at the level their maker fixed.
KiteOS sets it again at every start, as some laptops forget. Switch it off
the evening before a day away from the charger.

**What sleep costs.** Each time the laptop sleeps and wakes, KiteOS notes how
long it slept and how much of the battery that used. `kite-power sleep` and
Settings → Battery show the result, for example "about 0.8 % of the battery
an hour (0.37 W, from the last 6 sleeps on battery)", and `kite-power` shows
the kind of sleep the firmware gives (`s2idle` or `deep`). Only sleeps on
battery of ten minutes or more count. With the lid closed the laptop
hibernates after 60 minutes anyway, so a sleep never costs more than an
hour of that.
`ANIMATIONS_ON_BATTERY=0` in `~/.config/kite/display.conf` turns window
animations off while saving power (shadows stay).

## Drivers and devices

Linux's drivers are all in the kernel; what differs between computers is the
**firmware** their chips load. The KiteOS USB stick carries it for Intel and
AMD processors and graphics, NVIDIA graphics (the open driver) and the common
Wi-Fi, Bluetooth and sound chips. Installing keeps the big sets only where
the computer uses them (the small ones always stay, so a common USB adapter
just works).

- **Settings → Drivers** (or `kite-drivers`) lists what this computer asks
  for and whether anything is missing.
- **Changed a part or added an adapter?** Plug the KiteOS USB stick in again
  (or go online) and press **Install what is missing** (`sudo kite-drivers
  install`). `sudo kite-drivers install --all` puts every set on, for a disk
  that moves between computers.
- **Printers and scanners** that speak the driverless standards (nearly all
  from the last ten years, by USB or network) appear in **Settings → Print
  Settings** and in **Document Scanner**. Nothing for them runs until you
  print or scan.
- **Printing:** **Ctrl+P**, or **Print…** in the menu, in Preview (pictures
  and PDFs), Text Editor, Notes, Paint and Brave. Pages keep their real size
  and are made smaller only where they do not fit the paper; the last tab of
  the dialog has the other sizes. **Preview** shows the pages first, and
  **Print to File** makes a PDF of them. To print a PDF, open it in Preview.
  A document that takes long to print says so in a notification with
  **Cancel**, and you can work on meanwhile.
- **Printers on your network** are listed in **Settings → Printers** without
  being added; they are looked for while that page is open.
- **Older printers** (HP, Epson, Canon, Samsung, Brother, Kyocera and others):
  the drivers Debian has are included. Add the printer in **Print Settings**
  and choose its model there.
- **Folders on other computers:** in Files, **Add a network folder** in the
  sidebar takes the address as Windows writes it, `\\computer\folder`, or
  `sftp://computer/folder` for a server with SSH. Newer Windows computers are
  not listed by themselves, so type the computer's name or its IP address.
- **Android phones and cameras on a USB cable** show in Files under Devices.
  Unlock the phone and choose "File transfer" there.
- **Thunderbolt / USB4 docks** work when plugged in, on computers whose
  firmware protects memory from such devices; on older ones use
  `boltctl enroll`.
- **Fingerprint reader and face sign-in:** see "Signing in with a finger or
  your face" below.
- **Mobile broadband** (a card in the laptop, or a USB modem): it is started when a modem is there. Set the
  connection up with **Advanced Network Configuration** in Start (your provider is on its list). Modems that are only a
  serial port need `sudo systemctl enable --now ModemManager`; some built-in ones are locked by their maker
  until ModemManager is allowed to unlock them (its documentation: "FCC unlock").
- **Connections that cost money** (a phone's hotspot, mobile data): with the KiteOS Firewall installed, **Firewall →
  Metered networks** keeps the apps you choose off them; they go on with the next network. Settings → Network →
  IP settings says whether a connection is metered.
- **Speakers with a protecting amplifier** (many newer laptops): when its firmware is missing, Settings → Drivers says so and
  KiteOS plays them without its extra loudness.
- **Firmware updates from the maker** (BIOS, SSD, dock): **Settings →
  Firmware Updates** lists the devices, checks when you press the button and
  installs what the maker offers. KiteOS does not check in the background.
- **Intel Wi-Fi and 5 GHz networks it cannot see:** Intel cards choose their
  channels from their firmware's table for the country they work out from
  nearby access points, and some countries' tables leave most 5 GHz channels
  off (in Indonesia only 149–161). **App Centre → KiteOS extras → Wi-Fi
  channels** (or `sudo kite-update --add kite-wifi-channels`) builds a copy
  of Intel's driver that follows a country you choose instead (US to start
  with); it is built again by itself after every kernel update.
  **Settings → Network → Wi-Fi channels** shows what the card uses now (the
  country, the 5 GHz channels it may use, whether the driver is built for
  this kernel) and **Change…** picks another country or gives the choice
  back to the card.
  The same from a terminal: `kite-wifi-channels`,
  `sudo kite-wifi-channels set XX`, `sudo kite-wifi-channels set off`. Using another country's channels may not be
  allowed where you are. With Secure Boot on, enrol DKMS's key first
  (`kite-wifi-channels` says how); until then the card keeps Intel's rules.

## Two graphics chips, and NVIDIA's own driver

Many laptops have a graphics chip inside the processor and a second,
stronger one (NVIDIA, AMD or an Intel Arc card). The strong one can use more
power idle than the rest of the laptop together, so KiteOS keeps the desktop
and ordinary apps on the chip in the processor and lets the other one sleep.
**Settings → Graphics** shows both chips, which one is awake, and a list of
the apps that should start on the strong one (*Add an app...*; a game, a 3D
program). On a computer with one chip the window says so and there is
nothing to set.

- In **Battery saver** the listed apps stay on the chip in the processor, and
  a notice says so; in Balanced, plugged in and Best performance they use the
  strong chip.
- `kite-gpu run COMMAND` starts one command on the strong chip from a
  terminal; `kite-gpu` alone shows the chips and whether the strong one is
  asleep.
- The strong chip may sleep while nothing uses it in every power mode,
  plugged in too (`kite-power` shows the line "Second GPU").

**NVIDIA's own driver.** KiteOS drives NVIDIA chips with the open driver. On
the **NVIDIA's driver** page of the same window you can install NVIDIA's own,
which is faster in games and 3D programs and is not free software. It comes
from Debian's packages, needs the internet, about 200 MB of download and
0.7 GB of disk, and several minutes; *Remove* takes all of it off again.
Chips older than the GeForce GTX 745 and chips newer than the RTX 40 series
stay on the open driver (Debian 13 has no driver for them).

- **With Secure Boot on** the driver must be signed with a key your
  computer's firmware accepts. The window asks you to choose a password; at
  the next start a blue screen (MOK management) waits ten seconds for a key:
  choose *Enroll MOK*, *Continue*, *Yes*, and type that password. Until that
  is done, neither NVIDIA's driver nor the open one drives the chip.
- Every kernel update builds the driver again (about a minute).

## Wrong passwords

Four wrong passwords in a row cost nothing. After the fifth the next try waits
30 seconds, and longer after each further one, 15 minutes at most; the screen
says how long, also after a restart. The right password ends it, and a day
later it is forgotten. The lock screen, the login screen, `sudo` and remote
sign-in count for themselves, so nobody who types nonsense at one of them
shuts you out of another. A finger or your face still works meanwhile.

## Signing in with a finger or your face

Both are extra ways in: **your password always works everywhere**. Nothing is
switched on until you add a finger or your face and tick where to use it:

| Tick | What it does | Worth knowing |
|---|---|---|
| **Lock screen** | Unlocks the screen when you come back | The safest place: you are already signed in |
| **Login screen** | Signs you in after a start | Your password is asked for once afterwards, to open your saved Wi-Fi and browser passwords (a finger or face cannot) |
| **Administrator tasks** | `sudo` in a terminal and the password prompts | A card on the desktop shows what is asking; whoever your finger or face lets in can change the whole computer |

Changing a tick asks for an administrator's password.

**The sign-in card.** When an administrator task tries your face or your
finger, a small card comes down at the top of the screen: a ring turns round
a face or a fingerprint while KiteOS looks, then it closes into a green tick
("It's you") or turns red and shakes ("Not recognised: type your
password"), and the card goes away. It takes no clicks and no keys, so the
password prompt under it always works. `/usr/lib/kite/desktop/kite-auth-overlay
demo` plays it. The lock screen and the login screen have no card: there
the screen itself says what it is waiting for.

**Fingerprint** (**Settings → Sign-in options**): on every KiteOS install; the
window names the reader, adds and removes your fingers, and has the three
ticks. On a computer without a reader it says so.

**Face** (**Settings → Sign-in options**) needs a laptop with an **infrared
camera** (the kind Windows Hello uses). Debian has no package for it, so the
KiteOS stick carries its own build of Howdy, made when the ISO was made.
**The installer keeps it where it finds such a camera and takes it off every
other computer**, with the libraries only it needed: nothing is downloaded or
compiled, and it works offline. Then **Add my face** and tick the places (the
first-start setup's Sign-in page offers the same). If
it was taken off (a camera added later), **Install** in the window fetches
Howdy from its maker instead: that needs the internet, several minutes and
about 1 GB of disk.

- Its own makers say a face is **not as secure as a password**: someone who
  looks like you, or a well-made photo, could be enough. It is a convenience;
  think twice before ticking Administrator tasks.
- **If it gives up too soon** (the infrared light goes out before it knows
  you), raise *Keep looking for* in the window; in a dim room raise *Skip
  frames darker than*. *Strictness* says how alike a face must be.
- Some cameras keep their infrared light off until they are told to use it.
  For the ones KiteOS knows (so far the Lenovo Yoga Slim 7 14IMH9's) it does
  that by itself, just before looking for your face.
- If adding your face says the camera saw only darkness, the infrared light
  did not come on at all. A camera KiteOS does not know may need a separate
  tool (linux-enable-ir-emitter); KiteOS does not run it for you because its
  makers warn that its search can upset a camera's firmware.
- **Remove face sign-in** in the same window takes it off again, out of every
  place first.

## Screen scale

The desktop is laid out for a plain screen such as the Chromebook's. On a
sharper screen a new account gets bigger text, taskbar and pointer by
itself, worked out from the screen's real size and resolution (for example
1.25 on a 14-inch 1920 × 1200 laptop); the login screen follows too. On a
plain screen nothing is changed. `kite-scale` shows the screen and the scale
in use; `kite-scale 1.5` (1, 1.25, 1.5, 1.75 or 2) sets your own, and
`kite-scale auto` goes back to the one that suits the screen. Log out and in
for every app to follow.

## A second screen

Plug a monitor in and the desktop goes on to it. **Super+P** (or the key with
two screens on it) chooses how it is used, as on Windows:

- **PC screen only**: the computer's own screen; the other one is off.
- **Duplicate**: the same picture on both.
- **Extend**: the desktop goes on to the second screen, on the side that screen
  was on last. Windows can be dragged across.
- **Second screen only**: the other screen; the computer's own is off.

Press Super+P again, or the arrows, to go to the next one, Enter to take it,
Esc to leave it as it is. **Second screen only** then asks whether to keep it;
without an answer in 15 seconds (the monitor may be switched off) everything
goes back. When you unplug the only screen that was on, the
computer's own comes back by itself; plug the same screen in again and your
choice is back too. With the lid closed only the other screen is used; what
you chose counts again when you open it.

**Your windows stay in reach:** when a screen goes (unplugged, switched off, the
lid closed), its windows move to the screen that is left, on the same desktops.
When it is back, the ones you have not touched return to where they were.

**Where the second screen is:** Settings → Display (or **Display settings** on
the Super+P card) shows a small picture of the two. Choose the place where the
second one stands: left, right, above or below the first, with a click, a tap,
or Tab and Space. The pointer and your windows then go across at that edge.
KiteOS remembers the place of every monitor and puts it there again when you
plug it in, on another connector too; one it has not seen gets the side you
chose last. Beside each other the screens line up at the top, one above the
other in the middle, whatever their sizes and scales.

**Settings → Display** also has the main screen (with the taskbar), and each
screen's resolution, scale and rotation. A taskbar that hides itself, with the
other screen below it: rest the pointer on the bottom edge for a moment.

## A wireless display (Cast)

KiteOS can show its screen on a TV, a wireless display adapter or a Windows
PC's **Wireless Display** app, over Miracast, as Windows does. Press
**Super+K**, or open Quick settings and choose **Cast** (shown only when the
computer's Wi-Fi can do Wi-Fi Direct; most Intel and many other Wi-Fi cards
can). Turn on the display's screen mirroring first: TVs call it Screen
mirroring, Screen share or Miracast.

- **Pick the display** from the list. KiteOS connects to it straight over Wi-Fi
  Direct, beside your normal Wi-Fi connection: you stay on the internet.
- **Projection mode**, under the list:
  - **Duplicate**: the same picture on both screens (the first choice).
  - **Extend**: the display becomes a second screen to the right of yours;
    move windows onto it as onto a screen with a cable.
  - **Second screen only**: your own screen goes dark and only the display
    shows a picture.
  KiteOS remembers the mode you last used with each display.
- **Sound** goes to the display while you cast, and back afterwards.
- While casting, a cast sign sits in the tray; click it (or press Super+K)
  to change the mode or **Disconnect**. Settings > Display shows the cast
  screen under the display's name, and **Connect to a wireless display**.
- Whatever ends the cast (Disconnect, the display turned off, Wi-Fi off, a
  fault), your screens and sound come back as they were.
- The screen stays on while you cast, but Sleep and the lid still work.

Costs: nothing runs until you open Cast. While casting, the picture is
encoded by the graphics chip where it can (a few per cent of one core on an
Intel laptop, more with a lot of movement on screen), at 1080p, 30 pictures
a second; in Battery saver 720p. Computers without hardware video encoding
use 720p and noticeably more processor time.

With the KiteOS Firewall on, it lets the display in on Wi-Fi Direct groups
only (`p2p-*`), never on your normal network.

## Apps on an external disk

Open **App Centre** (a pinned app, or from the menu). The sidebar has four pages
and, at the bottom, how full the internal and external disks are.

1. **Storage → Set up external disk:** choose your USB/SD partition. A Linux file
   system (ext4) is required because apps need permissions and symlinks. If the
   disk is FAT/exFAT/NTFS it will offer to format it, which **erases it**. The disk
   is then mounted at `/mnt/kite-external` and remounted automatically whenever it
   is plugged in.
2. **Discover:** search, press **Install**, then tick where the app's **program
   files** and its **settings & data** should live. The app is installed on the
   internal disk first, copied to the external disk, verified, and the
   originals are replaced by symlinks.
3. **Installed:** every app shows **Internal** or **External**. **Move to
   external** moves an existing app (for example Brave or ONLYOFFICE) the same
   way, **Bring back** returns it, and **Remove** uninstalls it (your settings
   are kept).
4. **Storage → Move a folder to the external disk** keeps a folder (Downloads,
   Videos, …) there; moved folders are listed with **Bring back**.
5. **A downloaded `.deb` file:** double-click it in Files (or open it from
   Brave's downloads). App Centre says what it is, whether it is a new app,
   an upgrade, a reinstall or an older version, what else it brings along,
   and that it does not come from KiteOS's or Debian's app sources; **Install**
   asks for your password. A package made for another kind of computer (such
   as arm64) is refused before anything changes.

Long tasks run at the bottom of the window with a **Details** log; you can
keep browsing meanwhile.

How it behaves:
- Updates keep working: dpkg follows the symlinks and writes to the external disk.
- If the disk is **unplugged**, opening the app shows "connect your external
  disk", and `apt` refuses to upgrade or remove that app until it is back.
  Nothing is half-changed.
- Unplug only when the app is closed.

Command line (same features): `kite-storage --help`, e.g.
```bash
sudo kite-storage setup /dev/sda1 --format
sudo kite-storage install --app-ext --data-ext --user "$USER" gimp
sudo kite-storage move-app brave-browser
sudo kite-storage move-data brave-browser --user "$USER"
sudo kite-storage remove gimp
kite-storage status
```

A move that was cut off (a power cut, a pulled cable) is finished or undone when
the computer starts next, or by hand with `sudo kite-storage heal`; for some of
it the disk has to be connected. Where it cannot be sure that a copy is not
needed any more, it stays beside the folder as `NAME.kept-DATE`. A folder that
a program is using is not moved: close the program first.

**Backup** (Settings) copies folders that you moved to the external disk too.
While that disk is not connected, the backup keeps the copy from before and
says from which day; it also says when only a part of a folder was copied, and
names links to other drives, which it does not follow.

## Another language

**Settings → Region and language** has every language Debian knows, by its own
name. Choosing one that is not on the computer yet asks for an administrator's
password and makes it ready (a few seconds); the letters it needs and the
translations of some apps come from the internet, and are offered again when
there was none. **Sign out**, and Brave, OnlyOffice and the others use it. KiteOS's
own windows are in English in every language. The formats of dates, numbers and
money, the clock and the first day of the week are chosen apart from it. **Use mine**
gives the login screen and new accounts the same.

## Hotels, airports, trains: networks with a sign-in page

KiteOS says "“Hotel” wants you to sign in". **Sign in** opens the network's page; for
a network you have just joined it opens by itself. It is a window of its own, which
knows nothing of your browser: no proxy, no cookies, and forgotten when you close it.
If it does not show up, switch a VPN off and press **Sign in** beside the network in
Quick settings or Settings → Network.

To notice such networks, the computer fetches a small page from Debian
(network-test.debian.org) at each connection and once an hour. **Settings → Network →
Check for internet and sign-in pages** switches that off.

## Behind a proxy

**Settings → Network → Proxy**, only where the network's owner asks for one.
With **Manual**, apps, Terminal, updates and App Centre use it; for the last
two an administrator's password is asked for, as they run as the system
(`/etc/kite/proxy` and `/etc/apt/apt.conf.d/62kite-proxy`). A **setup script**
works for apps only. A Terminal that was open before has to be opened again.

## Drives in Files: format, check and partitions

Every drive shows in Files' side bar under **Devices** and in **Computer**,
also ones Files cannot open, with the reason beside the name (*Blank*,
*Can't read this drive*, *Locked*, *Swap space*, *Can't open it here (ISO
9660)* for an installer image written to a stick). A drive with several
partitions is a row with its partitions under it (click the row to fold
them away); in Computer it has its own heading.

Right-click a drive (or one of its partitions) for:

- **Format drive…**: the whole drive becomes one partition. Pick a name and
  a type: **exFAT** (the default; works with Windows, Mac, cameras and
  phones), **FAT32** (older devices; files up to 4 GB) or **ext4** (Linux
  only; keeps permissions). exFAT and FAT32 drives up to 2 TB get an MBR
  partition table, the layout cameras and older devices read; ext4 and
  bigger drives get GPT. *Erase everything first* writes zeros over the
  whole drive (slow). A removable drive is opened again afterwards.
- **Partitions…**: the drive's layout as a bar and a list. Make a new
  partition in free space, format or delete one, or resize one. Resizing is
  offered only where the system's tools can do it (ext4 grows and shrinks;
  exFAT and FAT32 cannot be resized here, and the window says so).
- **Format partition…**: format just that partition; the rest of the drive
  is left as it is.
- **Check and repair**: checks the file system (it is closed for that and
  opened again after) and offers a repair if it finds problems.
- **Eject** and **Properties** (model, size, how full, file system,
  partition table, connection).

What Files allows:

| Drive | Format, partitions, check |
| --- | --- |
| A drive you plugged in (USB stick, SD card, external disk) | Yes, after a plain "Are you sure?" |
| An internal disk with nothing on it in use | Yes: type the disk's name to confirm anything that deletes, then give the administrator password |
| The disk KiteOS runs from (/, /boot, /boot/efi, /home or swap on it) | Never; only Properties |
| Anything in a RAID or LVM set, a disc drive, an empty card reader | Never |

## Machines: containers and virtual machines

**Machines** is an extra (App Centre > KiteOS extras). It does what Docker Desktop and VMware do. Nothing of it runs
while nothing is used.

- **Overview** shows what runs, what it takes now, what needs a look (a container that stopped with an error, or that
  crashes and starts again and again), what takes the disk, and what happened lately. **Run something ready-made**
  opens the Run dialog already filled in: nginx, PostgreSQL, Redis, MariaDB, Adminer, Python.
- **Search** in the side bar, or **Ctrl+K**, finds any container, image, volume, network, machine or setting.
- **Containers** is a table; click a column's title to sort, and the button with two columns to choose what it shows. Tick
  several to start, stop, restart, pause or delete them together (Ctrl+A ticks all, Space the one you are on, Delete
  deletes, the menu key opens its menu). A compose project is one line that opens to its containers; its page has the
  logs of all of them as one. The menu of a container has more: **Copy docker run**, **Limits and restarts**, **Save as an
  image**, **Export its files**.
- A container's page has **Logs** (search, timestamps, save the whole log; web addresses open), **Inspect** (in words, or
  as JSON), **Mounts**, **Terminal**, **Files** and **Stats**. In **Files** you go through its folders, change a text file,
  save files here, drop files into it, and see what the container added, changed and deleted.
- **Images**: pull, build, push, tag, save to a file and bring in from one, what each layer is, which containers use it.
- **Volumes**: look at the files in one, clone it, empty it, export it to a .tar.gz and import one again. Containers that
  use it are stopped meanwhile and started again.
- **Networks**: put containers that work together on one of yours; they then reach each other by their names.
- **Builds**: choose a folder with a Dockerfile. Every build made here is kept with its log (the last 50).
- **The engine's state is at the foot of the side bar**; a click there pauses, resumes or stops every container, restarts
  the engine or frees up space.
- **Settings** has what a new container may take at most, signing in to registries (in a terminal: Machines never sees
  the password), a mirror for Docker Hub, starting containers at sign-in, and what Battery saver does.

`docker`, `docker compose` and VS Code use the same engine.

## Updating

App Centre → Updates → **Update all**, or `sudo kite-storage update`
(it uses the external disk for download space when available).

Afterwards it removes what the update itself left without a use (their
settings under `/etc` stay) and old kernels; the kernel that is running and
the newest one always stay. A package that nothing needed already before the
update is left alone and named in **Details**: `sudo apt autoremove` lists
all of those and asks before removing them. Removing an app works the same
way: only what came with that app goes with it.

## Updating KiteOS

```bash
kite-update --check     # what's new in the newest KiteOS release of your line
kite-update             # install it (asks for your password)
sudo apt update && sudo apt upgrade     # Debian, Brave, ONLYOFFICE and VS Code updates
```

App Centre → Updates shows the same check, with **Update KiteOS**.
`kite-update` installs the newer KiteOS packages (`kite-system`, `kite-desktop`, …)
attached to the newest KiteOS release of this computer's line on GitHub
(a 2.x computer follows the newest release, 2.x or a later major, never
1.x and never a pre-release; a 1.x computer stays on 1.x; moving from 1.x to
2.x is only a new installation from the 2.0 ISO), after checking them against the
release's checksum list, together with any new Debian packages they need. Your
own changes to files under `/etc` are kept. Log out and in again afterwards.
It looks first whether there is room on the disk, and only one runs at a time.
If the power goes during an update, the next start finishes it before the
sign-in, also without the internet. Switch nothing off meanwhile. An update that
cannot be finished at two starts is left to **Repair updates** (Settings >
Troubleshoot); **Go back to the previous version**, beside it, works then too.

## Light-weight defaults you may want to change

- `/etc/default/grub.d/kite-idle.cfg`: two words on the kernel's boot line that let it wake fewer processors while little
  goes on. The file says how to start once without them and how to leave them out for good.
- `sudo kite-small-start on`: start from an image with only this computer's drivers (about a third of the size), made beside
  the usual one after the next start on mains power. After a start that failed, and in another computer, the usual one
  is taken by itself. Off at first; `sudo kite-small-start off` takes it away again. Not with an encrypted disk.
- On 4 GB of memory or less Brave lets tabs you do not look at go sooner (Memory Saver at its most eager).
- `/etc/apt/apt.conf.d/60kite-no-recommends`: Recommends are not installed.
- `/etc/brave/policies/managed/kite.json`: Brave Rewards, Wallet, VPN and Tor are off.
- `/etc/kite/brave-flags.conf`: Brave's command-line flags (hardware video decoding is on).
  Put your own in `~/.config/brave-flags.conf`; `--enable-features` lists from both files are merged.
- `/etc/kite/zswap.conf`: compressed swap cache (zstd, up to 25% of RAM).
- `/etc/kite/display.conf`: the built-in screen in the power modes (panel self refresh, a fast
  screen at 60 Hz in Battery saver). The vivid colours of KiteOS 1.x (`kite-vivid`) needed X11 and
  are not in the Wayland desktop.
- `/usr/lib/systemd/system/earlyoom.service.d/kite.conf`: out-of-memory guard.
- The kernel keeps whatever was used in the last second in memory
  (`/usr/lib/tmpfiles.d/kite-memory.conf`), so switching between windows stays
  quick while Brave fills the rest. (KiteOS 1.x also shielded the X server,
  the window manager and picom from swapping; the Wayland desktop does not do
  that yet.)
