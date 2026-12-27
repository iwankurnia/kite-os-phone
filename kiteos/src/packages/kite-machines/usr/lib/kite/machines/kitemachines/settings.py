"""Machines > Settings: the container engine and the docker command, what a
new container may take, registries, start at sign-in, Battery saver, and
what the computer can run.

Every switch acts at once (Windows 11's Settings): user units are enabled or
disabled with `systemctl --user` in the background; nothing here needs a
password.
"""
import os
import re
import shutil
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import dockerctx, registries, util  # noqa: E402

POWER_PATH_UNIT = "kite-machines-power.path"
RESTART_UNIT = "podman-restart.service"


def systemctl_user(*args):
    """`systemctl --user ARGS`: (ok, message)."""
    try:
        r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return r.returncode == 0, (r.stderr or r.stdout).strip()


def unit_enabled(unit):
    ok, out = systemctl_user("is-enabled", unit)
    return ok and out.strip() in ("enabled", "enabled-runtime")


def docker_engine_present():
    return os.path.exists("/run/docker.sock") or shutil.which("dockerd") is not None


def kvm_state():
    """(usable, words) for hardware virtualisation."""
    if not os.path.exists("/dev/kvm"):
        flags = ""
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("flags"):
                        flags = line
                        break
        except OSError:
            pass
        if " vmx" in flags or " svm" in flags:
            return False, "Turned off in the computer's firmware (look for Intel VT-x or AMD-V)"
        return False, "This processor has none: virtual machines run slowly"
    if os.access("/dev/kvm", os.R_OK | os.W_OK):
        return True, "Available (KVM)"
    return False, "Available after you sign out and in again"


def folder_size(path):
    total = 0
    for root, _dirs, files in os.walk(path, onerror=lambda e: None):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_blocks * 512
            except OSError:
                pass
    return total


class SettingsPage(Gtk.Box):
    def __init__(self, ctx):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.ctx = ctx
        self.body = None
        self.building = False

    # ---- page contract ----
    def shown(self):
        self.build()

    def hidden(self):
        pass

    # ---- the page ----
    def build(self):
        if self.building:
            return
        self.building = True

        def read():
            return {
                "restart": unit_enabled(RESTART_UNIT),
                "power": unit_enabled(POWER_PATH_UNIT),
                "context": dockerctx.current(),
                "kvm": kvm_state(),
                "docker": docker_engine_present(),
                "versions": self.versions(),
                "logins": registries.logins(),
                "mirror": registries.mirror(),
            }
        self.ctx.run(read, self.fill, lambda e: (setattr(self, "building", False), self.ctx.toast(str(e))))

    @staticmethod
    def versions():
        out = {}
        for name, argv in (("Podman", ["podman", "--version"]), ("QEMU", ["qemu-system-x86_64", "--version"]),
                           ("libvirt", ["libvirtd", "--version"]), ("Docker CLI", ["docker", "--version"]),
                           ("Compose", ["docker-compose", "version", "--short"])):
            try:
                r = subprocess.run(argv, capture_output=True, text=True, timeout=10)
                found = re.search(r"(\d+\.\d+(?:\.\d+)?)", r.stdout or "")
            except (OSError, subprocess.TimeoutExpired):
                found = None
            if found:
                out[name] = found.group(1)
        return out

    def fill(self, state):
        self.building = False
        place = kiteui.focus_place(self.body) if self.body is not None else []
        if self.body is not None:
            self.body.destroy()
        prefs = self.ctx.prefs
        children = [kiteui.page_title("Settings")]

        # -- containers --
        children.append(kiteui.section_label("Containers"))
        card = kiteui.Card()
        if state["docker"]:
            combo = Gtk.ComboBoxText()
            combo.append("podman", "Podman (this account, no administrator rights)")
            combo.append("docker", "Docker Engine")
            combo.set_active_id(prefs.get("engine", "podman"))
            combo.connect("changed", self.on_engine)
            card.add_row(kiteui.Row("Container engine", None, control=combo))
        else:
            card.add_row(kiteui.Row("Container engine", "Podman: no daemon, no administrator rights"))
        ctxname = state["context"]
        words = {"kite-podman": "Podman, through Machines", "kite-docker": "Docker Engine, through Machines",
                 "default": "Docker's default (/run/docker.sock)"}.get(ctxname, "Your own context “%s”" % ctxname)
        follow = Gtk.Switch(active=ctxname in ("kite-podman", "kite-docker"), valign=Gtk.Align.CENTER)
        follow.connect("state-set", self.on_follow)
        card.add_row(kiteui.Row("The docker command uses Machines’ engine",
                                "Now: %s. docker, docker compose and VS Code follow it." % words, control=follow))
        signin = Gtk.Switch(active=state["restart"], valign=Gtk.Align.CENTER)
        signin.connect("state-set", self.on_signin)
        card.add_row(kiteui.Row("Start containers at sign-in",
                                "Containers set to restart always or unless stopped start again", control=signin))
        children.append(card)

        # -- new containers --
        from .ui_container_more import cpu_choice, memory_choice
        children.append(kiteui.section_label("New containers"))
        card = kiteui.Card()
        memory = memory_choice(int(prefs.get("run_memory") or 0))
        memory.connect("changed", lambda c: self.on_default("run_memory", int(c.get_active_id())))
        card.add_row(kiteui.Row("Memory", "The most a container may take when it is run here; the Run dialog can say otherwise", control=memory))
        cpu = cpu_choice(float(prefs.get("run_cpus") or 0), os.cpu_count() or 1)
        cpu.connect("changed", lambda c: self.on_default("run_cpus", float(c.get_active_id())))
        card.add_row(kiteui.Row("Processors", None, control=cpu))
        children.append(card)

        # -- registries --
        children.append(kiteui.section_label("Registries"))
        card = kiteui.Card()
        for registry, user in state["logins"]:
            out = kiteui.pill_button("Sign out")
            out.connect("clicked", lambda _b, r=registry: self.on_sign_out(r))
            card.add_row(kiteui.Row("Docker Hub" if registry == "docker.io" else registry, "Signed in%s" % (" as " + user if user else ""), control=out))
        sign_in = kiteui.pill_button("Sign in…")
        sign_in.connect("clicked", lambda _b: self.on_sign_in())
        card.add_row(kiteui.Row("Sign in to a registry", "For images that are not public, and to push yours. It opens a terminal "
                                "with docker login: Machines never sees the password", control=sign_in))
        if prefs.get("engine", "podman") == "podman":
            change = kiteui.pill_button("Change…")
            change.connect("clicked", lambda _b: self.on_mirror(state["mirror"]))
            card.add_row(kiteui.Row("A mirror for Docker Hub", state["mirror"] or "None: images come from Docker Hub itself", control=change))
        children.append(card)

        # -- battery --
        children.append(kiteui.section_label("Battery saver"))
        card = kiteui.Card()
        for key, title, words in (
                ("saver_pause_vms", "Pause virtual machines", "They carry on where they were when it ends"),
                ("saver_stop_containers", "Stop containers", "The same containers start again when it ends")):
            switch = Gtk.Switch(active=bool(prefs.get(key)), valign=Gtk.Align.CENTER)
            switch.connect("state-set", self.on_saver, key)
            card.add_row(kiteui.Row(title, words, control=switch))
        children.append(card)

        # -- this computer --
        children.append(kiteui.section_label("This computer"))
        card = kiteui.Card()
        usable, words = state["kvm"]
        card.add_row(kiteui.Row("Hardware virtualisation", words,
                                icon="emblem-ok-symbolic" if usable else "dialog-warning-symbolic"))
        free = kiteui.pill_button("Free up space…")
        free.connect("clicked", lambda _b: self.ctx.show_page("overview", action="clean"))
        self.storage_row = kiteui.Row("Container storage", "Measuring…", control=free)
        card.add_row(self.storage_row)
        versions = state["versions"]
        if versions:
            card.add_row(kiteui.Row("Versions", ", ".join("%s %s" % kv for kv in versions.items())))
        children.append(card)

        self.body = kiteui.page(*children, width=980)
        self.pack_start(self.body, True, True, 0)
        self.body.show_all()
        kiteui.focus_at(self.body, place)
        self.measure_storage()

    def measure_storage(self):
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
        path = os.path.join(base, "containers", "storage")

        def done(size):
            home = os.path.expanduser("~")
            shown = "~" + path[len(home):] if path.startswith(home + "/") else path
            self.storage_row.set_subtitle("%s in %s" % (util.size(size), shown))
        self.ctx.run(lambda: folder_size(path), done)

    # ---- actions ----
    def on_default(self, key, value):
        self.ctx.prefs[key] = value
        self.ctx.save_prefs()

    def on_sign_in(self):
        registry = kiteui.ask_text(self.ctx.window, "Sign in to a registry", "Its address, such as ghcr.io. Empty: Docker Hub.",
                                   ok="Open the terminal", placeholder="Docker Hub")
        if registry is None:
            return
        registry = registry.strip()
        if registry and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*(:\d+)?(/[A-Za-z0-9._/-]+)?", registry):
            self.ctx.toast("%s is not a registry's address." % registry)
            return
        try:
            env = self.ctx.containers().cli_env()
            subprocess.Popen(["kite-terminal", "--hold", "-T", "Sign in", "-e", "docker", "login"] + ([registry] if registry else []),
                             env=env, start_new_session=True)
        except Exception as e:                  # noqa: BLE001 (no engine, no terminal: said)
            self.ctx.toast("Could not open it: %s" % e)

    def on_sign_out(self, registry):
        if kiteui.confirm(self.ctx.window, "Sign out of %s?" % ("Docker Hub" if registry == "docker.io" else registry),
                          "The docker command and Machines forget the account.", ok="Sign out"):
            try:
                registries.logout(registry)
            except OSError as e:
                self.ctx.toast("Could not sign out: %s" % e.strerror)
            self.build()

    def on_mirror(self, now):
        text = kiteui.ask_text(self.ctx.window, "A mirror for Docker Hub", "Images of Docker Hub are looked for there first, such as "
                               "mirror.gcr.io or one of your company's. Empty: no mirror.", value=now, ok="Save", placeholder="mirror.gcr.io")
        if text is None:
            return
        try:
            registries.set_mirror(text)
        except ValueError as e:
            self.ctx.toast(str(e))
        except OSError as e:
            self.ctx.toast("Could not save it: %s" % e.strerror)
        self.build()

    def on_engine(self, combo):
        engine = combo.get_active_id()
        if not engine or engine == self.ctx.prefs.get("engine"):
            return
        self.ctx.prefs["engine"] = engine
        self.ctx.save_prefs()
        self.ctx.reset_containers()
        try:
            switched = dockerctx.switch(engine)
        except OSError as e:
            switched = False
            self.ctx.toast("The docker command was left as it was: %s" % (e.strerror or e))
        if switched:
            self.ctx.toast("The docker command now uses %s." % ("Podman" if engine == "podman" else "Docker Engine"))
        GLib.idle_add(lambda: (self.build(), False)[1])

    def on_follow(self, switch, active):
        engine = self.ctx.prefs.get("engine", "podman")
        try:
            if active:
                dockerctx.use(dockerctx.ensure(engine))
            elif dockerctx.ours(dockerctx.current()):
                dockerctx.use("default")
        except OSError as e:
            self.ctx.toast("Could not change the docker command: %s" % (e.strerror or e))
            GLib.idle_add(lambda: (self.build(), False)[1])     # the switch goes back
            return True
        self.ctx.prefs["kite_context"] = bool(active)
        self.ctx.save_prefs()
        GLib.idle_add(lambda: (self.build(), False)[1])
        return False

    def on_signin(self, switch, active):
        self.ctx.prefs["start_at_signin"] = bool(active)
        self.ctx.save_prefs()
        self._unit(RESTART_UNIT, active, "start_at_signin", now=False)
        return False

    def on_saver(self, switch, active, key):
        self.ctx.prefs[key] = bool(active)
        self.ctx.save_prefs()
        wanted = bool(self.ctx.prefs.get("saver_pause_vms") or self.ctx.prefs.get("saver_stop_containers"))
        self._unit(POWER_PATH_UNIT, wanted, key, now=True)
        return False

    def _unit(self, unit, on, key, now):
        """KEY: the setting that asked for it; it goes back when systemd refuses."""
        args = ["enable" if on else "disable"] + (["--now"] if now else []) + [unit]

        def done(result):
            ok, message = result
            if not ok:
                self.ctx.toast("Could not %s %s: %s" % ("switch on" if on else "switch off", unit, message))
                self.ctx.prefs[key] = not self.ctx.prefs.get(key)
                self.ctx.save_prefs()
                self.build()
        self.ctx.run(lambda: systemctl_user(*args), done)
