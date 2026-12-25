# Changes KiteOS needs for the phone

Against the release in `kiteos/version.conf`. **They are in `kiteos/src` already** and are kept here as the list of what to offer. Each is meant to go into kite-os itself,
where the owner reviews it; it is removed here once a release has it. None changes anything on a laptop.

| Patch | Why |
|---|---|
| 0001 kite-update: this processor's packages | It only knew `amd64`, so a phone would have been offered packages it cannot run |
| 0002 kite-storage: shared library folders | `/usr/lib/aarch64-linux-gnu` was taken for one app's own folder: moving an app to a memory card could have moved every app's libraries |
| 0003 Tablet mode without SMBIOS | A phone says what it is in its device tree (`chassis-type`); gives it the tablet layout and the on-screen keyboard |
| 0004 Screen scale 2.5 and 3 | A phone's screen has no EDID; a device package names its scale in `/usr/share/kite/hardware/screen-scales` |
| 0005 First-start setup, upright | The card was at least 640 px wide |
| 0006 GTK 4 with cairo on the Mali-G71 | A line in the table of graphics chips |
| 0007 Pages stay above the keyboard | **A fault on laptops with a touch screen too:** the corner buttons of the login, lock and setup pages lay half under the on-screen keyboard when the screen's scale changed its size |
| 0008 Start on a narrow screen | It was always 580 px wide and ran off the screen |

The phone's updates come from releases of this repository, to which the image points `/etc/kite/update.conf`; there is none
yet. `kite-update` in `kiteos/src` has what a phone needs ([docs/UPDATES.md](../docs/UPDATES.md)) and some that is good for a laptop,
too, not yet a patch here: `docs/desktop-lessons/updates.md`.

A change is made in `kiteos/src`; a patch here is only brought up to date before it is offered.
