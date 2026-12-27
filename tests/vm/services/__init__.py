"""What the pages do with the real services behind them (phonevm.py ... services, or services:wifi,cards for some groups):
Wi-Fi, hotspot, VPN, Bluetooth, cards, SIM card and mobile data, printers and network folders, and the rest that no other
test has a service for. Every step is a finger on the phone's own page; its effect is looked for where it happens.

Not in the ordinary run: it takes an hour. gh workflow run image.yml --ref BRANCH -f only=services
Its phone has the stand-ins of setup.sh (KITE_SERVICES=1 for prepare.sh). docs/IMAGE.md, "The services"."""
import importlib
import os
import subprocess
import time

from .phone import Phone, SLOW, each

ACCOUNT, PIN = "robin", "730518"
GROUPS = ("wifi", "vpn", "hotspot", "bluetooth", "cards", "mobile", "shares", "rest", "keys")


def ready(vm, r):
    """A phone that somebody has set up already (the first start has its own test), signed in."""
    if not r.check("a phone for the services starts", vm.wait("pgrep -f /usr/lib/kite/setup/kite-setup$", "the first-start setup", 300)):
        return None
    vm.run("export NO_COLOR=1 TERM=dumb")
    apply = "/usr/lib/kite/setup/kite-setup-apply "
    code, text = vm.run("cd /; %stimezone Asia/Jakarta; %skeyboard gb; echo %s | %suser %s Robin && %sfinish %s" % (apply, apply, PIN, apply, ACCOUNT, apply, ACCOUNT), 240)
    r.check("with somebody's account", code == 0, text[-300:])
    vm.run("systemctl stop greetd; pkill -u _kitesetup; sleep 2; systemctl reset-failed; systemctl start greetd", 60)
    vm.wait("pgrep -f shell/kite-greeter$", "the login page", 120)
    time.sleep(12 * SLOW)
    home = "pgrep -u %s -f kite-mobile-shell$" % ACCOUNT
    for _again in range(2):
        vm.touch(180, 60)
        vm.pin(PIN, (84, 180, 276), (319, 407, 495, 583))
        if vm.wait(home, "Home", 120):
            break
    phone = Phone(vm, r, ACCOUNT, PIN)
    vm.wait(phone.user("kite-wf call kite-cover/state") + " | grep -q '\"active\": *false'", "the sign-in's picture gone", 90)
    end = time.time() + 60 * SLOW
    while time.time() < end and phone.state().get("base") != "home":
        time.sleep(2)
    # emulated, everything takes longer than a screen stays on
    vm.run("systemd-run --quiet --unit=kite-test-lit -p Restart=on-failure -p RestartSec=5 -p StartLimitIntervalSec=0 --uid=%s --setenv=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u %s)/bus python3 -c \""
           "from gi.repository import Gio, GLib; b = Gio.bus_get_sync(Gio.BusType.SESSION, None); b.call_sync('org.kiteos.Power1', '/org/kiteos/Power1', "
           "'org.kiteos.Power1', 'KeepScreenOn', GLib.Variant('(ss)', ('kite-settings', 'A test')), None, 0, -1, None); GLib.MainLoop().run()\"" % (ACCOUNT, ACCOUNT))
    r.check("somebody signs in, and the test can ask the shell what it shows", isinstance(phone.ask("words"), list), str(phone.ask("words"))[:300])
    phone.compositor = phone.out("pgrep -u %s -x wayfire" % ACCOUNT).split("\n")[0] or "0"
    vm.run("sysctl -q -w kernel.core_pattern=/var/tmp/core.%%e fs.suid_dumpable=2; prlimit --core=unlimited --pid %s" % phone.compositor)
    phone.shot("home")
    return phone


def run(vm_class, folder, out, r, which=""):
    groups = [g for g in which.split(",") if g] or list(GROUPS)
    disk = os.path.join(folder, "services.qcow2")
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b", os.path.join(folder, "disk.img"), disk], check=True)
    more = ["-device", "sdhci-pci,id=slot", "-drive", "if=none,id=sd0", "-device", "sd-card,drive=sd0"]     # a slot without a card in it
    began = time.time()
    vm = vm_class(folder, out, "services", disk=disk, more=more, keyboard=True)
    vm.folder = folder
    try:
        phone = ready(vm, r)
        if phone is None:
            return
        print("     ready after %d s" % (time.time() - began), flush=True)
        code, text = phone.world("air", 240)
        r.check("a router, its networks and somebody else's device are around it", code == 0 and phone.ok("ip netns exec router ip link show office | grep -q LOWER_UP"),
                text[-300:] + phone.out("ip netns exec router ip -br link; systemctl status kite-test-hostapd --no-pager | tail -n 12; rfkill"))
        for name in groups:
            print("== " + name, flush=True)
            started = time.time()
            module = importlib.import_module("." + name, __name__)
            each(phone, module.TESTS)
            if not alive(phone):
                break
            phone.go_home()
            r.check("%s: the shell still runs, and nothing has failed" % name, phone.ok("pgrep -u %s -f kite-mobile-shell$" % ACCOUNT) and
                    not phone.out("systemctl --failed --no-legend --plain | grep -v kite-test"), phone.out("systemctl --failed --no-legend --plain"))
            print("== %s took %d s" % (name, time.time() - started), flush=True)
        faults(vm, r)
        vm.off()
    finally:
        if vm.process.poll() is None:
            vm.kill()
        os.unlink(disk)


def faults(vm, r):
    _code, text = vm.run("cat /home/%s/.cache/kite/shell.log /home/%s/.local/state/kite/session.log; journalctl -b --no-pager -o cat _UID=$(id -u %s)" % (
        ACCOUNT, ACCOUNT, ACCOUNT), 60)
    lines = text.splitlines()
    found = [i for i, v in enumerate(lines) if "Traceback (most recent call last)" in v and not any("'KeepScreenOn'" in l for l in lines[i:i + 6])]      # (this test's own)
    r.check("no program had an exception", not found, "%d" % len(found))
    if found:
        r.note("Exceptions", "\n----\n".join("\n".join(lines[max(0, i - 2):i + 24]) for i in found[:12]))
    r.note("Errors in the journal", vm.run("journalctl -b --no-pager -q -p err -o short-monotonic | grep -v kite-test | tail -n 60", 60)[1])
