"""One thing for the installer to do. Every action can say what it does
(describe(), printed by --dry-run and written to the log) and do it
(run(rt), rt being the runner). A failure raises ActionError; an action
with ignore=True only logs it and the install goes on (what Calamares'
"-" prefix did for KiteOS's own steps).

The passphrase is never part of an action: Run(stdin=SECRET) asks the
runner for it when the command starts."""
import os
import shlex
import shutil
import time


class ActionError(Exception):
    pass


class _Secret:
    def __repr__(self):
        return "SECRET"


SECRET = _Secret()


class Action:
    ignore = False

    def describe(self, rt):
        raise NotImplementedError

    def run(self, rt):
        raise NotImplementedError


class Run(Action):
    """A command. chroot=True runs it inside the new system (timeout None:
    no limit). stdin: None,
    SECRET (the passphrase, exactly as typed) or a text (an sfdisk script).
    only_if: a path in the new system that must exist, else it is skipped."""

    def __init__(self, argv, chroot=False, stdin=None, ok=(0,), ignore=False, timeout=600,
                 progress=None, only_if=None, critical=False):
        self.argv = list(argv)
        # critical: a tool that must never be stopped half way (a file system
        # being shrunk): no time limit, and a request to stop waits for it.
        self.critical = critical
        self.chroot = chroot
        self.stdin = stdin
        self.ok = tuple(ok)
        self.ignore = ignore
        self.timeout = timeout
        self.progress = progress
        self.only_if = only_if

    def full_argv(self, rt):
        return (["chroot", rt.target] if self.chroot else []) + self.argv

    def describe(self, rt):
        text = "$ " + shlex.join(self.full_argv(rt))
        if self.stdin is SECRET:
            text += " < (passphrase)"
        elif self.stdin is not None:
            text += " <<< " + shlex.quote(self.stdin)
        if self.only_if:
            text += "   (if %s exists)" % self.only_if
        if self.ignore:
            text += "   (a failure is only noted)"
        return text

    def run(self, rt):
        if self.only_if and not os.path.lexists(rt.in_target(self.only_if)):
            rt.log("skipped: %s is not in the new system" % self.only_if)
            return
        if self.stdin is SECRET:
            data = rt.secret()
        elif self.stdin is not None:
            data = self.stdin.encode("utf-8")
        else:
            data = None
        rc = rt.run_process(self.full_argv(rt), data, self.timeout, self.progress)
        if rc not in self.ok:
            raise ActionError("%s stopped with status %s" % (self.argv[0], rc))


class Write(Action):
    """A file with this text (or bytes), made with this mode."""

    def __init__(self, path, text, mode=0o644):
        self.path, self.text, self.mode = path, text, mode

    def describe(self, rt):
        body = self.text if isinstance(self.text, str) else "(%d bytes)" % len(self.text)
        return "write %s (mode %o):\n%s" % (self.path, self.mode, body.rstrip("\n"))

    def run(self, rt):
        rt.check_inside(self.path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        data = self.text.encode("utf-8") if isinstance(self.text, str) else self.text
        if os.path.lexists(self.path):
            os.unlink(self.path)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, self.mode)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(self.path, self.mode)


class RandomFile(Action):
    """NBYTES random bytes (a key file, a random seed), made with MODE."""

    def __init__(self, path, nbytes, mode=0o600):
        self.path, self.nbytes, self.mode = path, nbytes, mode

    def describe(self, rt):
        return "write %d random bytes to %s (mode %o)" % (self.nbytes, self.path, self.mode)

    def run(self, rt):
        Write(self.path, os.urandom(self.nbytes), self.mode).run(rt)


class Symlink(Action):
    def __init__(self, points_to, path):
        self.points_to, self.path = points_to, path

    def describe(self, rt):
        return "link %s -> %s" % (self.path, self.points_to)

    def run(self, rt):
        rt.check_inside(self.path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if os.path.lexists(self.path):
            if os.path.isdir(self.path) and not os.path.islink(self.path):
                shutil.rmtree(self.path)
            else:
                os.unlink(self.path)
        os.symlink(self.points_to, self.path)


class Remove(Action):
    """Remove a file or a folder (with what is in it) in the new system."""

    def __init__(self, path):
        self.path = path

    def describe(self, rt):
        return "remove %s" % self.path

    def run(self, rt):
        rt.check_inside(self.path)
        if os.path.isdir(self.path) and not os.path.islink(self.path):
            shutil.rmtree(self.path)
        elif os.path.lexists(self.path):
            os.unlink(self.path)


class Mkdir(Action):
    def __init__(self, path):
        self.path = path

    def describe(self, rt):
        return "make folder %s" % self.path

    def run(self, rt):
        os.makedirs(self.path, exist_ok=True)


class SetKeys(Action):
    """Set KEY=value lines in a shell-style settings file (/etc/default/grub):
    a line that sets the key (commented out or not) is replaced, a missing
    key is added at the end. What Calamares' grubcfg step does."""

    def __init__(self, path, items):
        self.path, self.items = path, dict(items)

    def describe(self, rt):
        return "set in %s: %s" % (self.path, " ".join("%s=%s" % kv for kv in self.items.items()))

    def run(self, rt):
        rt.check_inside(self.path)
        try:
            with open(self.path, encoding="utf-8") as f:
                lines = f.read().splitlines()
        except FileNotFoundError:
            lines = []
        left = dict(self.items)
        out = []
        for line in lines:
            key = line.strip().lstrip("#").split("=", 1)[0].strip()
            if "=" in line and key in left:
                out.append("%s=%s" % (key, left.pop(key)))
            else:
                out.append(line)
        out += ["%s=%s" % kv for kv in left.items()]
        mode = os.stat(self.path).st_mode & 0o7777 if os.path.exists(self.path) else 0o644
        Write(self.path, "\n".join(out) + "\n", mode).run(rt)


class SetLocale(Action):
    """LANG in /etc/locale.conf, generated first when the new system
    lacks it (Calamares' localecfg). An unknown language falls back to
    C.UTF-8, which is always there."""

    def __init__(self, lang):
        self.lang = lang

    def describe(self, rt):
        return "language %s: in /etc/locale.gen (locale-gen) and /etc/locale.conf" % self.lang

    def run(self, rt):
        lang = self.lang
        if lang not in ("C", "C.UTF-8", "POSIX"):
            charset = "UTF-8" if "." not in lang or lang.split(".", 1)[1].split("@")[0].lower() in ("utf-8", "utf8") \
                else lang.split(".", 1)[1]
            entry = "%s %s" % (lang, charset)
            supported = rt.in_target("/usr/share/i18n/SUPPORTED")
            try:
                with open(supported, encoding="utf-8", errors="replace") as f:
                    known = {line.strip() for line in f}
            except OSError:
                known = set()
            if entry not in known:
                rt.log("the language %s is not one the new system can make: C.UTF-8 instead" % lang)
                lang = "C.UTF-8"
            else:
                gen = rt.in_target("/etc/locale.gen")
                try:
                    with open(gen, encoding="utf-8") as f:
                        lines = f.read().splitlines()
                except OSError:
                    lines = []
                found = False
                for i, line in enumerate(lines):
                    if line.lstrip("# ").strip() == entry:
                        lines[i], found = entry, True
                if not found:
                    lines.append(entry)
                Write(gen, "\n".join(lines) + "\n").run(rt)
                if os.path.exists(rt.in_target("/usr/sbin/locale-gen")):
                    Run(["locale-gen"], chroot=True, timeout=900).run(rt)
                else:
                    rt.log("locale-gen is not in the new system: %s is left for the first-start setup" % lang)
        # /etc/default/locale is Debian's link to it: a file of its own there would hide what is set later
        Write(rt.in_target("/etc/locale.conf"), "LANG=%s\n" % lang).run(rt)
        Symlink("../locale.conf", rt.in_target("/etc/default/locale")).run(rt)


class Require(Action):
    """Stop with MESSAGE when PATH is missing from the new system."""

    def __init__(self, path, message):
        self.path, self.message = path, message

    def describe(self, rt):
        return "check that %s is there" % self.path

    def run(self, rt):
        if not os.access(rt.in_target(self.path), os.X_OK):
            raise ActionError(self.message)


class WaitDevice(Action):
    """Wait for udev to make a device node (after the partition table changed)."""

    def __init__(self, path, timeout=20):
        self.path, self.timeout = path, timeout

    def describe(self, rt):
        return "wait for %s" % self.path

    def run(self, rt):
        end = time.monotonic() + self.timeout
        while not os.path.exists(rt.dev_path(self.path)):
            if time.monotonic() > end:
                raise ActionError("%s did not appear" % self.path)
            time.sleep(0.25)


class CheckPartition(Action):
    """The kernel's own view of a new partition must be where the plan put
    it, before anything is written to it (a wrong number would mean writing
    over someone's files)."""

    def __init__(self, path, start, size=None):
        self.path, self.start, self.size = path, start, size

    def describe(self, rt):
        return "check that %s starts at byte %d%s" % (self.path, self.start,
                                                       "" if self.size is None else " and has %d bytes" % self.size)

    def run(self, rt):
        base = rt.sys_path("/sys/class/block/%s" % os.path.basename(self.path))
        try:
            with open(os.path.join(base, "start")) as f:
                start = int(f.read()) * 512
            with open(os.path.join(base, "size")) as f:
                size = int(f.read()) * 512
        except (OSError, ValueError) as e:
            raise ActionError("could not read where %s is (%s)" % (self.path, e))
        if start != self.start or (self.size is not None and size != self.size):
            raise ActionError("%s is at byte %d with %d bytes, not where it was meant to be" % (
                self.path, start, size))


class CopyLog(Action):
    def __init__(self, path):
        self.path = path

    def describe(self, rt):
        return "copy the installer's log to %s" % self.path

    def run(self, rt):
        rt.copy_log(self.path)


class Unmount(Action):
    """Unmount PATH and everything under it, a few tries (a process that
    just ended may still hold it), lazily as the last resort."""

    def __init__(self, path, ignore=False):
        self.path, self.ignore = path, ignore

    def describe(self, rt):
        return "$ umount -R %s" % shlex.quote(self.path)

    def run(self, rt):
        for attempt in range(4):
            if rt.run_process(["umount", "-R", self.path], None, 120) == 0:
                return
            time.sleep(1 + attempt)
        if rt.run_process(["umount", "-R", "-l", self.path], None, 120) == 0:
            rt.log("%s was only unmounted lazily (something still used it)" % self.path)
            return
        raise ActionError("%s could not be unmounted" % self.path)
