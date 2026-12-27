#!/usr/bin/python3
"""as-person.py ACCOUNT COMMAND...: with that person's rights and the environment of their shell (the one that starts their apps)."""
import os
import pwd
import subprocess
import sys

account = pwd.getpwnam(sys.argv[1])
pids = subprocess.run(["pgrep", "-u", str(account.pw_uid), "-f", "kite-mobile-shell$"], capture_output=True, text=True).stdout.split()
env = {"XDG_RUNTIME_DIR": "/run/user/%d" % account.pw_uid}
for pid in pids[:1]:
    with open("/proc/%s/environ" % pid, "rb") as f:
        env = dict(os.fsdecode(part).split("=", 1) for part in f.read().split(b"\0") if b"=" in part)
if pids:                        # into the shell's own session: polkit asks who sits at the phone, not only whose program it is
    with open("/proc/%s/cgroup" % pids[0]) as f:
        there = "/sys/fs/cgroup" + f.read().strip().split("::", 1)[-1]
    with open(there + "/cgroup.procs", "w") as f:
        f.write(str(os.getpid()))
env.pop("KITE_PROBE", None)
env.update(HOME=account.pw_dir, PATH="/usr/local/bin:/usr/bin:/bin:/usr/games", NO_COLOR="1")
env.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=%s/bus" % env["XDG_RUNTIME_DIR"])
os.initgroups(account.pw_name, account.pw_gid)
os.setgid(account.pw_gid)
os.setuid(account.pw_uid)
os.chdir(account.pw_dir)
os.execvpe(sys.argv[2], sys.argv[2:], env)
