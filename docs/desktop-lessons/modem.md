# From the modem track

## 1. Test the network code against a simulated Wi-Fi card

**What.** Debian's kernel has `mac80211_hwsim`: Wi-Fi cards made of software that see each other, with an access point
on one and a client on the other. The VM test could join a network, switch between two, share the connection as a
hotspot and go through flight mode, at each release, without a radio. A laptop user notices fewer releases that break
Wi-Fi, which is the fault that also cuts the way to the repair.

**Evidence.** Measured here for the modem: driver, daemon and the real ModemManager run together against a modem in software
at each push (`modem/test`, 4 minutes with the kernel's build). Its first run found a race that switched a healthy modem off
at its start; reading the code twice and ten kernel tests had not (commit "a quick modem is no failure"). For Wi-Fi
it is expected, not measured. The module is in Debian 13's kernel (`drivers/net/wireless/virtual/mac80211_hwsim.ko`, `CONFIG_MAC80211_HWSIM=m`).

**In kite-os today.** No test uses it (`grep -r hwsim` finds nothing). `tests/shell/test_hotspot.py` checks the decisions on
made-up `iw` output, and `kiteshell/hotspot.py` says itself what is open: "Not proven on a device yet: NetworkManager
hands kiteap0 to wpa_supplicant …".

**Change.** Tests only, no package: a step in `tests/vm/ci-vm-test.sh`. `modprobe mac80211_hwsim radios=2`, `hostapd` from
Debian on one, KiteOS's own hotspot and Settings on the other. Medium. What could go wrong: the simulated card allows
more at once than a real one, so a pass is no proof for a card with one client interface; the test has to say so.

**How to check it.** In the installed VM: `modprobe mac80211_hwsim radios=2`; the quick settings show Wi-Fi, and
`iw dev` shows two cards.

## 2. ModemManager that starts when there is a modem

**What.** Laptops with a mobile broadband card (ThinkPads, EliteBooks, Latitudes) have no mobile data in KiteOS. Put
ModemManager on every computer but let udev start it when a modem appears, also a USB stick plugged in later. Nobody
else pays more than the 7 MB on the disk.

**Evidence.** The modem daemon here is wanted by its device, not by the boot (`WantedBy=dev-….device`, a udev rule with
`TAG+="systemd"`); it does not run on a phone without the driver. Installed sizes from Debian 13's lists: modemmanager
4.7 MB, libmbim 0.9 MB; libqmi and libmm-glib are on a KiteOS laptop already. ModemManager took 14.5 MB of memory in the test here: that is what
it would cost every laptop without a modem if it ran always.

**In kite-os today.** Not installed (`docs/notes/desktop-lessons-system.md`, *ModemManager*): left out because it would run
everywhere, with a proposal to install it by hardware. Everything around it is there: flight mode
(`kiteshell/flight.py`, `WwanEnabled`), polkit wording, nm-applet's dialogue. Starting it by hardware instead of installing
it by hardware also covers modems that come later, and needs no network to get the package that gives the network.

**Change.** `kite-system`: a dependency on `modemmanager`; a drop-in that takes it out of `multi-user.target`; a udev rule,
`SUBSYSTEM=="wwan"` and `SUBSYSTEM=="usbmisc", KERNEL=="cdc-wdm*"`, with `ENV{SYSTEMD_WANTS}="ModemManager.service"`. Small.
What could go wrong: NetworkManager may start it through D-Bus activation at each start, which has to be looked at
first; old modems that are serial ports only (`ttyUSB*`) would not start it.

**How to check it.** A laptop without a modem: `systemctl is-active ModemManager` says `inactive` after an hour. With one:
`mmcli -L` lists it.
