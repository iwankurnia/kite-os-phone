"""kite-install-run: the installer's back end, run as root by the app.

  kite-install-run probe                       the disks, as one JSON object
  kite-install-run run PLAN.json [--dry-run]   install; the passphrase (when
                                               the plan encrypts) is the first
                                               line of stdin

Options for tests and for looking: --probe FILE (a recorded probe in place
of the disks), --seed N (the same UUIDs every time). Settings from the
environment (tests): KITE_INSTALL_TARGET, KITE_INSTALL_SQUASHFS,
KITE_INSTALL_ROOTFS, KITE_INSTALL_LOG, KITE_INSTALL_PLYMOUTH_THEME,
KITE_INSTALL_PATH (folders put before the system's on PATH; with
KITE_INSTALL_PATH_ONLY=1 the only ones, so no real tool can be reached),
KITE_INSTALL_DEV_ROOT, KITE_INSTALL_SYS_ROOT, KITE_INSTALL_ALLOW_USER."""
import json
import os
import shutil
import subprocess
import sys

from . import common, planner, probe
from .common import PlanError
from .runner import Runner

LOG = "/var/log/kite-installer.log"
USAGE = "usage: kite-install-run probe | run PLAN.json [--dry-run] [--probe FILE] [--seed N]"


def _plymouth_theme(env):
    if "KITE_INSTALL_PLYMOUTH_THEME" in env:
        return env["KITE_INSTALL_PLYMOUTH_THEME"] or None
    tool = shutil.which("plymouth-set-default-theme", path=env.get("PATH", "") + ":" + "/usr/sbin:/sbin")
    if not tool:
        return None
    try:
        out = subprocess.run([tool], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    name = out.decode("utf-8", "replace").strip()
    return name if name and all(c.isalnum() or c in "-_." for c in name) else None


def context(env, seed=None):
    squashfs = env.get("KITE_INSTALL_SQUASHFS")
    if squashfs is None:
        squashfs = common.SQUASHFS if os.path.isfile(common.SQUASHFS) else ""
    return planner.Context(target=env.get("KITE_INSTALL_TARGET", "/target"), squashfs=squashfs or None,
                           rootfs=env.get("KITE_INSTALL_ROOTFS", common.LIVE_ROOTFS),
                           plymouth_theme=_plymouth_theme(env), seed=seed)


def _say(line):
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def cmd_probe(args):
    try:
        data = probe.gather()
    except Exception as e:  # anything: the app shows the last stderr line
        print("The disks could not be read: %s" % e, file=sys.stderr)
        return 1
    json.dump(data, sys.stdout, indent=1 if "--pretty" in args else None)
    sys.stdout.write("\n")
    return 0


def _read_passphrase(dry_run):
    if dry_run and sys.stdin.isatty():
        return None
    line = sys.stdin.buffer.readline()
    text = line.decode("utf-8", "replace")
    if text.endswith("\n"):
        text = text[:-1]
    if text.endswith("\r"):
        text = text[:-1]
    return text


def cmd_run(args):
    env = os.environ
    dry_run = "--dry-run" in args
    rest = [a for a in args if a != "--dry-run"]
    probe_file = seed = None
    if "--probe" in rest:
        i = rest.index("--probe")
        probe_file = rest[i + 1] if i + 1 < len(rest) else None
        del rest[i:i + 2]
    if "--seed" in rest:
        i = rest.index("--seed")
        try:
            seed = int(rest[i + 1])
        except (IndexError, ValueError):
            print(USAGE, file=sys.stderr)
            return 2
        del rest[i:i + 2]
    if len(rest) != 1 or (probe_file is None and "--probe" in args):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        with open(rest[0], encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, ValueError) as e:
        _say("FAILED plan The plan could not be read (%s)." % e)
        return 1
    if not dry_run and os.geteuid() != 0 and not env.get("KITE_INSTALL_ALLOW_USER"):
        _say("FAILED plan The installer must run as root.")
        return 1
    passphrase = None
    if isinstance(plan, dict) and plan.get("encrypt") is True:
        passphrase = _read_passphrase(dry_run)
        if not dry_run and not passphrase:
            _say("FAILED plan No passphrase was given for the encryption.")
            return 1
        if dry_run and not passphrase:
            passphrase = None
    try:
        if probe_file:
            with open(probe_file, encoding="utf-8") as f:
                found = json.load(f)
        else:
            found = probe.gather()
    except Exception as e:
        _say("FAILED plan The disks could not be read (%s)." % e)
        return 1
    ctx = context(env, seed)
    try:
        steps, summary = planner.build(plan, found, ctx)
    except PlanError as e:
        _say("FAILED plan %s" % e)
        return 1
    # A dry run writes nothing, not even the log.
    log_path = None if dry_run else env.get("KITE_INSTALL_LOG", LOG)
    runner = Runner(steps, ctx, summary=summary, log_path=log_path or None, dry_run=dry_run,
                    passphrase=passphrase, dev_root=env.get("KITE_INSTALL_DEV_ROOT", ""),
                    sys_root=env.get("KITE_INSTALL_SYS_ROOT", ""), extra_path=env.get("KITE_INSTALL_PATH", ""),
                    path_only=bool(env.get("KITE_INSTALL_PATH_ONLY")))
    return 0 if runner.execute() else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0 if argv else 2
    if argv[0] == "probe":
        return cmd_probe(argv[1:])
    if argv[0] == "run":
        return cmd_run(argv[1:])
    print(USAGE, file=sys.stderr)
    return 2
