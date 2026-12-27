#!/usr/bin/python3
"""In the machine: what KiteOS's pages show, asked of the page itself (tests/mobile/probe.py, which every program of KiteOS's
with a window runs in here: guest/probed.py). The person's account is taken first, so that nobody is asked who may not be.

  ask.py ACCOUNT find WORDS       brings the control into sight; where its middle is, in the screen's logical units
  ask.py ACCOUNT words            all words of the window in front, a line each
  ask.py ACCOUNT controls         what takes a tap there, with place and state
  ask.py ACCOUNT type TEXT        into the field with the focus; over TEXT: in place of what is in it
  ask.py ACCOUNT bar              the words and symbols of the status bar
  ask.py ACCOUNT whole            "" when the app in front has the screen it should have, else what is wrong
  ask.py ACCOUNT state            what the compositor says is in front

In front: the shell's when a panel is open, Home shows or the shell asks something (the PIN), else the program of the open
app's window."""
import json
import os
import pwd
import socket
import struct
import sys
import time

account = pwd.getpwnam(sys.argv[1])
RUN = "/run/user/%d" % account.pw_uid
os.initgroups(account.pw_name, account.pw_gid)
os.setgid(account.pw_gid)
os.setuid(account.pw_uid)


def wayfire(method, **data):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(15)
        s.connect(os.path.realpath(RUN + "/kite-wayfire.socket"))
        message = json.dumps({"method": method, "data": data}).encode()
        s.sendall(struct.pack("<I", len(message)) + message)
        f = s.makefile("rb")
        return json.loads(f.read(struct.unpack("<I", f.read(4))[0]))


class Program:
    def __init__(self, pid):
        self.pid = pid
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(40)
        for _again in range(20):
            try:
                self.socket.connect("%s/kite-probe/%d" % (RUN, pid))
                break
            except BlockingIOError:             # it is busy, and others wait already
                time.sleep(1)
        self.stream = self.socket.makefile("rwb")

    def ask(self, word, **data):
        self.stream.write(json.dumps(dict(data, do=word)).encode() + b"\n")
        self.stream.flush()
        answer = json.loads(self.stream.readline() or b'{"error": "it has ended"}')
        if "error" in answer:
            raise RuntimeError("%s: %s" % (word, answer["error"]))
        return answer


def shell():
    """The shell's process: the one with the probe whose program is it."""
    for name in os.listdir(RUN + "/kite-probe"):
        try:
            with open("/proc/%s/cmdline" % name, encoding="utf-8", errors="replace") as f:
                if "kite-mobile-shell" in f.read():
                    return int(name)
        except OSError:
            continue
    raise RuntimeError("the shell has no probe")


def front():
    """-> (Program, state, views)"""
    state, views = wayfire("kite-mobile/state"), wayfire("window-rules/list-views")
    own = Program(shell())
    if state.get("panel") or state.get("base") != "app" or any(w["active"] for w in own.ask("tree")["windows"]):
        return own, state, views
    view = next((t.get("view") for t in state.get("tasks", ()) if t.get("task") == state.get("task")), None)
    pids = [v["pid"] for v in views if v.get("id") == view] or [v["pid"] for v in views if v.get("activated") and v.get("mapped")]
    for pid in pids:
        if os.path.exists("%s/kite-probe/%d" % (RUN, pid)):
            return Program(pid), state, views
    raise RuntimeError("no window with a probe in front: %s" % json.dumps({k: v for k, v in state.items() if k != "tasks"}))


def windows(program, views):
    tree = program.ask("tree")
    mine = [v for v in views if v.get("pid") == program.pid and v.get("mapped")]
    for window in tree["windows"]:
        # a sheet may have the title of the app it lies over ("Notes"): the one of the same height is meant
        for view in sorted(mine, key=lambda v: abs(v["geometry"]["height"] - window.get("height", 0))):
            if window["title"] in (view["title"], view.get("app-id")) and view["geometry"]["width"] == window["width"]:
                window["at"] = [view["geometry"]["x"], view["geometry"]["y"]]
                break
        else:                                   # a sheet of the shell's: its surface has the name of its kind, and stands on the keyboard
            for view in mine:
                if view.get("app-id") == "kite-sheet" and view["geometry"]["height"] == window.get("height"):
                    window["at"] = [view["geometry"]["x"], view["geometry"]["y"]]
    if any(w["active"] for w in tree["windows"]):
        titles = {w["title"] for w in tree["windows"] if w["active"]} | {w.get("of") for w in tree["windows"] if w["active"]}
        return [w for w in tree["windows"] if w["active"] or w.get("of") in titles and w.get("of")]
    return tree["windows"]


def find(program, views, words):
    best, low = None, words.lower()
    for window in windows(program, views):
        for w in window["widgets"]:
            name, text = w.get("name") or "", w.get("text") or ""
            if not (w.get("target") and low in name.lower() or words in (text, name)):
                continue
            x, y, width, height = w["shown"]
            if width > 0 and height > 0 and not w.get("unseen"):
                near = 2 if words in (name, text) else 1 if name.lower().startswith(low) else 0
                rank = (window["active"], near, bool(w.get("target")), "active" in w)
                if best is None or rank > best[1]:
                    best = ([window["at"][0] + x + width / 2, window["at"][1] + y + height / 2, w.get("active")], rank)
    return best and best[0]


def controls(program, views):
    seen = []
    for window in windows(program, views):
        for w in window["widgets"]:
            if w.get("target") and (w.get("name") or w.get("text")):
                seen.append("%s%s" % (w.get("name") or w.get("text"), {True: " [on]", False: " [off]", None: ""}[w.get("active")]))
    return seen


def main():
    what, rest = sys.argv[2], " ".join(sys.argv[3:])
    if what == "state":
        return wayfire("kite-mobile/state")
    if what == "whole":
        state, views = wayfire("kite-mobile/state"), wayfire("window-rules/list-views")
        view = next((t.get("view") for t in state.get("tasks", ()) if t.get("task") == state.get("task")), None)
        g = next((v["geometry"] for v in views if v.get("id") == view), None)
        if state.get("base") != "app" or state.get("keyboard") or g is None or g["height"] >= (680 if state.get("keyboard_button") else 739) or state.get("fitted"):
            return ""
        high = next((t.get("high") for t in state["tasks"] if t.get("task") == state.get("task")), None)
        return "%s is %dx%d (asked to be %s high), with no keyboard; %s" % (state.get("app_id"), g["width"], g["height"], high, json.dumps(
            {k: v for k, v in state.items() if k not in ("tasks", "event", "what")}))
    if what == "bar":
        return [w.get("text") or w.get("name") or "" for window in Program(shell()).ask("tree")["windows"] if "statusbar" in window["title"]
                for w in window["widgets"] if w.get("text") or w.get("name")]
    program, _state, views = front()
    if what == "find":
        program.ask("bring", words=rest)
        program.ask("quiet")
        found = find(program, views, rest)
        return found or {"error": "nothing on the screen is called %r; there is: %s" % (rest, ", ".join(dict.fromkeys(controls(program, views))))}
    if what == "said":
        return program.ask("tree")["said"]
    if what == "words":
        program.ask("quiet")
        # what was said over the foot in the last 45 seconds is there for four seconds only: too short for a test in emulation
        out = ["(said) " + words for ago, words in program.ask("tree")["said"] if ago < 45]
        for window in windows(program, views):
            for w in window["widgets"]:
                if w.get("text") and not w.get("unseen") and w["text"] not in out[-1:]:
                    out.append(w["text"])
        return out
    if what == "controls":
        return controls(program, views)
    if what in ("type", "over"):
        end = time.time() + 20
        while True:                             # the page may still be on its way in
            try:
                program.ask("type", text=rest, over=what == "over")
                break
            except RuntimeError as e:
                if "no field has the focus" not in str(e) or time.time() > end:
                    raise
                time.sleep(.3)
        return program.ask("quiet")
    raise RuntimeError("unknown word " + what)


try:
    print(json.dumps(main()))
except Exception as e:                          # noqa: BLE001 - the test says what it was after
    print(json.dumps({"error": "%s: %s" % (type(e).__name__, e)}))
