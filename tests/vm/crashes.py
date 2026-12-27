"""What a compositor that dies leaves behind, out of the machine before that is gone.

It died twice in some 80 sessions (27 December 2026: 52092111093, 52137245690), and both times nothing was kept: kite-wayfire writes
down where it was (patches/wayfire/33: ~/.local/state/kite/wayfire-crash-*.log), and that went with the machine. So a unit of the
test's own (WATCH, put in by prepare.sh) looks every two seconds whether the compositor of the session is still there, and says all
there is to know on the serial console, which the host has in a file: however a part ends, and whether it noticed or not. After each
part look() reads it: a red check of its own, the record, and the lines of the source (scripts/explain-crash.sh)."""
import glob
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
EXPLAIN = os.path.join(HERE, "../../kiteos/src/scripts/explain-crash.sh")
SYMBOLS = os.environ.get("KITE_SYMBOLS") or os.path.join(HERE, "../../out/kiteos-native/symbols")

# A test that ends a session on purpose makes /run/kite-test-ends first
WATCH = r"""#!/bin/bash
shopt -s nullglob
declare -A told
mkfifo /run/kite-test-crash.fifo; exec 3<> /run/kite-test-crash.fifo
say() { sed "s/^/KITE-CRASH $1 | /" > /dev/ttyAMA0; }
was=; name=
while :; do
	read -r -t 2 -u 3
	pid=$(pidof -s wayfire)
	if [ -n "$was" ] && [ "$pid" != "$was" ]; then
		read -r -t 1 -u 3			# (it is still writing)
		records=
		for f in /home/*/.local/state/kite/wayfire-crash-*.log; do
			[ -n "${told[$f]}" ] || { records=1; told[$f]=1; echo "process $was" | say begin; cat "$f" | say record; }
		done
		if [ -n "$records" ] || [ ! -e /run/kite-test-ends ]; then
			[ -n "$records" ] || echo "process $was, without a record" | say begin
			for f in /home/*/.local/state/kite/session.log; do tail -n 120 "$f" | cut -c1-300 | say session; done
			journalctl -b --no-pager -q -o short-precise -n 150 | grep -v 'pam_unix\|pam_systemd' | cut -c1-260 | say journal
			echo "$(uptime) $(free -m | sed -n 2p)" | say end
		fi
		rm -f /run/kite-test-ends
	fi
	was=$pid
done
"""
_seen = {}


def found(out):
    """[(console log, {"begin": [...], "record": [...], ...})] that are new since the last time."""
    new = []
    for path in sorted(glob.glob(os.path.join(out, "*.console.log"))):
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = re.findall(r"KITE-CRASH (\w+) \| ?([^\r\n]*)", f.read())
        deaths = []
        for kind, words in lines:
            if kind == "begin":
                deaths.append({"begin": [words]})
            elif deaths:
                deaths[-1].setdefault(kind, []).append(words)
        new += [(os.path.basename(path), d) for d in deaths[_seen.get(path, 0):]]
        _seen[path] = len(deaths)
    return new


def explained(record):
    """RECORD with the lines of the source under each step, where there are symbols."""
    symbols = sorted(glob.glob(os.path.join(SYMBOLS, "*.tar.xz")))
    if not symbols:
        return "(no symbols in %s)" % SYMBOLS
    done = subprocess.run(["bash", EXPLAIN, record, *symbols], capture_output=True, text=True, check=False)
    return done.stdout + done.stderr[-600:]


def look(out, r, part):
    """After PART. -> what is known of each compositor that died in it."""
    known = []
    for log, death in found(out):
        n = len(glob.glob(os.path.join(out, "crash-*.log"))) + 1
        path = os.path.join(out, "crash-%d.log" % n)
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(death.get("record", ["(no record)"])) + "\n")
        words = explained(path) if "record" in death else "It left no record: ended by the system, or by itself."
        rest = "\n\n".join("== %s\n%s" % (k, "\n".join(death[k])) for k in ("session", "journal", "end") if k in death)
        with open(os.path.join(out, "crash-%d.txt" % n), "w", encoding="utf-8") as f:
            f.write("%s, %s, %s\n\n%s\n\n%s\n" % (part, log, death["begin"][0], words, rest))
        r.check("the compositor lived through %s" % part, False, "%s, %s: crash-%d.txt" % (log, death["begin"][0], n))
        r.note("The compositor died (%s)" % part, words + "\n\n" + rest)
        print(words + "\n" + rest[:6000], flush=True)
        known.append(words)
    return known
