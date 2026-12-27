"""Restart, Shut down, Sleep and Hibernate, and what is said when they do not happen.

logind refuses while a program holds a block: apt does as long as it installs or removes packages. `systemctl reboot`
then ends with an error that nobody read: the card closed and nothing happened (found 2026-12-26).

    start("reboot")            what systemctl calls it; the reason comes as a notification
    why(rows, "reboot")        the sentence for logind's ListInhibitors ROWS
"""
WORDS = {"reboot": ("Restart", "The computer did not restart"), "poweroff": ("Shut down", "The computer was not shut down"),
         "suspend": ("Sleep", "The computer did not go to sleep"), "hibernate": ("Hibernate", "The computer did not hibernate")}


def why(rows, action):
    """ROWS: (what, who, why, mode, uid, pid) each."""
    needs = "sleep" if action in ("suspend", "hibernate") else "shutdown"
    for what, who, reason, mode, *_rest in rows or ():
        if mode.startswith("block") and needs in what.split(":"):
            if who.lower() in ("apt", "dpkg", "unattended-upgrades") or "installing or removing packages" in reason:
                text = "Apps or updates are being installed."
            else:
                text = "“%s” keeps it from happening%s." % (who or "A program", ": " + reason.rstrip(".") if reason else "")
            return "%s %s again when that is done." % (text, "Choose %s" % WORDS[action][0])
    return "The system refused it. Try again in a moment."


def _tell(app, action, rows):
    from gi.repository import Gio
    note = Gio.Notification.new(WORDS[action][1])
    note.set_body(why(rows, action))
    note.set_category("x-kite.answer")          # comes up in spite of Do not disturb
    note.set_icon(Gio.ThemedIcon.new("system-shutdown-symbolic"))
    app.send_notification("session-end", note)


def start(action, app=None):
    """False when it cannot even be asked for."""
    from gi.repository import Gio, GLib
    app = app or Gio.Application.get_default()
    try:
        asked = Gio.Subprocess.new(["systemctl", "--no-wall", action], Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error as e:
        print("kiteshell.sessionend: %s" % e.message)
        return False

    def held(bus, result):
        try:
            rows = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            rows = []
        _tell(app, action, rows)

    def done(process, result):
        try:
            process.wait_check_finish(result)
        except GLib.Error as e:
            print("kiteshell.sessionend: %s: %s" % (action, e.message))
            if app is None:
                return
            try:
                bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            except GLib.Error:
                _tell(app, action, [])
                return
            bus.call("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "ListInhibitors", None,
                     GLib.VariantType.new("(a(ssssuu))"), Gio.DBusCallFlags.NONE, 3000, None, held)
    asked.wait_check_async(None, done)
    return True


def takes(argv):
    """ARGV is one of these."""
    return len(argv) == 2 and argv[0] == "systemctl" and argv[1] in WORDS


def main(argv):
    """For the safety screen, which runs apart from the shell."""
    import html
    import subprocess
    if not takes(["systemctl"] + argv[1:]):
        return 2
    action = argv[1]
    if subprocess.run(["systemctl", "--no-wall", action], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        return 0
    rows = []
    try:
        from gi.repository import Gio, GLib
        rows = Gio.bus_get_sync(Gio.BusType.SYSTEM, None).call_sync(
            "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "ListInhibitors", None,
            GLib.VariantType.new("(a(ssssuu))"), Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
    except Exception as e:                      # noqa: BLE001 - then without the reason
        print("kiteshell.sessionend: %s" % e)
    subprocess.run(["notify-send", "-a", "KiteOS", "-c", "x-kite.answer", "-i", "system-shutdown-symbolic", WORDS[action][1],
                    html.escape(why(rows, action), quote=False)])
    return 1


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv))
