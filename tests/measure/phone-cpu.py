#!/usr/bin/python3
"""Processor time of KiteOS Phone's windows while they stream.

  phone-cpu.py [SECONDS]

Samples every thread of every scrcpy process (one per phone window, one for
sound), Wayfire and the kite-phone agent over SECONDS (default 15), and
prints each as a share of one core. Scroll a feed in a phone window while it
runs. A scrcpy video thread near 100 % is decoding at the limit of one core.
Also prints the GL driver each scrcpy has loaded: iris/i915/radeonsi = drawn
on the GPU, swrast/llvmpipe = drawn on the processor too.
"""
import os
import sys
import time

SECS = float(sys.argv[1]) if len(sys.argv) > 1 else 15
HZ = os.sysconf("SC_CLK_TCK")


def comm(pid, tid=None):
    path = "/proc/%s/task/%s/comm" % (pid, tid) if tid else "/proc/%s/comm" % pid
    try:
        return open(path).read().strip()
    except OSError:
        return "?"


def ticks(pid, tid):
    try:
        st = open("/proc/%s/task/%s/stat" % (pid, tid)).read().rsplit(")", 1)[1].split()
        return int(st[11]) + int(st[12])
    except OSError:
        return None


def cmdline(pid):
    try:
        return open("/proc/%s/cmdline" % pid).read().split("\0")
    except OSError:
        return []


def watched():
    out = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        c = comm(pid)
        line = cmdline(pid)
        if c == "scrcpy":
            title = next((x.split("=", 1)[1] for x in line if x.startswith("--window-title=")), "")
            what = "sound" if "--no-video" in line else (title or "window")
            out[pid] = "scrcpy " + what
        elif c.startswith("wayfire"):
            out[pid] = "wayfire"
        elif any("kite-phoned" in x or "kitephone.agent" in x for x in line[:3]):
            out[pid] = "kite-phone agent"
    return out


def gl_driver(pid):
    try:
        maps = open("/proc/%s/maps" % pid).read()
    except OSError:
        return "?"
    found = sorted({os.path.basename(l.split()[-1]) for l in maps.splitlines()
                    if l.split()[-1].endswith(("_dri.so", "dri_gbm.so")) or "libvulkan_" in l
                    or "swrast" in l or "llvmpipe" in l or "libgallium" in l})
    return ", ".join(found) or "no GL driver loaded"


def snapshot(procs):
    out = {}
    for pid in procs:
        try:
            tids = os.listdir("/proc/%s/task" % pid)
        except OSError:
            continue
        for tid in tids:
            t = ticks(pid, tid)
            if t is not None:
                out[(pid, tid)] = (comm(pid, tid), t)
    return out


procs = watched()
if not any(v.startswith("scrcpy") for v in procs.values()):
    print("no scrcpy running: open a phone app window first")
a = snapshot(procs)
time.sleep(SECS)
b = snapshot(procs)
rows = {}
for key, (name, t1) in b.items():
    t0 = a.get(key, (name, t1))[1]
    share = 100.0 * (t1 - t0) / HZ / SECS
    rows.setdefault(key[0], []).append((share, name))
for pid, label in sorted(procs.items(), key=lambda kv: kv[1]):
    threads = sorted(rows.get(pid, []), reverse=True)
    total = sum(s for s, _ in threads)
    print("%-34s pid %-7s %6.1f %% of a core" % (label, pid, total))
    for share, name in threads:
        if share >= 1.0:
            print("    %-28s %6.1f %%" % (name, share))
    if label.startswith("scrcpy"):
        print("    GL: " + gl_driver(pid))
