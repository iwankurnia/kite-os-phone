#!/usr/bin/python3
"""Stand-ins for the programs kite-setup-apply runs, for tests. Each is a
two-line wrapper in the test's bin folder (fixture.make_bin) calling

    standin.py NAME ARGS...

with KITE_SETUP_ROOT set (the helper passes it on). They change only files
under that folder, log every call to ROOT/../calls.jsonl, and act out what
the real program would do to those files (passwd, group, shadow, homes,
enabled units). Nothing here touches the real system.
"""
import hashlib
import json
import os
import shutil
import sys

ROOT = os.environ.get("KITE_SETUP_ROOT", "")
if not ROOT or os.path.realpath(ROOT) == "/":
    print("standin: no test root", file=sys.stderr)
    sys.exit(99)
HERE = os.path.dirname(os.path.realpath(ROOT))


def log(name, args, extra=None):
    entry = {"cmd": name, "args": args}
    entry.update(extra or {})
    with open(os.path.join(HERE, "calls.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def p(rel):
    return os.path.join(ROOT, rel)


def lines(rel):
    try:
        with open(p(rel), encoding="utf-8") as f:
            return f.read().splitlines()
    except OSError:
        return []


def put(rel, items):
    os.makedirs(os.path.dirname(p(rel)), exist_ok=True)
    with open(p(rel), "w", encoding="utf-8") as f:
        f.write("".join(line + "\n" for line in items))


def flag(args, name, default=None):
    if name in args:
        i = args.index(name)
        value = args[i + 1]
        del args[i:i + 2]
        return value
    return default


def useradd(args):
    args = list(args)
    system = "--system" in args
    for f in ("--system", "--user-group", "--create-home", "--no-create-home"):
        if f in args:
            args.remove(f)
    home = flag(args, "--home-dir")
    shell = flag(args, "--shell", "/bin/sh")
    comment = flag(args, "--comment", "")
    extra = flag(args, "--groups", "")
    name = args[-1]
    passwd = lines("etc/passwd")
    if any(line.split(":")[0] == name for line in passwd):
        print("useradd: user '%s' already exists" % name, file=sys.stderr)
        return 9
    used = {int(line.split(":")[2]) for line in passwd}
    uid = next(n for n in (range(900, 999) if system else range(1000, 60000)) if n not in used)
    home = home or "/home/%s" % name
    passwd.append("%s:x:%d:%d:%s:%s:%s" % (name, uid, uid, comment, home, shell))
    put("etc/passwd", passwd)
    group = lines("etc/group")
    group.append("%s:x:%d:" % (name, uid))
    for g in filter(None, extra.split(",")):
        group = [line + ("," if line.split(":")[3] else "") + name if line.split(":")[0] == g else line
                 for line in group]
    put("etc/group", group)
    if not system:
        os.makedirs(p(home.lstrip("/")), exist_ok=True)
    return 0


def usermod(args):
    args = list(args)
    comment = flag(args, "--comment")
    name = args[-1]
    out = []
    for line in lines("etc/passwd"):
        parts = line.split(":")
        if parts[0] == name and comment is not None:
            parts[4] = comment
        out.append(":".join(parts))
    put("etc/passwd", out)
    return 0


def userdel(args):
    name = args[-1]
    home = None
    keep = []
    for line in lines("etc/passwd"):
        if line.split(":")[0] == name:
            home = line.split(":")[5]
        else:
            keep.append(line)
    if home is None:
        return 6
    put("etc/passwd", keep)
    put("etc/group", [line for line in lines("etc/group") if line.split(":")[0] != name])
    put("etc/shadow", [line for line in lines("etc/shadow") if line.split(":")[0] != name])
    if "--remove" in args:
        shutil.rmtree(p(home.lstrip("/")), ignore_errors=True)
    return 0


def chpasswd(_args):
    data = sys.stdin.read()
    name, _sep, password = data.rstrip("\n").partition(":")
    if not any(line.split(":")[0] == name for line in lines("etc/passwd")):
        return 1
    shadow = [line for line in lines("etc/shadow") if line.split(":")[0] != name]
    shadow.append("%s:%s" % (name, hashlib.sha256(password.encode()).hexdigest()))
    put("etc/shadow", shadow)
    return 0


def localedef(args):
    if args == ["--list-archive"]:
        for line in lines("../compiled.txt"):
            print(line)
        return 0
    return 1


def locale_gen(_args):
    made = set(lines("../compiled.txt"))
    for line in lines("etc/locale.gen"):
        line = line.strip()
        if line and not line.startswith("#"):
            name = line.split()[0]
            if ".UTF-8" not in name:
                base, at, mod = name.partition("@")
                name = base + ".UTF-8" + (at + mod if at else "")
            made.add(name.replace("UTF-8", "utf8"))
    put("../compiled.txt", sorted(made))
    print("Generating locales...")
    return 0


def nmcli(args):
    if args[:2] == ["connection", "load"]:
        return 0 if os.path.isfile(p(args[2].lstrip("/"))) else 1
    if "up" in args:
        ident = args[-1]
        for name in os.listdir(p("etc/NetworkManager/system-connections")):
            if ident in name:
                text = open(p("etc/NetworkManager/system-connections/" + name), encoding="utf-8").read()
                if "psk=wrong" in text:
                    print("Error: Connection activation failed: Secrets were required, but not provided.")
                    return 4
                return 0
        return 10
    return 0


def kite_update(args):
    fail = os.environ.get("STANDIN_FAIL", "").split(",")
    if args[:1] == ["--add"]:
        print("Adding %s" % args[1])
        return 1 if args[1] in fail else 0
    import time
    time.sleep(float(os.environ.get("STANDIN_SLOW", "0") or 0))
    print("Updates in KiteOS v9.9.9:")
    print("  kite-shell 2.1.71 -> 2.1.72")
    print("Installing…")
    print("KiteOS updated to v9.9.9.")
    return 1 if "update" in fail else 0


def session_switch(args):
    root = args[1] if args[:1] == ["--root"] else None
    conf = "/etc/kite/greetd.toml" if os.path.exists(p("etc/kite/greetd.toml")) else \
        "/usr/share/kite/shell/greetd.toml"
    put("etc/systemd/system/greetd.service.d/kite.conf",
        ["[Service]", "ExecStart=", "ExecStart=/usr/sbin/greetd --config %s" % conf])
    log("kite-session-switch-root", [root])
    return 0


def systemctl(args):
    args = [a for a in args if not a.startswith("--root=")]
    if args[:1] in (["enable"], ["disable"]):
        link = p("etc/systemd/system/multi-user.target.wants/%s" % args[1])
        if args[0] == "enable":
            os.makedirs(os.path.dirname(link), exist_ok=True)
            open(link, "w").close()
        elif os.path.exists(link):
            os.remove(link)
    return 0


def visudo(args):
    real = shutil.which("visudo", path="/usr/sbin:/sbin:/usr/bin")
    if real:
        os.execv(real, [real] + args)
    return 0


def signin_tool(name, args):
    if name == "fprintd-enroll":
        print("Enroll result: enroll-stage-passed")
        print("Enroll result: enroll-completed")
    elif name == "kite-face":
        print("Adding face model for the user")
        print("Scan complete")
    return 0


def main(argv):
    name, args = argv[1], argv[2:]
    log(name, args, {"sudo_uid": os.environ.get("SUDO_UID")} if name == "kite-face" else None)
    table = {"useradd": useradd, "usermod": usermod, "userdel": userdel, "chpasswd": chpasswd,
             "localedef": localedef, "locale-gen": locale_gen, "nmcli": nmcli, "kite-update": kite_update,
             "kite-session-switch": session_switch, "systemctl": systemctl, "visudo": visudo}
    if name in table:
        return table[name](args)
    if name in ("kite-face", "kite-signin", "fprintd-enroll"):
        return signin_tool(name, args)
    return 0            # hostname, timedatectl, systemd-run: logged only


if __name__ == "__main__":
    sys.exit(main(sys.argv))
