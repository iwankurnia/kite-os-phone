"""The real lock screen and the real sign-in on a phone, with a finger: kite-lock
over the compositor's lock protocol and PAM, kite-greeter with a greetd made
of forty lines. What the pictures cannot tell: that one gets in, and nobody else."""
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import inside  # noqa: E402

PIN = "204118"                  # lay-over.sh gives it to the account the tests run as
KEYS = {str(d + 1): (84 + 96 * (d % 3), 319 + 88 * (d // 3)) for d in range(9)}
KEYS["0"] = (180, 583)


def type_pin(s, digits):
    for digit in digits:
        s.tap(*KEYS[digit])
        time.sleep(.12)


def start(theme="light"):
    s = inside.Session()
    s.settings(theme, 1.0)
    os.makedirs(s.home + "/.config/kite", exist_ok=True)
    with open(s.home + "/.config/kite/pin", "w", encoding="ascii") as f:
        f.write("6\n")
    return s


def seen(path, x, y, width, height):
    """Something is written there: light and dark in one place (logical units)."""
    from PIL import Image
    with Image.open(path) as picture:
        low, high = picture.convert("L").crop([v * 3 for v in (x, y, x + width, y + height)]).getextrema()
    return high - low > 90


def keep_log(s, out, name):
    text = s.log_text()
    with open(os.path.join(out, name + ".txt"), "w", encoding="utf-8") as f:
        f.write(text)
    if "Traceback" in text:
        print(text[text.index("Traceback"):][:1500], flush=True)
    return text


PILE = 200                      # MB more than when the lock screen came up. It was a gigabyte while a PIN was typed: every frame was
                                # copied to the graphics chip whole, and no copy was given back (kite-damage)


def shared():
    """MB of shared memory in this container, an Intel chip's buffers among it; None where nobody counts it."""
    try:
        with open("/sys/fs/cgroup/memory.stat", encoding="ascii") as f:
            return next(int(line.split()[1]) >> 20 for line in f if line.startswith("shmem "))
    except (OSError, StopIteration):
        return None


def size(s):
    """MB of the compositor (its own and shared), and of all in this container."""
    def mb(path, key):
        try:
            with open(path, encoding="ascii") as f:
                return next(int(line.split()[1]) for line in f if line.startswith(key))
        except (OSError, StopIteration):
            return -1
    try:
        with open("/sys/fs/cgroup/memory.current", encoding="ascii") as f:
            whole = int(f.read()) >> 20
    except OSError:
        whole = -1
    kinds, largest = {}, []
    try:
        with open("/sys/fs/cgroup/memory.stat", encoding="ascii") as f:
            kinds = {k: int(v) >> 20 for k, v in (line.split() for line in f) if k in ("anon", "file", "shmem", "kernel")}
    except OSError:
        pass
    for pid in filter(str.isdigit, os.listdir("/proc")):
        largest.append((mb("/proc/%s/status" % pid, "VmRSS") >> 10, pid, name_of(pid)))
    return "compositor %d MB, all %d MB %s, %s, largest %s" % (
        mb("/proc/%d/status" % s.wayfire.pid, "VmRSS") >> 10, whole, kinds, s.wayfire.poll(), sorted(largest, reverse=True)[:4])


def name_of(pid):
    try:
        with open("/proc/%s/cmdline" % pid, "rb") as f:
            return f.read().replace(b"\0", b" ").decode(errors="replace")[:60]
    except OSError:
        return "?"


def lock(out, check):
    s = start()
    lock = s.start(["python3", "-X", "faulthandler", "/usr/lib/kite/shell/kite-lock", "--foreground"])

    pile = []

    def shot(name):
        pile.append(shared())
        print("     %s: %s" % (name, size(s)), flush=True)
        s.picture(os.path.join(out, "lock-%s.png" % name))
    try:
        time.sleep(4)
        check("the lock screen stands", lock.poll() is None, str(lock.poll()))
        shot("1-front")
        check("its clock can be seen, nothing lies over it", seen(out + "/lock-1-front.png", 100, 85, 160, 55))
        s.drag(180, 560, 180, 200, 180)
        time.sleep(.8)
        shot("2-pin")
        check("and the keys for the PIN", seen(out + "/lock-2-pin.png", 60, 290, 240, 60))
        type_pin(s, "000000")
        time.sleep(3.5)                         # PAM takes its two seconds
        shot("3-wrong")
        check("a wrong PIN does not open it", lock.poll() is None, str(lock.poll()))
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.kiteos.Lock", "--object-path", "/org/kiteos/Lock", "--method",
                        "org.gtk.Actions.Activate", "power-menu", "[]", "{}"], env=s.env, stdout=subprocess.DEVNULL)
        time.sleep(.6)
        shot("4-power")
        s.tap(180, 672)                         # Cancel
        time.sleep(.6)
        s.drag(180, 560, 180, 200, 180)
        time.sleep(.6)
        type_pin(s, PIN)
        end = time.monotonic() + 10
        while lock.poll() is None and time.monotonic() < end:
            time.sleep(.1)
        if lock.poll() is None:                 # where it stands, into the log
            shot("5-stays")
            lock.send_signal(6)
            time.sleep(1)
            print("     the lock stays: %s" % " | ".join(line.strip() for line in s.log_text().splitlines() if line.startswith("  File")), flush=True)
        if s.wayfire.poll() is not None:
            print("     the compositor has gone: %s" % s.wayfire.poll(), flush=True)
        shot("5-open")
        check("the right PIN opens it", lock.poll() == 0, str(lock.poll()))
        if None not in pile:
            check("its pictures do not pile up on the graphics chip", max(pile) <= pile[0] + PILE, "MB: %s" % pile)
    finally:
        check("nothing went wrong in the lock screen", "Traceback" not in keep_log(s, out, "lock"))
        s.close()


class Greetd(threading.Thread):
    """greetd's side of greetd-ipc(7), for one account."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.asked, self.started = [], None
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(path)
        self.server.listen(4)

    def run(self):
        while True:
            conn, _ = self.server.accept()
            threading.Thread(target=self.serve, args=(conn,), daemon=True).start()

    def serve(self, conn):
        stream = conn.makefile("rwb")
        while True:
            head = stream.read(4)
            if len(head) < 4:
                return
            said = json.loads(stream.read(struct.unpack("=I", head)[0]))
            kind = said["type"]
            answer = {"type": "success"}
            if kind == "create_session":
                self.asked.append(said["username"])
                answer = {"type": "auth_message", "auth_message_type": "secret", "auth_message": "Password: "}
            elif kind == "post_auth_message_response" and said.get("response") != PIN:
                answer = {"type": "error", "error_type": "auth_error", "description": "no"}
            elif kind == "start_session":
                self.started = said.get("cmd")
            text = json.dumps(answer).encode()
            stream.write(struct.pack("=I", len(text)) + text)
            stream.flush()


def sign_in(out, check):
    s = start("dark")
    path = os.path.join(s.dir, "greetd.sock")
    greetd = Greetd(path)
    greetd.start()
    page = s.start(["/usr/lib/kite/shell/kite-greeter", "--window"], GREETD_SOCK=path)

    def shot(name):
        s.picture(os.path.join(out, "sign-in-%s.png" % name))
    try:
        end = time.monotonic() + 40             # (six seconds were too few for a laptop with other work, once)
        while not greetd.asked and page.poll() is None and time.monotonic() < end:
            time.sleep(.1)
        time.sleep(2)
        check("the sign-in stands", page.poll() is None and greetd.asked[:1] == ["kite"], "%s %s" % (page.poll(), greetd.asked))
        shot("1-pin")
        type_pin(s, "111111")
        time.sleep(1.2)
        shot("2-wrong")
        check("a wrong PIN starts nothing", greetd.started is None)
        type_pin(s, PIN)
        end = time.monotonic() + 8
        while greetd.started is None and time.monotonic() < end:
            time.sleep(.1)
        shot("3-in")
        check("the right PIN starts the session", bool(greetd.started), str(greetd.started))
    finally:
        check("nothing went wrong in the sign-in", "Traceback" not in keep_log(s, out, "sign-in"))
        s.close()


RECORD = """#!/usr/bin/python3
import json, sys
with open(%r, "a") as f:
    f.write(json.dumps([sys.argv[1:], sys.stdin.read().strip()]) + "\\n")
"""
# nmcli: one network, joined once the helper was asked to
NMCLI = """#!/bin/sh
grep -q '"wifi"' %r 2>/dev/null && in=x || in=
case "$*" in
    *SSID*) echo "${in:+*}:80:WPA2:Home Wi-Fi" ;;
    *) echo "wlan0:wifi:${in:+connected}:${in:+Home Wi-Fi}" ;;
esac
"""


def first_start(out, check):
    """The first start from "Start" to a session: a network with a password, no
    SIM card; what root would do is written down instead."""
    s = start()
    path, record, helper = (os.path.join(s.dir, n) for n in ("greetd.sock", "record", "helper"))
    with open(helper, "w", encoding="utf-8") as f:
        f.write(RECORD % record)
    nmcli = os.path.join(s.dir, "nmcli")
    with open(nmcli, "w", encoding="utf-8") as f:
        f.write(NMCLI % record)
    os.chmod(nmcli, 0o755)
    greetd = Greetd(path)
    greetd.start()
    s.env.update(KITE_SETUP_NMCLI=nmcli, GREETD_SOCK=path, KITE_SETUP_STATE=s.home + "/state.json",
                 KITE_SCALE="true", KITE_SETUP_HELPER="python3 " + helper)
    app = inside.App(s, "/usr/lib/kite/setup/kite-setup", {})
    number = [0]

    def go(line, wait=.7):
        if line.startswith("pin "):
            for digit in line[4:]:
                s.tap(*app.find(digit))
                time.sleep(.12)
        else:
            inside.step(s, app, line)
        time.sleep(wait)
        number[0] += 1
        s.picture(os.path.join(out, "first-%02d.png" % number[0]))

    def clear_of_keyboard(what):
        seen = [w["shown"] for v in app.tree()["windows"] for w in v["widgets"] if w["type"] == "Entry" and w["shown"][3] > 0]
        check("%s stands clear of the keyboard" % what, bool(seen) and any(y > 40 and h >= 48 and y + h < 540 for _x, y, _w, h in seen),
              str(seen))
    try:
        time.sleep(2)
        go("tap Accessibility", 1)
        go("tap Less movement", .5)
        go("tap Close", .8)
        go("tap Start", 1.5)
        go("tap Home Wi-Fi", 1)
        clear_of_keyboard("the Wi-Fi password's field")
        go("type kite-kite", .5)
        go("tap Connect", 2)
        go("tap Next", 1)
        go("tap Name", .8)
        go("type sam", .5)
        clear_of_keyboard("the name's field")
        go("tap Next", 1)
        go("pin 123456", .8)                    # too easy: refused
        go("pin " + PIN, .8)
        go("pin " + PIN, 1.5)
        go("tap Next", .8)                      # battery
        if any(w.get("text") == "Get some apps" for v in app.tree()["windows"] for w in v["widgets"]):
            go("tap Next", .8)                  # only where a part of KiteOS is missing
        go("tap Next", .8)                      # stay safe
        s.tap(*app.find("Start using KiteOS"))
        time.sleep(1.2)
        s.picture(os.path.join(out, "first-99.png"))
        end = time.monotonic() + 8
        while greetd.started is None and time.monotonic() < end:
            time.sleep(.1)
        with open(record, encoding="utf-8") as f:
            asked = [json.loads(line) for line in f]
        words = [a[0] for a in asked]
        check("the first start makes the account", ["user", "sam", "sam"] in words, str(words))
        check("joins the network", ["wifi", "Home Wi-Fi", "wpa-psk"] in words, str(words[:2]))
        check("with the PIN on its input alone", [a[1] for a in asked if a[0][0] == "user"] == [PIN] and
              not any(PIN in " ".join(w) for w in words))
        check("and ends", any(w[:1] == ["finish"] for w in words) and any(w[:1] == ["choices"] for w in words), str(words))
        choices = next((w[1:] for w in words if w[:1] == ["choices"]), [])
        check("what was chosen goes along", "calm=on" in choices and "large-text=off" in choices and ["keyboard", "gb"] in words, str(words))
        check("in a session of that account", greetd.asked[-1:] == ["sam"] and bool(greetd.started),
              "%s %s" % (greetd.asked, greetd.started))
        with open(s.home + "/state.json", encoding="utf-8") as f:
            check("the PIN is not written down", PIN not in f.read())
    finally:
        check("nothing went wrong in the first start", "Traceback" not in keep_log(s, out, "first"))
        s.close()


def both(out, check):
    for part in (lock, sign_in, first_start):
        try:
            part(out, check)
        except Exception as e:
            check("%s: %s: %s" % (part.__name__, type(e).__name__, e), False)


def main():
    """tools/local run OUT --locks [TIMES]: the lock screen alone, again and again."""
    out, failed = sys.argv[1], []

    def check(name, true, more=""):
        print("%s %s %s" % ("ok  " if true else "FAIL", name, more), flush=True)
        if not true:
            failed.append(name)
    for _i in range(int(sys.argv[2]) if len(sys.argv) > 2 else 10):
        lock(out, check)
    print("%d failed" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
