"""What no other test had together: X11 programs and the background's rules, the browser that KiteOS has paused and a link, the
switches that another part of the system follows (battery's percentage, the index, backups), a battery that runs low."""
import json
import time

from .phone import SLOW, card


def app(phone, name):
    """What org.kiteos.Life1 says of the app NAME."""
    text = phone.out(phone.user("busctl --user --json=short call org.kiteos.Life1 /org/kiteos/Life1 org.kiteos.Life1 GetApp s %s" % name))
    try:
        return {k: v["data"] for k, v in json.loads(text)["data"][0].items()}
    except (ValueError, KeyError, IndexError):
        return {"state": text[-200:]}


def becomes(phone, name, state, limit=60):
    end = time.time() + limit * SLOW
    while time.time() < end:
        now = app(phone, name)
        if now.get("state") == state:
            return True
        time.sleep(2)
    return False


def from_start(phone, name):
    """Found and tapped in Start."""
    phone.go_home()
    phone.run(phone.user("kite-shell-action start"), 20)
    time.sleep(3 * SLOW)
    phone.tap("Search", 2)
    phone.type(name)
    phone.tap(name, 5)


def launch(phone, desktop):
    """As Start does it."""
    phone.run("cat > /run/kite-test/open.py <<'E'\nimport sys\nfrom gi.repository import Gio\nsys.path.insert(0, '/usr/lib/kite/shell')\nfrom kiteshell import appscope\n"
              "info = Gio.DesktopAppInfo.new(sys.argv[1])\ninfo.launch([], appscope.launch_context(info))\nE")
    phone.run(phone.user("setsid -w python3 /run/kite-test/open.py %s.desktop" % desktop), 40)


def x11(phone):
    phone.run("printf '[Desktop Entry]\\nType=Application\\nName=Old Clock\\nExec=xclock -update 1\\nIcon=clock\\n' > /usr/share/applications/oldclock.desktop; "
              "printf '[Desktop Entry]\\nType=Application\\nName=Old Terminal\\nExec=xterm -e sh -c \"while :; do date +%%s > /tmp/xterm-alive; sleep 1; done\"\\nIcon=utilities-terminal\\n' > /usr/share/applications/oldterm.desktop")
    phone.go_home()
    launch(phone, "oldclock")
    ok = phone.until(phone.user("kite-wf call kite-mobile/state") + " | grep -q '\"base\": *\"app\"'", "the X11 program", 60)
    time.sleep(3 * SLOW)
    phone.shot("x11")
    phone.check("an X11 program opens as a page of its own", ok, phone.state())
    phone.check("KiteOS knows which app it is", app(phone, "oldclock").get("state") == "open", app(phone, "oldclock"))
    phone.go_home()
    ok = becomes(phone, "oldclock", "paused", 40)
    pid = phone.out("pgrep -n xclock")
    before = phone.out("cut -d' ' -f14,15 /proc/%s/stat" % pid)
    time.sleep(6)
    phone.check("out of sight it is paused like any other, and does nothing", ok and before == phone.out("cut -d' ' -f14,15 /proc/%s/stat" % pid) and
                "frozen 1" in phone.out("cat /sys/fs/cgroup$(cut -d: -f3 /proc/%s/cgroup)/cgroup.events" % pid), app(phone, "oldclock"))
    phone.check("Xwayland, which they share, is not", phone.ok("pgrep Xwayland && ! grep -q 'frozen 1' /sys/fs/cgroup$(cut -d: -f3 /proc/$(pgrep -n Xwayland)/cgroup)/cgroup.events"))
    launch(phone, "oldterm")
    time.sleep(6 * SLOW)
    phone.check("another one starts while the first is paused", app(phone, "oldterm").get("state") == "open", app(phone, "oldterm"))
    phone.shot("x11-second")
    phone.run(phone.user("kite-shell-action task-view"), 30)
    time.sleep(4 * SLOW)
    phone.shot("x11-task-view")
    phone.go_home()
    phone.run("echo x | tee /dev/null")
    ok = becomes(phone, "oldterm", "running", 30) or app(phone, "oldterm").get("state")
    phone.r.note("An X11 terminal with a command, out of sight", str(app(phone, "oldterm")))
    from_start(phone, "Old Clock")
    phone.check("the first one goes on when it comes back", becomes(phone, "oldclock", "open", 30), app(phone, "oldclock"))
    phone.check("and is not started a second time", phone.out("pgrep -c xclock") == "1", phone.out("pgrep -a xclock"))
    phone.run(phone.user("busctl --user call org.kiteos.Life1 /org/kiteos/Life1 org.kiteos.Life1 CloseAll"), 30)
    phone.check("Close all closes it, and leaves the terminal that has work to do", phone.until("! pgrep xclock", "its end", 30) and phone.ok("pgrep xterm"), phone.out("pgrep -a 'xclock|xterm'"))
    phone.run(phone.user("kite-shell-action notifications"), 20)
    time.sleep(2 * SLOW)
    phone.tap("Stop", 3)
    phone.check("which the shade's Stop ends", phone.until("! pgrep xterm", "its end", 30), phone.out("pgrep -a xterm"))
    phone.run(phone.user("kite-shell-action close-popups"), 20)


def a_link_for_a_paused_browser(phone):
    www = "http://192.168.77.1:8000/"
    phone.run("for n in one two; do echo \"<title>Page $n</title><h1>Page $n</h1>\" > /run/kite-test/www/$n.html; done")
    if not phone.ok("nmcli -t -f NAME,TYPE,STATE con show --active | grep -q :802-11-wireless:activated"):
        phone.run("nmcli --wait 60 dev wifi connect Harbour password mapleharbour", 90)
    seen = "journalctl -b --no-pager -u kite-test-www | grep -q 'GET /%s.html'"
    launch(phone, "org.kiteos.Browser")
    time.sleep(10 * SLOW)
    phone.run(phone.user("setsid -f xdg-open %sone.html >/dev/null 2>&1" % www), 30)
    phone.check("a link opens in the browser", phone.until(seen % "one", "page one", 60), phone.out("journalctl -b --no-pager -u kite-test-www | tail -n 4"))
    phone.go_home()
    ok = becomes(phone, "org.kiteos.Browser", "paused", 60)
    phone.check("left alone the browser is paused", ok, app(phone, "org.kiteos.Browser"))
    phone.run(phone.user("setsid -f xdg-open %stwo.html >/dev/null 2>&1" % www), 30)
    phone.check("a link from elsewhere wakes it, and the page comes", phone.until(seen % "two", "page two", 40), app(phone, "org.kiteos.Browser"))
    phone.check("and it is in front", phone.until(phone.user("kite-wf call kite-mobile/state") + " | grep -q '\"base\": *\"app\"'", "the browser", 20), phone.state())
    phone.shot("browser-link")


def the_battery(phone):
    """The status bar and its switch on one screen; then a battery that runs low, by a driver that pretends (test_power)."""
    phone.run("modprobe test_power; p=/sys/module/test_power/parameters; echo on > $p/ac_online; echo 57 > $p/battery_capacity; echo charging > $p/battery_status")
    phone.settings("battery")
    ok = False
    for _i in range(20):
        ok = "57%" in phone.ask("bar")
        if ok:
            break
        time.sleep(3)
    phone.shot("battery")
    phone.check("the status bar has the battery's percentage", ok, phone.ask("bar"))
    phone.tap("Show battery percentage", 3)
    phone.check("without it when the switch is off", "57%" not in phone.ask("bar"), phone.ask("bar"))
    phone.shot("battery-no-percent")
    phone.tap("Show battery percentage", 3)
    phone.check("and with it again", "57%" in phone.ask("bar"), phone.ask("bar"))
    phone.run("p=/sys/module/test_power/parameters; echo off > $p/ac_online; echo discharging > $p/battery_status; echo 19 > $p/battery_capacity")
    time.sleep(35)
    phone.go_home()
    phone.run(phone.user("kite-shell-action notifications"), 20)
    time.sleep(3 * SLOW)
    phone.check("at 19 per cent the phone says so", phone.see("19 % left", limit=60), " | ".join(phone.words())[:300] + phone.out("upower -d | grep -iE 'percentage|state|warning'"))
    phone.shot("battery-low")
    phone.tap("Battery saver", 3)
    phone.check("and its button switches Battery saver on", phone.until("grep -q saving /run/kite/power", "Battery saver", 30), phone.out("cat /run/kite/power"))
    phone.run("p=/sys/module/test_power/parameters; echo 9 > $p/battery_capacity")
    time.sleep(20)
    phone.run("p=/sys/module/test_power/parameters; echo on > $p/ac_online; echo charging > $p/battery_status; echo 80 > $p/battery_capacity")
    phone.check("on the charger Battery saver ends", phone.until("! grep -q saving /run/kite/power", "the end of it", 60),
                phone.out("journalctl -b --no-pager -u kite-power -o short-monotonic | tail -n 8 | cut -c1-160; cat /run/kite/power /sys/class/power_supply/*/status; upower -d | grep -E 'state|percentage|on-battery'"))
    phone.check("and the card goes", phone.gone("% left", 30), " | ".join(phone.words())[:400] + phone.out("upower -d | grep -E 'state|percentage'"))
    phone.run(phone.user("kite-shell-action close-popups"), 20)


def the_index(phone):
    phone.run("printf 'The lighthouse keeper counts the gulls\\n' > {0}/Documents/Log.txt; chown {1}: {0}/Documents/Log.txt".format(phone.home, phone.account))

    def found(words, name, limit=90):
        phone.go_home()
        phone.run(phone.user("kite-shell-action start"), 20)
        time.sleep(3 * SLOW)
        phone.tap("Search", 2)
        phone.type(words)
        got = phone.see(name, limit=limit)
        phone.shot("search-" + words)
        phone.go_home()
        return got
    phone.check("Start's search finds a file by the words in it", found("gulls", "Log.txt"), phone.out(phone.user("tracker3 daemon 2>/dev/null || localsearch daemon"), 60)[-300:])
    phone.settings("search")
    phone.tap("Index files for search", 3)
    phone.check("switched off, nothing looks through the files any more", phone.until("! pgrep -u %s -f 'tracker-miner|localsearch'" % phone.account, "its end", 40),
                phone.out("pgrep -af 'tracker|localsearch'"))
    phone.check("and it is not found", not found("gulls", "Log.txt", 8))
    phone.settings("search")
    phone.tap("Index files for search", 3)
    phone.check("on again it is", found("gulls", "Log.txt", 120))


def backups(phone):
    """Back up now, and by itself when the card is put in: the shell follows the switch of Settings."""
    from . import cards
    path = card(phone.vm, phone.vm.folder, "backup", 512)
    phone.run("modprobe sdhci-pci; modprobe mmc_block")
    cards.put_in(phone, path)
    phone.run("printf 'label: dos\\n,,\\n' | sfdisk -q /dev/mmcblk0; udevadm settle; mkfs.ext4 -q -F -L Attic /dev/mmcblk0p1; mount /dev/mmcblk0p1 /mnt; chmod 777 /mnt; umount /mnt", 60)
    cards.pull_out(phone)
    cards.put_in(phone, path)
    if not cards.opened(phone, "/dev/mmcblk0p1", 20):       # (GVfs: later than five seconds after the card)
        cards.files_home(phone)
        phone.tap("Attic", 4)
        cards.opened(phone, "/dev/mmcblk0p1")
    phone.settings("backup")
    phone.shot("backup")
    phone.tap("Back up to", 2)
    phone.tap("Attic", 3)
    phone.tap("Back up now", 3)
    done = "find \"%s\" -name Log.txt | grep -q ." % (cards.AT % "/dev/mmcblk0p1")
    phone.check("Back up now copies the person's files to the card", phone.until(done, "the backup", 180), " | ".join(phone.words())[:300] + phone.out(cards.OPEN))
    phone.until("! pgrep -f kite-backup", "its end", 60)
    phone.shot("backup-done")
    phone.check("the page has it", phone.see("today", "just now", "minute", limit=30), " | ".join(phone.words())[:400])
    cards.pull_out(phone)
    count = "ls -d \"%s\"/*/* 2>/dev/null | wc -l" % (cards.AT % "/dev/mmcblk0p1")
    # the last one was two days ago
    phone.run("timedatectl set-ntp false; date -s '+2 days'")
    cards.put_in(phone, path)
    cards.opened(phone, "/dev/mmcblk0p1")
    before = phone.out(count)
    phone.check("two days later a backup starts by itself when the card is put in", phone.until("pgrep -f kite-backup || [ \"$(%s)\" != \"%s\" ]" % (count, before), "a backup by itself", 180),
                phone.out(count) + " | " + before)
    phone.until("! pgrep -f kite-backup", "its end", 120)
    phone.settings("backup")
    phone.tap("Automatically", 3)
    phone.check("the switch is kept", "\"auto\": false" in phone.out("cat %s/.config/kite/backup.json" % phone.home), phone.out("cat %s/.config/kite/backup.json" % phone.home))
    phone.tap("Restore files", 6)
    phone.shot("backup-restore")
    phone.check("Restore files opens the newest one", "iles" in phone.state().get("app_id", ""), phone.state())
    phone.run("timedatectl set-ntp true; date -s '-2 days'")


TESTS = (x11, a_link_for_a_paused_browser, the_battery, the_index, backups)
