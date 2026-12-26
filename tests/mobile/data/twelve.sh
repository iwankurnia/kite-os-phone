#!/bin/sh
# Settings > Region, Time format: 12 hours
file="$HOME/.config/glib-2.0/settings/keyfile"
grep -q '^\[org/gnome/desktop/interface\]' "$file" || printf '\n[org/gnome/desktop/interface]\n' >> "$file"
sed -i "s|^\[org/gnome/desktop/interface\]|&\nclock-format='12h'|" "$file"
