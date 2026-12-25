"""The compositor's settings on a phone (kite-shell-config, phone_layer): the
list of plug-ins of docs/MOTION.md, and nothing that moves windows beside it."""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr")
PHONE = os.path.join(ROOT, "packages", "kite-mobile", "usr", "share", "kite", "mobile", "wayfire.ini")
FIGHTS = {"kite-animate", "animate", "kite-decor", "decoration", "kite-place", "place", "kite-overview", "kite-edge", "kite-peek",
          "kite-switcher", "switcher", "kite-screens", "kite-touchpad", "grid", "move", "resize", "vswitch", "vswipe", "scale"}


def build(tmp_path, phone, chosen=""):
    plugins = tmp_path / "plugins"
    plugins.mkdir(exist_ok=True)
    with open(PHONE, encoding="utf-8") as f:
        names = next(line for line in f if line.startswith("plugins")).split("=")[1].split()
    for name in names + ["kite-hang", "kite-animate", "kite-place", "kite-rest"]:
        (plugins / ("lib%s.so" % name)).touch()
    config = tmp_path / "config"
    (config / "kite").mkdir(parents=True, exist_ok=True)
    (config / "kite" / "shell.ini").write_text(chosen)
    env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "WAYFIRE_SOCKET")}
    env.update(HOME=str(tmp_path), XDG_CONFIG_HOME=str(config), KITE_MOBILE="1" if phone else "0", KITE_WAYFIRE_PLUGINS=str(plugins),
               KITE_SHELL_DATA=os.path.join(SHELL, "share", "kite", "shell"),
               KITE_SHELL_LIB=os.path.join(SHELL, "lib", "kite", "shell"), KITE_PHONE_CONFIG=PHONE, PYTHONDONTWRITEBYTECODE="1")
    subprocess.run(["python3", os.path.join(SHELL, "bin", "kite-shell-config"), "build"], env=env, check=True)
    found, section = {}, None
    for line in (config / "kite" / "wayfire.ini").read_text().splitlines():
        if line.startswith("["):
            section = found.setdefault(line[1:-1], {})
        elif " = " in line:
            key, value = line.split(" = ", 1)
            section[key] = value
    return found


def test_a_phone_gets_its_own_plugins(tmp_path):
    found = build(tmp_path, True, "[kite-shell]\nreduce_motion = true\ntheme_mode = dark\n")
    plugins = found["core"]["plugins"].split()
    assert plugins[0] == "kite-mobile-motion" and not FIGHTS & set(plugins)
    assert "autostart" in plugins and "session-lock" in plugins         # or no shell is started, no phone locked
    assert "enable_input_method_v2" not in found["workarounds"] and "input-method-v1" in plugins     # what the keyboard speaks
    assert found["kite-mobile-motion"]["reduce_motion"] == "true"
    assert found["kite-mobile-motion"]["bubble_ink"] == "\\#FFFFFFFF"


def test_a_laptop_with_the_package_keeps_its_own(tmp_path):
    found = build(tmp_path, False)
    assert "kite-mobile-motion" not in found["core"]["plugins"].split() and "kite-animate" in found["core"]["plugins"].split()


def test_the_package_has_the_list_the_films_run_with():
    with open(PHONE, encoding="utf-8") as a, \
            open(os.path.join(ROOT, "compositor", "kite-wayfire", "phone.ini"), encoding="utf-8") as b:
        assert a.read() == b.read()
