# Changes KiteOS needs for the phone

Against the release in `kiteos/version.conf`, applied by `kiteos/source.sh`. Each is meant to go into kite-os itself,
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

Not done here, for the owner to decide: `kite-update` on a phone. A release has no arm64 packages and its kite-shell
lacks these patches, so the image points `/etc/kite/update.conf` at this repository, which has no releases: the phone
finds no KiteOS updates until it does. Debian's security updates install as on a laptop.

To change a patch: clone kite-os at the tag, `git am kite-os-patches/*.patch`, commit, then
`git format-patch --zero-commit -N -o .../kite-os-patches <tag>` and raise `PHONE_REVISION`.
