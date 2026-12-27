#!/usr/bin/python3
"""What the phone's own programs cost while nobody does anything: tools/local run OUT --rest

The compositor, the shell and the keyboard, after they have come up, and once more after the keyboard was up; for each its own
memory (Pss, MB), and how often it woke up and how long it worked in half a minute. To compare one checkout with another on
the same laptop, not with the phone. The same file runs in an older checkout."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import inside  # noqa: E402

SECONDS = 30


def look():
    out = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                words = f.read().split(b"\0")
            name = next((os.path.basename(w).decode() for w in words if b"kite-" in w or b"demo.py" in w or w == b"wayfire"), None)
            if name is None or "rest.py" in name:
                continue
            with open("/proc/%s/smaps_rollup" % pid, encoding="ascii") as f:
                pss = sum(int(line.split()[1]) for line in f if line.startswith("Pss:"))
            woke = {}
            for task in os.listdir("/proc/%s/task" % pid):
                with open("/proc/%s/task/%s/status" % (pid, task), encoding="ascii", errors="replace") as f:
                    woke[task] = sum(int(line.split()[1]) for line in f if line.startswith("voluntary"))
            with open("/proc/%s/stat" % pid, encoding="ascii", errors="replace") as f:
                stat = f.read().rsplit(")", 1)[1].split()
            out[pid] = name, pss / 1024, woke, (int(stat[11]) + int(stat[12])) * 10
        except (OSError, ValueError):
            continue
    return out


def rest(what):
    before = look()
    time.sleep(SECONDS)
    after, rows = look(), {}
    for pid, (name, mb, woke, ms) in after.items():
        if pid in before:
            times = sum(n - before[pid][2].get(task, 0) for task, n in woke.items())       # (of the threads that are still there)
            rows[name] = {"mb": round(mb, 1), "wakes": times, "ms": ms - before[pid][3]}
            print("%-22s %-26s %6.1f MB  %4d times awake  %4d ms" % (what, name, mb, times, ms - before[pid][3]), flush=True)
    return rows


def main():
    s, out = inside.Session(), {}
    s.settings("light", 1.0)
    s.start(["python3", "/repo/tests/mobile/shell/demo.py", "together"])
    s.wait(lambda: s.ask_keyboard("org.freedesktop.DBus.Peer.Ping") == 0, 30, "the keyboard did not start")
    time.sleep(15)
    out["come up"] = rest("come up")
    for _ in range(3):                                      # what is made with the first use stays
        s.ask_keyboard("Show")
        time.sleep(1.5)
        s.ask_keyboard("Hide")
        time.sleep(1.5)
    time.sleep(5)
    out["after the keyboard"] = rest("after the keyboard")
    with open(os.path.join(sys.argv[1], "rest.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    s.close()


if __name__ == "__main__":
    main()
