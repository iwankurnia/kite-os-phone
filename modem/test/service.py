#!/usr/bin/python3
"""KiteOS's service for calls and texts (kite-callsd) over the real ModemManager,
the daemon and the driver, inside user-mode Linux: service.py first|again SMS-FILE
Started by inside.sh, which has the simulated modem call and write."""
import os
import sqlite3
import subprocess
import sys
import time

from gi.repository import Gio, GLib

NAME, PATH = "org.kiteos.Calls1", "/org/kiteos/Calls1"
DO = "/sys/module/samsung_sipc/parameters/sim"
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)


def get(name):
    return bus.call_sync(NAME, PATH, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (NAME, name)), None, 0, 20000,
                         None).unpack()[0]


def do(method, kind=None, *args):
    answer = bus.call_sync(NAME, PATH, NAME, method, GLib.Variant(kind, args) if kind else None, None, 0, 60000, None)
    return answer.unpack() if answer else None


def until(what, ready, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        try:
            found = ready()
        except GLib.Error as e:
            found, last = None, e.message
            print(last)
        if found:
            print("ok: the service: %s" % what, flush=True)
            return found
        time.sleep(0.2)
    print("Line %s\nCalls %s" % (get("Line"), get("Calls")))
    subprocess.run(["tail", "-40", "/run/calls.log"])
    sys.exit("the service: " + what)


def modem_does(what):
    with open(DO, "w") as f:
        f.write(what)


def texts():
    db = sqlite3.connect("file:/run/home/.local/share/kite/calls/phone.db?mode=ro", uri=True)
    return db.execute("SELECT out, text, state, modem FROM texts ORDER BY id").fetchall()


def left():
    return subprocess.run("mmcli -m any --messaging-list-sms", shell=True, stdout=subprocess.PIPE, text=True).stdout


until("the line is ready", lambda: get("Line")["calls"], 60)
before = len(texts())
modem_does("sms")
until("a text is kept", lambda: len(texts()) == before + 1 and not texts()[-1][0])
until("and the modem has forgotten it", lambda: "(received)" not in left() and texts()[-1][3] is None)
number, = do("SendText", "(ss)", "+99000000001", "Hello from the service, é €")
until("a text is sent", lambda: texts()[-1][2] == "sent")
modem_does("call")
call = until("it rings", lambda: next((c for c in get("Calls") if c["ringing"]), None))
do("Answer", "(us)", call["id"], "")
until("the call is taken", lambda: any(c["state"] == "active" for c in get("Calls")))
if sys.argv[1] == "first":
    do("HangUp", "(u)", call["id"])
else:
    # a second caller: the first one is held, they change places, and each ends alone
    def states():
        return {c["number"][-1]: c["state"] for c in get("Calls") if c["state"] != "ended"}
    modem_does("second")
    second = until("somebody else calls", lambda: next((c for c in get("Calls") if c["state"] == "waiting" and c["ringing"]), None))
    if not second["number"].endswith("99900000003"):
        sys.exit("the second caller has no number")
    do("Answer", "(us)", second["id"], "hold")
    until("the first is held, the second taken", lambda: states() == {"2": "held", "3": "active"})
    time.sleep(5)                                       # ModemManager reads the list every two seconds: it stays so
    until("and it stays so", lambda: states() == {"2": "held", "3": "active"})
    do("Hold")
    until("they change places", lambda: states() == {"2": "active", "3": "held"})
    do("Hold")
    until("and back", lambda: states() == {"2": "held", "3": "active"})
    modem_does("end")                                   # the second caller has said all
    until("the second ends, the first is still there", lambda: states() == {"2": "held"})
    do("Hold")
    until("and is taken back", lambda: states() == {"2": "active"})
    modem_does("second")
    second = until("he calls once more", lambda: next((c for c in get("Calls") if c["state"] == "waiting"), None))
    do("Answer", "(us)", second["id"], "end")
    until("taken in the place of the first", lambda: states() == {"3": "active"})
    modem_does("end")                                   # the other side
until("and is over", lambda: all(c["state"] == "ended" for c in get("Calls")))
db = sqlite3.connect("file:/run/home/.local/share/kite/calls/phone.db?mode=ro", uri=True)
result = db.execute("SELECT result FROM calls ORDER BY id DESC LIMIT 1").fetchone()[0]
if result != "answered":
    sys.exit("the log says %s" % result)
if sys.argv[1] == "first":
    call, = do("Dial", "(sa{sv})", "+99000000002", {})
    until("a call goes out", lambda: any(c["id"] == call and c["state"] in ("dialling", "ringing out", "active") for c in get("Calls")))
    do("HangUp", "(u)", call)
    until("and is ended", lambda: not any(c["id"] == call and c["state"] != "ended" for c in get("Calls")))
if os.path.getsize("/run/calls.log") and "Traceback" in open("/run/calls.log").read():
    subprocess.run(["cat", "/run/calls.log"])
    sys.exit("the service complained")
