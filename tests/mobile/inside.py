#!/usr/bin/python3
"""In the container, as an ordinary user: opens every screen of
tests/mobile/screens in a headless Wayfire of its own, photographs it in each
variant, looks for what is wrong and writes OUT/index-1.html, OUT/report-1.txt and
one strip of pictures for each screen. run.sh starts it.

    inside.py OUT [NAME ...]        only the screens whose names contain one of NAME, or of that group

Screens with a "group =" line are left out of a run without names: they have a
job of their own (.github/workflows/media.yml).
"""
import concurrent.futures
import html
import json
import os
import re
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PHONE_INI = os.path.join(HERE, "../../kiteos/src/compositor/kite-wayfire/phone.ini")
sys.path.insert(0, HERE)
import checks  # noqa: E402

WIDTH, HEIGHT, SCALE = 1080, 2220, 3
WALLPAPERS = "/usr/share/backgrounds/kite/"
SILK = "bloom.jpg"              # KiteOS's default
VARIANTS = {                    # name -> (theme, text size, keyboard, wallpaper)
    "light": ("light", 1.0, False, SILK),
    "dark": ("dark", 1.0, False, SILK),
    "end": ("light", 1.0, False, SILK),         # scrolled to the page's end
    "end160": ("light", 1.6, False, SILK),      # the same with large text
    "text160": ("light", 1.6, False, SILK),
    "keyboard": ("dark", 1.0, True, SILK),
    "keys-light": ("light", 1.0, True, SILK),
    # the hard ones: light mode on a dark picture, dark mode on a bright one, a busy one
    "on-dark": ("light", 1.0, False, "nightfall.jpg"),
    "on-bright": ("dark", 1.0, False, "dunes.jpg"),
    "on-busy": ("light", 1.0, False, "kites.jpg"),
    "rtl": ("light", 1.0, False, SILK),         # as with a language that is written from right to left
}
LOOKS = "/tmp/kite-looks"       # a home for each theme and wallpaper, with kite-accent's theme in it
JOBS = int(os.environ.get("JOBS", "4"))
PART, PARTS = (int(n) for n in (os.environ.get("PART") or "1/1").split("/"))    # "2/4": every fourth screen from the second


def read_screens(names):
    screens = []
    for file in sorted(os.listdir(os.path.join(HERE, "screens"))):
        if not file.endswith(".screen"):
            continue
        screen = {"name": file[:-7], "steps": [], "allow": [], "says": [], "variants": ["light", "dark", "text160"], "size": None,
                  "env": {}, "draft": "", "group": ""}
        with open(os.path.join(HERE, "screens", file), encoding="utf-8") as f:
            for number, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                key, _, value = (part.strip() for part in line.partition("="))
                if key == "step":
                    screen["steps"].append(value)
                elif key in ("allow", "says"):
                    screen[key].append(value)
                elif key == "env":                      # NAME=VALUE; $HOME is the test's own
                    name, _, told = value.partition("=")
                    screen["env"][name] = told
                elif key == "variants":
                    screen["variants"] = value.split()
                elif key in ("run", "settle", "size", "setup", "draft", "window", "group"):
                    screen[key] = value
                else:
                    sys.exit("%s:%d: unknown word %r" % (file, number, key))
        if "run" not in screen:
            sys.exit("%s: no run =" % file)
        wanted, others = [n for n in names if n[0] != "-"], [n[1:] for n in names if n[0] == "-"]
        asked = any(n in screen["name"] or n == screen["group"] for n in wanted) if wanted else not screen["group"]
        if asked and not any(n in screen["name"] for n in others):
            screens.append(screen)
    return screens


PATIENCE = 12 if os.environ.get("KITE_SAN_UNDER") else 1     # valgrind (tools/local)


def write_home(home, theme, wallpaper):
    """What kite-shell-init writes at the first login, as far as looks go."""
    for part in (".config/kite", ".config/gtk-3.0", ".config/glib-2.0/settings", ".local/share"):
        os.makedirs(os.path.join(home, part), exist_ok=True)
    files = {
        ".config/kite/shell.ini": "[kite-shell]\ntheme_mode = %s\n" % theme,
        ".config/kite/desktop.json": json.dumps({"wallpaper": WALLPAPERS + wallpaper}),
        ".config/gtk-3.0/gtk.css": '@import url("/usr/share/kite/shell/gtk-apps.css");\n',
        ".config/glib-2.0/settings/keyfile":
            "[org/gnome/desktop/interface]\ngtk-theme='Fluent-Light'\nicon-theme='KiteOS'\nfont-name='Inter 10'\n"
            "monospace-font-name='JetBrains Mono 10'\ncursor-theme='DMZ-White'\n"}
    for name, text in files.items():
        with open(os.path.join(home, name), "w", encoding="utf-8") as f:
            f.write(text)


def settings_of_wayfire(motion, xwayland, size, without=()):
    """wayfire.ini: with MOTION the phone's own (phone.ini) and stipc, which is
    the finger; without, Wayfire's plug-ins that make windows fill the screen,
    for what the kit does by itself."""
    plugins, extra = "place grid ipc ipc-rules stipc wm-actions input-method-v1 kite-keyboard", ""
    if motion:
        with open(PHONE_INI, encoding="utf-8") as f:
            text = f.read()
        plugins = re.search(r"(?m)^plugins = (.*)", text).group(1) + " stipc" + (" kite-reel" if os.environ.get("KITE_REEL") else "")
        plugins += "\n" + re.search(r"(?m)^transaction_timeout.*", text).group()
        extra = text[text.index("[workarounds]"):]
        for word in without:                    # to find out what something costs
            plugins, extra = plugins.replace(word + " ", ""), extra.replace(word + " = true", word + " = false")
    return ("[core]\nplugins = %s\nxwayland = %s\npreferred_decoration_mode = %s\n"
            "[input]\ncursor_theme = none\n[place]\nmode = maximize\n"
            "[output:HEADLESS-1]\nmode = %dx%d@60000\nscale = %d\n%s" % (
                plugins, xwayland if isinstance(xwayland, str) else "true" if xwayland else "false", "server" if motion else "client", *size, SCALE, extra))


def make_look(look):
    """A home with the accent of its wallpaper (kite-accent) and the frosted
    picture (kiteshell/mica.py) in it, once for all screens."""
    theme, wallpaper = look
    home = os.path.join(LOOKS, "%s-%s" % look)
    write_home(home, theme, wallpaper)
    env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=home + "/.config", XDG_DATA_HOME=home + "/.local/share",
               XDG_CACHE_HOME=home + "/.cache", GSETTINGS_BACKEND="keyfile", KITE_SESSION="wayland",
               KITE_ACCENT_PRUNE_AFTER="0")
    found = subprocess.run(["/usr/lib/kite/desktop/kite-accent"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True).stdout
    print("%s, %s: %s" % (theme, wallpaper, found.strip()[-160:]))


def real_settings(env, size):
    """KITE_TEST_REAL=1: what kite-session gives Wayfire on the phone, made by the same program, all of it: Xwayland that starts when
    somebody asks, the X11 scaling, key bindings, the pointer's theme. Of the tests' own only the finger and the made-up screen; the shell
    is started by who tests it."""
    checked = "/opt/kite-san/lib/wayfire"       # sanitise/build.sh's compositor has its plug-ins there
    subprocess.run(["kite-shell-config", "build"], env=dict(env, **({"KITE_WAYFIRE_PLUGINS": checked} if os.path.isdir(checked) else {})), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(os.path.join(env["XDG_CONFIG_HOME"], "kite/wayfire.ini"), encoding="utf-8") as f:
        text = f.read()
    with open(PHONE_INI, encoding="utf-8") as f:
        wanted = re.search(r"(?m)^plugins = (.*)", f.read()).group(1).split()
    has = re.search(r"(?m)^plugins = (.*)", text).group(1).split()
    if not set(wanted) <= set(has) or "xwayland = lazy" not in text:
        raise RuntimeError("not the phone's settings: %s" % sorted(set(wanted) - set(has)))
    text = re.sub(r"(?m)^(plugins = .*)", r"\1 stipc" + (" kite-reel" if os.environ.get("KITE_REEL") else ""), text, count=1)
    text = re.sub(r"(?m)^kite = .*kite-autostart$", "", text)
    return text + "\n[output:HEADLESS-1]\nmode = %dx%d@60000\nscale = %d\n" % (*size, SCALE)


class Session:
    """One headless Wayfire with a home and a runtime folder of its own."""

    def __init__(self, width=WIDTH, height=HEIGHT, env=None, xwayland=False, motion=True, without=(), extra=""):
        self.motion = motion and os.path.exists(PHONE_INI)
        self.wide, self.high = width // SCALE, height // SCALE
        self.dir = tempfile.mkdtemp(prefix="kite-")
        self.home, run = os.path.join(self.dir, "home"), os.path.join(self.dir, "run")
        os.makedirs(self.home)
        os.mkdir(run, 0o700)
        self.env = dict(os.environ, HOME=self.home, XDG_RUNTIME_DIR=run, XDG_CONFIG_HOME=self.home + "/.config",
                        XDG_CACHE_HOME=self.home + "/.cache", XDG_DATA_HOME=self.home + "/.local/share",
                        WLR_BACKENDS="headless", WLR_LIBINPUT_NO_DEVICES="1", WLR_RENDERER_ALLOW_SOFTWARE="1",
                        LIBGL_ALWAYS_SOFTWARE="1", LP_NUM_THREADS="2", GSETTINGS_BACKEND="keyfile",
                        XDG_CURRENT_DESKTOP="KiteOS", XDG_SESSION_TYPE="wayland", GDK_BACKEND="wayland",
                        KITE_PROBE_TOUCH="1", KITE_MOBILE="1", KITE_KIT_STRICT="1", KITE_APPHOST="0", NO_AT_BRIDGE="1", LANG="C.UTF-8", TZ="Asia/Jakarta",
                        _WAYFIRE_SOCKET=run + "/wayfire.sock", WAYFIRE_SOCKET=run + "/wayfire.sock")
        if os.environ.get("KITE_TEST_GPU"):     # tools/local: a real graphics chip, for real times
            for name in ("LIBGL_ALWAYS_SOFTWARE", "WLR_RENDERER_ALLOW_SOFTWARE", "LP_NUM_THREADS"):
                self.env.pop(name, None)
        if not self.motion and os.environ.get("KITE_TEST_GPU"):     # without kite-damage: tests/browser/wayfire.py says why. With it
            # scan-out stays on; and where the processor draws, each frame would cost what the app needs
            self.env["WAYFIRE_DISABLE_DIRECT_SCANOUT"] = "1"
        self.env.update(env or {})
        self.env.pop("DISPLAY", None)
        self.env.pop("WAYLAND_DISPLAY", None)
        self.children, self.stalled = [], 0
        config = os.path.join(self.dir, "wayfire.ini")
        real = self.motion and not without and os.environ.get("KITE_TEST_REAL")
        made = real_settings(self.env, (width, height)) if real else settings_of_wayfire(self.motion, xwayland, (width, height), without)
        with open(config, "w", encoding="utf-8") as f:
            f.write(made + extra)
        self.log = open(os.path.join(self.dir, "log"), "w+", encoding="utf-8", errors="replace")
        bus = subprocess.run(["dbus-daemon", "--session", "--fork", "--print-address=1", "--print-pid=1"], env=self.env,
                             stdout=subprocess.PIPE, text=True, check=True).stdout.split()
        self.env["DBUS_SESSION_BUS_ADDRESS"], self.bus = bus[0], int(bus[1])
        self.env["DBUS_SYSTEM_BUS_ADDRESS"] = bus[0]    # made-up services (data/fakebus.py), else nobody answers
        watch = {}
        if os.environ.get("KITE_WATCH"):        # whose file is it? (sanitise/watch.c; lay-over.sh has built it)
            watch = {"LD_PRELOAD": "/usr/lib/kite-watch.so", "KITE_WATCH_LOG": os.path.join(os.environ["KITE_WATCH"], "watch-%s.txt" % os.path.basename(self.dir))}
        self.wayfire = self.start(["wayfire", "-c", config], **watch)
        self.wait(lambda: os.path.exists(run + "/wayland-1") and os.path.exists(run + "/wayfire.sock"), 15,
                  "Wayfire did not start")
        self.env["WAYLAND_DISPLAY"] = "wayland-1"
        def answers():                          # the file is there a moment before somebody listens on it
            ipc = socket.socket(socket.AF_UNIX)
            try:
                ipc.connect(run + "/wayfire.sock")
                return ipc
            except OSError:
                ipc.close()
                return None
        self.ipc = self.wait(answers, 10, "Wayfire does not listen")
        self.ipc.settimeout(15 * PATIENCE)
        self.call("stipc/move_cursor", x=0.0, y=0.0)
        self.tap(180, 200)                      # after a finger the pointer is hidden, as on the phone
        if real and real != "quiet":            # KITE_TEST_REAL=quiet: the settings only
            sys.path.insert(0, os.path.join(HERE, "together"))
            import late_x                       # (it takes this file in, too)
            late_x.Visitors(self)

    def start(self, command, **env):
        child = subprocess.Popen(command, env=dict(self.env, **env), stdout=self.log, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, cwd=self.home, start_new_session=True)
        self.children.append(child)
        return child

    @staticmethod
    def wait(ready, seconds, what):
        end = time.monotonic() + seconds * PATIENCE
        while time.monotonic() < end:
            found = ready()
            if found:
                return found
            time.sleep(0.03)
        raise RuntimeError(what)

    def call(self, method, **data):
        self.send(method, **data)
        return self.answer(method)

    def send(self, method, **data):
        message = json.dumps({"method": method, "data": data}).encode()
        self.ipc.sendall(struct.pack("<I", len(message)) + message)

    def answer(self, method):
        def read(n):
            out = b""
            while len(out) < n:
                part = self.ipc.recv(n - len(out))
                if not part:
                    raise RuntimeError("Wayfire is gone")
                out += part
            return out
        answer = json.loads(read(struct.unpack("<I", read(4))[0]))
        if isinstance(answer, dict) and answer.get("error"):
            raise RuntimeError("%s: %s" % (method, answer["error"]))
        return answer

    def tell(self, app=None):
        """For a finding: what the compositor and the app think is going on."""
        if self.motion:
            state = self.call("kite-mobile/state")
            print("     state: %s" % {k: v for k, v in state.items() if k not in ("event", "what", "zoom", "actual", "fitted")})
            frames = self.call("kite-mobile/frames")
            print("     moving %s, stage %s, last: %s" % (frames.get("moving"), frames.get("stage"), [
                {k: v for k, v in r.items() if not isinstance(v, (list, dict))} for r in frames.get("runs", [])[-4:]]))
        print("     windows: %s" % [(v.get("title"), v.get("type"), v.get("activated"), v["geometry"]) for v in
                                    self.call("window-rules/list-views") if v.get("mapped")])
        if app is not None and app.child.poll() is None:
            heard = app.ask("touches")
            print("     touches: %s\n     the app was busy (until, ms): %s" % (heard["touches"], heard["busy"]), flush=True)

    def used(self):
        """ms of processor time the compositor has used so far."""
        with open("/proc/%d/stat" % self.wayfire.pid, encoding="ascii") as f:
            fields = f.read().rsplit(")", 1)[1].split()
        return (int(fields[11]) + int(fields[12])) * 1000 // os.sysconf("SC_CLK_TCK")

    def still(self, most=3.0):
        """Wait until the compositor moves nothing any more."""
        end = time.monotonic() + most
        while self.motion and time.monotonic() < end:
            if not self.call("kite-mobile/frames").get("moving"):
                return
            time.sleep(0.03)

    def caught_up(self):
        """As still(), and everything is painted: in software the last frames of a movement are still being
        painted for half a second, and a finger's events wait for that; a picture of the screen does too."""
        self.still()
        self.picture(os.path.join(self.dir, "caught-up.png"))
        self.stalled = 0

    # -- a finger, in the screen's logical units
    def touch(self, x, y, finger=0):
        began = time.monotonic()
        self.call("stipc/touch", finger=finger, x=float(x), y=float(y))
        took = (time.monotonic() - began) * 1000
        self.stalled = max(self.stalled, took)
        if took > 120:
            print("     the compositor was busy for %d ms when a finger moved" % took, flush=True)

    def lift(self, finger=0):
        self.call("stipc/touch_release", finger=finger)

    def tap(self, x, y):
        self.touch(x, y)
        time.sleep(0.06)
        self.lift()

    def drag(self, x0, y0, x1, y1, ms=200, rest=0):
        steps = max(2, ms // 8)
        self.touch(x0, y0)
        for i in range(1, steps + 1):
            time.sleep(0.008)
            self.touch(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
        time.sleep(rest / 1000.0)
        self.lift()

    def swipe(self, x0, y0, x1, y1, ms=250):
        """As drag(), by a finger that waits for nobody: while the compositor is busy its way queues up, as a touch screen's
        does in the kernel. (drag() waits for each answer, and rests meanwhile: a long press.)"""
        steps = max(2, ms // 8)
        for i in range(steps + 1):
            self.send("stipc/touch", finger=0, x=x0 + (x1 - x0) * i / steps, y=y0 + (y1 - y0) * i / steps)
            time.sleep(0.008)
        self.send("stipc/touch_release", finger=0)
        for _i in range(steps + 2):
            self.answer("a swipe")

    def back(self):
        """The Back gesture; without the plug-in the key."""
        if self.motion:
            self.drag(1, 300, 130, 300, ms=160)
        else:
            self.key("KEY_BACK")

    def key(self, name):
        for down in (True, False):
            self.call("stipc/feed_key", key=name, state=down)
            time.sleep(0.02)

    def picture(self, path):
        subprocess.run(["grim", "-l", "1", path], env=self.env, check=True, stdout=subprocess.DEVNULL)

    def settings(self, theme, text, wallpaper=SILK):
        """The home as a phone's with this theme and wallpaper has it."""
        for part in (".config", ".local", ".themes"):
            shutil.rmtree(os.path.join(self.home, part), ignore_errors=True)
        look = os.path.join(LOOKS, "%s-%s" % (theme, wallpaper))
        if os.path.isdir(look):
            shutil.copytree(look, self.home, symlinks=True, dirs_exist_ok=True)
        else:
            write_home(self.home, theme, wallpaper)
        with open(self.home + "/.config/glib-2.0/settings/keyfile", "r+", encoding="utf-8") as f:
            kept = re.sub(r"(?m)^text-scaling-factor=.*\n", "", f.read())
            f.seek(0)
            f.truncate()
            f.write(kept.replace("[org/gnome/desktop/interface]\n",
                                 "[org/gnome/desktop/interface]\ntext-scaling-factor=%.2f\n" % text))

    def keyboard(self):
        """The phone's own keyboard, running and out of sight."""
        child = self.start(["python3", "/usr/lib/kite/mobile/kite-mobile-keyboard"])
        self.wait(lambda: self.ask_keyboard("org.freedesktop.DBus.Peer.Ping") == 0, 12, "the keyboard did not start")
        return child

    def ask_keyboard(self, method, *words):
        return subprocess.run(["gdbus", "call", "--session", "--dest", "org.kiteos.Keyboard", "--object-path", "/org/kiteos/Keyboard",
                               "--method", method if "." in method else "org.kiteos.Keyboard." + method, *words], env=self.env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode

    def keyboard_top(self):
        """Where the keyboard on the screen begins (y), or None."""
        if self.motion:                         # it is mapped always; the compositor knows whether it is up
            if not self.call("kite-mobile/state").get("keyboard"):
                return None
            return self.high - next(v["geometry"]["height"] for v in self.call("window-rules/list-views")
                                          if v.get("app-id") == "kite-osk")
        for view in self.call("window-rules/list-views"):
            if view.get("app-id") == "kite-osk" and view.get("mapped"):
                y = view["geometry"]["y"]
                return y if y < self.high - 8 else None
        return None

    def app(self, command, env=None):
        """Start COMMAND (a Python program is given the probe) -> App."""
        ready = self.log_text().count("demo: ready")
        app = App(self, command, {k: v.replace("$HOME", self.home) for k, v in (env or {}).items()})
        if "shell/demo.py" in command and not re.search(r"demo\.py (lock|login|setup)", command):         # its parts come one after the other: a settle time is a guess
            self.wait(lambda: self.log_text().count("demo: ready") > ready or app.child.poll() is not None, 40, "the shell did not come up")
        return app

    def close(self):
        self.ipc.close()
        for child in reversed(self.children):
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
        try:
            os.kill(self.bus, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def log_text(self):
        self.log.flush()
        with open(self.log.name, encoding="utf-8", errors="replace") as f:
            return f.read()


def python_of(program):
    """The Python program behind a KiteOS launcher (a line of shell)."""
    with open(program, encoding="utf-8", errors="replace") as f:
        text = f.read()
    if "python" in text.split("\n", 1)[0]:
        return program
    found = re.findall(r'(/usr/lib/kite/\S+) "\$@"\s*$', text)
    if not found:
        raise RuntimeError("%s is not a Python program" % program)
    return found[-1]


class App:
    count = 0
    front = None                # the only window whose controls a step means (.screen: window = TITLE)

    def __init__(self, session, command, env):
        App.count += 1
        self.session = session
        self.path = os.path.join(session.dir, "probe-%d" % App.count)
        words = shlex.split(command.replace("$HOME", session.home))
        program = shutil.which(words[0])
        if program is None:
            raise RuntimeError("no program %s" % words[0])
        program = python_of(program)
        self.child = session.start(["python3", os.path.join(HERE, "probe.py"), program, *words[1:]], KITE_PROBE=self.path,
                                   **env)
        self.socket = socket.socket(socket.AF_UNIX)

        def connected():
            if self.child.poll() is not None:
                raise RuntimeError("the program ended with %d" % self.child.returncode)
            try:
                self.socket.connect(self.path)
                return True
            except OSError:
                return False
        session.wait(connected, 20, "the program did not start")
        self.socket.settimeout(25)              # a program that hangs is a finding, not a test that hangs
        self.stream = self.socket.makefile("rwb")

    def ask(self, word, **data):
        self.stream.write(json.dumps(dict(data, do=word)).encode() + b"\n")
        self.stream.flush()
        try:
            line = self.stream.readline()
        except TimeoutError:                    # where it hangs, in the log (probe.py)
            self.child.send_signal(signal.SIGUSR1)
            time.sleep(0.5)
            raise RuntimeError("the program did not answer %r in 25 s" % word) from None
        if not line:
            raise RuntimeError("the program ended (%s) while it was asked for %s" % (self.child.wait(5), word))
        answer = json.loads(line)
        if "error" in answer:
            raise RuntimeError("%s: %s" % (word, answer["error"]))
        return answer

    def quiet(self, settle=0):
        self.ask("quiet", settle=settle)
        self.session.still()

    def tree(self):
        tree = self.ask("tree")
        views = [v for v in self.session.call("window-rules/list-views") if v.get("pid") == tree["pid"] and v.get("mapped")]
        for window in tree["windows"]:
            for view in views:
                # a surface of the shell has its name as its app-id
                if window["title"] in (view["title"], view.get("app-id")) and view["geometry"]["width"] == window["width"]:
                    window["at"] = [view["geometry"]["x"], view["geometry"]["y"]]
        return tree

    def find(self, words):
        """The middle of the control named WORDS: its whole name or words, else
        the first whose name begins with them, else one that has them in it;
        in the window on top."""
        best = None
        for window in self.tree()["windows"]:
            if self.front and self.front not in (window["title"], window.get("of")):
                continue
            for w in window["widgets"]:
                if w.get("target") and words.lower() in (w.get("name") or "").lower() or \
                        words == w.get("text") or words == w.get("name"):
                    x, y, width, height = w["shown"]
                    if width > 0 and height > 0:
                        spot = (window["at"][0] + x + width / 2, window["at"][1] + y + height / 2)
                        name = (w.get("name") or "").lower()
                        near = 2 if words in (w.get("name"), w.get("text")) else 1 if name.startswith(words.lower()) else 0
                        rank = (window["active"], near, bool(w.get("target")))      # a field, and not its name over it
                        if best is None or rank > best[1]:
                            best = (spot, rank)
                            self.found = "%r at %d, %d in %r, %d x %d at %s; the compositor has %s" % (
                                w.get("name") or w.get("text"), *spot, window["title"], window["width"], window["height"], window["at"],
                                [(v["title"], v["geometry"], v.get("role")) for v in self.session.call("window-rules/list-views")
                                 if v.get("mapped") and v.get("type") == "toplevel"])
        if best is None:
            raise RuntimeError("nothing on the screen is called %r; there is: %s" % (words, ", ".join(
                sorted({w.get("name") or w.get("text") or "" for v in self.tree()["windows"] for w in v["widgets"]
                        if w.get("target")}))))
        return best[0]

    def end(self):
        if self.child.poll() is None:
            os.killpg(self.child.pid, signal.SIGKILL)
            self.child.wait()
        self.session.still()


def press(session, words, purpose=None):
    """Types WORDS with a finger on the keyboard on the screen."""
    sys.path.insert(0, os.environ.get("KITE_UI_KIT", "/usr/lib/kite/mobile/kitemobile"))
    import keymodel as K
    session.wait(session.keyboard_top, 4, "no keyboard")
    time.sleep(0.4)
    top = session.keyboard_top()
    pictures = [("recent", "")] + [(line.split(":")[0], "") for line in open("/usr/share/kite/mobile/words/emoji.txt", encoding="utf-8")
                                   if not line.startswith("#")]
    lies = (session.high < K.LOW_SCREEN, K.WORDS_SIDE if (purpose or K.NORMAL) in (K.NORMAL, K.ALPHA, K.NAME) else K.SIDE)
    board = K.places(K.layout(K.LETTERS, purpose or K.NORMAL), session.wide, *lies)
    wanted = [words] if words in ("EMOJI", "ABC") else words.replace("_", " ")
    for letter in wanted:
        if letter == "ABC":
            board = K.places(K.emoji_layout([], 0, pictures), session.wide, *lies)
        for line in board:
            for key, x, y, w, h in line:
                if letter in (key.text or None, {K.BACK: "\b", K.ENTER: "\n", K.SPACE: " "}.get(key.kind)) or \
                        key.kind == K.PAGE and key.label == {"EMOJI": K.EMOJI}.get(letter, letter):
                    session.tap(x + w / 2, top + y + h / 2)
                    time.sleep(0.06)
    time.sleep(0.4)


def step(session, app, line):
    """One step of a screen: tap NAME | long NAME | see NAME | drag X0 Y0 X1 Y1 | twice X Y | pinch X Y FROM TO | key NAME | type TEXT | wait MS
    | press WORDS (on the keyboard on the screen, where its keys are drawn; EMOJI and ABC are its keys, too, _ is the space)
    | until KEY VALUE (of the compositor's state: "until base tasks") | turn (the phone on its side, or upright again; taps are only for upright)"""
    word, _, rest = line.partition(" ")
    if word in ("tap", "long", "see"):
        app.ask("bring", words=rest)
        app.quiet()
    if word == "see":                           # brought into sight above; and it has to be there
        there = "\n".join("%s\n%s" % (w.get("text") or "", w.get("name") or "") for v in app.tree()["windows"] for w in v["widgets"])
        if rest not in there:
            raise RuntimeError("%r is not on the screen; there is: %s" % (rest, there.replace("\n", " | ")[:600]))
    elif word == "tap":
        session.tap(*app.find(rest))
    elif word == "long":
        x, y = app.find(rest)
        session.touch(x, y)
        time.sleep(0.7)
        session.lift()
    elif word == "drag":
        session.swipe(*(float(v) for v in rest.split()))
    elif word == "twice":                       # two quick taps
        x, y = (float(v) for v in rest.split())
        for _n in (1, 2):
            session.tap(x, y)
            time.sleep(0.09)
    elif word == "pinch":                       # two fingers around X Y, FROM to TO px from it
        x, y, near, far = (float(v) for v in rest.split())
        for n in range(31):
            d = near + (far - near) * n / 30
            session.touch(x - d, y, 0)
            session.touch(x + d, y, 1)
            time.sleep(0.012)
        session.lift(0)
        session.lift(1)
    elif word == "key":
        session.key(rest)
    elif word == "type":
        until = time.time() + 5                 # the page may still be on its way in: a field has the focus once it is there
        while True:
            try:
                app.ask("type", text=rest)
                break
            except RuntimeError as e:
                if "no field has the focus" not in str(e) or time.time() > until:
                    raise
                time.sleep(0.1)
    elif word == "press":
        press(session, rest)
    elif word == "wait":
        time.sleep(int(rest) / 1000.0)
    elif word == "until":                       # not a guess in ms: a slow machine takes three times as long
        key, value = rest.split()
        session.wait(lambda: str(session.call("kite-mobile/state").get(key)) == value, 60, "waited in vain for %s" % rest)
        session.still()
    elif word == "turn":
        session.turned = not getattr(session, "turned", False)
        names = subprocess.run(["wlr-randr", "--json"], env=session.env, capture_output=True, text=True, timeout=10).stdout
        subprocess.run(["wlr-randr", "--output", json.loads(names)[0]["name"], "--transform", "90" if session.turned else "normal"],
                       env=session.env, check=True, timeout=10)
        time.sleep(0.8)
    else:
        raise RuntimeError("unknown step %r" % line)
    app.quiet()


def shoot(screen, out):
    """-> {"name", "seconds", "variants": {variant: {"findings", "notes", "error"}}}"""
    began = time.monotonic()
    result = {"name": screen["name"], "run": screen["run"], "draft": screen["draft"], "variants": {}}
    size = [int(v) * SCALE for v in screen["size"].split("x")] if screen["size"] else [WIDTH, HEIGHT]
    session = None
    try:
        session = Session(*size)
        keys, stuck = None, False
        for variant in screen["variants"]:
            theme, text, keyboard, wallpaper = VARIANTS[variant]
            entry = result["variants"][variant] = {"findings": [], "notes": []}
            path = os.path.join(out, "%s-%s.png" % (screen["name"], variant))
            session.settings(theme, text, wallpaper)
            app = None
            try:
                if screen.get("setup"):
                    subprocess.run(screen["setup"], shell=True, check=True, env=session.env, cwd=session.home,
                                   stdout=session.log, stderr=session.log)
                if keyboard:
                    keys = session.keyboard()
                app = session.app(screen["run"], dict(screen["env"], KITE_PROBE_RTL="1") if variant == "rtl" else screen["env"])
                app.front = screen.get("window")
                app.quiet(int(screen.get("settle", 0)))
                for line in screen["steps"]:
                    step(session, app, line)
                if variant in ("end", "end160"):
                    for _again in range(4):         # a list that builds its rows as they come near grows with them
                        app.ask("bring")
                        app.quiet()
                if keyboard:
                    if session.keyboard_top() is None:          # the steps tapped no field
                        session.ask_keyboard("Show")
                    session.wait(session.keyboard_top, 4, "no keyboard")
                    time.sleep(0.4)
                    app.quiet()
                    if session.motion and session.call("kite-mobile/state").get("keyboard_height") == 0:
                        print("%s:" % screen["name"])
                        session.tell(app)
                time.sleep(0.15)
                session.picture(path)
                tree = app.tree()
                with open(os.path.join(out, "tree", "%s-%s.json" % (screen["name"], variant)), "w", encoding="utf-8") as f:
                    json.dump(tree, f)
                seen = path
                if variant == "rtl":            # the rules are written from left to right: they get the mirrored picture
                    seen = mirror(tree, path)
                entry["findings"], entry["notes"] = checks.look(tree, seen, SCALE, [v // SCALE for v in size], variant,
                                                                screen["allow"], os.path.join(
                                                                    out, "grid-%s.webp" % screen["name"])
                                                                if variant == screen["variants"][0] else None,
                                                                screen.get("window"))
                if variant not in ("end", "end160"):
                    entry["findings"] += checks.unsaid(tree, screen["says"])
            except Exception as e:                  # the next variant may still tell something
                entry["error"] = "%s: %s" % (type(e).__name__, e)
                stuck = isinstance(e, TimeoutError)
                try:
                    session.picture(path)
                except Exception:
                    pass
            finally:
                if app is not None:
                    app.end()
                if keys is not None:
                    keys.kill()
                    keys = None
            if stuck:                               # 25 s for each variant would not tell more
                break
        text = session.log_text()
        result["log"] = [line for line in text.splitlines()
                         if re.search(r"Traceback|Fatal Python error|Error|CRITICAL|Gtk-WARNING|kitemobile:|^\s+File|^\w*Exception|^kite-\w+: |^kitemedia: ", line)][:30]
    except Exception as e:
        result["error"] = "%s: %s" % (type(e).__name__, e)
        if session is not None:
            result["log"] = session.log_text().splitlines()[-15:]
    finally:
        if session is not None:
            session.close()
    strip(screen, out)
    result["seconds"] = round(time.monotonic() - began, 1)
    return result


def mirror(tree, path):
    """TREE as in a mirror, in place, and the picture at PATH too -> its file."""
    from PIL import Image, ImageOps
    for window in tree["windows"]:
        wide = window["width"]
        for w in window["widgets"]:
            for box in ("rect", "shown"):
                w[box][0] = wide - w[box][0] - w[box][2]
            if "at" in w:
                w["at"][0] = wide - w["at"][0] - w["touch"][0]
            if "ink" in w:
                w["ink"][0] = wide - w["ink"][0] - w["words"][0]
        if window["focus"]:
            window["focus"][0] = wide - window["focus"][0] - window["focus"][2]
    seen = path[:-4] + "-mirrored.png"
    with Image.open(path) as image:
        ImageOps.mirror(image.convert("RGB")).save(seen)
    return seen


def strip(screen, out):
    """The variants side by side at half size: one picture to look at."""
    from PIL import Image
    pictures = []
    for variant in screen["variants"]:
        path = os.path.join(out, "%s-%s.png" % (screen["name"], variant))
        if os.path.exists(path):
            with Image.open(path) as image:
                pictures.append(image.convert("RGB").resize((image.width // 2, image.height // 2), Image.LANCZOS))
    if pictures:
        sheet = Image.new("RGB", (sum(p.width + 12 for p in pictures) - 12, max(p.height for p in pictures)), (255, 0, 160))
        x = 0
        for picture in pictures:
            sheet.paste(picture, (x, 0))
            x += picture.width + 12
        sheet.save(os.path.join(out, "strip-%s.webp" % screen["name"]), quality=88)


def report(results, out):
    lines, bad = [], 0
    page = ["<!doctype html><meta charset=utf-8><title>Phone screens</title><style>body{font:15px sans-serif;margin:24px}"
            "img{height:640px;border:1px solid #999;margin:4px}li{margin:2px 0}.bad{color:#b00020}</style>"]
    for r in results:
        lines.append("== %s (%s, %.1f s)" % (r["name"], r["run"], r["seconds"]))
        page.append("<h2>%s</h2><p><code>%s</code></p>" % (html.escape(r["name"]), html.escape(r["run"])))
        if "error" in r:
            bad += 1
            lines.append("   FAIL %s" % r["error"])
        for variant, entry in r["variants"].items():
            for text in ([entry["error"]] if "error" in entry else []) + entry["findings"]:
                bad += not r["draft"]
                lines.append("   %s %-9s %s" % ("todo" if r["draft"] else "FAIL", variant, text))
                page.append("<li class=bad>%s: %s" % (variant, html.escape(text)))
            for text in entry["notes"]:
                lines.append("   note %-9s %s" % (variant, text))
            page.append("<img src='%s-%s.png' title='%s'>" % (r["name"], variant, variant))
        for line in r.get("log", []):
            lines.append("   log  %s" % line[:220])
        if any(line.startswith("Traceback") for line in r.get("log", [])):      # Terminal's search was dead, and its picture good
            bad += not r["draft"]
            lines.append("   %s an exception in the app, see the log above" % ("todo" if r["draft"] else "FAIL"))
    lines.append("%d screens, %d findings" % (len(results), bad))
    with open(os.path.join(out, "report-%d.txt" % PART), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(out, "index-%d.html" % PART), "w", encoding="utf-8") as f:
        f.write("\n".join(page))
    print("\n".join(lines))
    return bad


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(os.path.join(out, "tree"), exist_ok=True)
    screens = read_screens(sys.argv[2:])[PART - 1::PARTS]
    looks = {(VARIANTS[v][0], VARIANTS[v][3]) for screen in screens for v in screen["variants"]}
    with concurrent.futures.ThreadPoolExecutor(JOBS) as pool:
        list(pool.map(make_look, sorted(looks)))
        results = []
        for result in pool.map(lambda s: shoot(s, out), screens):
            results.append(result)
            print("%-28s %5.1f s  %s" % (result["name"], result["seconds"], "; ".join(
                [result["error"]] if "error" in result else sorted({v["error"][:200] for v in result["variants"].values()
                                                                    if "error" in v}))), flush=True)
    return 1 if report(results, out) else 0


if __name__ == "__main__":
    sys.exit(main())
