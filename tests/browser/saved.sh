#!/bin/sh
# For a picture: a profile, an open keyring and made-up passwords in it.   saved.sh [none|shut]
mkdir -p "$HOME" && cp -a /tmp/profile/. "$HOME/"
printf 204118 | gnome-keyring-daemon --unlock --components=secrets --daemonize > /dev/null
[ "${1:-}" = none ] || python3 -B /repo/tests/browser/shown.py save "${1:-}"
