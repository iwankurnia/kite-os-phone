# Troubleshooting

## When something goes wrong

These work on every computer KiteOS runs on, not only the Chromebook. Try them
in this order: each one loses less than the next.

**An app does not answer.** After 5 seconds (10 for an older X11 app) a veil
covers it with **Wait**, **Close** and **Close and reopen**. Or press
**Ctrl+Shift+Esc** for Task Manager, pick the app and click **End task** (it is
asked to quit, and ended 3 seconds later if it does not).

**The taskbar, Start or the whole desktop do not answer.** Press
**Ctrl+Alt+Delete** (Chromebook keyboard: **Ctrl+Alt+Backspace**). The safety
screen comes up even when the desktop is stuck, because it is a small program
of its own: **Task Manager**, **Restart the desktop** (the taskbar, Start and
notifications start again; open windows stay open), **Lock**, **Sign out**,
**Restart**, **Shut down**, or **Cancel**. **Settings > Troubleshoot > Restart
the desktop** does the same from Settings.

**The power button.**
- A press shows the power menu (Sleep, Hibernate, Shut down, Restart, Sign out;
  Settings > Battery chooses what a press does, and two presses and a hold
  where the button can pass them on). On a dark screen a press only switches it on;
  on the lock screen a press switches the screen off.
- When the desktop is not running (the login screen, a text console, or after
  it stopped) a press puts the computer to **sleep**, so nothing is lost; once
  hibernation is set up it sleeps and then hibernates, as closing the lid does.
- Without the desktop, holding the button for **5 seconds** shuts down cleanly.
- Holding it longer (4 to 10 seconds, depending on the computer) makes the
  firmware cut the power: work that is not saved is lost, and it is the only
  thing holding the button does while the desktop runs but is stuck. Try
  Ctrl+Alt+Delete and the keys below first.

**Everything is frozen, even the pointer (usually memory).** Wait half a
minute: KiteOS takes memory from apps before the desktop, and ends the biggest
app (Brave's tabs first) when memory runs out. To end it at once, press
**Alt+SysRq+F**: it ends the process the out-of-memory killer would pick,
usually a browser tab.

**The SysRq key.** Hold **Alt**, press and release **SysRq**, then press the
letter while still holding Alt.
- Most PCs: **SysRq** is **PrtSc** (on some laptops **Fn+PrtSc**).
- Chromebooks whose top row has a screenshot key: that key.
- The HP Chromebook 11 G8 EE and other Chromebooks with the classic top row
  have no SysRq key: use Ctrl+Alt+Backspace and the text console instead.

**Nothing answers at all: restart without holding the power button.** Hold
Alt+SysRq and type **R E I S U B**, a second or two between letters: **R**
takes the keyboard back from the desktop, **E** asks every program to quit,
**I** ends the rest, **S** writes everything still in memory to disk, **U**
makes the disks read-only, **B** restarts. Work that is not saved is lost, but
the disk is left tidy, which holding the power button does not promise. A
kernel crash (a panic) restarts the computer by itself after 10 seconds.

**A text console.** **Ctrl+Alt+F2** (up to F6) gives a login prompt in text,
also when the screen is black; sign in with your user name and password. Back
to the desktop: **Ctrl+Alt+F7**. On a Chromebook keyboard the top-row keys are
the F keys: **Ctrl+Alt + the second top-row key** for the console, **Ctrl+Alt
+ the seventh** to go back. On a text console Ctrl+Alt+Delete (and
Ctrl+Alt+Backspace) does nothing: plain Debian would restart at once, so KiteOS
turns that off; type `sudo reboot` to restart. From the console:
- `loginctl terminate-user $USER` signs you out (everything open is closed);
  the login screen comes back on Ctrl+Alt+F7.
- `sudo systemctl restart greetd` starts the login screen again.
- `sudo kite-update --repair` and `sudo kite-update --previous` (below).

**Settings > Troubleshoot.** Buttons for the common fixes, no terminal needed:
**Restart Wi-Fi** (then **Restart the service** if that was not enough),
**Reset Bluetooth**, **Restart sound** (no password), **Restart the desktop**,
**Repair updates** and **Go back to the previous version**, and the list of
keys that always work.

**Find out what went wrong (Settings > Troubleshoot).**
- **System log** shows the journal's messages, newest first: **This start** or
  **The start before**; **Errors**, **Warnings and errors** (the default) or
  **Everything**; a search field; and a filter by app or service. Click a
  message to see the whole entry, every field, with **Copy**. It is read when
  you open it, change a choice, press Refresh or **Show more** (2,000 messages
  at a time); nothing runs while it only sits there, and leaving the page
  forgets what was read. Below the messages, **KiteOS logs** opens the
  desktop session's and the shell's own logs (`~/.local/state/kite/session.log`,
  `~/.cache/kite/shell.log`, their `.old` copies from the start before, and
  `shell-crash.log`).
- An account outside the `adm` and `systemd-journal` groups sees only its own
  apps' messages. **Show system messages too** reads the system's as well
  through `pkexec journalctl` (your password; journalctl exits as soon as it
  has read, nothing stays running as root). Each new read asks again; **Only
  my apps** goes back.
- **Report a problem** saves `KiteOS problem report YYYY-MM-DD HH.MM.zip` on
  your desktop (your home folder when there is no desktop folder): facts
  about the computer and KiteOS, services that failed, warnings and errors
  from this start and the one before (the system's too if you chose **Show
  system messages too** first: one more password question), the KiteOS logs
  and the crash list, with a `README.txt` that says what is inside. You can
  untick any part first. Nothing is sent anywhere. Serial numbers, MAC
  addresses, Wi-Fi network names, the machine id, your account name, full
  name and the computer's name are taken out, and your home folder's path is
  written as `~`. IP addresses and app names are kept.

**An update went wrong.**
- One that the power cut off is finished by the next start by itself, before the sign-in, with what it had
  fetched (`journalctl -b -u kite-update-finish`). When that was not possible, the commands below do it.
- `sudo kite-update --repair` (Settings > Troubleshoot > **Repair updates**)
  finishes an update that was cut short (a power cut, a closed window: it runs
  `dpkg --configure -a` and `apt-get -f install`, but never removes a package
  by itself; it tells you which one it would), then checks every installed
  KiteOS package's files and installs again any that are damaged, at the same
  version. It needs the internet only for a damaged package that was not
  installed by kite-update.
- `sudo kite-update --previous` (**Go back to the previous version**) puts back
  the KiteOS packages you had before the last update. Every update keeps them
  in `/var/cache/kite-update/previous`, so this works without the internet;
  without that record (the first update after installing) it downloads the
  release before the installed one. Your files and settings stay. Run it again
  to go back one more release. `kite-update` would bring the newer release
  back: wait for a fixed one.
- Every `kite-update` also finishes an unfinished installation before and
  after it installs anything.

**The computer does not start (or did not finish starting last time).** After
a start that did not finish (a freeze, a kernel crash, the power cut before
the system was up), the boot menu shows for 5 seconds by itself;
normally it stays hidden. Choose **Advanced options for KiteOS** to start an
older kernel or recovery mode. To see the menu any time, hold **Esc** right
after the firmware logo. Press `e` on an entry and remove `quiet splash` to see
the start-up messages. (The menu only shows by itself where GRUB can write its
small state file: a plain ext4 or FAT `/boot`, not an encrypted, LVM or btrfs
one.)

## Specific problems

**The installer will not install alongside Windows.** The *Where* page says
why under the choice: BitLocker on (turn off Device encryption in Windows and
restart into it once), Windows hibernated, or Fast startup leaving its disk in
use (turn Fast startup off, restart once and shut down), or too little free
space. Do that in Windows, then start the installer again; or erase the disk.

**The installer stopped.** Its last page says whether anything was written.
The whole log is `/var/log/kite-installer.log` on the live system (**Show the
log** shows it); after a finished install it is also in the installed system's
`/var/log/`. To try again, start the stick with **Install KiteOS**; a disk the
installer only partly changed does not start KiteOS until an install finishes.
Keep the log if you ask for help.

**The first-start setup.** It shows in place of the login screen until it has
made an account. To show it again (a computer passed on to someone else):
`sudo kite-setup --reset`, then restart.

**Hibernation doesn't work.**
```bash
sudo kite-hibernate-setup --check      # tells you what is missing
sudo kite-hibernate-setup              # (re)creates swap + resume config
sudo reboot
```
- "lockdown is active": Secure Boot is on. Disable it in the firmware setup (Esc → Device Manager).
- Resume starts a fresh boot instead of restoring: check `cat /proc/cmdline` has
  `resume=UUID=… resume_offset=…`, and that `/etc/initramfs-tools/conf.d/resume` exists; then
  `sudo update-initramfs -u -k all`.
- Logs: `journalctl -b -1 -u systemd-hibernate`.

**No sound.**
- `sudo /usr/lib/kite/chromebook/kite-chromebook-setup` then reboot.
- `aplay -l` should list a `sof-glk…` card. If not: `sudo dmesg | grep -i sof`;
  `firmware-sof-signed` must be installed, and Intel ME must not be disabled in the firmware.
- Pick the right output in `pavucontrol`.
- Upstream help: <https://github.com/WeirdTreeThing/chromebook-linux-audio>.

**Keyboard keys wrong.** `sudo keyd monitor` shows what each key sends.
Regenerate the map with `sudo systemctl restart kite-chromebook-setup keyd`.
To switch it off: `sudo systemctl disable --now keyd`.

**Black screen / login loop after the splash.** Switch to a text console
(Ctrl+Alt+F2; Chromebook keyboard: Ctrl+Alt + the second top-row key), log in,
and check `journalctl -b -u greetd` (the
login screen) and `~/.local/state/kite/session.log` (your desktop: Wayfire and
the shell write there; the previous session's is `session.log.old`).
`/usr/sbin/kite-session-switch status` says which login screen is chosen;
`sudo kite-session-switch wayland` sets the KiteOS one up again. Resetting your
desktop settings: `mv ~/.config/kite ~/.config/kite.bak`, then log in again
(the KiteOS desktop is set up afresh; your wallpaper choice goes with it).

**Start does not open with the Search key.** The key is Wayfire's
(`binding_start` in `~/.config/kite/wayfire.ini`, built from
`/usr/share/kite/shell/wayfire.ini` and your choices in
`~/.config/kite/shell.ini`). `kite-shell-config build` writes it again;
`kite-shell-action start` (or clicking Start) shows whether Start itself
works.

**External disk app won't start.** `kite-storage status` shows each moved
folder's state; `sudo kite-storage verify --repair` fixes links. To bring
everything back: `sudo kite-storage restore-app <pkg>`.

**Running low on memory.** Close Brave tabs (use Brave's Memory Saver), check
`cat /sys/kernel/debug/zswap/*` (as root) and `journalctl -u earlyoom`. Which
memory is protected: `systemctl show user.slice user-$(id -u).slice
session-$XDG_SESSION_ID.scope -p MemoryLow`; apps started from the desktop
run in their own `app-kite-*.scope` (`systemctl --user list-units 'app-kite-*'`).

**Go back to ChromeOS.** Use the stock-firmware backup with the MrChromebox
script ("Restore stock firmware"), then a ChromeOS recovery USB.

## The screen flickers or the pointer lags on battery

In Battery saver and Balanced, KiteOS switches on the panel's self refresh
where the panel offers it. A few panels do it badly. `sudo kite-power` shows
"Screen: self refresh on (PSR1, switched on by KiteOS)" when it did. Switch it
off for good with `PANEL_SELF_REFRESH=0` in `/etc/kite/display.conf`, then
plug the charger in and out once (or restart).

## The touchpad or keyboard is slow to answer on battery

In Battery saver and Balanced, idle I2C and SPI devices may sleep. `kite-power`
lists them under "Idle devices". Put the name of the one that misbehaves in
`IDLE_DEVICES_SKIP` in `/etc/kite/power.conf` (or `IDLE_DEVICES=0` for none at
all), then plug the charger in and out once.

## An older app is too small, or X11 apps misbehave

Apps that use X11 (ONLYOFFICE, some older apps and games) draw at the screen's
own resolution, so they are sharp at 125 % and the like. They learn the size to
use from the X resource `Xft.dpi`; one that ignores it (some Wine programs, very
old apps) comes out small. Look in the app's own settings for a scale first.
To go back to enlarging every X11 app (soft, but never small):

```bash
kite-shell-config set workarounds force_xwayland_scaling false    # true again to undo
```

It counts at once for open windows; start the app again if its text keeps the
old size. If the desktop itself misbehaves since the update that brought
`kite-wayfire`, Settings > Troubleshoot > Go back to the previous version puts
Debian's Wayfire back as well (or `sudo apt-get install wayfire`).
