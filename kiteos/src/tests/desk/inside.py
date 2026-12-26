"""Inside the desk's sandbox: the stand-in services, sound, a home, then the KiteOS
session itself (or a bare compositor with one program). Starts programs on
request over $XDG_RUNTIME_DIR/desk.sock. See tests/desk/desk."""
import json
import os
import socket
import subprocess
import sys
import threading
import time

O = json.loads(sys.argv[1])
RUN, HOME = os.environ["XDG_RUNTIME_DIR"], os.environ["HOME"]
W, H = O["size"].split("x")
env = dict(os.environ)


def start(argv, more=None, log=None):
    out = open(log, "w") if log else None
    return subprocess.Popen(argv, env=dict(env, **(more or {})), stdin=subprocess.DEVNULL, stdout=out, stderr=out, cwd=HOME)


def wait(ready, seconds, what):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if ready():
            return True
        time.sleep(0.05)
    print("desk: %s" % what, flush=True)
    return False


def bus(path, extra=""):
    name = os.path.basename(path)
    conf = "/tmp/%s.conf" % name
    with open(conf, "w") as f:
        f.write('<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" '
                '"http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd"><busconfig><type>%s</type>'
                '<listen>unix:path=%s</listen><auth>EXTERNAL</auth>%s<policy context="default"><allow send_destination="*" eavesdrop="true"/>'
                '<allow eavesdrop="true"/><allow own="*"/></policy></busconfig>' % ("session", path, extra))
    start(["dbus-daemon", "--config-file=" + conf, "--nofork", "--nopidfile"])
    wait(lambda: os.path.exists(path), 5, "no bus " + name)
    return "unix:path=" + path


# ---- a home
for part in (".config/kite", ".config/gtk-3.0", ".local/share", ".local/state/kite", ".cache", "Desktop", "Documents", "Downloads",
             "Music", "Pictures", "Videos"):
    os.makedirs(os.path.join(HOME, part), exist_ok=True)
sys.path.insert(0, "/desk")
import things  # noqa: E402

things.fill(HOME)
os.makedirs("/run/kite", exist_ok=True)
with open("/run/kite/power", "w") as f:
    f.write("balanced\n")

# ---- the buses, and who answers on them
os.makedirs("/run/dbus", exist_ok=True)     # the place every program looks for the system's bus
env["DBUS_SYSTEM_BUS_ADDRESS"] = os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = bus("/run/dbus/system_bus_socket")
env["DBUS_SESSION_BUS_ADDRESS"] = bus(RUN + "/bus", "<standard_session_servicedirs/>")
os.environ.update({k: env[k] for k in ("DBUS_SESSION_BUS_ADDRESS", "DBUS_SYSTEM_BUS_ADDRESS")})
if O["tools"]:
    mock_env = {"PYTHONPATH": "/tools/usr/lib/python3/dist-packages", "KITE_DESK_PROBE": ""}
    for template, more in (("networkmanager", '{"Version": "1.52.1", "State": 70, "Connectivity": 4}'),
                           ("upower", '{"DaemonVersion": "1.90.9", "OnBattery": true}'), ("bluez5", "{}"), ("logind", "{}")):
        start(["python3", "-m", "dbusmock", "--system", "--template", template, "-p", more], mock_env, "/tmp/mock-%s.log" % template)
    subprocess.run(["python3", "/desk/services.py"], env=dict(env, **mock_env))
if O["sound"]:
    for program in ("pipewire", "wireplumber", "pipewire-pulse"):
        start([program], log="/tmp/%s.log" % program)
        time.sleep(0.3)
    if wait(lambda: subprocess.run(["pactl", "info"], env=env, capture_output=True).returncode == 0, 6, "no sound server"):
        for line in ("load-module module-null-sink sink_name=speakers sink_properties=device.description=Speakers",
                     "load-module module-null-sink sink_name=hdmi sink_properties=device.description='\"HDMI / DisplayPort 3 Output (Built-in Audio Digital Stereo) of a monitor with a long name\"'",
                     "load-module module-null-sink media.class=Audio/Source/Virtual sink_name=microphone sink_properties=device.description=Microphone",
                     "set-default-sink speakers", "set-default-source microphone", "set-sink-volume speakers 60%"):
            subprocess.run("pactl " + line, shell=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# ---- the compositor
shell_ini = ["[kite-shell]", "theme_mode = %s" % O["theme"]] + [s.replace("=", " = ", 1) for s in O["set"]]
# the compositor reads its settings again as the shell starts: what wlr-randr says below would be forgotten
shell_ini += ["", "[output:HEADLESS-1]", "mode = %sx%s@60000" % (W, H), "scale = %s" % O["scale"]]
with open(HOME + "/.config/kite/shell.ini", "w") as f:
    f.write("\n".join(shell_ini) + "\n")
if O.get("damage"):
    for name in ("shell.ini", "wayfire.ini", "look.ini", "desktop.json", "start.json", "accent", "accent-colour", "scale", "scale-wayland",
                 "idle.conf", "nightlight.conf", "shortcuts.json", "keys", "locale.conf", "taskbar.json", "notifications.conf",
                 "display.conf", "buttons.conf", "autobrightness.json", "backup.json", "cast.json", "screen-places.json", "lid-output.json",
                 "display-off.json", "only-screen.json", "rotate.json", "phones.json", "bluetooth-used.json", "headphones.conf"):
        with open(HOME + "/.config/kite/" + name, "wb") as f:
            f.write({"junk": b"\xff\xfe{[kite\n= \x80\n[]\n]", "nuls": b"\0" * 200, "empty": b""}[O["damage"]])
env.update(WLR_HEADLESS_OUTPUTS="1")
if O["app"]:
    with open("/tmp/wayfire.ini", "w") as f:
        f.write("[core]\nplugins = place ipc ipc-rules stipc wm-actions grid xdg-activation\nxwayland = false\n[input]\ncursor_theme = none\n")
    env.update(XDG_CURRENT_DESKTOP="KiteOS:GNOME", KITE_SESSION="wayland", _WAYFIRE_SOCKET=RUN + "/kite-wayfire.socket")
    # icons, letters and accent of a KiteOS account (the session does this itself)
    subprocess.run(["/usr/lib/kite/shell/kite-shell-init"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    main = start(["wayfire", "-c", "/tmp/wayfire.ini"])
else:
    main = start(["/usr/lib/kite/shell/kite-session"])
wait(lambda: main.poll() is not None or os.path.exists(RUN + "/wayland-1") and os.path.exists(RUN + "/kite-wayfire.socket"), 15, "the compositor did not start")
if main.poll() is not None or not os.path.exists(RUN + "/wayland-1"):
    sys.exit("desk: the compositor ended with %s" % main.poll())
env.update(WAYLAND_DISPLAY="wayland-1", XDG_CURRENT_DESKTOP="KiteOS:GNOME", XDG_SESSION_TYPE="wayland", KITE_SESSION="wayland", GDK_BACKEND="wayland",
           WAYFIRE_SOCKET=RUN + "/kite-wayfire.socket",
           XDG_DATA_DIRS="/usr/local/share:/usr/share/kite/shell/xdg:/usr/share/kite/xdg:/usr/share",
           XDG_CONFIG_DIRS="/usr/share/kite/shell/xdg-config:/usr/share/kite/xdg-config:/etc/xdg")


def screen():
    subprocess.run(["wlr-randr", "--output", "HEADLESS-1", "--custom-mode", "%sx%s@60" % (W, H), "--scale", str(O["scale"])], env=env)


screen()
if O["text"] != 1.0:
    subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", "text-scaling-factor", str(O["text"])], env=env)
if not O["app"]:
    wait(lambda: "kite-shell" in subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout and
         os.path.isdir(RUN + "/probe") and os.listdir(RUN + "/probe"), 20, "the shell did not start")
    time.sleep(1.5)
    screen()                # the session's own settings, read again as the shell starts, put the scale back to 1
else:
    start(["bash", "-c", O["app"]])

# ---- start programs on request
server = socket.socket(socket.AF_UNIX)
server.bind(RUN + "/desk.sock")
server.listen(16)
with open(RUN + "/ready", "w") as f:
    json.dump({"scale": O["scale"]}, f)


def serve(conn):
    try:
        request = json.loads(conn.makefile("r").readline())
        if request["wait"]:
            done = subprocess.run(request["argv"], env=dict(env, KITE_DESK_PROBE=""), cwd=HOME, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=590)
            answer = {"code": done.returncode, "out": done.stdout}
        else:
            answer = {"pid": start(request["argv"]).pid}
    except Exception as e:
        answer = {"error": "%s: %s" % (type(e).__name__, e)}
    try:
        conn.sendall((json.dumps(answer) + "\n").encode())
    except OSError:
        pass
    conn.close()


def listen():
    while True:
        conn, _ = server.accept()
        threading.Thread(target=serve, args=(conn,), daemon=True).start()


threading.Thread(target=listen, daemon=True).start()
print("desk: the compositor ended with %s" % main.wait(), flush=True)
