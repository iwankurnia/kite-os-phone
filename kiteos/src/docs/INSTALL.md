# 3. Installing

## From the live USB

1. Write the ISO to a USB stick (8 GB or more). This **erases the stick**:
   ```bash
   sudo dd if=out/kiteos-*.iso of=/dev/sdX bs=4M status=progress conv=fsync
   ```
   (Or use balenaEtcher / GNOME Disks.) Replace `/dev/sdX` with the stick, not your disk!
   On Windows, use balenaEtcher, or Rufus with **Write in DD Image mode** when
   it asks. Rufus's other mode copies the files and changes the start menu's,
   so **Utilities... > Verify integrity of the boot medium** then reports a
   fault that is not one.
2. Plug it in and start the computer from the stick: on the Chromebook press
   **Esc** at power-on and choose the USB drive; on other computers it is
   usually **F12**, **F9**, **Esc** or **F2** (Lenovo: **F12**, or the small
   Novo button). **Secure Boot** may stay on: the stick and the installed
   system start either way. With it on, Debian's kernel does not hibernate,
   so the lid only sleeps; switch Secure Boot off in the firmware settings
   if you want hibernation (the Chromebook has none to switch).
3. The stick's menu offers **Try KiteOS** (the default, after 5 seconds),
   **Install KiteOS**, **Try KiteOS (safe graphics)** (for a screen that stays
   black) and **Utilities...**.
   - **Try KiteOS** starts the live desktop by itself (no password needed; if
     the screen ever asks, the live password is `live`). Check that Wi-Fi,
     sound, the touchpad and the keyboard work, then click **Install KiteOS**
     (first pinned app on the taskbar) to open the installer in a window.
   - **Install KiteOS** starts the same live system with the installer open
     over the whole screen; **Try KiteOS** on its first page closes it and
     the live desktop is there.
4. The installer only puts KiteOS on the disk. Its pages:
   - **Welcome:** the language of the installer's pages and the keyboard
     layout (used for the passphrase below; the computer's own language and
     keyboard are chosen at the first start).
   - **Where:** the disk, and how to use it:
     - *Erase the disk and install KiteOS*: everything on the disk goes.
     - *Install alongside Windows* (or another Linux): a slider shares the
       space and the other system keeps its files; at every start a menu
       lets you choose. Back up anything important first. The choice is
       refused, with the reason and what to do, when BitLocker is on, Windows
       was hibernated or left its disk in use by Fast startup, or there is
       too little free space.
     - *Choose a partition*: for people who know partitions; the one you
       pick is erased, the computer's EFI partition is reused.

     KiteOS uses ext4 only (hibernation relies on it) and needs no swap
     partition: the installer creates a swap file of RAM (room to hibernate)
     + max(10 GB − RAM, 2 GB) for apps: 10 GB on a 4 GB laptop, at most 40 %
     of the disk.
   - **Encrypt** (off by default): switch it on and type a passphrase twice.
     Everything but the small EFI partition is encrypted, the swap file (and so
     the hibernation image) included. At every start, and when waking from
     hibernation, GRUB asks for the passphrase before anything else, on a plain
     text screen with the **US keyboard layout**: choose one you can type there.
     GRUB is slow at it: allow up to half a minute after Enter on a small
     processor such as the Chromebook's. The system then opens without asking
     again. There is no way back to an unencrypted disk short of a new install,
     and a forgotten passphrase cannot be recovered.
     (The VM test has an encrypted run; not yet tried on a real computer.)
   - **Ready:** what will happen, in one sentence (for example which disk is
     erased). Nothing is written to the disk before **Install**.

   While it installs, a bar shows each step; **Show the log** shows the
   details (`/var/log/kite-installer.log`, also kept in the installed
   system). Near the end the installer removes the big firmware sets this
   computer does not use (Wi-Fi, graphics); they stay on the stick. Keep the
   stick: when you change a part or add an adapter, plug it in and open
   **Settings → Drivers** (or `sudo kite-drivers install`).
5. **Restart** when it is done and remove the USB stick when the screen goes
   dark.

## The first start

The installed computer starts into a full-screen **setup** in place of the
login screen, and asks, in this order:

1. **Region:** language, formats and time zone.
2. **Keyboard:** the layout, with a field to try it.
3. **Network:** a Wi-Fi network and its password (or Skip).
4. **Updates:** when online, KiteOS's newest packages are installed (or Skip).
5. **Account:** your name, login name, password and picture, and the
   computer's name.
6. **Sign-in:** face or fingerprint, only where the computer has the camera or
   the reader (or later, in **Settings → Sign-in options**).
7. **Extras:** KiteOS's optional apps that suit this computer (Phone,
   Firewall, Notes, Wi-Fi channels); without a network they can be added
   later from App Centre.

Then the desktop opens, once without asking for the password; from the next
start the login screen asks as usual. Because the account is made at the first
start, KiteOS can be installed for someone else, who sets it up themselves.
`sudo kite-setup --reset` prepares the computer for a new owner: the setup
shows again at the next start.

## After installing: check-list

| Check | How |
|---|---|
| Hibernation ready | `sudo kite-hibernate-setup --check` → "Hibernation looks ready" |
| Hibernate + resume | Save some work, run `systemctl hibernate`; power on → your session returns |
| Lid | Close the lid → sleeps; after 60 min it hibernates by itself |
| Keyboard | Tap Search → menu; top-row volume/brightness; Search+Backspace = Delete |
| Audio | Speakers and headphone jack (`pavucontrol` to pick outputs) |
| Video decode | Brave: `brave://gpu` → "Video Decode: Hardware accelerated"; play a video, then `brave://media-internals` → `kVideoDecoderName` is `VaapiVideoDecoder`. Compare CPU in `top` with the line in `/etc/kite/brave-flags.conf` commented out |
| Memory | `free -h`, `cat /sys/module/zswap/parameters/enabled` → `Y` |
| Desktop | The KiteOS login screen (greetd) after the splash; the taskbar with Start, Task view and the pinned apps in the middle; the Search key opens Start, Alt+Tab and three-finger swipes switch windows, Super+L locks; the window animations look smooth (`grep -o kite-animate ~/.config/kite/wayfire.ini`); a password prompt (e.g. Settings → Users) appears and works |
| Battery saving | Unplug: `kite-power` → "On battery: saving power"; `kite-power` → "CPU boost: kept on battery (low-end CPU, 2 logical CPUs)"; `sudo tlp-stat -p` → EPP `balance_power`, `no_turbo = 0`, `hwp_dynamic_boost = 1`, and `grep MHz /proc/cpuinfo` above 1100 while a page loads; `sudo tlp-stat -e` → runtime PM `auto`; `cat /sys/class/drm/card0/gt_max_freq_mhz` lower than plugged in; window animations keep going. Plug in: all back. Power mode slider (battery pop-up and Settings → Battery): Batt, Bal and Pow each switch at once, `kite-power` names the mode, and plugging in or unplugging ends the choice; in Balanced `sudo tlp-stat -p` → EPP `balance_performance` and `gt_max_freq_mhz` is not lowered. `sudo powertop` (if installed) or the battery's `power_now` for the discharge rate, saving vs full speed |
| Screen and idle devices | On battery: `sudo kite-power` → "Screen: self refresh on" (or "the panel does not offer it"), frame-buffer compression and the display idle states; watch for flicker or a lagging pointer for a few minutes (`PANEL_SELF_REFRESH=0` in `/etc/kite/display.conf` if so); "Idle devices" lists what may sleep: touchpad, keyboard and touch screen must still answer at once after a minute untouched (`IDLE_DEVICES_SKIP` in `/etc/kite/power.conf` if not) |
| Screen scale (sharp screens) | `kite-scale` names the screen, its dots per inch and the scale that suits it; text, taskbar and pointer are that size from the first login and at the login screen; the Chromebook stays at scale 1 with nothing changed |
| Fingerprint and firmware | Settings → Sign-in options: a reader is named (or "No fingerprint reader"); add a finger, tick Lock screen, lock the screen and unlock with it; the password still works. Settings → Firmware lists the devices; Check for updates answers |
| Face sign-in (infrared camera) | `/usr/lib/kite/kite-face` → "installed (Howdy 3.0.2, KiteOS's own build)" and the camera named, with no internet needed (on a computer without such a camera: "not installed", and `dpkg -l kite-howdy` finds nothing); Settings → Sign-in options: Add my face (darkness = the infrared light did not come on), tick Lock screen, lock and look at the camera; then Login screen and Administrator tasks one at a time, each time checking the password still works; "If it gives up too soon" when the light goes out early |
| Two graphics chips | Settings → Graphics names both chips and says the dedicated one is asleep; `kite-power` → "Second GPU: ... may sleep when idle, plugged in too"; add an app to the list, start it, and `kite-gpu` says the dedicated chip is awake; in Battery saver the app stays on the integrated chip and a notice says so. On a computer with one chip: the window says so, and `ls /etc/tlp.d/63-kite-gpu.conf` finds nothing |
| A computer without UEFI | The stick's menu appears and KiteOS starts; after installing, `lsblk -dno PTTYPE` on the disk says `dos`, `dpkg -l grub-pc` is installed and `sudo dpkg-reconfigure grub-pc` asks nothing |
| Charge limit | `kite-power` → "Charge limit: off; this laptop can stop charging at ..." (or "not offered by this laptop"); switch it on in Settings → Battery, plug in below the level and watch charging stop there; restart: still on |
| Sleep cost | Unplugged, close the lid for 15 minutes or more, open it: `kite-power sleep` → time asleep, % of the battery used, the sleep type and, where the firmware counts it, the share of time in the deepest idle state |
| Drivers | `kite-drivers` → "Nothing is missing", and the sets marked "needed, installed" are this computer's (Wi-Fi, graphics, processor); Wi-Fi, Bluetooth, sound, touchpad, touch screen and webcam all work. With the stick plugged in, `sudo kite-drivers install` says there is nothing to do |
| Secure Boot (other laptops) | `mokutil --sb-state`; with it enabled: the system starts, `kite-power sleep` says hibernation is off and closing the lid sleeps; with it disabled: the lid sleeps, then hibernates |
| Speakers (Lenovo Yoga Slim 7 14IMH9) | `cat /run/modprobe.d/kite-hardware.conf` names the woofer routing; music has bass |
| Desktop under memory pressure | `cat /sys/kernel/mm/lru_gen/enabled /sys/kernel/mm/lru_gen/min_ttl_ms` → `0x0007`, `1000`. Open Brave tabs until swap is in use (`free -m`): the pointer, Alt+Tab and Task view stay smooth; `journalctl -k | grep -i oom` shows what was ended, if anything |

If something fails, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
