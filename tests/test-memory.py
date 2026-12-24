#!/usr/bin/python3
"""No two reserved pieces of a phone's memory may lie over each other, and the
crash log's must be there (dts/*.dtsi of every device, and its SoC's patches)."""
import glob
import os
import re
import sys

T = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
RAM = re.compile(r"^\+?\s*reg = <0x0 (0x[89a-fA-F][0-9a-fA-F]{7}) (0x[0-9a-fA-F]+)>;")
bad = 0
for device in glob.glob(os.path.join(T, "devices/*/dts")):
    soc = re.search(r"^SOC=(\w+)", open(os.path.join(device, "../device.conf"), encoding="utf-8").read(), re.M)[1]
    files = glob.glob(device + "/*.dtsi") + glob.glob(os.path.join(T, "socs", soc, "patches/*.patch"))
    areas = {}
    log = False
    for path in sorted(files):
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        log |= '"ramoops"' in text
        for line in text.splitlines():
            m = RAM.match(line)
            if m:
                areas[int(m[1], 16), int(m[2], 16)] = os.path.basename(path)
    last = (0, 0)
    for start, size in sorted(areas):
        print("%08x-%08x %s" % (start, start + size - 1, areas[start, size]))
        if start < sum(last):
            print("  lies over the one before", file=sys.stderr)
            bad = 1
        last = (start, size)
    if not log:
        print("no ramoops area", file=sys.stderr)
        bad = 1
sys.exit(bad)
