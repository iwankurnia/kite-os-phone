#!/usr/bin/python3
"""Does a control do what it says? does.py OUT: taps through Settings, App Centre, the Firewall and Task Manager
as a finger would and reads what the made-up services of data/phone.py were asked for, and what would have
run as root (HOME/fake/asked.log). Phone, Messages, Contacts and Clock: does_calls.py, with what is kept afterwards;
the media apps and tools: does_apps.py.

    does.py OUT [WORDS ...]         only the cases with one of WORDS in their name or screen

Many of these go through a form, a page of its own over the one that asks: what the asking page needs
for the answer must still be there when it comes."""
import concurrent.futures
import os
import re
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from inside import SILK, Session, make_look, read_screens, step  # noqa: E402
from does_calls import CALLS, ENV, kept  # noqa: E402
import does_apps  # noqa: E402
from soak import prepared  # noqa: E402

CASES = (                       # (name, screen whose data and program it has, steps, what must have been asked, in this order)
    ("a page with something under its title begins below that", "kit-top", ["wait 2500"], [r"good: the first card"]),
    ("the hotspot takes another name", "set-page-hotspot",
     ["tap Name and band", "wait 600", "tap Network name", "type Two ", "tap Save"], [r"Update2? .*802-11-wireless"]),
    ("a hidden network is joined", "set-page-network",
     ["tap Join a hidden network", "wait 600", "tap Network name", "type Cellar", "tap Password", "type maple-harbour", "tap Next"],
     [r"AddAndActivateConnection2? .*psk.*maple-harbour"]),
    ("a network with a password is joined", "set-page-network",
     ["tap Lantern", "wait 600", "type maple-harbour", "tap Connect"], [r"AddAndActivateConnection2? .*maple-harbour"]),
    ("after a page before it, too", "set-list",
     ["tap Display", "wait 600", "tap Back", "wait 600", "tap Mobile hotspot", "wait 1200", "tap Name and band", "wait 600",
      "tap Network name", "type Two ", "tap Save"], [r"Update2? .*802-11-wireless"]),
    ("the SIM card's PIN goes to the card", "set-mobile-pin",
     ["tap Enter the PIN", "wait 600", "type 2468", "tap Unlock", "read SIM card unlocked"], [r"SendPin \('2468',\)"]),
    ("a switch that asks first shows its question", "set-page-mobile",
     ["tap Ask for its PIN", "wait 900", "type 2468", "tap Turn off"], [r"EnablePin \('2468', False\)"]),
    ("the network type", "set-page-mobile", ["tap Network type", "wait 500", "tap 2G only"], [r"SetCurrentModes \(\(2, 0\),\)"]),
    ("mobile data off is kept", "set-page-mobile", ["tap Mobile data"], [r"Update2? .*'gsm'"]),
    ("night light, all the time", "set-page-display",
     ["tap Night light", "wait 600", "tap Schedule", "wait 500", "tap All the time"], [r"ENABLED=1", r"SCHEDULE=always"]),
    ("the battery's percentage is hidden", "set-page-battery", ["tap Show battery percentage"], [r"battery_percentage *= *false"]),
    ("no light for what was missed", "set-page-notifications", ["tap Blinking light"], [r"missed_light *= *false"]),
    ("how often apps check", "set-battery-sleep", ["tap Rarely"], [r"SetSetting \('checkins', 'rarely'\)"]),
    ("an app's background", "set-app-info-drive", ["tap Paused"], [r"SetPolicy \('org.example.Drive', 'paused'\)"]),
    ("a device that begins the pairing itself is asked about", "set-page-bluetooth", ["wait 500"],
     [r"RequestDefaultAgent \(.*set Discoverable True|set Discoverable True.*RequestDefaultAgent \("]),
    ("the phone is found while Bluetooth is open, not after", "set-page-bluetooth", ["wait 500", "tap Back", "wait 800"],
     [r"set Discoverable True", r"set Discoverable False"]),
    ("a sensor measures only while it is tested", "set-sensors-test",
     ["wait 500", "tap Back", "wait 800"], [r"ClaimLight", r"ReleaseLight"]),
    ("the phone vibrates instead of ringing", "set-page-sound", ["tap Vibrate"], [r"Set \('ring_mode', 'vibrate'\)"]),
    ("a ringtone", "set-page-sound", ["tap Ringtone", "wait 700", "tap Dawn", "wait 300", "tap Back"], [r"Set \('ringtone', 'dawn'\)"]),
    ("a sound for texts", "set-page-sound", ["tap Text sound", "wait 700", "tap Wood"], [r"Set \('text_tone', 'wood'\)"]),
    ("an app may use mobile data again", "set-app-info-drive", ["tap Mobile data"],
     [r"pkexec \S*/kite-firewall-metered org.example.Drive on", r'firewall.json .*"wifi_only": \[\]']),
    ("an app loses its right to your files", "set-app-info-drive", ["tap Your files"],
     [r"flatpak override --user --nofilesystem=host --nofilesystem=home org.example.Drive"]),
    ("App Centre installs the app of the page", "store-app", ["tap Install"],
     [r"pkexec /usr/sbin/kite-storage ping", r"pkexec /usr/sbin/kite-storage flatpak-install --remote flathub \S*FieldNotes"]),
    ("App Centre uninstalls, once it was asked", "store-installed",
     ["tap Tides", "wait 900", "tap Uninstall", "wait 500", "tap Uninstall"],
     [r"pkexec /usr/sbin/kite-storage flatpak-remove org.example.Tides"]),
    ("a new kernel is written, once the way back was read", "set-updates-kernel",
     ["tap Write the new kernel", "wait 500", "tap Yes, write it"], [r"pkexec \S*/kite-kernel install"]),
    ("and the former one again", "set-page-updates",
     ["tap Kernel", "wait 800", "tap Go back to the former kernel", "wait 500", "tap Go back"], [r"pkexec \S*/kite-kernel back"]),
    ("KiteOS's own update", "store-updates", ["tap KiteOS"], [r"pkexec /usr/sbin/kite-storage ping", r"pkexec /usr/bin/kite-update\n"]),
    ("Update all", "store-updates", ["tap Update all"], [r"pkexec /usr/sbin/kite-storage update\n"]),
    ("a card is erased and set up, and no other disk", "store-card", ["tap Erase it and set it up"],
     [r"pkexec /usr/sbin/kite-storage setup /dev/sdy1 --format"]),
    ("the firewall goes off, once it was asked", "fw-overview", ["tap Firewall", "wait 500", "tap Turn off"],
     [r"kite-firewall-helper disable", r'firewall.json .*"enabled": false']),
    ("a blocked app is allowed on all networks", "fw-allow", ["tap On all networks"],
     [r"kite-firewall-helper allow tcp 22000 all Syncthing", r'firewall.json .*"22000"']),
    ("a network becomes public", "fw-networks", ["tap Office", "wait 500", "tap Public"],
     [r"kite-firewall-helper network 66666666-6666-4666-8666-666666666666 public"]),
    ("a port is opened by hand", "fw-add", ["tap Name", "type Garden camera", "tap Port", "type 8080", "tap UDP", "tap Allow"],
     [r"kite-firewall-helper allow udp 8080 private Garden camera", r'firewall.json .*"8080"']),
    ("ping is answered no more", "fw-settings", ["tap Answer ping"], [r"kite-firewall-helper option ping off"]),
    ("a task is ended", "tasks-processes", ["wait 3500", "tap nightjob", "wait 500", "tap End task"], [r"nightjob was asked to end"]),
    ("high contrast", "set-page-accessibility", ["tap High contrast"], [r"gtk-theme='HighContrast'"]),
    ("the text size", "set-text-size", ["drag 91 321 320 321"], [r"text-scaling-factor=1\.[4-6]"]),
    ("the look goes back", "set-page-appearance", ["wait 1500", "tap Dunes", "wait 500", "tap Reset the look", "wait 500", "tap Reset"],
     [r'"wallpaper": "[^"]*bloom.jpg"']),
    ("a printer that is only on the Wi-Fi is printed to first", "set-page-printers", ["wait 500", "tap Study LaserJet"],
     [r"lpoptions -d Study_LaserJet"]),
    ("a VPN is switched on with its row's switch", "set-page-vpn", ["tap Office"], [r"ActivateConnection \("]),
    ("the time zone", "set-page-datetime", ["tap Time zone", "wait 600", "tap Search for a city or country", "type Tokyo", "wait 400", "tap Tokyo (Asia)  ·  Asia/Tokyo"], [r"SetTimezone \('Asia/Tokyo'"]),
    ("the clock's twelve hours", "set-page-region", ["tap Time format", "wait 500", "tap 12-hour (1:00 pm)"], [r"clock-format='12h'"]),
    ("the screen goes off sooner", "set-page-display", ["tap Screen off after", "wait 500", "tap 30 seconds"],
     [r"SCREEN_OFF_ON_BATTERY=30"]),
    ("the power button does nothing", "set-page-battery", ["tap When I press the power button", "wait 500", "tap Do nothing"],
     [r"POWER_BUTTON=nothing"]),
    ("what the lock screen says", "set-page-notifications", ["tap On the lock screen", "wait 500", "tap Not at all"],
     [r"lock_notifications *= *none"]),
    ("an app's notifications", "set-page-notifications", ["tap Mail"], [r"off\tMail"]),
    ("dark mode", "set-page-appearance", ["tap Dark"], [r"theme_mode *= *dark"]),
    ("a wallpaper", "set-page-appearance", ["wait 1500", "tap Dunes"], [r'"wallpaper": "[^"]*dunes']),
    ("an accent of one's own", "set-page-appearance", ["tap Red"], [r'"accent": "#']),
    ("less movement", "set-page-gestures", ["tap Reduce motion"], [r"reduce_motion *= *true.*enable-animations=false"]),
    ("the screen turns with the phone", "set-page-sensors", ["tap Turn the screen with the phone"], [r"rotation_unlocked *= *true"]),
    ("the keyboard does not open by itself", "set-page-keyboard", ["tap Open it by itself"], [r"osk_auto *= *false"]),
    ("a network that costs money", "set-network-one", ["tap Save data here"], [r"Update2? .*'metered': 1"]),
    ("the network is forgotten, once it was asked", "set-network-one", ["tap Forget this network", "wait 500", "tap Forget"], [r"Delete"]),
    ("Wi-Fi goes off", "set-page-network", ["tap Wi-Fi"], [r"set WirelessEnabled False"]),
    ("a proxy, its second field too, with the keyboard up", "set-page-network",
     ["keyboard", "tap Proxy", "wait 600", "tap Use a proxy", "wait 500", "tap Manual", "wait 500", "tap Proxy server", "keyboard up",
      "type proxy.example", "wait 600", "tap Port", "wait 400", "tap Save"], [r"host='proxy.example'", r"port=8080"]),
    ("a proxy", "set-page-network", ["tap Proxy", "wait 600", "tap Use a proxy", "wait 500", "tap Manual", "wait 500",
                                     "tap Proxy server", "type proxy.example", "tap Save"], [r"host='proxy.example'"]),
    ("a word over the page's foot goes with its shadow", "set-page-about",
     ["see Memory", "wait 800", "remember", "tap Memory", "read copied", "wait 5500", "as before"], []),
    ("a form that grows shows what has come", "dialog-grows", ["read Harbour 3.jpg", "read out of reach"], []),
    ("a Wi-Fi with a page to fill in", "set-network-door", ["read Sign in", "read before it gives internet"], []),
    ("a Wi-Fi without internet says so, once that is known", "set-network-lost", ["read Connected", "wait 6000", "read Connected, no internet"], []),
    ("a form that is saved while the keyboard is up: the page has the whole screen again", "set-page-network",
     ["keyboard", "tap Proxy", "wait 600", "tap Use a proxy", "wait 500", "tap Manual", "wait 500", "tap Proxy server", "keyboard up",
      "type proxy.example", "wait 300", "tap Save", "whole"], [r"host='proxy.example'"]),
    ("the mobile network page lives through a restart of its service", "set-page-mobile",
     ["services stop", "wait 900", "services start", "wait 2500", "tap Network type", "wait 500", "tap 2G only"],
     [r"SetCurrentModes \(\(2, 0\),\)"]),
    ("the network page, too", "set-page-network",
     ["services stop", "wait 900", "services start", "wait 3500", "tap Lantern", "wait 600", "type maple-harbour", "tap Connect"],
     [r"AddAndActivateConnection2? .*maple-harbour"]),
    ("a page that takes another's place keeps its choices", "set-page-bluetooth",
     ["wait 1500", "run gapplication action org.kiteos.Settings open-page \"'sound'\"", "wait 2500", "tap Output device", "wait 600",
      "tap Buds Pro", "wait 300"], [r"set-default-sink bluez_output"]),
    ("the phone's name is a phone's", "set-page-bluetooth", ["tap This phone's name", "wait 600", "read Rename this phone"], []),
    ("and Bluetooth", "set-page-bluetooth", ["services stop", "wait 900", "services start", "wait 2500"],
     [r"set Discoverable True", r"set Discoverable True"]),
    ("and what decides about sleep", "set-battery-sleep", ["services stop", "wait 900", "services start", "wait 2500", "tap Rarely"],
     [r"SetSetting \('checkins', 'rarely'\)"]),
)
# The shell. (A fifth entry: what nobody may have asked for.)
NOTIFY = ("run gdbus call --session --dest org.freedesktop.Notifications --object-path /org/freedesktop/Notifications "
          "--method org.freedesktop.Notifications.Notify %s >/dev/null")
CASES += (
    ("the data tile, off: the modem stays on, or nobody could call", "shell-quick-live", ["tap Mobile data"],
     [r"Update2? .*'autoconnect': False.*'gsm'"], r"WwanEnabled"),
    ("a tile that goes away stays away", "shell-quick-live", ["tap Edit tiles", "wait 600", "tap Take Torch away", "tap Close"],
     [r"phone_tiles *= *wifi,bluetooth,data,dnd,rotate"]),
    ("night light by its tile, once it is among them", "shell-quick-live",
     ["tap Edit tiles", "wait 600", "tap Show Night light", "tap Close", "wait 900", "tap Night light, off"], [r"ENABLED=1"]),
    ("a tile's page in Settings", "shell-quick-live", ["long Do not disturb, off"], [r"ran kite-settings notifications"]),
    ("a hotspot that cannot start says why", "shell-quick-live", ["tap Hotspot, off", "read cannot share the Wi-Fi network"], [], r"Activate"),
    ("Enter in Start: what stands first, a setting", "shell-search-enter", ["tap Search apps", "type hotspot", "wait 900", "key KEY_ENTER"],
     [r"ran kite-settings hotspot"]),
    # each letter takes some of the apps away; the ones that stay move up into the gaps (one stood open, 27 December 2026)
    ("Start's search has no gap, whatever was typed before", "shell-search-enter",
     ["tap Search apps", "type c", "wait 400", "grid", "type a", "wait 400", "grid", "type l", "wait 900", "grid",
      "key KEY_BACKSPACE", "wait 400", "grid", "key KEY_BACKSPACE", "wait 900", "grid"], [r""]),
    ("a notification that has nothing to open opens its app", "shell-notes-live",
     [NOTIFY % "Mail 0 '' 'Three new' 'Words' [] \"{'desktop-entry': <'kite-mail'>}\" -- -1", "wait 900", "drag 200 84 200 84"], [r"ran true"]),
    ("an answer that is typed outlives the next message", "shell-notes-live",
     ["run gdbus monitor --session --dest org.kiteos.Shell >> $HOME/fake/asked.log 2>&1 &",
      NOTIFY % "WhatsApp 0 '' Rina 'Lunch?' \"['inline-reply', 'Reply']\" \"{'desktop-entry': <'whatsapp'>, 'x-kite-lasting': <true>}\" -- -1", "wait 900", "tap Reply",
      "wait 300", "type On my way", NOTIFY % "Mail 0 '' 'Newsletter' 'Kites' [] {} -- -1", "wait 900", "key KEY_ENTER"],
     [r"NotificationReplied .*'On my way'"], r"ActionInvoked"),
    ("a card's button is that button, and not the card", "shell-notes-live",
     ["run gdbus monitor --session --dest org.kiteos.Shell >> $HOME/fake/asked.log 2>&1 &",
      NOTIFY % "Mail 0 '' Ticket 'Friday' \"['default', '', 'archive', 'Archive']\" {} -- -1", "wait 900", "tap Archive"],
     [r"ActionInvoked .*'archive'"], r"'default'"),
    ("nor in the shade", "shell-shade-live",
     ["run gdbus monitor --session --dest org.kiteos.Shell >> $HOME/fake/asked.log 2>&1 &", "wait 300", "tap Mark as read"],
     [r"ActionInvoked .*'read'"], r"'default'"),
)
KEPT = ("kite/shell.ini", "kite/desktop.json", "kite/idle.conf", "kite/buttons.conf", "kite/notifications.conf", "kite/nightlight.conf",
        "glib-2.0/settings/keyfile")
RUNS = {"a task is ended": ["fake/bin/nightjob"]}            # what runs beside the app


def case(what):
    (name, screen, steps, wanted), media = what[:4], what in does_apps.CASES
    look = what[4] if media and len(what) > 4 else None         # where the effect is (does_apps.py)
    never = what[4] if not media and len(what) > 4 else None
    session = Session()
    try:
        source = SCREENS[screen]
        env = dict(prepared(session, source) if "setup" in source or not media else {}, **ENV.get(name, {}))
        if media:
            if "setup" not in source:
                session.settings("light", 1.0)
            does_apps.stand_ins(session.home, screen)
        fake = os.path.join(session.home, "fake")
        os.makedirs(fake, exist_ok=True)
        log = os.path.join(fake, "asked.log")
        for key, value in (("PATH", fake + "/bin:/usr/sbin:/usr/bin:/sbin:/bin"), ("KITE_FIREWALL_RUN", fake + "/firewall"),
                           ("KITE_NMCLI", fake + "/nmcli")):
            env.setdefault(key, value)
        open(log, "a", encoding="utf-8").close()
        if name in RUNS:
            session.start([os.path.join(session.home, *RUNS[name])])
        app = session.app(source["run"], env)
        app.front = source.get("window")
        app.quiet(int(source.get("settle", 0)))
        for line in source["steps"]:
            step(session, app, line)
        begun = os.path.getsize(log) if os.path.exists(log) and "Discoverable" not in "".join(wanted) and "Claim" not in "".join(wanted) else 0
        for line in steps:
            if line.startswith("run "):
                subprocess.run(line[4:].replace("$HOME", session.home), shell=True, check=True, env=session.env, cwd=session.home, timeout=20)
            elif line.startswith("read "):      # it says so, somewhere on the screen
                session.wait(lambda: any(line[5:] in (w.get("text") or "") for v in app.tree()["windows"] for w in v["widgets"]), 6,
                             "nothing says %r" % line[5:])
            elif line == "grid":                # the apps in sight stand in rows of four, without a gap
                spots = sorted((round(w["rect"][1] / 20), round((w["rect"][0] + w["rect"][2] / 2 - 4) // 88)) for v in app.tree()["windows"]
                               for w in v["widgets"] if w["type"].endswith("Cell") and w["shown"][3] > 0 and v["title"] == "kite-start")
                rows = [[c for y, c in spots if y == row] for row in sorted({y for y, _c in spots})]
                if not spots or any(row != list(range(len(row))) for row in rows) or any(len(row) < 4 for row in rows[:-1]):
                    raise RuntimeError("a gap: columns of each row %s" % rows)
            elif line == "services stop":       # as when they crash
                with open(os.path.join(fake, "services.pid"), encoding="ascii") as f:
                    os.kill(int(f.read()), signal.SIGKILL)
            elif line == "keyboard":            # the phone's own, as in a session
                session.keyboard()
            elif line == "keyboard up":
                session.wait(session.keyboard_top, 12, "no keyboard")
            elif line == "remember":            # what the screen looks like
                session.still()
                session.picture(os.path.join(session.dir, "before.png"))
            elif line == "as before":           # nothing is left of what has come and gone
                from PIL import Image, ImageChops
                session.picture(os.path.join(session.dir, "after.png"))
                one, two = (Image.open(os.path.join(session.dir, n)).convert("RGB").crop((0, 200, *Image.open(os.path.join(
                    session.dir, n)).size)) for n in ("before.png", "after.png"))
                left = ImageChops.difference(one, two).getbbox()
                if left:
                    raise RuntimeError("something is left on the screen at %s" % (left,))
            elif line == "whole":               # no keyboard, and the app has the whole screen again
                session.wait(lambda: session.keyboard_top() is None and any(
                    v.get("pid") == app.tree()["pid"] and v["geometry"]["height"] >= session.high - 1
                    for v in session.call("window-rules/list-views") if v.get("mapped")), 8, "the app is not as high as the screen: %s" % [
                        (v.get("app-id"), v["geometry"]) for v in session.call("window-rules/list-views") if v.get("mapped")])
            elif line == "front":               # another app comes in front of this one
                session.app("kite-mobile-gallery page").quiet()
            elif line.startswith("ask "):
                subprocess.run(line[4:], shell=True, check=True, env=session.env, stdout=session.log, stderr=session.log)
            elif line.startswith("over "):      # typed over what is chosen, as the keyboard does
                app.ask("type", text=line[5:], over=True)
                app.quiet()
            elif line == "services start":
                subprocess.run(source["setup"], shell=True, check=True, env=session.env, cwd=session.home, stdout=session.log,
                               stderr=session.log)
            else:
                step(session, app, line)
        end = time.monotonic() + 6
        while True:
            with open(log, encoding="utf-8") as f:
                f.seek(begun)
                asked = f.read()
            for name_ in KEPT:                  # what is kept in a file of the shell's, the desktop's or an app's
                try:
                    with open(os.path.join(session.home, ".config", name_), encoding="utf-8") as f:
                        asked += "%s\n%s\n" % (os.path.basename(name_), f.read())
                except OSError:
                    pass
            asked += kept(session.home)
            if never and re.search(never, asked):
                return name, "somebody asked for %s" % never, "\n".join(asked.splitlines()[-12:])
            if look == "screen":
                asked = "\n".join(w.get("text") or "" for v in app.tree()["windows"] for w in v["widgets"])
            elif look:
                shown = subprocess.run(look, shell=True, env=dict(session.env, **env), cwd=session.home, capture_output=True, text=True,
                                       timeout=20, errors="replace")
                asked = shown.stdout + shown.stderr
            if re.search(".*".join(wanted), asked, re.S):
                return name, "", ""
            if time.monotonic() > end:
                session.picture(os.path.join(sys.argv[1], "does-%s.png" % re.sub(r"\W+", "-", name)))
                return name, "nobody asked for %s" % " then ".join(wanted), "\n".join(
                    ["the last tap: " + getattr(app, "found", "none")] + asked.splitlines()[-12:])
            time.sleep(0.2)
    except Exception as e:
        try:
            session.picture(os.path.join(sys.argv[1], "does-%s.png" % re.sub(r"\W+", "-", name)))
        except Exception as wrong:
            print("no picture: %r" % wrong)
        return name, repr(e), "\n".join(session.log_text().splitlines()[-12:])
    finally:
        session.close()


SCREENS = {}


def main():
    make_look(("light", SILK))
    SCREENS.update({s["name"]: s for s in read_screens([]) + read_screens(["does", "files", "media", "tools"])})
    bad, words = 0, sys.argv[2:]
    times = int(words.pop()[1:]) if words and re.fullmatch(r"x\d+", words[-1]) else 1       # WORDS x30: what is only red now and then
    cases = [c for c in CASES + CALLS + does_apps.CASES if not words or any(w.lower() in (c[0] + " " + c[1]).lower() for w in words)] * times
    # Where the processor draws (GitHub), four at once keep the compositor busy for most of a second while a finger moves
    with concurrent.futures.ThreadPoolExecutor(4 if os.environ.get("KITE_TEST_GPU") else 2) as pool:
        said = list(zip(cases, pool.map(case, cases)))
    for what, (name, fault, more) in said:
        again = ""
        if fault and times == 1:                # once more, alone: a fault of ours is there then, too
            print("     %s: %s; once more, alone" % (name, fault), flush=True)
            name, fault, more = case(what)
            again = " (at the second try)"
        print("%s %s%s" % ("FAIL" if fault else "ok  ", name, ": " + fault if fault else again), flush=True)
        if fault:
            bad += 1
            print("\n".join("       " + line[:700] for line in more.splitlines()))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
