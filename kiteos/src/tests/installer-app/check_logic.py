#!/usr/bin/python3
"""The installer app's logic without a screen: the choices each computer
offers (model.py), the plan written for every choice, and what the back end
is handed (backend.py, through the stand-in fake-install-run): the plan in
a private file, the passphrase only as the first line of stdin, the lines
read back. Runs anywhere (GLib's main loop, no GTK, no display).

    check_logic.py INSTALLER_DIR
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, sys.argv[1])
os.environ["KITE_INSTALL_RUN"] = os.path.join(HERE, "fake-install-run")

from gi.repository import GLib  # noqa: E402
from kiteinstaller import backend, model  # noqa: E402

passed = failed = 0


def check(what, ok):
    global passed, failed
    if ok:
        passed += 1
        print("ok   " + what)
    else:
        failed += 1
        print("FAIL " + what)


def fixture(kind):
    out = subprocess.run([os.environ["KITE_INSTALL_RUN"], "probe"], env=dict(os.environ, KITE_FAKE_PROBE=kind),
                         capture_output=True, text=True, check=True).stdout
    return model.parse_probe(out)


# ------------------------------------------------------------- choices --
win = fixture("windows")
disk = model.default_disk(win)
check("windows: the internal disk is chosen, not the USB stick", disk["path"] == "/dev/nvme0n1")
check("windows: the stick KiteOS runs from is never offered", all(not d.get("live_medium") for d in model.usable_disks(win)))
kinds = [k for k, _e in model.offers(win, disk)]
check("windows: alongside, erase and choose a partition are offered", kinds == ["alongside", "erase", "partition"])
check("windows: alongside is the starting choice (it keeps Windows)", model.default_offer(win, disk)[0] == "alongside")
check("windows: the disk line names Windows, its size and free space, EFI and Recovery",
      model.disk_contents(disk).startswith("Windows 11 (412 GB, 196 GB free) · EFI · Recovery"))
check("windows: erase says what goes", model.offer_text("erase", None, disk) ==
      "Removes Windows 11 and every file on this disk.")
entry = model.offers(win, disk)[0][1]
low, high, start = model.share_range(entry)
check("share: the slider runs from KiteOS's smallest to its largest", (low, high) == (20 * 1024 ** 3, 176 * 10 ** 9))
check("share: it starts half way, on a whole GB", low <= start <= high and start % model.GB == 0)

bl = fixture("bitlocker")
bdisk = model.default_disk(bl)
bentry = model.offers(bl, bdisk)[0][1]
check("bitlocker: alongside is still shown (its page says why not)", model.default_offer(bl, bdisk)[0] == "alongside")
check("bitlocker: the reason tells how to turn BitLocker off",
      "Turn it off in Windows 11" in model.blocker_text(bentry, bdisk, bl))
check("bitlocker: the page title", model.blocker_title(bentry) == "Windows 11 can’t be shrunk yet")
for reason in ("hibernated", "dirty", "too-full", "unsupported"):
    words = model.blocker_text(dict(bentry, blocker=reason), bdisk, bl)
    check("blocker %s has its own words" % reason, words and "{" not in words and reason not in ("", None))
linux = {"partition": "/dev/sda2", "os": "Debian GNU/Linux 13", "blocker": "dirty"}
check("a Linux system's unclean file system: words of its own, not Windows' Fast startup",
      "Fast startup" not in model.blocker_text(linux, {"partitions": []}, bl))

# ------------------------------------------ what the installer cannot see into --
def with_parts(*parts):
    d = json.loads(json.dumps(disk))
    d.update(alongside=[], partitions=list(parts), esp=None)
    return d


luks = {"path": "/dev/sda2", "size": 400 * model.GB, "fstype": "crypto_LUKS", "os": None, "esp": False}
for fstype, words in (("crypto_LUKS", "an encrypted Linux partition"), ("LVM2_member", "a Linux volume group (LVM)"),
                      ("btrfs", "a Linux partition"), ("apfs", "a macOS partition")):
    d = with_parts(dict(luks, fstype=fstype))
    check("%s: nothing is chosen to begin with, erase least of all" % fstype,
          model.default_offer(win, d) == (None, None))
    check("%s: erase says what goes" % fstype,
          model.offer_text("erase", None, d) == "Removes %s and every file on this disk." % words)
d = with_parts(dict(luks))
check("LUKS: named in the disk's line", model.disk_contents(d).startswith("Encrypted Linux partition (400 GB)"))
check("LUKS: named on the Ready page", model.ready_disk_line({"mode": "erase"}, d) ==
      "An encrypted Linux partition and every file on it removed")
d = with_parts({"path": "/dev/sda1", "size": 400 * model.GB, "fstype": "exfat", "os": None, "esp": False})
check("files only: nothing chosen, and said that they go", model.default_offer(win, d) == (None, None)
      and model.offer_text("erase", None, d) == "Removes every file on this disk.")
d = dict(with_parts(), fstype="crypto_LUKS")
check("a whole disk encrypted without partitions is not called empty",
      model.disk_contents(d) == "An encrypted Linux partition on the whole disk"
      and model.default_offer(win, d) == (None, None))
d = with_parts()
check("a RAID member keeps its words", model.disk_contents({"partitions": [
    {"fstype": "linux_raid_member", "size": 500 * 10 ** 9}]}) == "Part of a RAID array (500 GB)")
check("an empty disk: erase is chosen, as ever", model.disk_contents(d) == "Empty"
      and model.default_offer(win, d) == ("erase", None))

# ------------------------------------------------ room made in Windows before --
GIB = 1024 ** 3
part3 = model.partition_of(disk, entry["partition"])
made = dict(entry, gap=100 * GIB, kite_max=entry["kite_max"] + 100 * GIB)
low, high, start = model.share_range(made)
check("room made before: the slider starts at just that", start == 100 * GIB)
check("room made before: Windows keeps all it has up to there", model.kept_size(made, part3, start) == part3["size"]
      and model.kept_size(made, part3, 30 * GIB) == part3["size"])
check("room made before: beyond it Windows gives the rest",
      model.kept_size(made, part3, start + 10 * GIB) == part3["size"] - 10 * GIB)
check("room made before: the words follow the slider", "is not shrunk" in model.spare_text(made, part3, start)
      and "is shrunk for the rest" in model.spare_text(made, part3, start + 10 * GIB)
      and model.spare_text(entry, part3, start) == "")
pick = {"mode": "alongside", "disk": disk["path"], "shrink_partition": entry["partition"], "kite_size": start,
        "gap": made["gap"], "os": "Windows 11"}
check("room made before: summary and Ready page say Windows stays as it is",
      "Windows 11 stays as it is" in model.summary(pick, disk)
      and model.ready_disk_line(pick, disk).startswith("Windows 11 stays as it is"))
check("a few MB behind it do not count as room made", model.share_range(dict(entry, gap=2 ** 20))[2] ==
      model.share_range(entry)[2])
words = model.blocker_text(dict(bentry, gap=100 * GIB, kite_min=20 * GIB), bdisk, bl)
check("BitLocker with room made before: told that it can be used, and about the recovery key",
      "Choose a partition".lower() in words.lower() and "recovery key" in words)

check("the back end's own sentence is shown as it is when it gives one",
      model.blocker_text(dict(bentry, blocker="no-esp", reason="This disk has no EFI partition."), bdisk, bl)
      == "This disk has no EFI partition.")
data = {"partition": "/dev/sda2", "os": None, "fstype": "ntfs", "kite_min": 1, "kite_max": 2, "blocker": None}
check("a partition with files but no system: offered as Share sda2, ntfs with KiteOS",
      model.offer_title("alongside", data, {}) == "Share sda2, ntfs with KiteOS")
both = {"size": 10 ** 12, "partitions": [], "targets": [],
        "alongside": [data, {"partition": "/dev/sda3", "os": "Ubuntu 24.04", "blocker": None}]}
check("the system, not the data partition, is the starting choice",
      model.default_offer(win, both)[1]["os"] == "Ubuntu 24.04")
check("a disk the back end marks too small is refused, with its reason",
      model.disk_refusal(win, {"size": 10 ** 12, "blocker": "too-small", "reason": "Too small."}) == "Too small.")

empty = fixture("empty")
edisk = model.default_disk(empty)
check("empty disk: only erase and choose a partition", [k for k, _e in model.offers(empty, edisk)] == ["erase", "partition"])
check("empty disk: erase is the starting choice", model.default_offer(empty, edisk)[0] == "erase")
check("empty disk: the disk line says Empty", model.disk_contents(edisk) == "Empty")

two = fixture("two")
check("two disks: both are offered, the stick is not", [d["path"] for d in model.usable_disks(two)] ==
      ["/dev/nvme0n1", "/dev/sda"])
small = fixture("small")
check("a disk too small: no choices", model.offers(small, model.usable_disks(small)[0]) == [] and
      model.default_disk(small) is None)
check("no disk at all: nothing to choose", model.default_disk(fixture("none")) is None)

# ---------------------------------------------------------------- plans --
kb = {"model": "pc105", "layout": "gb", "variant": "", "options": ""}
plans = {
    "erase": {"mode": "erase", "disk": "/dev/nvme0n1", "encrypt": False, "keyboard": kb},
    "alongside": {"mode": "alongside", "disk": "/dev/nvme0n1", "encrypt": True, "keyboard": kb,
                  "shrink_partition": "/dev/nvme0n1p3", "kite_size": 120 * model.GB + 12345},
    "partition": {"mode": "partition", "disk": "/dev/nvme0n1", "encrypt": False, "keyboard": kb,
                  "target": disk["targets"][0]},
    "free": {"mode": "partition", "disk": "/dev/nvme0n1", "encrypt": True, "keyboard": kb,
             "target": disk["targets"][2]},
}
p = model.make_plan(plans["erase"])
check("plan, erase: the contract's keys only", set(p) == {"mode", "disk", "encrypt", "language", "keyboard"}
      and p["language"] == "en_GB.UTF-8" and p["keyboard"]["layout"] == "gb")
p = model.make_plan(plans["alongside"])
check("plan, alongside: the partition to shrink and KiteOS's size in whole MiB",
      p["shrink"] == {"partition": "/dev/nvme0n1p3", "kite_size": (120 * model.GB + 12345) // model.MIB * model.MIB})
check("plan, choose a partition: the partition", model.make_plan(plans["partition"])["target"] ==
      {"partition": "/dev/nvme0n1p3"})
p = model.make_plan(plans["free"])
check("plan, space not in use: its start and size", set(p["target"]) == {"free_start", "size"})
p = model.make_plan(plans["erase"], disk)
check("plan with the probe's disk: what the probe said about it, to be checked before writing",
      p["expect"].get("size") == disk["size"] and p["expect"].get("model") == disk.get("model")
      and "partition" not in p["expect"])
p = model.make_plan(plans["alongside"], disk)
part3 = model.partition_of(disk, "/dev/nvme0n1p3")
check("plan, alongside: the partition to shrink as the probe saw it",
      p["expect"]["partition"]["path"] == "/dev/nvme0n1p3" and p["expect"]["partition"]["size"] == part3["size"]
      and p["expect"]["partition"]["start"] == part3["start"])
check("plan, space not in use: no partition to expect", "partition" not in model.make_plan(plans["free"], disk)["expect"])
check("summary, erase: one plain sentence naming the disk",
      model.summary(dict(plans["erase"], os=None), disk).startswith("Everything on Samsung SSD 980 512GB (512 GB) will be erased"))
check("Ready: the start-up menu offers Windows after alongside, nothing after erase",
      model.other_systems(plans["alongside"], disk, win) == ["Windows 11"] and
      model.other_systems(plans["erase"], disk, win) == [])

# ---------------------------------------------------------- passphrases --
check("passphrase: too short is refused", model.passphrase_problem("abc", "abc") is not None)
check("passphrase: two different ones are refused", model.passphrase_problem("correct horse", "correct hors") is not None)
check("passphrase: a long one is Strong and accepted", model.strength("correct horse battery")[0] == "Strong"
      and model.passphrase_problem("correct horse battery", "correct horse battery") is None)

# ------------------------------------------------------------ lines --
check("lines: STEP", model.parse_line("STEP copy Copying KiteOS\n") == ("step", ("copy", "Copying KiteOS")))
check("lines: PROGRESS", model.parse_line("PROGRESS 0.250") == ("progress", (0.25,)))
check("lines: FAILED", model.parse_line("FAILED copy The disk is full.") == ("failed", ("copy", "The disk is full.")))
check("lines: anything else is kept as is", model.parse_line("Traceback (most recent call last):")[0] == "other")
check("kite.install on the kernel's line turns install mode on",
      model.install_mode_on("BOOT_IMAGE=/live/vmlinuz boot=live quiet kite.install") and
      not model.install_mode_on("boot=live kite.installx") and not model.install_mode_on("boot=live"))
lays, vars_ = model.parse_rules("! layout\n  us  English (US)\n  gb  English (UK)\n! variant\n  dvorak  us: English (Dvorak)\n")
check("keyboard: xkeyboard-config's list read", lays == {"us": "English (US)", "gb": "English (UK)"} and
      vars_ == {"us": [("dvorak", "English (Dvorak)")]})
with tempfile.NamedTemporaryFile("w", delete=False) as f:
    f.write('XKBMODEL="pc105"\nXKBLAYOUT="us,id"\nXKBVARIANT=","\nXKBOPTIONS="grp:alt_shift_toggle"\n')
kd = model.keyboard_default(f.name)
os.unlink(f.name)
check("keyboard: the live system's own, first layout of a list", kd == {"model": "pc105", "layout": "us",
                                                                         "variant": "", "options": "grp:alt_shift_toggle"})


# ------------------------------------------------- the back end, for real --
def run_plan(choice, passphrase, fail=""):
    out = tempfile.mkdtemp(prefix="kite-fake-out-", dir=os.environ.get("TMPDIR"))
    os.environ["KITE_FAKE_OUT"] = out
    os.environ["KITE_FAKE_FAIL"] = fail
    lines, status = [], []
    loop = GLib.MainLoop()
    run = backend.Run(model.make_plan(choice), passphrase, lines.append,
                      lambda s: (status.append(s), loop.quit()))
    folder = run.folder
    GLib.timeout_add_seconds(20, loop.quit)
    loop.run()
    return out, lines, status, folder


secret = "correct horse battery staple"
for name, choice in plans.items():
    out, lines, status, folder = run_plan(choice, secret if choice["encrypt"] else None)
    plan_text = open(os.path.join(out, "plan.json")).read()
    stdin = open(os.path.join(out, "stdin")).read()
    argv = open(os.path.join(out, "argv")).read()
    check("run %s: the back end got the plan the page chose" % name, json.loads(plan_text) == model.make_plan(choice))
    check("run %s: the passphrase is in neither the plan nor the command line" % name,
          secret not in plan_text and secret not in argv)
    if choice["encrypt"]:
        check("run %s: the passphrase is the first line of stdin, nothing more" % name, stdin == secret + "\n")
    else:
        check("run %s: nothing on stdin without encryption" % name, stdin == "")
    check("run %s: the plan file was private (0600) and is gone afterwards" % name,
          open(os.path.join(out, "plan-mode")).read().strip() == "600" and not os.path.exists(folder))
    check("run %s: every line read, DONE last, status 0" % name, lines and lines[-1] == "DONE" and status == [0])
out, lines, status, _f = run_plan(plans["erase"], None, fail="copy")
check("run that fails: FAILED read and the status is 1", status == [1] and
      any(line.startswith("FAILED copy") for line in lines) and any("No space left" in line for line in lines))

# Sleep and shutdown held off only while the back end writes: taken before it
# starts, let go when it has ended and before on_exit (the Done page), so its
# Restart and the desktop's Shut down work (logind refuses them under a block
# inhibitor, even from root: 2026.12.1). No logind: a LOG line, the install goes on.
def held_open(read_end):
    try:
        os.read(read_end, 1)
        return False                    # end of file: the only writer was closed
    except BlockingIOError:
        return True


def run_inhibited(answer):
    real, seen = backend.inhibit, {"why": [], "during": [], "at_exit": None}

    def fake(why):
        seen["why"].append(why)
        if answer is not None:
            return -1, answer
        r, w = os.pipe()
        os.set_blocking(r, False)
        seen["read"] = r
        return w, None
    backend.inhibit = fake
    lines, status = [], []
    loop = GLib.MainLoop()

    def line(text):
        lines.append(text)
        if "read" in seen:
            seen["during"].append(held_open(seen["read"]))

    def ended(s):
        status.append(s)
        if "read" in seen:
            seen["at_exit"] = held_open(seen["read"])
        loop.quit()
    os.environ["KITE_FAKE_OUT"] = tempfile.mkdtemp(prefix="kite-fake-out-", dir=os.environ.get("TMPDIR"))
    os.environ["KITE_FAKE_FAIL"] = ""
    try:
        backend.Run(model.make_plan(plans["erase"]), None, line, ended)
        GLib.timeout_add_seconds(20, loop.quit)
        loop.run()
    finally:
        backend.inhibit = real
    if "read" in seen:
        os.close(seen["read"])
    return seen, lines, status


seen, lines, status = run_inhibited(None)
check("run: sleep and shutdown held off once, before the back end starts", len(seen["why"]) == 1
      and seen["during"] and all(seen["during"]))
check("run: let go when the back end has ended, before the Done page (Restart works)",
      status == [0] and seen["at_exit"] is False)
seen, lines, status = run_inhibited("no system bus")
check("run without logind: said in the log, the install still runs to DONE", status == [0]
      and any(x.startswith("LOG ") and "no system bus" in x for x in lines) and lines[-1] == "DONE")
check("the inhibitor holds sleep, shutdown, the lid and the power button, as a block",
      backend.INHIBIT_WHAT.split(":") == ["sleep", "shutdown", "handle-lid-switch", "handle-power-key"])

got = []
loop = GLib.MainLoop()
os.environ["KITE_FAKE_PROBE"] = "two"
backend.probe(lambda r: (got.append(r), loop.quit()))
GLib.timeout_add_seconds(20, loop.quit)
loop.run()
check("probe through the back end: two disks and the stick", got and isinstance(got[0], dict) and len(got[0]["disks"]) == 3)
os.environ["KITE_INSTALL_RUN"] = "/nonexistent/kite-install-run"
got = []
backend.probe(lambda r: (got.append(r), loop.quit()))
loop.run()
check("probe without a back end: a plain error, no crash", got and isinstance(got[0], model.ProbeError))

# ------------------------------- the real back end accepts the app's plans --
# (part A's kite-install-run, when it is there: --dry-run with a recorded
# probe and no tool reachable on its PATH, so nothing can be run)
REAL = os.path.join(sys.argv[1], "kite-install-run")
if os.access(REAL, os.X_OK):
    scratch = tempfile.mkdtemp(prefix="kite-dry-", dir=os.environ.get("TMPDIR"))
    os.makedirs(os.path.join(scratch, "nothing"))
    fake = os.path.join(HERE, "fake-install-run")
    for name, choice in plans.items():
        with open(os.path.join(scratch, "probe.json"), "w") as f:
            f.write(subprocess.run([fake, "probe"], env=dict(os.environ, KITE_FAKE_PROBE="windows"),
                                   capture_output=True, text=True, check=True).stdout)
        found = json.load(open(os.path.join(scratch, "probe.json")))
        the_disk = next(d for d in found["disks"] if d["path"] == choice["disk"])
        with open(os.path.join(scratch, "plan.json"), "w") as f:
            json.dump(model.make_plan(choice, the_disk), f)
        r = subprocess.run([REAL, "run", os.path.join(scratch, "plan.json"), "--dry-run",
                            "--probe", os.path.join(scratch, "probe.json"), "--seed", "1"],
                           input=(secret + "\n") if choice["encrypt"] else "", capture_output=True, text=True,
                           timeout=60, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                                                KITE_INSTALL_PATH=os.path.join(scratch, "nothing"),
                                                KITE_INSTALL_PATH_ONLY="1"))
        lines = r.stdout.splitlines()
        check("kite-install-run --dry-run takes the app's %s plan (DONE)" % name,
              r.returncode == 0 and lines and lines[-1] == "DONE" and secret not in r.stdout)
    # the disk at the path is another one now: refused before anything is written
    plan = model.make_plan(plans["erase"], the_disk)
    plan["expect"]["size"] += 1
    with open(os.path.join(scratch, "plan.json"), "w") as f:
        json.dump(plan, f)
    r = subprocess.run([REAL, "run", os.path.join(scratch, "plan.json"), "--dry-run",
                        "--probe", os.path.join(scratch, "probe.json"), "--seed", "1"], input="",
                       capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                                KITE_INSTALL_PATH=os.path.join(scratch, "nothing"), KITE_INSTALL_PATH_ONLY="1"))
    check("kite-install-run refuses a plan whose disk is not the one the app showed (FAILED plan)",
          r.returncode == 1 and r.stdout.startswith("FAILED plan The disk at /dev/nvme0n1 is not the one chosen"))
else:
    print("skip the real back end is not there")


# ------------------------------------------------ Restart and Shut down --
# power_do with a stand-in for kitelock.system (logind): no computer restarts.
def power_case(answers, clicks=1):
    """ANSWERS: logind's answer to each call in turn (None = agreed). Returns
    (actions asked, dialogs shown, busy at the end)."""
    import types
    for path in (os.path.join(REPO, "packages/kite-shell/usr/lib/kite/shell"),
                 os.path.join(REPO, "packages/kite-shell/usr/lib/kite/ui")):
        if path not in sys.path:
            sys.path.insert(0, path)
    from kiteinstaller import app
    asked, shown = [], []
    fake = types.ModuleType("kitelock.system")

    def do(action, callback):
        asked.append(action)
        answer = answers[len(asked) - 1] if len(asked) <= len(answers) else None
        GLib.idle_add(lambda: (callback(answer), False)[1])
    fake.do = do
    import kitelock
    real_system = sys.modules.get("kitelock.system")
    sys.modules["kitelock.system"] = fake
    kitelock.system = fake
    real_message = app.ui.message
    app.ui.message = lambda parent, title, text=None, error=False: shown.append((title, text))
    try:
        inst = app.Installer("window")
        for _ in range(clicks):
            inst.power_do("restart")
        loop = GLib.MainLoop()
        GLib.timeout_add(2500, loop.quit)
        loop.run()
    finally:
        app.ui.message = real_message
        if real_system is not None:
            sys.modules["kitelock.system"] = real_system
            kitelock.system = real_system
    return asked, shown, inst.power_busy


REPO = os.path.dirname(os.path.dirname(HERE))
refused = "Access denied due to active block inhibitor"
try:
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk  # noqa: F401
    have_gtk = True
except (ImportError, ValueError):
    have_gtk = False
if not have_gtk:
    print("skip Restart and Shut down: no GTK 3 here")
else:
    asked, shown, busy = power_case([refused, None])
    check("Restart met by the install's inhibitor just let go: asked once more, a second later, no dialog",
          asked == ["restart", "restart"] and shown == [])
    asked, shown, busy = power_case([refused, refused])
    check("Restart refused twice: one dialog that says why and how to switch off, the buttons work again",
          asked == ["restart", "restart"] and len(shown) == 1 and shown[0][0] == "The computer could not restart"
          and shown[0][1].startswith(refused + ".") and "Hold the power button" in shown[0][1] and busy is False)
    asked, shown, busy = power_case([None], clicks=3)
    check("Restart clicked three times: logind asked once", asked == ["restart"] and shown == [])

print("%d checks, %d failed" % (passed + failed, failed))
sys.exit(1 if failed else 0)
