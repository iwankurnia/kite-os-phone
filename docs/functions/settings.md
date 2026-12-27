# Functions: Settings, Task Manager, Firewall, Drivers, Encryption, Updates

Audit of 26 December 2026, by somebody who did not write it. Every page, row, switch, sheet and button that is offered, and where its effect was seen.
`does` is `tests/mobile/does.py` (a tap, then what the service, the file or root was asked for; the name of the case behind the colon), `system` is `tests/mobile/test_system.py`,
**used** is the real service in the test machine, by touch, looked at where its effect is (27 December 2026, `tests/vm/services`, [IMAGE.md](../IMAGE.md), "The services"; in brackets the group),
`read` is the code from the control to its reader on the phone. "Only the phone" says what to look at there.
Short paths: `set/` = `kite-mobile/.../phonesettings/pages/`, `desk/` = `kite-shell/.../kitesettings/`, `ks/` = `kite-shell/.../kiteshell/`, `ps/` = `kite-mobile/.../phoneshell/`.

## The list, its search, Start's search
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| List | 27 rows and the person's card open their page | pictures `set-page-*`, all of them | the page | ok |
| List | values at the end (network, SIM, Bluetooth, VPN, hotspot, battery and mode, time zone, version) | picture `set-list`; read values.py | NetworkManager, ModemManager, BlueZ, `/sys`, `/run/kite/power` | ok |
| Search | finds pages and their rows, jumps to the row and marks it | picture `set-search`; read app.py, host.py `jump` | the page | mended: "night light", "magnifier" and a card's "format" led to pages that do not have them |
| Start's search | the same pages | system: search finds no page for what is not there | `ps/words.py` reads `index.py` | mended with it |
| `kite-settings PAGE[/PART]`, `open-page` | opens a page from outside; the laptop's names lead to the nearest | read index.py `route`; picture `set-battery-sleep` | the page | ok |
| Developer | is listed only with `kite-device-phone-dev` | read developer.py | | ok |

## Connections
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Network | Aeroplane mode | read desk/hotspot.py `set_flight_mode`, ks/flight.py | the shell's action `flight-mode`: rfkill, NetworkManager, BlueZ | mended: it had another name here ("Flight mode") than in Quick settings and Phone. Only the phone: the modem goes quiet and comes back |
| Network | Wi-Fi on, off | does: Wi-Fi goes off | `WirelessEnabled` | ok |
| Network | a network: join, with password, for work (802.1x), cancel | **used** (wifi): right and wrong password, WPA3, open, for work (802.1x, PEAP with its certificate) | `AddAndActivateConnection` | ok; mended: a refused password was asked for again without a word; one that never worked was kept |
| Network | the network one is on: Let somebody join, a QR code with its password | picture `set-network-code`; `tests/media/test_qr.py` reads such a code back | `GetSecrets` | new, 27 December |
| Network | saved network's menu: Forget | **used** (wifi) | `Delete` | ok |
| Network | Show all networks | picture `set-network-all` | the list | ok |
| Network | Join a hidden network | **used** (wifi) | `AddAndActivateConnection` | ok |
| Network | a cable in an adapter: its state | read | NetworkManager | only the phone: an adapter |
| Network | Proxy: off, by hand, by script | **used** (wifi): a page of the browser comes by a proxy that writes down who asks | GSettings `org.gnome.system.proxy`, then the browser's network process | **mended**: nobody read it. GLib and libproxy obey it only under a desktop called GNOME |
| The network in use | Save data here | **used** (wifi) | the connection's `metered` | ok |
| The network in use | Address and DNS | **used** (wifi): DNS servers of one's own, at once | the connection, `Reapply` | ok |
| The network in use | each line copies itself; Disconnect | read; Disconnect **used** (wifi): it does not come back by itself | the clipboard; `Disconnect` | ok |
| The network in use | Forget this network, with a question | **used** (wifi): gone with its password | `Delete` | ok |
| SIM and mobile network | state; Enter the PIN, the PUK | **used** (mobile): the real ModemManager and our daemon, a modem in software that refuses | `SendPin`; `SendPuk` read | **mended**: our daemon refused every PIN once ModemManager had chosen its character set |
| SIM and mobile network | Mobile data | **used** (mobile): on, off, an access point nobody knows, through a sleep | the connection's `autoconnect` | mended: what the network refuses is said under the switch; only the phone: its own modem |
| SIM and mobile network | Data while roaming, Save mobile data | **used** (mobile): abroad data stops, and goes on when it is allowed | `gsm.home-only`, `metered` | ok |
| SIM and mobile network | Network type (each of the modem's) | does: the network type | `SetCurrentModes` | ok; only the phone |
| SIM and mobile network | Mobile provider: Automatic, Search, a network found | **used** (mobile): search, one that does not let the card in, automatic | `Register`, `Scan` | new in the daemon (`AT+COPS`); only the phone: whether its modem says it like that |
| SIM and mobile network | Access point: automatic, the provider's, one's own | **used** (mobile): one's own | `gsm.apn`, connects again | ok |
| SIM and mobile network | Ask for its PIN; Change its PIN | **used** (mobile): on, off, another PIN, a wrong one | `EnablePin`, `ChangePin` | **mended**: its question never came onto the screen; new in the daemon (`AT+CLCK`, `+CPWD`); only the phone: whether its modem says it like that |
| Mobile hotspot | on, off, with a question when Wi-Fi is left | **used** (hotspot, mobile): a guest joins and is on the internet, by Wi-Fi and by the SIM card | NetworkManager's connection | ok in software radios; only the phone: whether its Wi-Fi can be an access point nobody knows yet |
| Mobile hotspot | Name and band; password: show, copy; connected devices | does: the hotspot takes another name (twice) | `Update`; the clipboard; `iw event` | ok |
| Bluetooth | on, off; found while the page is open; the phone's name | does: the phone is found while Bluetooth is open, not after | `Discoverable`, `Alias` | ok |
| Bluetooth | a device: pair, connect, disconnect, remove; Search again | **used** (bluetooth): a phone and headphones of another maker's software; declined, out of reach, back again | BlueZ | mended: BlueZ's own words on the page; only the phone: its chip |
| Bluetooth | Send files, Receive files | **used** (bluetooth): sent whole, declined; received | `org.bluez.obex` | **mended**: nothing could be received at all (obexd registered none of its services); the first one sent failed while obexd started; what was chosen, and why it failed, could not be seen |
| VPN | on, off | **used** (vpn): WireGuard and OpenVPN with servers behind them; the server falls and comes back | `ActivateConnection` | **mended**: its switch was not on the screen (the kit left out a switch beside a menu); the status bar did not show one |
| VPN | menu: Remove, with a question; Import a file; WireGuard by hand | **used** (vpn): both kinds, a file that is none, a wrong key, typed in by hand, removed | `nmcli connection import` | **mended**: an .ovpn file could not be chosen |
| Printers | the printers on the Wi-Fi, "by themselves" | **used** (shares): found on a private network, chosen, printed on from Share | `lpstat -e` | **mended**: only printers with a queue were asked for, and nothing makes one; and nobody could start avahi: the list stayed empty for ever |
| Printers | why none is found on a public network, to Firewall | picture `set-printers-public` | the firewall's `state.json` | new: a network is public until somebody says otherwise, and then no printer's answer comes in |
| Printers | tap: printed to first; Look again | **used** (shares); does: a printer is printed to first | `lpoptions -d`, and written by KiteOS while CUPS has no queue | **mended**: the choice never held on a phone |

## Screen and sound
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Display | Brightness | read ks/media.py | the backlight, by `brightnessctl` | only the phone |
| Display; Sensors | Adjust it by itself | read ks/autobright.py (a service of the phone's shell) | `shell.ini auto_brightness` | only the phone: light and dark rooms |
| Display | Text size, seen before it is chosen | does: the text size; system: what the compositor was told | GSettings; `look.ini`; `qt-colours.conf` | **mended**: Task view's names and Qt apps never heard of it (on a laptop the taskbar tells them) |
| Display | Screen off after | does: the screen goes off sooner | `idle.conf`, read by kite-powerd | ok |
| Display | Night light, schedule, hours, warmth | system: only with a gamma table; read the display's driver also `does`: the switch, "All the time", the tile | `nightlight.conf`; the bytes to the panel: `tests/drivers` | **mended** twice: on, and nothing changed; then the display's driver learnt it. Not offered where the kernel says that it cannot |
| Sound | Ring, Vibrate, Silent | does: the phone vibrates instead of ringing | `org.kiteos.Calls1 Set` | ok |
| Sound | Ringtone (4), heard once | does: a ringtone is heard, and no longer than the page | `Set`, `Try` | ok |
| Sound | Ring volume, Vibrate while ringing, Start softly, Turn over to silence, Sound for texts | read kitecalls/service.py: each is looked up when it rings | `calls.json` | ok; only the phone: vibration, turning over |
| Sound | output and input: device, volume, balance; sound modes, noise reduction, headphones' model and boost | read desk/sound.py | `pactl`, `kite-speaker`, `kite-mic`, `kite-headphones` | only the phone; each shows only where its program says that there is something to do |
| Sound | each app's volume, mute | read | `pactl set-sink-input-volume` | ok |
| Sound | Test the microphone | read | `parec`, ends with the page | ok |
| Notifications | Do not disturb | read; the action is in ks/notify.py, which the phone's shell runs | `notifications.json` | ok (it is there only while the shell runs, so in no picture) |
| Notifications | On the lock screen: without words, with, not at all | does: what the lock screen says | `lock_notifications`, read by ps/lockfeed.py | ok |
| Notifications | a switch for each app that has sent one | does: an app's notifications | `notifications.conf`, read by the shell | ok |

## Look
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Appearance | Light, Dark, Mixed | does: dark mode | `shell.ini theme_mode`, kite-accent | ok |
| Appearance | a wallpaper (12), one from your photos | does: a wallpaper | `desktop.json`, read by ps/look.py | ok |
| Appearance | accent: from the wallpaper, 11 colours, your own | does: an accent of one's own | `desktop.json`, kite-accent | ok |
| Appearance | Icons | read; the shell and the apps ask GTK's theme | GSettings `icon-theme` | ok |
| Appearance | Font | read | GSettings `font-name` | mended: Home, Start and the shades have letters of their own; it says "in apps" now |
| Appearance; Accessibility; Gestures | Reduce motion | does: less movement | `reduce_motion` in `wayfire.ini` of the plug-in, `enable-animations` | ok |
| Appearance | Reset the look, with a question | does: the look goes back | `kite-shell-config reset-desktop` | mended: it promised Start's pins (there are none), left the font and "high contrast" told to apps, and brought the battery's percentage back without a word |
| Accessibility | Text size | leads to Display | | ok |
| Accessibility | High contrast | does; pictures `set-contrast-*` in light and dark | GTK's theme, the kit's colours, Home and the shades | **mended, the worst one**: in dark mode every title was dark grey on black (1.1 to 1), the switch to get back too; the phone's own greys and lines did not follow at all |
| Accessibility | Screen reader: install, on, off | read ks/screenreader.py, the shell runs it | GSettings, `orca` | mended: it promised to read "what is on the screen". Orca reads what has the keyboard's focus, a finger gives none: it stands under "With a connected keyboard" and says so |
| Accessibility | Sticky keys, slow keys and their choices | read desk/a11ykeys.py; the plug-in is in the phone's list | `wayfire.ini kite-a11y-keys` | ok; only with a keyboard |

## Battery and touch
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Battery | level, time left; Battery use, day's chart, each app | pictures `set-battery-use*`; read | UPower, `org.kiteos.Life1 Usage` | mended: hours in the 24-hour form for those who read 12 |
| Battery | Battery saver, Balanced, Best performance | read kite-power, 62-kite-phone.conf, kitelife, look | `/run/kite/power`, TLP | mended: nothing said what Best performance does here (Wi-Fi and idle parts stay awake; the processor is no quicker), and Battery saver promised less blur where there is none |
| Battery | Screen off on battery, plugged in; Lock the screen after | does: the screen goes off sooner; read | `idle.conf` | ok. Known: "after" counts from the last touch, also while somebody reads |
| Battery | Show battery percentage | does | `shell.ini` | ok |
| Battery | Stop charging at 80 % | shows only where the kernel has the limit; the A8's has none | | ok |
| Battery | When I press the power button | does: the power button does nothing | `buttons.conf`, read by ks/power.py | ok |
| Battery | health, cycles, model | read | UPower | only the phone: what its gauge says |
| While the screen is off | Often, Normally, Rarely, Only when I open the app | does: how often apps check (after a restart of the service, too) | `SetSetting` | ok |
| While the screen is off | Stay awake while charging; Stop, for what keeps it awake; last night | read life.py | `SetSetting`, `Stop` | ok; hours as above |
| Keyboard | Open it by itself | does: the keyboard does not open by itself | `osk_auto`, read by kitemobile/osk.py | ok |
| Keyboard | Suggest words, Correct slips, Learn my words, Indonesian, English | test_words (each switch); screen set-page-keyboard | `~/.config/kite/keyboard.json`, read each time the keyboard comes up | ok |
| Keyboard | Forget learned words | asks; test_words (forget) | `~/.local/share/kite/keyboard` is empty | ok |
| Keyboard | Try it here | a field | | ok |
| Keyboard | Languages and layouts, order, remove | read; test_keys (the letters stand as) | `wayfire.ini input`; the keyboard on the screen takes the first one's order | mended: the keyboard on the screen never looked; now QWERTY, QWERTZ or AZERTY by the first layout, and the page says so |
| Keyboard | key that changes the layout, repeat | read | `wayfire.ini input` | ok; only with a keyboard |
| Gestures | seven gestures, explained | the shell's area | | ok |
| Rotation and sensors | Turn the screen with the phone | does | `rotation_unlocked`, read by ks/tablet.py | ok; only the phone |
| Rotation and sensors | which sensors answer; the test of three | does: a sensor measures only while it is tested | `Claim…`, `Release…` | ok; only the phone |

## Apps and files
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Apps | search, each app's page; Open, Stop | read; pictures | the program; `Life1 Stop` | ok |
| App info | Paused, Wakes now and then, Always runs | does: an app's background | `SetPolicy` | ok |
| App info | Notifications; Mobile data | does: an app may use mobile data again | `notifications.conf`; `kite-firewall-metered` | ok |
| App info | Internet, Your files, Sound and microphone, Devices (Flathub) | does: an app loses its right to your files | `flatpak override` | ok |
| App info | Uninstall | read | App Centre on the app's page | ok |
| Default apps | browser, mail, files, text, pictures, video, music | read desk/looks.py | `mimeapps.list` | ok |
| Start-up apps (also in Task Manager) | a switch for each | read desk/autostart.py | `~/.config/autostart`, read by kite-autostart | mended: KiteOS's own notice about the phone's parts was offered as an app |
| Storage | how full; categories, folders, Show more; measure again | picture; read | | ok |
| Storage | Temporary files, Trash, old downloads, unused runtimes, each after a question | read desk/storage.py | `kite-storage`, the Trash | ok |
| Storage | memory card: Use it, Open in Files, Keep apps on it, Eject | **used** (cards): all but Use it | UDisks | mended: the phone's own partitions (modem, Android) could be listed as cards; a card that cannot be read was "No memory card"; taking it out ended with an error |
| (every start) | a memory card is ready | **used** (cards): with nosuid,nodev; one set up long ago, too | UDisks | **mended**: nobody opened it. Backups "when the drive is plugged in", the recovery key "to a memory card", music on a card waited until somebody opened Files. Only the phone |
| Search | index on, off, where, inside files, left-out folders, rebuild | **used** (rest): a file is found by the words in it, not when it is off | GSettings, tracker | ok |
| Backup | to a card, a stick, a folder, a share; now, stop; by itself | read ks/backupengine.py; its own tests | rsync, `backup.json` | ok with the card opened (above) |
| Backup | Restore files; each backup's Open | read | Files at that folder | ok |

## Security and time, System
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Your account | 8 pictures, one of your photos, remove it | read desk/pages/users.py; picture `shell-start` | `~/.face` | mended: "shows on the lock screen" was not so, and Start showed a letter in its place; it shows in Start now. The first start said the same of the name |
| Your account; Security | Change PIN or password | pictures `set-change-pin*`; `tools/local pin` | `passwd`, the keyring, the encryption's key | ok |
| Security | Lock the screen after | leads to Battery | | ok |
| Security | Fingerprint, Face | words: not yet, and why | | ok |
| Security | SIM card's PIN | leads to the SIM's page | | ok |
| Encryption | on, off, damaged: what it is worth; Recovery key: show with the PIN, written down, save to a card | pictures `set-encryption-*`; tests/mobile/test_crypt.py | `kite-crypt.socket` | ok; the card: see Storage |
| Date and time | automatically; time zone; by hand; 24 hours | does: the time zone | `SetNTP`, `SetTimezone`, `SetTime`, `clock-format` | ok; only the phone: the PIN is asked for |
| Region | Language, Regional format | read | `locale.conf`, read by kite-session, passed on to systemd and D-Bus | ok after a restart. The image has two languages, English of the UK and the US, and says that only those are listed |
| Region | Time format | does: the clock's twelve hours | `clock-format`, followed by status bar, lock screen, Clock | ok |
| Updates | what waits; the way to App Centre | read; pictures | `updates.json` | ok |
| Kernel | write, go back, restart, the way back | does: a new kernel is written; the former one again | `kite-kernel` | ok; only the phone |
| Drivers | each part and its state; look again; install firmware of a plugged-in adapter | picture; read | `/sys`; `kite-drivers install` | ok; only the phone |
| Troubleshoot | Restart Wi-Fi, its service; Reset Bluetooth, its service; Restart sound | read desk/troubleshoot.py; the programs are in the image | `nmcli`, `bluetoothctl`, `systemctl` | ok |
| Troubleshoot | Restart Home and the shades | read kite-desktop-restart; the shell has `restart` | the shell starts anew | mended: it answered "The desktop was started again" |
| Troubleshoot | Repair updates; Go back to the previous version (only when there is one) | read kite-update | `kite-update --repair`, `--previous` | ok |
| Troubleshoot | System log: source, level, start, system's messages; Report a problem | read | `journalctl`; a zip in the folder Desktop | mended: "the desktop session", "your password" |
| Troubleshoot | When nothing answers | words from the device package | | only the phone |
| Developer | network over USB, ssh, Terminal | read | systemd | only the phone |
| About | each line copies; IMEI and serial number on a tap; packages | read | the clipboard | ok |

## Task Manager
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Processes | search, sort by three, the system's; a process: facts, App info, Start it again, End task | does: a task is ended | SIGTERM, SIGKILL after 3 s | ok |
| More | Restart Home and the shades; Open as administrator | read | `kite-desktop-restart`; `pkexec` | ok |
| Performance | processor, memory, storage, Wi-Fi, mobile data, graphics, battery | pictures | `/proc`, `/sys` | only the phone: graphics |

## Firewall
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Overview | on, off with a question; trust a network; networks in use; blocked lately | does: the firewall goes off | `kite-firewall-helper disable` | ok |
| Networks | Public, Private | does: a network becomes public | `helper network` | ok |
| Allowed | by hand, known ones, where, remove with undo | does: a port is opened by hand | `helper allow` | ok |
| Blocked | allow, clear with undo | does: a blocked app is allowed on all networks | `helper allow` | ok |
| Apps on mobile data | a switch for each | does (App info); `mobile-data.yml` | the kernel's rule | ok |
| Settings | tell me, let devices find this phone, ping, tell me again, restore the defaults | does: ping is answered no more | `helper option`, `reset` | ok |

## Left, and why
- **A phone that speaks.** Orca needs a keyboard's focus. Reading what a finger touches is a program of its own.
- **Other alphabets on the keyboard on the screen.** Latin letters in three orders, with accents under a held letter.
- **Other languages.** Two are compiled into the image, and the phone's own words are English only.
- `backupengine.when_words` and the log write hours in 24-hour form whatever is chosen.
