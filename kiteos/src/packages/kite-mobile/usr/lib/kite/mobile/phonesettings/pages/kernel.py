"""Settings > Updates > Kernel: a new one into the only place the phone has for it, and
the former one back. What is so, and whether it may be, says kite-kernel; this page has
the words, and asks. The way back is on it before anything is written: afterwards it may
be too late to look it up on this phone."""
import json
import os
import re
import subprocess

import kitemobile as km
import kiteui

from .. import host

TOOL = os.environ.get("KITE_KERNEL_BIN", "/usr/sbin/kite-kernel")
GUIDE = "github.com/iwankurnia/kite-os-phone, docs/UPDATES.md"
NONE = {"state": "none", "version": "", "new": "", "former": "", "second": ""}


def state():
    """kite-kernel's answer; NONE where there is no such thing (a computer, an image without a kernel)."""
    if not os.access(TOOL, os.X_OK):
        return dict(NONE)
    try:
        said = subprocess.run([TOOL, "--json"], capture_output=True, text=True, timeout=20, check=False).stdout
        found = json.loads(said)
        return {**NONE, **{k: str(v) for k, v in found.items()}}
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return dict(NONE, state="unknown")


def name(version):
    """"7.3.12+20261226.0900" -> "7.3.12 of 26 December 2026"."""
    m = re.fullmatch(r"([0-9.]+)\+(\d{4})(\d\d)(\d\d)\.\d{4}", version or "")
    months = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
    if not m or not 1 <= int(m[3]) <= 12:
        return version or "unknown"
    return "%s of %d %s %s" % (m[1], int(m[4]), months[int(m[3]) - 1], m[2])


def line(found):
    """What the row in Updates says."""
    return {
        "current": "%s. It is the newest." % name(found["version"]),
        "ready": "A new one is ready: %s" % name(found["new"]),
        "restart": "The new one runs after a restart",
        "second": "The former one runs. The new one is still in its place",
        "refused": "%s. A newer one did not start on this phone and was taken back." % name(found["version"]),
        "damaged": "Damaged: do not switch off the phone. Tap here",
        "writing": "Being written: do not switch off the phone",
        "unknown": "It is looked at after the next restart",
    }.get(found["state"], "")


class Page(host.PhonePage):
    title = "Kernel"
    id = "updates/kernel"

    def build(self):
        self.found, self.working = dict(NONE), False
        self.head = km.Row("", "", icon="application-x-firmware-symbolic", lines=6)
        self.before = host.section("Before you begin", km.Card(
            km.Row("What it is", "The part of KiteOS that starts the phone and runs its hardware. The phone has one place for it, "
                   "so the new one goes where the present one is.", lines=12),
            km.Row("What it needs", "A few seconds in which the phone must not go off: 40 % in the battery, or a charger.", lines=4)))
        self.held = km.Row("Nothing on the screen", "Hold Volume down and the power button for ten seconds. When the screen goes dark, let go "
                           "of the power button only, until “former kernel” is on the screen: that one starts.", lines=16)
        self.wait = km.Row("Wait", "If it starts again and again, or asks something: after three starts that get nowhere the former "
                           "kernel comes back by itself.", lines=12)
        self.ways = host.section("If the phone does not start afterwards", km.Card(
            self.wait,
            self.held,
            km.Row("With TWRP", "Start TWRP: hold Volume up and the power button. Tap Install, then Install Image. In the folder "
                   "/data/boot choose kiteos-former.img, then Boot and nothing else, and swipe. Then Reboot, System. No computer is "
                   "needed, and nothing on the phone is lost.", lines=20)),
            host.note("You cannot read this page on a phone that does not start: photograph it with another one, or open %s "
                      "there." % GUIDE))
        self.back = km.Row("Go back to the former kernel", "", icon="edit-undo-symbolic", lines=4, on_activate=self.on_back_kernel)
        self.backs = host.section("The former kernel", km.Card(self.back))
        self.foot = km.BigButton("Write the new kernel", self.on_foot)
        return host.body(km.Card(self.head), self.before, self.ways, self.backs)

    def shown(self):
        if not self.working:
            self.later(state, self.fill)

    def fill(self, found):
        self.found, what = found, found["state"]
        title, words = {
            "current": ("The newest", "%s. New ones come with KiteOS's updates." % name(found["version"])),
            "ready": ("%s is ready" % name(found["new"]), "This phone has %s." % name(found["version"])),
            "restart": ("Written", "%s runs after a restart. If it does not start the phone, see below." % name(found["new"])),
            "second": ("The former kernel runs", "Volume down was held while the phone started. %s is still in its place, and starts the "
                       "next time." % name(found["new"])),
            "refused": ("The former kernel is back", "%s did not start on this phone, or was taken back. It is not offered again; the next "
                        "one is." % name(found["new"])),
            "writing": ("Being written", "Do not switch off the phone. This takes a few seconds."),
            "damaged": ("Do not switch off the phone", "Writing the kernel failed, and the phone would not start again. Plug in a charger, "
                        "and write it again."),
        }.get(what, ("Not looked at yet", "KiteOS looks at the end of each start. Restart the phone once."))
        self.head.title.set_text(title)
        self.head.set_subtitle(words)
        host.show(self.before, what == "ready")
        broken = what == "damaged"                      # nothing in its place starts: only TWRP is left, or writing it now
        host.show(self.ways, what in ("ready", "restart") or broken)
        host.show(self.wait, not broken)
        host.show(self.held, bool(found["second"]) and not broken)
        host.show(self.backs, bool(found["former"]) and (broken or what in ("current", "restart", "second")
                                                         and found["former"] != found["version"]))
        self.back.set_subtitle("%s is kept on this phone" % name(found["former"]))
        self.foot.set_text({"restart": "Restart now", "second": "Restart now", "damaged": "Write it again"}.get(what, "Write the new kernel"))
        host.show(self.foot, what in ("ready", "restart", "second", "damaged"))
        self.foot.set_sensitive(True)

    def on_foot(self):
        what = self.found["state"]
        if what in ("restart", "second"):
            if km.confirm(self.window, "Restart the phone?", "What is not saved in open apps is lost.", ok="Restart"):
                kiteui.run_async(lambda: subprocess.run(["systemctl", "reboot"], check=False), lambda _r: None, lambda _e: None)
        elif what == "damaged" or km.confirm(
                self.window, "Can you read the way back?", "If the new kernel does not start this phone, this page is gone with it. Have "
                "it photographed, or open on another device.", ok="Yes, write it"):
            self.do("install", "Writing the new kernel…")

    def on_back_kernel(self):
        if self.working:
            return
        if self.found["state"] == "damaged" or km.confirm(
                self.window, "Go back to the former kernel?", "%s is written in place of the present one, and runs after a restart."
                % name(self.found["former"]), ok="Go back"):
            self.do("back", "Writing the former kernel…")

    def do(self, command, words):
        """As root, and to its end whatever becomes of this window (kite-kernel sees to that)."""
        self.working = True
        self.foot.set_sensitive(False)
        self.foot.set_text(words)

        def work():
            done = subprocess.run(["pkexec", TOOL, command], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
            return done.returncode, (done.stderr or "").strip(), state()

        def done(result):
            self.working = False
            code, said, found = result
            if not self.on_screen:
                return
            self.fill(found)
            if code == 0:
                self.snack("Written, read back and the same. Restart the phone to use it")
            elif code not in (126, 127):                # else: no PIN was given
                km.message(self.window, "The kernel is damaged" if found["state"] == "damaged" else "Not written",
                           said.splitlines()[-1] if said else "It did not say why.", error=True)
        kiteui.run_async(work, done, lambda e: done((1, str(e), dict(NONE, state="unknown"))))
