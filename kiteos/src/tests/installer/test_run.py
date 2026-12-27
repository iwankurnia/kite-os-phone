"""kite-install-run itself, end to end, with stand-ins for every tool it
starts (PATH holds only the stand-ins, so no real disk tool can be
reached), a scratch folder as the new system and recorded probes under
disk names no computer has. Checks the output lines, the files written
into the new system, and that the passphrase reaches cryptsetup's stdin
and nothing else (not a command line, not the output, not the log)."""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from helpers import probe_of, renamed
from kiteinstall import planner
from kiteinstall.actions import CheckPartition

HERE = os.path.dirname(os.path.realpath(__file__))
BACKEND = os.path.realpath(os.path.join(HERE, "../../live/config/includes.chroot/usr/lib/kite/installer/kite-install-run"))
PASS = "Kite secret 9!"
TOOLS = ("wipefs", "sfdisk", "udevadm", "partx", "mkfs.fat", "mkfs.ext4", "cryptsetup", "mount", "umount",
         "unsquashfs", "rsync", "chroot", "ntfsresize", "e2fsck", "resize2fs", "swapoff", "sync")

STANDIN = """#!%s -I
import json, os, sys
name = os.path.basename(sys.argv[0])
data = sys.stdin.buffer.read()
with open(os.environ["KITE_TEST_CALLS"], "a") as f:
    f.write(json.dumps({"argv": [name] + sys.argv[1:], "stdin": data.decode("utf-8", "replace")}) + "\\n")
line = " ".join([name] + sys.argv[1:])
fail = os.environ.get("KITE_TEST_FAIL")
if fail and fail in line:
    print("stand-in: %%s fails on purpose" %% name)
    sys.exit(1)
if name == "ntfsresize" and "--force" in sys.argv and os.environ.get("KITE_TEST_SLOW_RESIZE"):
    import time
    print("resizing", flush=True)
    time.sleep(3)
    with open(os.environ["KITE_TEST_SLOW_RESIZE"], "w") as f:
        f.write("finished\\n")
if name == "unsquashfs":
    for n in (0, 12, 50, 99, 100):
        print(n, flush=True)
    if os.environ.get("KITE_TEST_SLEEP"):
        import time
        time.sleep(60)
print("stand-in %%s ran" %% name)
"""


class FakeRun(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="kite-install-run-")
        self.bin = os.path.join(self.dir, "bin")
        os.makedirs(self.bin)
        standin = os.path.join(self.dir, "standin")
        with open(standin, "w") as f:
            f.write(STANDIN % sys.executable)
        os.chmod(standin, 0o755)
        for t in TOOLS:
            os.symlink(standin, os.path.join(self.bin, t))
        self.target = os.path.join(self.dir, "target")
        self.dev = os.path.join(self.dir, "devroot")
        self.sys = os.path.join(self.dir, "sysroot")
        self.calls = os.path.join(self.dir, "calls.jsonl")
        self.log = os.path.join(self.dir, "var/log/kite-installer.log")
        t = self.target
        self.put("etc/default/grub", 'GRUB_DEFAULT=0\nGRUB_TIMEOUT=5\nGRUB_CMDLINE_LINUX_DEFAULT="quiet"\n'
                                     '#GRUB_DISABLE_OS_PROBER=false\n')
        self.put("etc/locale.gen", "# en_GB.UTF-8 UTF-8\n# en_US.UTF-8 UTF-8\n")
        self.put("usr/share/i18n/SUPPORTED", "en_GB.UTF-8 UTF-8\nen_US.UTF-8 UTF-8\nid_ID.UTF-8 UTF-8\n")
        self.put("usr/sbin/locale-gen", "", 0o755)
        self.put("usr/sbin/plymouth-set-default-theme", "", 0o755)
        self.put("usr/lib/kite/setup/kite-setup-apply", "", 0o755)
        self.put("usr/lib/kite/installer/finish-install", "", 0o755)
        self.put("etc/xdg/autostart/kite-install-auto.desktop", "")
        self.put("etc/apt/sources.list.d/base.list", "deb http://deb.debian.org/debian trixie main\n")
        self.put("etc/machine-id", "0123456789abcdef0123456789abcdef\n")
        os.makedirs(os.path.join(t, "var/lib/dbus"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def put(self, rel, content, mode=0o644):
        path = os.path.join(self.target, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(content)
        os.chmod(path, mode)

    def nodes(self, plan, data):
        """Device nodes and the kernel's view of the partitions the plan
        makes, as they will be after its partition step."""
        steps, summary = planner.build(plan, data, planner.Context(target=self.target, seed=3))
        for s in steps:
            for a in s.actions:
                if isinstance(a, CheckPartition):
                    base = os.path.join(self.sys, "sys/class/block", os.path.basename(a.path))
                    os.makedirs(base, exist_ok=True)
                    with open(os.path.join(base, "start"), "w") as f:
                        f.write("%d\n" % (a.start // 512))
                    with open(os.path.join(base, "size"), "w") as f:
                        f.write("%d\n" % ((a.size or 1024 ** 3) // 512))
                    node = os.path.join(self.dev, a.path.lstrip("/"))
                    os.makedirs(os.path.dirname(node), exist_ok=True)
                    open(node, "w").close()
        return summary

    def env(self, **more):
        env = {"PATH": self.bin, "HOME": os.environ["HOME"], "KITE_INSTALL_PATH": self.bin,
               "KITE_INSTALL_PATH_ONLY": "1", "KITE_INSTALL_ALLOW_USER": "1", "KITE_INSTALL_TARGET": self.target,
               "KITE_INSTALL_SQUASHFS": "/run/live/medium/live/filesystem.squashfs", "KITE_INSTALL_LOG": self.log,
               "KITE_INSTALL_PLYMOUTH_THEME": "kite", "KITE_INSTALL_DEV_ROOT": self.dev,
               "KITE_INSTALL_SYS_ROOT": self.sys, "KITE_TEST_CALLS": self.calls}
        env.update(more)
        return env

    def start(self, plan, data, env):
        with open(os.path.join(self.dir, "plan.json"), "w") as f:
            json.dump(plan, f)
        with open(os.path.join(self.dir, "probe.json"), "w") as f:
            json.dump(data, f)
        return subprocess.Popen([sys.executable, "-I", "-B", BACKEND, "run", os.path.join(self.dir, "plan.json"),
                                 "--probe", os.path.join(self.dir, "probe.json")], stdout=subprocess.PIPE,
                                stdin=subprocess.DEVNULL, env=env)

    def run_backend(self, plan, data, stdin="", extra=(), fail=None):
        with open(os.path.join(self.dir, "plan.json"), "w") as f:
            json.dump(plan, f)
        with open(os.path.join(self.dir, "probe.json"), "w") as f:
            json.dump(data, f)
        env = {"PATH": self.bin, "HOME": os.environ["HOME"], "KITE_INSTALL_PATH": self.bin,
               "KITE_INSTALL_PATH_ONLY": "1", "KITE_INSTALL_ALLOW_USER": "1", "KITE_INSTALL_TARGET": self.target,
               "KITE_INSTALL_SQUASHFS": "/run/live/medium/live/filesystem.squashfs", "KITE_INSTALL_LOG": self.log,
               "KITE_INSTALL_PLYMOUTH_THEME": "kite", "KITE_INSTALL_DEV_ROOT": self.dev,
               "KITE_INSTALL_SYS_ROOT": self.sys, "KITE_TEST_CALLS": self.calls}
        if fail:
            env["KITE_TEST_FAIL"] = fail
        r = subprocess.run([sys.executable, "-I", "-B", BACKEND, "run", os.path.join(self.dir, "plan.json"),
                            "--probe", os.path.join(self.dir, "probe.json"), "--seed", "3"] + list(extra),
                           input=stdin.encode(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, timeout=120)
        out = r.stdout.decode()
        calls = []
        if os.path.exists(self.calls):
            with open(self.calls) as f:
                calls = [json.loads(line) for line in f]
        return r.returncode, out, calls

    def read(self, rel):
        with open(os.path.join(self.target, rel)) as f:
            return f.read()

    # -------------------------------------------------------------- tests --
    def test_encrypted_erase(self):
        data = renamed(probe_of("empty-nvme"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "erase", "disk": "/dev/kitetestn1", "encrypt": True, "language": "en_GB.UTF-8",
                "keyboard": {"model": "pc105", "layout": "gb", "variant": "", "options": ""}}
        summary = self.nodes(plan, data)
        rc, out, calls = self.run_backend(plan, data, stdin=PASS + "\nsecond line ignored\n")
        lines = out.splitlines()
        self.assertEqual(rc, 0, out)
        self.assertEqual(lines[-1], "DONE")
        # every line is one of the five kinds
        for line in lines:
            self.assertRegex(line, r"^(STEP [a-z]+ \S.*|PROGRESS [01]\.\d{3}|LOG .*|DONE|FAILED \S+ .*)$")
        steps = [l.split()[1] for l in lines if l.startswith("STEP ")]
        self.assertEqual(steps, ["partition", "format", "mount", "copy", "keyfile", "fstab", "identity", "sources",
                                 "hibernate", "bootloader", "cleanup", "drivers", "signin", "initramfs", "finish",
                                 "setup", "unmount"])
        progress = [float(l.split()[1]) for l in lines if l.startswith("PROGRESS ")]
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(progress[-1], 1.0)
        self.assertGreater(len([p for p in progress if 0.05 < p < 0.6]), 3)  # the copy moves the bar

        # the passphrase: cryptsetup's stdin, exactly as typed, three times; nowhere else
        crypt = [c for c in calls if c["argv"][0] == "cryptsetup" and c["stdin"]]
        self.assertEqual([c["stdin"] for c in crypt], [PASS] * 3)
        self.assertEqual([c["argv"][-1] for c in crypt][:1], ["/dev/kitetestn1p2"])
        for c in calls:
            self.assertNotIn(PASS, " ".join(c["argv"]))
            if c["argv"][0] != "cryptsetup":
                self.assertNotIn(PASS, c["stdin"])
        self.assertNotIn(PASS, out)
        with open(self.log) as f:
            log = f.read()
        self.assertNotIn(PASS, log)
        self.assertNotIn("second line", out + log)
        self.assertEqual(stat.S_IMODE(os.stat(self.log).st_mode), 0o600)

        # the new system
        mapper = summary["mapper"]
        fstab = self.read("etc/fstab")
        self.assertRegex(fstab, r"/dev/mapper/%s\s+/\s+ext4\s+defaults,noatime\s+0 1" % mapper)
        self.assertRegex(fstab, r"UUID=[0-9A-F]{4}-[0-9A-F]{4}\s+/boot/efi\s+vfat\s+defaults,umask=0077\s+0 2")
        crypttab = [l for l in self.read("etc/crypttab").splitlines() if l and not l.startswith("#")]
        self.assertRegex(crypttab[0], r"^luks-[0-9a-f-]+\s+UUID=[0-9a-f-]+\s+/crypto_keyfile\.bin\s+luks,discard,keyscript=/bin/cat$")
        key = os.path.join(self.target, "crypto_keyfile.bin")
        self.assertEqual(os.path.getsize(key), 2048)
        self.assertEqual(stat.S_IMODE(os.stat(key).st_mode), 0o600)
        self.assertTrue(os.access(os.path.join(self.target, "usr/share/initramfs-tools/hooks/encrypt_hook"), os.X_OK))
        grub = self.read("etc/default/grub")
        self.assertIn("GRUB_ENABLE_CRYPTODISK=y\n", grub)
        self.assertIn('GRUB_CMDLINE_LINUX_DEFAULT="quiet"', grub)  # the rest as it was
        self.assertRegex(self.read("etc/machine-id"), r"^[0-9a-f]{32}\n$")
        self.assertNotEqual(self.read("etc/machine-id"), "0123456789abcdef0123456789abcdef\n")
        self.assertEqual(os.readlink(os.path.join(self.target, "var/lib/dbus/machine-id")), "/etc/machine-id")
        self.assertEqual(self.read("etc/hostname"), "kiteos\n")
        self.assertIn("127.0.1.1\tkiteos", self.read("etc/hosts"))
        self.assertEqual(self.read("etc/default/locale"), "LANG=en_GB.UTF-8\n")
        self.assertIn("\nen_GB.UTF-8 UTF-8\n", "\n" + self.read("etc/locale.gen"))
        self.assertIn("# en_US.UTF-8 UTF-8", self.read("etc/locale.gen"))
        self.assertIn('XKBLAYOUT="gb"', self.read("etc/default/keyboard"))
        self.assertEqual(os.readlink(os.path.join(self.target, "etc/localtime")), "/usr/share/zoneinfo/Etc/UTC")
        self.assertIn("trixie-security", self.read("etc/apt/sources.list"))
        for gone in ("etc/apt/sources.list.d/base.list", "etc/dpkg/dpkg.cfg.d/kite-installer-unsafe-io",
                     "usr/lib/kite/installer", "etc/xdg/autostart/kite-install-auto.desktop"):
            self.assertFalse(os.path.lexists(os.path.join(self.target, gone)), gone)
        self.assertFalse(os.path.exists(os.path.join(self.target, "etc/default/grub.d/zz-kite-dual-boot.cfg")))
        copied = os.path.join(self.target, "var/log/kite-installer.log")
        self.assertEqual(stat.S_IMODE(os.stat(copied).st_mode), 0o600)

        # the commands, in order, as the stand-ins saw them
        argv = [c["argv"] for c in calls]
        chrooted = [a[2:] for a in argv if a[0] == "chroot"]
        self.assertTrue(all(a[1] == self.target for a in argv if a[0] == "chroot"))
        self.assertIn(["/usr/lib/kite/setup/kite-setup-apply", "prepare"], chrooted)
        self.assertIn(["grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi", "--bootloader-id=KiteOS",
                       "--force"], chrooted)
        self.assertIn(["locale-gen"], chrooted)
        self.assertIn(["plymouth-set-default-theme", "kite"], chrooted)
        self.assertEqual(argv[-2:], [["umount", "-R", self.target], ["cryptsetup", "close", mapper]])
        order = [a[0] if a[0] != "chroot" else a[2] for a in argv]
        self.assertLess(order.index("unsquashfs"), order.index("/usr/sbin/kite-hibernate-setup"))
        self.assertLess(order.index("/usr/sbin/kite-hibernate-setup"), order.index("grub-install"))
        self.assertLess(order.index("update-initramfs"), order.index("/usr/lib/kite/setup/kite-setup-apply"))

    def test_alongside_windows(self):
        data = renamed(probe_of("windows11"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "alongside", "disk": "/dev/kitetestn1", "encrypt": False, "language": "id_ID.UTF-8",
                "keyboard": {"layout": "us"}, "shrink": {"partition": "/dev/kitetestn1p3", "kite_size": 60 * 1024 ** 3}}
        self.nodes(plan, data)
        rc, out, calls = self.run_backend(plan, data)
        self.assertEqual(rc, 0, out)
        resize = [c for c in calls if c["argv"][0] == "ntfsresize"]
        self.assertEqual(resize[0]["argv"][1], "--no-action")
        self.assertEqual(resize[1]["argv"][1], "--force")
        self.assertEqual(resize[1]["stdin"], "y\n")
        self.assertFalse([c for c in calls if c["argv"][0] in ("mkfs.fat", "cryptsetup")])
        self.assertFalse([c for c in calls if c["argv"][0] == "wipefs" and "/dev/kitetestn1p3" in c["argv"]])
        self.assertIn("Windows on /dev/kitetestn1p3", self.read("etc/default/grub.d/zz-kite-dual-boot.cfg"))
        self.assertIn("UUID=4A1B-2C3D", self.read("etc/fstab"))
        self.assertEqual(self.read("etc/default/locale"), "LANG=id_ID.UTF-8\n")
        self.assertEqual(self.read("etc/locale.conf"), "LANG=id_ID.UTF-8\n")     # one file and Debian's link to it
        self.assertFalse(self.read("etc/crypttab").replace("#", "").strip().startswith("luks"))

    def test_a_failing_step_stops_and_says_which(self):
        data = renamed(probe_of("empty-nvme"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "erase", "disk": "/dev/kitetestn1", "encrypt": False}
        self.nodes(plan, data)
        rc, out, calls = self.run_backend(plan, data, fail="grub-install")
        self.assertEqual(rc, 1)
        last = out.splitlines()[-1]
        self.assertTrue(last.startswith("FAILED bootloader "), last)
        self.assertIn("grub-install", last)
        self.assertFalse([c for c in calls if "update-initramfs" in c["argv"]])
        self.assertTrue(os.path.lexists(os.path.join(self.target, "usr/lib/kite/installer")))

    def test_ignored_failures_go_on(self):
        data = renamed(probe_of("empty-nvme"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "erase", "disk": "/dev/kitetestn1", "encrypt": False}
        self.nodes(plan, data)
        rc, out, _ = self.run_backend(plan, data, fail="kite-drivers")
        self.assertEqual(rc, 0, out)
        self.assertIn("LOG note: that did not work", out)

    def test_setup_program_missing(self):
        os.unlink(os.path.join(self.target, "usr/lib/kite/setup/kite-setup-apply"))
        data = renamed(probe_of("empty-nvme"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "erase", "disk": "/dev/kitetestn1", "encrypt": False}
        self.nodes(plan, data)
        rc, out, _ = self.run_backend(plan, data)
        self.assertEqual(rc, 1)
        self.assertRegex(out.splitlines()[-1], r"^FAILED setup .*first-start setup.*missing")

    def test_partition_in_the_wrong_place_is_not_written_to(self):
        data = renamed(probe_of("empty-nvme"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "erase", "disk": "/dev/kitetestn1", "encrypt": False}
        self.nodes(plan, data)
        with open(os.path.join(self.sys, "sys/class/block/kitetestn1p2/start"), "w") as f:
            f.write("4096\n")
        rc, out, calls = self.run_backend(plan, data)
        self.assertEqual(rc, 1)
        self.assertTrue(out.splitlines()[-1].startswith("FAILED partition "))
        self.assertFalse([c for c in calls if c["argv"][0].startswith("mkfs")])

    def test_no_passphrase(self):
        data = renamed(probe_of("empty-nvme"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "erase", "disk": "/dev/kitetestn1", "encrypt": True}
        rc, out, calls = self.run_backend(plan, data, stdin="")
        self.assertEqual((rc, out.strip()), (1, "FAILED plan No passphrase was given for the encryption."))
        self.assertEqual(calls, [])

    def test_refused_plan_touches_nothing(self):
        data = renamed(probe_of("empty-nvme"), "/dev/nvme0n1", "/dev/kitetestn1")
        rc, out, calls = self.run_backend({"mode": "erase", "disk": "/dev/sdb"}, data)
        self.assertEqual(rc, 1)
        self.assertRegex(out.strip(), r"^FAILED plan .*USB stick")
        self.assertEqual(calls, [])

    def test_dry_run(self):
        data = renamed(probe_of("windows11"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "alongside", "disk": "/dev/kitetestn1", "encrypt": True,
                "shrink": {"partition": "/dev/kitetestn1p3", "kite_size": 60 * 1024 ** 3}}
        os.unlink(os.path.join(self.target, "usr/lib/kite/setup/kite-setup-apply"))  # not even checked
        rc, out, calls = self.run_backend(plan, data, stdin=PASS + "\n", extra=["--dry-run"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(calls, [])
        self.assertFalse(os.path.exists(self.log))
        self.assertEqual(out.splitlines()[-1], "DONE")
        self.assertIn("LOG $ ntfsresize --no-action --size", out)
        self.assertIn("LOG $ cryptsetup --batch-mode --type luks1", out)
        self.assertIn("< (passphrase)", out)
        self.assertNotIn(PASS, out)
        self.assertIn("LOG $ chroot %s /usr/lib/kite/setup/kite-setup-apply prepare" % self.target, out)
        self.assertFalse(os.path.exists(os.path.join(self.target, "etc/fstab")))
        self.assertTrue(os.path.lexists(os.path.join(self.target, "usr/lib/kite/installer")))

    def test_stopped_while_copying(self):
        import signal
        import time
        data = renamed(probe_of("empty-nvme"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "erase", "disk": "/dev/kitetestn1", "encrypt": False}
        self.nodes(plan, data)
        with open(os.path.join(self.dir, "plan.json"), "w") as f:
            json.dump(plan, f)
        with open(os.path.join(self.dir, "probe.json"), "w") as f:
            json.dump(data, f)
        env = {"PATH": self.bin, "HOME": os.environ["HOME"], "KITE_INSTALL_PATH": self.bin,
               "KITE_INSTALL_PATH_ONLY": "1", "KITE_INSTALL_ALLOW_USER": "1", "KITE_INSTALL_TARGET": self.target,
               "KITE_INSTALL_SQUASHFS": "/x.squashfs", "KITE_INSTALL_LOG": self.log, "KITE_INSTALL_PLYMOUTH_THEME": "",
               "KITE_INSTALL_DEV_ROOT": self.dev, "KITE_INSTALL_SYS_ROOT": self.sys, "KITE_TEST_CALLS": self.calls,
               "KITE_TEST_SLEEP": "1"}
        proc = subprocess.Popen([sys.executable, "-I", "-B", BACKEND, "run", os.path.join(self.dir, "plan.json"), "--probe",
                                 os.path.join(self.dir, "probe.json")], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                env=env)
        lines = []
        for raw in proc.stdout:
            lines.append(raw.decode().rstrip("\n"))
            if lines[-1] == "STEP copy Copying KiteOS":
                time.sleep(1.5)
                proc.send_signal(signal.SIGTERM)
                break
        rest = proc.communicate(timeout=30)[0].decode().splitlines()
        self.assertEqual(proc.returncode, 1)
        self.assertTrue(rest[-1].startswith("FAILED copy The installer was stopped."), rest[-1])
        # the stand-in was ended with it, nothing left running
        out = subprocess.run(["ps", "-eo", "args"], stdout=subprocess.PIPE).stdout.decode() \
            if shutil.which("ps") else ""
        self.assertNotIn(self.bin + "/unsquashfs", out)

    def alongside_plan(self):
        data = renamed(probe_of("windows11"), "/dev/nvme0n1", "/dev/kitetestn1")
        plan = {"mode": "alongside", "disk": "/dev/kitetestn1", "encrypt": False,
                "shrink": {"partition": "/dev/kitetestn1p3", "kite_size": 60 * 1024 ** 3}}
        self.nodes(plan, data)
        return plan, data

    def test_a_resize_is_never_cut_short(self):
        import signal
        plan, data = self.alongside_plan()
        marker = os.path.join(self.dir, "resize-finished")
        proc = self.start(plan, data, self.env(KITE_TEST_SLOW_RESIZE=marker))
        lines = []
        for raw in proc.stdout:
            lines.append(raw.decode().rstrip("\n"))
            if lines[-1] == "LOG resizing":
                # the app (or a person) asks it to stop, twice, mid-resize
                proc.send_signal(signal.SIGTERM)
                proc.send_signal(signal.SIGINT)
                break
        self.assertFalse(os.path.exists(marker))
        rest = proc.communicate(timeout=60)[0].decode().splitlines()
        self.assertEqual(proc.returncode, 1)
        self.assertTrue(os.path.exists(marker), "the resize was stopped half way")
        self.assertTrue(rest[-1].startswith("FAILED partition The installer was stopped."), rest[-1])
        self.assertIn("LOG cleaning up after the failure", rest)
        with open(self.calls) as f:
            calls = [json.loads(line) for line in f]
        names = [c["argv"][0] for c in calls]
        # stopped after the resize, before the next command
        self.assertEqual(names[-1], "ntfsresize")
        with open(self.log) as f:
            log = f.read()
        self.assertIn("waiting for the running tool to finish first", log)

    def test_the_app_going_away_does_not_stop_the_install(self):
        plan, data = self.alongside_plan()
        proc = self.start(plan, data, self.env(KITE_TEST_SLOW_RESIZE=os.path.join(self.dir, "m")))
        for raw in proc.stdout:
            if raw.decode().startswith("LOG resizing"):
                break
        proc.stdout.close()  # the installer app closed or crashed
        proc.wait(timeout=120)
        self.assertEqual(proc.returncode, 0)
        with open(self.log) as f:
            log = f.read()
        self.assertIn("the installer app stopped reading; the install carries on", log)
        self.assertIn(" STEP unmount Unmounting", log)
        self.assertTrue(log.rstrip().endswith(" DONE"))
        with open(self.calls) as f:
            self.assertIn("/usr/lib/kite/setup/kite-setup-apply", f.read())

    def test_usage(self):
        r = subprocess.run([sys.executable, "-I", "-B", BACKEND, "fly"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(r.returncode, 2)
        self.assertIn(b"usage", r.stderr)
        r = subprocess.run([sys.executable, "-I", "-B", BACKEND, "run", "/nonexistent/plan.json", "--dry-run"],
                           stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stdout.startswith(b"FAILED plan The plan could not be read"))

    def test_launcher(self):
        with open(BACKEND) as f:
            self.assertTrue(f.readline().startswith("#!/usr/bin/python3"))
        self.assertTrue(os.access(BACKEND, os.X_OK))
        self.assertIsNone(re.search(r"login-setup", open(BACKEND).read()))


if __name__ == "__main__":
    unittest.main()
