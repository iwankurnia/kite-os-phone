"""Programs that are slow to read what the compositor tells them, or never do (patches/wayfire/25): run in the films
(scenes.py) and beside the shell (tests/mobile/together/listeners.py). Without the patch the first loses the rest of a message
and reads the next in the middle of it."""
import json
import os
import socket
import struct
import time

MANY = 1500                     # answers of a kilobyte or more: far more than a socket takes


def ask(path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(path)
    return s


def say(s, method, **data):
    text = json.dumps({"method": method, "data": data}).encode()
    s.sendall(struct.pack("=I", len(text)) + text)


def hear(s):
    """One message, or None at the connection's end; ValueError when it is none."""
    def read(n):
        out = b""
        while len(out) < n:
            part = s.recv(n - len(out))
            if not part:
                return None
            out += part
        return out
    head = read(4)
    if head is None:
        return None
    size = struct.unpack("=I", head)[0]
    if size > 1 << 20:
        raise ValueError("a message of %d bytes" % size)
    text = read(size)
    return None if text is None else json.loads(text)


def slow(path):
    """Asks MANY things at once, stands still, and reads then -> what is wrong with the answers, or ""."""
    s = ask(path)
    s.settimeout(20)
    try:
        for _ in range(MANY):
            say(s, "list-methods")
        time.sleep(1)
        for n in range(MANY):
            answer = hear(s)
            if answer is None or "methods" not in answer:
                return "answer %d of %d is %s" % (n + 1, MANY, str(answer)[:80])
    except (OSError, ValueError) as e:
        return "answer: %s: %s" % (type(e).__name__, e)
    finally:
        s.close()
    return ""


def never(path, megabytes=12):
    """Asks and asks, and reads nothing -> (whether it was cut off, how much it could ask for)."""
    s = ask(path)
    s.settimeout(10)
    asked = 0
    try:
        size = None
        while asked < megabytes << 20:
            say(s, "list-methods")
            if size is None:                    # the first answer says how long they are
                size = 4 + len(json.dumps(hear(s)))
            asked += size
            if asked % 200 < 1:
                time.sleep(.001)
        time.sleep(1)
        say(s, "list-methods")
        time.sleep(.2)
        say(s, "list-methods")
        return False, asked
    except (ConnectionError, BrokenPipeError):
        return True, asked
    finally:
        s.close()


def memory(pid):
    """MB of the compositor's own."""
    with open("/proc/%d/status" % int(pid), encoding="ascii") as f:
        return next(int(line.split()[1]) >> 10 for line in f if line.startswith("RssAnon"))


def look(path, pid, check):
    """CHECK(name, true, more) for all of it."""
    wrong = slow(path)
    check("a listener that stood still hears every word, whole", not wrong, wrong)
    before = memory(pid)
    cut, asked = never(path)
    check("one that never reads is cut off", cut, "after %.1f MB" % (asked / 1048576))
    # malloc may keep the 4 MB, and what was needed to make them, for the next time (8 MB, once in five runs): not for each one more
    once = memory(pid)
    for _ in range(4):
        never(path)
    check("and costs nothing afterwards", once - before < 14 and memory(pid) - once < 8, "%d MB before, %d after, %d after four more" % (before, once, memory(pid)))
    began, s = time.monotonic(), ask(path)
    s.settimeout(5)
    say(s, "list-methods")
    check("the others are answered at once", "methods" in (hear(s) or {}) and time.monotonic() - began < 1, "%.2f s" % (time.monotonic() - began))
    s.close()


if __name__ == "__main__":
    import sys

    def told(name, true, more=""):
        print("ok  " if true else "FAIL", name, more)
    look(os.environ["WAYFIRE_SOCKET"], sys.argv[1], told)
