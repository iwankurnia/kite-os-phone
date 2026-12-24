#!/usr/bin/python3
"""What the installer's back end would do for a fresh install, as text:
kite-install-run's --dry-run of an "erase" plan on an empty 64 GiB disk
(the installer app's stand-in probe), with no tool reachable on its PATH,
so nothing can be run. Used by the tests that check KiteOS's own scripts
are called at the right step (test-hardware, test-bios, test-howdy,
tests/shell/test_disk_encryption.py).

  install-dry-run.py [--bios] [--encrypt]                 the back end's lines
  install-dry-run.py [--bios] [--encrypt] --commands      the commands only
  install-dry-run.py [--bios] [--encrypt] --in-order LINE...

The back end's lines are STEP <id> <words>, LOG $ <command>, ..., DONE.
--commands prints one line per command, "<step id> <command>"; a command
whose failure the install only notes (and carries on) ends in
"   (a failure is only noted)". --in-order checks that each LINE is one of
those, each after the one before (a LINE ending in "*" matches the lines
that start with the rest); exit status 1 and what is missing on stderr if
not. Exit status 1 too, with the output on stderr, when the run did not
end in DONE."""
import json
import os
import subprocess
import sys
import tempfile

TESTS = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(TESTS)
BACKEND = os.path.join(REPO, "live/config/includes.chroot/usr/lib/kite/installer/kite-install-run")
FAKE = os.path.join(TESTS, "installer-app/fake-install-run")


def main(args):
    wanted = None
    if "--in-order" in args:
        i = args.index("--in-order")
        args, wanted = args[:i], args[i + 1:]
    bios, encrypt, commands = "--bios" in args, "--encrypt" in args, "--commands" in args
    unknown = [a for a in args if a not in ("--bios", "--encrypt", "--commands")]
    if unknown or wanted == []:
        sys.exit("usage: install-dry-run.py [--bios] [--encrypt] [--commands | --in-order LINE...]")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    with tempfile.TemporaryDirectory(prefix="kite-dry-") as scratch:
        probe = json.loads(subprocess.run([sys.executable, "-I", "-B", FAKE, "probe"], check=True, capture_output=True,
                                          text=True, env=dict(env, KITE_FAKE_PROBE="empty")).stdout)
        if bios:
            probe["firmware"] = "bios"
        disk = next(d["path"] for d in probe["disks"] if not d["live_medium"])
        plan = {"mode": "erase", "disk": disk, "encrypt": encrypt, "language": "en_GB.UTF-8",
                "keyboard": {"model": "pc105", "layout": "gb", "variant": "", "options": ""}}
        for name, data in (("probe.json", probe), ("plan.json", plan)):
            with open(os.path.join(scratch, name), "w", encoding="utf-8") as f:
                json.dump(data, f)
        nothing = os.path.join(scratch, "nothing")
        os.mkdir(nothing)
        r = subprocess.run([sys.executable, "-I", "-B", BACKEND, "run", os.path.join(scratch, "plan.json"), "--dry-run",
                            "--probe", os.path.join(scratch, "probe.json"), "--seed", "1"],
                           input="a passphrase\n" if encrypt else "", capture_output=True, text=True, timeout=60,
                           env=dict(env, KITE_INSTALL_PATH=nothing, KITE_INSTALL_PATH_ONLY="1"))
    lines = r.stdout.splitlines()
    if r.returncode != 0 or not lines or lines[-1] != "DONE":
        sys.stderr.write(r.stdout + r.stderr)
        return 1
    if not commands and wanted is None:
        sys.stdout.write(r.stdout)
        return 0
    found, step = [], ""
    for line in lines:
        if line.startswith("STEP "):
            step = line.split()[1]
        elif line.startswith("LOG $ "):
            found.append("%s %s" % (step, line[len("LOG $ "):]))
    if wanted is None:
        print("\n".join(found))
        return 0
    at = -1
    for want in wanted:
        hits = [n for n, line in enumerate(found)
                if (line.startswith(want[:-1]) if want.endswith("*") else line == want)]
        later = [n for n in hits if n > at]
        if not later:
            sys.stderr.write("%s: %s\n" % ("not in this order" if hits else "not run", want))
            return 1
        at = later[0]
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
