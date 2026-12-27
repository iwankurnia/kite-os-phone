"""Xwayland that starts late, goes when nobody needs it, and is wanted again: tools/local run OUT --late-x [busy|killed|idle|starting] [TIMES]

An X11 program (here only what it says first) wakes it; ten seconds after the last one has gone Xwayland ends by itself. In wlroots
0.18.2 two then close the file on which the window manager spoke with it, and by the second time its number belongs to
somebody else: the compositor's own listening for the next X11 program. That one wakes Xwayland, and the compositor dies of an
event for a thing it has freed (the image's test, 52173737487; handover/sanitise.md)."""
import os
import random
import re
import signal
import socket
import struct
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import inside  # noqa: E402


def visit(display, app=True):
    """An X11 program comes, is greeted, and shows a window -> its connection. Without APP one as a menu's, small and in no list, so
    that the app in front stays there."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(30)
    s.connect("/tmp/.X11-unix/X%s" % display)
    s.sendall(struct.pack("<BxHHHHxx", 0x6c, 11, 0, 0, 0))
    head = s.recv(8, socket.MSG_WAITALL)
    if head[:1] != b"\1":
        raise OSError("not greeted: %r" % head)
    setup = s.recv(4 * struct.unpack("<H", head[6:8])[0], socket.MSG_WAITALL)
    base, vendor, formats = struct.unpack("<I", setup[4:8])[0], struct.unpack("<H", setup[16:18])[0], setup[21]
    root = struct.unpack("<I", setup[32 + (vendor + 3) // 4 * 4 + 8 * formats:][:4])[0]
    window = base + 1
    s.sendall(struct.pack("<BBHIIhhHHHHIII", 1, 0, 9, window, root, 0, 0, *((200, 200) if app else (2, 2)), 0, 1, 0, 0x200, not app) + struct.pack("<BxHI", 8, 2, window)
              + struct.pack("<BxHIIII", 55, 5, base + 2, window, 4, 0x3366cc))
    return s, window, base + 2


def draw(program):
    """Something new in its window: Xwayland tells the compositor, which is therefore to hear from it before all that comes after."""
    s, window, pen = program
    s.sendall(struct.pack("<BxHIIhhHH", 70, 5, window, pen, 10, 10, 100, 100))


def xwaylands():
    found = []
    for n in os.listdir("/proc"):
        try:
            with open("/proc/%s/stat" % n, encoding="ascii") as f:
                if n.isdigit() and re.match(r"\d+ \(Xwayland\) [^Z]", f.read()):     # (one that has ended waits for its parent)
                    found.append(int(n))
        except OSError:
            pass
    return found


def fill(s, many=12):
    """Programs on the compositor's socket take all low numbers that are free: the next file it opens after one was closed gets that
    one's number, as in a session with many programs."""
    for _i in range(many):
        c = socket.socket(socket.AF_UNIX)
        c.connect(s.env["WAYFIRE_SOCKET"])
        kept.append(c)
    s.call("list-methods")


kept = []


def strangers(s):
    """What the event loop waits for under a number that is not its own any more -> ["12: socket:[1] is not open"]: the kernel says for
    each entry of an epoll which number it was given and which file that was. An entry nobody can take back any more is an event for
    freed memory sooner or later."""
    folder, wrong = "/proc/%d/" % s.wayfire.pid, []
    for n in os.listdir(folder + "fd"):
        try:
            if "eventpoll" not in os.readlink(folder + "fd/" + n):
                continue
            with open(folder + "fdinfo/" + n, encoding="ascii") as f:
                text = f.read()
        except OSError:
            continue
        for number, inode in re.findall(r"^tfd:\s*(\d+).*?ino:([0-9a-f]+)", text, re.M):
            try:
                real = os.stat(folder + "fd/" + number).st_ino
            except OSError:
                real = None
            if real != int(inode, 16):
                wrong.append("%s: waited for as file %d, %s" % (number, int(inode, 16), "is not open" if real is None else "is file %d" % real))
    return wrong


class Visitors(threading.Thread):
    """X11 programs that come and go while something else is tested (KITE_TEST_REAL=1): most stay a moment, now and then for longer than
    the pause before is long, so that Xwayland ends and starts, or is just about to end."""

    def __init__(self, session):
        super().__init__(daemon=True)
        self.s, self.rnd = session, random.Random(session.wayfire.pid)
        self.start()

    def display(self):
        for name in os.listdir("/tmp"):
            found = re.fullmatch(r"\.X(\d+)-lock", name)
            try:
                if found and int(open("/tmp/" + name, encoding="ascii").read().strip(" \0\n")) == self.s.wayfire.pid:
                    return found[1]
            except (OSError, ValueError):
                pass
        return None

    def run(self):
        came = missed = 0
        while self.s.wayfire.poll() is None:
            try:
                program = visit(self.display(), app=False)
                came += 1
                for _i in range(self.rnd.choice((1, 3, 20))):
                    draw(program)
                    time.sleep(.1)
                program[0].close()
            except (OSError, struct.error) as why:     # the compositor stands still longer than a program waits, or has ended
                missed += 1
                print("     an X11 program was not let in: %r" % why, flush=True)
            if (came + missed) % 5 == 1:
                print("     X11 programs so far: %d, not let in: %d, Xwayland started %d times" % (came, missed, self.starts()), flush=True)
            time.sleep(self.rnd.choice((1, 9.5, 10, 10.5, 12, 15)))

    def starts(self):
        try:
            with open(os.path.join(self.s.dir, "log"), encoding="utf-8", errors="replace") as f:
                return f.read().count("Starting Xwayland on")
        except OSError:
            return 0


def main():
    how = sys.argv[2] if len(sys.argv) > 2 else "busy"
    times, failed = int(sys.argv[3]) if len(sys.argv) > 3 else 3, []

    def check(what, good, more=""):
        print("%s %s %s" % ("ok  " if good else "FAIL", what, more), flush=True)
        failed.extend([] if good else [what])
        return good
    s = inside.Session(xwayland="lazy")
    lives = lambda: s.wayfire.poll() is None        # noqa: E731
    try:
        display = "".join(c for c in s.wait(lambda: (sorted(os.listdir("/tmp/.X11-unix")) or [None])[-1], 10, "no place for X11 programs") if c.isdigit())
        for n in range(times):
            if how == "starting":                   # it goes before it was ready
                early = socket.socket(socket.AF_UNIX)
                early.connect("/tmp/.X11-unix/X%s" % display)
                pid = s.wait(xwaylands, 10, "Xwayland does not start")[0]
                os.kill(s.wayfire.pid, signal.SIGSTOP)      # busy again: it hears of Xwayland's first words and its end at once
                time.sleep(.7)
                os.kill(pid, signal.SIGKILL)
                time.sleep(.3)
                os.kill(s.wayfire.pid, signal.SIGCONT)
                time.sleep(4)                       # (the memory checker takes its time to say what it found)
                check("the compositor lives through a start that fails", lives() and not strangers(s))
                break
            try:
                program = visit(display)
            except OSError as e:
                program = check("X11 program %d is greeted" % (n + 1), False, e) and None
            time.sleep(6.5)                         # (wlroots does not start one again that lived for less than five seconds)
            if not check("X11 program %d came, and the compositor lives" % (n + 1), lives()) or program is None:
                break
            fill(s)
            gone = s.log_text().count("Restarting Xwayland")
            if how == "busy":                       # as the one in an emulator's is for a while: it hears of all of it at once
                os.kill(s.wayfire.pid, signal.SIGSTOP)
                draw(program)
                time.sleep(.3)
                program[0].close()
                s.wait(lambda: not xwaylands(), 25, "Xwayland does not end")
                os.kill(s.wayfire.pid, signal.SIGCONT)
            elif how == "killed":
                os.kill(s.wayfire.pid, signal.SIGSTOP)
                os.kill(xwaylands()[0], signal.SIGKILL)
                time.sleep(.5)
                os.kill(s.wayfire.pid, signal.SIGCONT)
            else:
                program[0].close()
            s.wait(lambda: s.log_text().count("Restarting Xwayland") > gone or not lives(), 25, "Xwayland does not end")
            time.sleep(.3)
            wrong = strangers(s) if lives() else ["it is gone"]
            check("after Xwayland has gone the compositor waits for its own files only", not wrong, wrong or "")
        time.sleep(1)
        check("the compositor lives", lives(), "" if lives() else "status %s" % s.wayfire.poll())
    finally:
        with open(os.path.join(sys.argv[1], "log.txt"), "w", encoding="utf-8") as f:
            f.write(s.log_text())
        s.close()
    print("%d failed" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
