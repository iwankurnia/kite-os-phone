# The start screen
The owner, 26 December 2026: "also the botting screen I want it black with nice kite os icon, name and spinner", and "make more nice and vibrant icon like the app icon".
Black, the kite, "KiteOS" in Inter (light, OS semi-bold), a spinner; one picture from the boot loader to the sign-in.

`kite.svg` is the kite the owner chose, of three (26 December 2026: "A"; the others are in the history of this folder, 6148e789). **It is the only
source**: change it, and the next build has it everywhere. `make.py` draws the picture and makes the files for uniLoader, `kite-splash` and the
sign-in's compositor; `kernel/make-boot.sh`, `image/build-initramfs.sh` and `image/build-packages.sh` call it. To look at it: `tools/local start OUT`,
then `OUT/start.png`. Who shows it when: "The start screen" in `docs/IMAGE.md`.
