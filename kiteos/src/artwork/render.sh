#!/bin/sh
# Re-render the PNG/JPEG artwork from the SVG sources (needs rsvg-convert and
# python3-gi with the GdkPixbuf SVG loader).
set -eu
cd "$(dirname "$0")"
P=../packages
r() { rsvg-convert "$@"; }
# Full-screen images (wallpapers, login backgrounds) ship as JPEG, rendered
# by render-wallpapers.py (soft gradients make multi-MB PNGs).
mkdir -p $P/kite-shell/usr/share/backgrounds/kite $P/kite-shell/usr/share/kite \
         $P/kite-shell/usr/share/icons/hicolor/scalable/apps $P/kite-shell/usr/share/icons/hicolor/256x256/apps \
         $P/kite-system/usr/share/kite/plymouth
rm -f $P/kite-shell/usr/share/backgrounds/kite/*
# Wallpapers and login backgrounds: 1920 x 1200, sharp on 16:10 monitors too
python3 render-wallpapers.py $P/kite-shell/usr/share/backgrounds/kite
r -w 220 greeter-logo.svg       -o $P/kite-shell/usr/share/kite/greeter-logo.png
r -w 256 logo.svg               -o $P/kite-shell/usr/share/icons/hicolor/256x256/apps/kiteos.png
cp logo.svg     $P/kite-shell/usr/share/icons/hicolor/scalable/apps/kiteos.svg
# "Install KiteOS" (live session only): the kite with an install badge
r -w 256 install.svg            -o ../live/config/includes.chroot/usr/share/icons/hicolor/256x256/apps/kiteos-install.png
cp install.svg  ../live/config/includes.chroot/usr/share/icons/hicolor/scalable/apps/kiteos-install.svg
# The start screen: the boot splash and the USB stick's menu
python3 render-start.py $P/kite-system/usr/share/kite/plymouth ../live/config/bootloaders/grub-pc/splash.png
echo "artwork rendered"
