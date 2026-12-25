#!/usr/bin/python3
"""Does a control do what it says? does.py OUT: taps through pages of Settings as a finger would and
reads what the made-up services of data/phone.py were asked for (HOME/fake/asked.log).

Many of these go through a form, a page of its own over the one that asks: what the asking page needs
for the answer must still be there when it comes."""
import concurrent.futures
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from inside import SILK, Session, make_look, read_screens, step  # noqa: E402
from soak import prepared  # noqa: E402

CASES = (                       # (name, screen whose data and program it has, steps, what must have been asked, in this order)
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
     ["tap Enter the PIN", "wait 600", "type 2468", "tap Unlock"], [r"SendPin \('2468',\)"]),
    ("the network type", "set-page-mobile", ["tap Network type", "wait 500", "tap 2G only"], [r"SetCurrentModes \(\(2, 0\),\)"]),
    ("mobile data off is kept", "set-page-mobile", ["tap Mobile data"], [r"Update2? .*'gsm'"]),
    ("how often apps check", "set-battery-sleep", ["tap Rarely"], [r"SetSetting \('checkins', 'rarely'\)"]),
    ("an app's background", "set-app-info-drive", ["tap Paused"], [r"SetPolicy \('org.example.Drive', 'paused'\)"]),
    ("the phone is found while Bluetooth is open, not after", "set-page-bluetooth", ["wait 500", "tap Back", "wait 800"],
     [r"set Discoverable True", r"set Discoverable False"]),
    ("a sensor measures only while it is tested", "set-sensors-test",
     ["wait 500", "tap Back", "wait 800"], [r"ClaimLight", r"ReleaseLight"]),
)


def case(what):
    name, screen, steps, wanted = what
    session = Session()
    try:
        source = SCREENS[screen]
        env = prepared(session, source)
        log = os.path.join(session.home, "fake", "asked.log")
        app = session.app(source["run"], env)
        app.quiet(int(source.get("settle", 0)))
        for line in source["steps"]:
            step(session, app, line)
        begun = os.path.getsize(log) if os.path.exists(log) and "Discoverable" not in wanted[0] and "Claim" not in wanted[0] else 0
        for line in steps:
            step(session, app, line)
        end = time.monotonic() + 6
        while True:
            with open(log, encoding="utf-8") as f:
                f.seek(begun)
                asked = f.read()
            if re.search(".*".join(wanted), asked, re.S):
                return name, "", ""
            if time.monotonic() > end:
                return name, "nobody asked for %s" % " then ".join(wanted), "\n".join(asked.splitlines()[-12:])
            time.sleep(0.2)
    except Exception as e:
        return name, repr(e), "\n".join(session.log_text().splitlines()[-12:])
    finally:
        session.close()


SCREENS = {}


def main():
    make_look(("light", SILK))
    SCREENS.update({s["name"]: s for s in read_screens([])})
    bad = 0
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for name, fault, more in pool.map(case, CASES):
            print("%s %s%s" % ("FAIL" if fault else "ok  ", name, ": " + fault if fault else ""))
            if fault:
                bad += 1
                print("\n".join("       " + line[:300] for line in more.splitlines()))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
