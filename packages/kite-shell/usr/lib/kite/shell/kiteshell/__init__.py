"""The KiteOS shell: one process for the wallpaper, the taskbar, the tray, the
clock, quick settings, notifications, the volume pop-up and Start.

Each module has `start(app)`, called once by /usr/lib/kite/shell/kite-shell
(see app.py), and can be run alone: `python3 -m kiteshell.NAME` from
/usr/lib/kite/shell. Nothing is imported here, so that the data code of a
module can be tested without a screen.
"""
