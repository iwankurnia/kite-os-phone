"""Light, dark and mixed mode (kiteshell/thememode.py, kite-shell-config mode,
kite-accent's dark and mixed copies, kite-shell-action theme-mode, the
quick-settings tile's words and icons). No screen, no GSettings: kite-accent's
calls out are stubbed."""
import colorsys
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
BIN = os.path.join(ROOT, "packages", "kite-shell", "usr", "bin")
ACCENT = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "desktop", "kite-accent")
ICONS = os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "icons", "KiteOS")
sys.path.insert(0, SHELL)
from kiteshell import thememode as tm  # noqa: E402

PRESETS = ("#0078D4", "#2D7D9A", "#038387", "#107C10", "#986F0B", "#CA5010", "#D13438", "#C30052",
           "#B146C2", "#744DA9", "#515C6B", "#1A73E8", "#2760F2")


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# ------------------------------------------------------------- the modes --
def test_modes_and_schemes():
    assert tm.normalise("DARK") == "dark" and tm.normalise("nonsense") == "light" and tm.normalise(None) == "light"
    assert [tm.shell_scheme(m) for m in tm.MODES] == ["light", "dark", "dark"]
    assert [tm.apps_scheme(m) for m in tm.MODES] == ["light", "dark", "light"]


def test_toggle_goes_back_to_the_last_dark_choice():
    assert tm.next_mode("toggle", "light", None) == "dark"
    assert tm.next_mode("toggle", "light", "mixed") == "mixed"
    assert tm.next_mode("toggle", "mixed", "mixed") == "light"
    assert tm.next_mode("toggle", "dark", "dark") == "light"
    assert [tm.next_mode("cycle", m) for m in tm.MODES] == ["dark", "mixed", "light"]
    assert tm.next_mode("mixed", "light") == "mixed"
    assert tm.next_mode("sepia", "light") is None


def test_choices_for_writes_shell_and_remembers_dark():
    assert tm.choices_for("mixed") == {"theme_mode": "mixed", "theme_shell": "dark", "theme_last_dark": "mixed"}
    assert tm.choices_for("light", {"theme_last_dark": "mixed"}) == {
        "theme_mode": "light", "theme_shell": "light", "theme_last_dark": "mixed"}
    assert tm.choices_for("light") == {"theme_mode": "light", "theme_shell": "light"}


# ------------------------------------------------------ the dark accent --
@pytest.mark.parametrize("colour", PRESETS)
def test_dark_accent_reads_on_dark_and_carries_black_text(colour):
    light = tm.parse(colour)
    dark = tm.dark_accent(light)
    assert tm.contrast(dark, tm.DARK_CARD) >= tm.DARK_TARGET - 0.05      # on the darkest card
    assert tm.contrast(dark, tm.DARK_BAR) >= 6.0
    assert tm.contrast(dark, tm.ON_DARK_ACCENT) >= 7.0                    # black text on it
    assert tm.luminance(dark) > tm.luminance(light)                       # lighter, as Windows'
    assert tm.dark_accent(dark) == dark                                   # twice changes nothing
    h1 = colorsys.rgb_to_hsv(*(c / 255 for c in light))[0]
    h2 = colorsys.rgb_to_hsv(*(c / 255 for c in dark))[0]
    if colorsys.rgb_to_hsv(*(c / 255 for c in light))[1] > 0.3:
        assert min(abs(h1 - h2), 1 - abs(h1 - h2)) < 0.03                 # same hue


def test_dark_accent_keeps_greys_grey_and_windows_blue_close():
    grey = tm.dark_accent((0x50, 0x50, 0x50))
    assert grey[0] == grey[1] == grey[2]
    assert tm.hexc(tm.dark_accent(tm.parse("#0078D4"))) == "#53abee"     # Windows' own: #60CDFF


def test_adwaita_accent_names():
    assert tm.adwaita_accent(tm.parse("#0078D4")) == "blue"
    assert tm.adwaita_accent(tm.parse("#CA5010")) == "orange"
    assert tm.adwaita_accent(tm.parse("#107C10")) == "green"
    assert tm.adwaita_accent(tm.parse("#515C6B")) == "slate"


def test_compositor_layer_light_and_dark():
    dark = tm.compositor_layer("mixed")
    assert dark == tm.compositor_layer("dark")
    assert dark["kite-decor"]["active_color"] == "\\#202020FF"
    assert dark["kite-decor"]["border_color"] == "\\#FFFFFF14"
    assert dark["kite-overview"] == {"backdrop_color": "\\#181818FF", "pill_color": "\\#2C2C2CFF",
                                     "text_color": "\\#FFFFFFFF"}
    assert dark["kite-switcher"]["card_color"] == "\\#2C2C2CFF"
    assert dark["kite-peek"]["text_color"] == "\\#FFFFFFFF"
    light = tm.compositor_layer("light")
    assert light["kite-decor"]["active_color"] == "\\#F3F3F3FF"
    assert light["kite-overview"]["pill_color"] == "\\#FFFFFFFF"
    for layer in (dark, light):
        for keys in layer.values():
            assert all(v.startswith("\\#") and len(v) == 10 for v in keys.values())


def test_light_compositor_colours_match_wayfire_ini():
    ksc = load_script("ksc_theme_base", os.path.join(BIN, "kite-shell-config"))
    base = ksc.read(os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "kite", "shell", "wayfire.ini"))
    for section in ("kite-decor", "kite-overview"):
        for key, value in tm.compositor_layer("light")[section].items():
            if key in base.get(section, {}):
                assert base[section][key] == value


# ---------------------------------------------- the tile and its chooser --
def test_tile_words_and_icons_exist():
    for mode in tm.MODES:
        assert tm.TILE_TEXT[mode].endswith(" mode") and tm.NAMES[mode] in tm.TILE_TEXT[mode]
        assert len(tm.EXPLAIN[mode]) <= 34                     # one line in the 326 px chooser
        assert os.path.isfile(os.path.join(ICONS, "symbolic", "status", tm.ICONS[mode] + ".svg"))


def test_quick_settings_has_the_tile():
    with open(os.path.join(SHELL, "kiteshell", "quick.py"), encoding="utf-8") as f:
        text = f.read()
    assert 'Tile("Dark mode", self.toggle_theme, lambda: self.show_page("theme")' in text
    assert 'thememode.switch("toggle")' in text and "class ThemePage(Page)" in text
    with open(os.path.join(SHELL, "kiteshell", "app.py"), encoding="utf-8") as f:
        assert '"thememode"' in f.read()                      # its action is registered


# ---------------------------------------------------- kite-shell-config --
@pytest.fixture
def ksc(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("KITE_SHELL_DATA", os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "kite",
                                                       "shell"))
    monkeypatch.setenv("KITE_KEYBOARD_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("KITE_WAYFIRE_PLUGINS", str(tmp_path / "no-plugins"))
    monkeypatch.setenv("KITE_ACCENT", str(tmp_path / "no-kite-accent"))
    monkeypatch.setenv("KITE_CMDLINE", str(tmp_path / "cmdline"))
    return load_script("ksc_theme_mode", os.path.join(BIN, "kite-shell-config"))


def test_mode_command_writes_keys_and_compositor_colours(ksc, tmp_path):
    assert ksc.main(["get", "kite-shell", "theme_mode"]) == 0
    assert ksc.build()["kite-shell"]["theme_shell"] == "light"
    assert ksc.main(["mode", "mixed"]) == 0
    shell = ksc.read(ksc.CHOICES)["kite-shell"]
    assert shell == {"theme_mode": "mixed", "theme_shell": "dark", "theme_last_dark": "mixed"}
    built = ksc.read(ksc.OUTPUT)
    assert built["kite-overview"]["pill_color"] == "\\#2C2C2CFF"
    assert built["kite-decor"]["text_color"] == "\\#FFFFFFFF"
    assert "kite-shell" not in built                            # the shell's keys stay out of wayfire.ini
    assert ksc.main(["set", "kite-shell", "theme_mode", "light"]) == 0       # the same way in
    assert ksc.read(ksc.CHOICES)["kite-shell"]["theme_last_dark"] == "mixed"
    assert ksc.read(ksc.OUTPUT)["kite-overview"]["pill_color"] == "\\#FFFFFFFF"
    assert ksc.main(["mode", "sepia"]) == 2
    assert ksc.main(["set", "kite-shell", "theme_mode", "sepia"]) == 2


def test_user_compositor_choice_still_wins(ksc):
    ksc.main(["set", "kite-decor", "active_color", "\\#112233FF"])
    ksc.main(["mode", "dark"])
    assert ksc.build()["kite-decor"]["active_color"] == "\\#112233FF"


def test_look_follows_the_mode(ksc):
    assert ksc.main(["look", "#0078d4", "1"]) == 0
    assert ksc.build()["kite-switcher"]["accent_color"] == "\\#0078D4FF"
    ksc.main(["mode", "mixed"])                                 # the shell's theme stays light, its accent too
    assert ksc.build()["kite-switcher"]["accent_color"] == "\\#53ABEEFF"
    assert ksc.build()["move"]["preview_base_color"] == "\\#53ABEE40"
    ksc.main(["look", "#53abee", "1"])                          # dark mode: the theme already gives the dark one
    ksc.main(["mode", "dark"])
    assert ksc.build()["kite-switcher"]["accent_color"] == "\\#53ABEEFF"
    assert ksc.build()["kite-decor"]["font"] == "Inter 10"


def test_reset_goes_back_to_light(ksc):
    out = ksc.reset_choices({"kite-shell": {"theme_mode": "dark", "theme_shell": "dark",
                                            "theme_last_dark": "dark", "main_output": "eDP-1"}})
    assert out["kite-shell"] == {"theme_last_dark": "dark", "main_output": "eDP-1"}


# ------------------------------------------------------- kite-shell-action --
def test_action_checks_the_mode_and_works_without_the_shell(tmp_path):
    fake = tmp_path / "kite-shell-config"
    record = tmp_path / "called"
    fake.write_text("#!/bin/sh\necho \"$@\" >> %s\n" % record)
    fake.chmod(0o755)
    env = dict(os.environ, KITE_SHELL_LIB=SHELL, KITE_SHELL_CONFIG_BIN=str(fake),
               DBUS_SESSION_BUS_ADDRESS="unix:path=%s" % (tmp_path / "no-bus"),
               XDG_CONFIG_HOME=str(tmp_path / "config"))
    action = os.path.join(BIN, "kite-shell-action")
    bad = subprocess.run(["sh", action, "theme-mode", "sepia"], env=env, capture_output=True, text=True)
    assert bad.returncode == 2
    os.makedirs(tmp_path / "config" / "kite")
    (tmp_path / "config" / "kite" / "shell.ini").write_text("[kite-shell]\ntheme_mode = dark\n")
    for command in ("toggle", "cycle", "mixed"):
        assert subprocess.run(["sh", action, "theme-mode", command], env=env, capture_output=True).returncode == 0
    assert record.read_text().split("\n")[:3] == ["mode light", "mode mixed", "mode mixed"]


# ------------------------------------------------------------ kite-accent --
FAKE_LIGHT = """@define-color theme_selected_bg_color #1A73E8;
window { background-color: #f3f3f3; color: rgba(0, 0, 0, 0.87); }
button.suggested-action { background-color: #1A73E8; color: white; }
*:link { color: #1E88E5; }
scale slider { background-image: -gtk-scaled(url("assets/scale-slider.png"), url("assets/scale-slider@2.png")); }
headerbar { background-color: #fafafa; }
"""
FAKE_DARK = """@define-color theme_selected_bg_color #3281EA;
@define-color theme_selected_fg_color white;
window { background-color: #333333; color: white; }
button.suggested-action { background-color: #3281EA; color: white; border-color: #3281EA; }
button.suggested-action:hover { background-color: #498fec; color: white; }
switch:checked { background-color: #3281EA; }
switch:checked slider { background-color: white; color: white; }
label.title { color: white; }
*:link { color: #1E88E5; }
placessidebar row:selected { background-image: url("assets/selected-line.png"), url("assets/selected-line@2.png"); }
/* a comment, with a comma */
headerbar, button.flat:checked { background-color: #202020; color: white; }
headerbar button:not(.suggested-action) { color: rgba(255, 255, 255, 0.7); }
button:not(headerbar) { color: white; }
@keyframes ripple { from { background-color: #202020; } to { background-color: #333333; } }
"""


@pytest.fixture
def accent(tmp_path, monkeypatch):
    base = tmp_path / "Fluent-Light"
    for gtk in ("gtk-3.0", "gtk-4.0"):
        (base / gtk).mkdir(parents=True)
        (base / gtk / "gtk.css").write_text(FAKE_LIGHT)
        (base / gtk / "gtk-dark.css").write_text(FAKE_DARK)
        (base / gtk / "assets").mkdir()
    (base / "index.theme").write_text("[Desktop Entry]\nName=Fluent-Light\n[X-GNOME-Metatheme]\nGtkTheme=Fluent-Light\n")
    config = tmp_path / "config"
    (config / "kite").mkdir(parents=True)
    monkeypatch.setenv("KITE_ACCENT_BASE", str(base))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("KITE_SESSION", "wayland")
    monkeypatch.setenv("KITE_ACCENT_PRUNE_AFTER", "0")
    # the mirror for Flatpak apps (never the real ~/.themes) and the system
    # themes it may copy from (the stand-in Fluent-Light above)
    monkeypatch.setenv("KITE_SANDBOX_THEMES", str(tmp_path / "home-themes"))
    monkeypatch.setenv("KITE_SYSTEM_THEMES", str(tmp_path))
    module = load_script("kite_accent_theme_mode", ACCENT)
    settings = {"gtk-theme": "Fluent-Light", "color-scheme": "default", "accent-color": "blue"}

    def gsettings(key, value=None):
        if value is None:
            return settings.get(key)
        settings[key] = value
        return ""
    monkeypatch.setattr(module, "gsettings", gsettings)
    module.settings = settings
    module.config = config
    return module


def set_mode(module, mode):
    (module.config / "kite" / "shell.ini").write_text("[kite-shell]\ntheme_mode = %s\n" % mode)


def theme_css(module, name=None, sheet="gtk.css", gtk="gtk-3.0"):
    path = os.path.join(module.THEMES, name or module.settings["gtk-theme"], gtk, sheet)
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_recolour_dark_sheet(accent):
    light = (0xCA, 0x50, 0x10)
    dark = accent.thememode.dark_accent(light)
    text = accent.recolour_dark_css(FAKE_DARK, light)
    assert "#3281EA" not in text and "#3281ea" not in text and "#498fec" not in text
    assert "button.suggested-action { background-color: %s; color: #000000;" % accent.hexc(dark) in text
    assert "switch:checked slider { background-color: #000000; color: #000000; }" in text
    assert "label.title { color: white; }" in text                     # white text on grey stays
    assert "*:link { color: %s; }" % accent.hexc(dark) in text
    assert "@define-color theme_selected_fg_color #000000;" in text
    assert "selected-line.png" not in text and "image(%s)" % accent.hexc(dark) in text
    assert "window { background-color: #333333;" in text               # plain greys, no accent tint
    assert "@define-color kite_accent_dark %s;" % accent.hexc(dark) in text
    assert "@define-color kite_accent_light #ca5010;" in text


def test_light_sheet_names_both_accents_and_draws_the_slider(accent):
    text = accent.recolour_css(FAKE_LIGHT, (0xCA, 0x50, 0x10))
    assert "#1A73E8" not in text and "*:link { color: #ca5010; }" in text
    assert "scale-slider.png" not in text and "radial-gradient(circle closest-side, #ca5010" in text
    assert "@define-color kite_accent_light #ca5010;" in text and "@define-color kite_accent_dark" in text


def test_titlebar_rules_take_only_title_bars(accent):
    rules = accent.titlebar_rules(FAKE_DARK)
    assert "headerbar {" in rules and "button.flat:checked" not in rules
    assert "headerbar button:not(.suggested-action)" in rules
    assert "button:not(headerbar)" not in rules                       # only inside :not(): not a title bar
    assert "ripple" not in rules and "comma" not in rules


def test_apply_dark_mixed_light(accent, tmp_path):
    set_mode(accent, "dark")
    accent.apply((0x00, 0x78, 0xD4), "/pic.jpg")
    assert accent.settings["gtk-theme"] in accent.DARK_SLOTS
    assert accent.settings["color-scheme"] == "prefer-dark"
    assert "background-color: #53abee" in theme_css(accent)
    assert "GtkTheme=%s" % accent.settings["gtk-theme"] in open(
        os.path.join(accent.THEMES, accent.settings["gtk-theme"], "index.theme")).read()
    ini3 = (accent.config / "gtk-3.0" / "settings.ini").read_text()
    assert "gtk-application-prefer-dark-theme=1" in ini3 and "gtk-theme-name=KiteOS-Accent-Dark" in ini3
    assert "prefer-dark" not in (accent.config / "gtk-4.0" / "settings.ini").read_text()
    assert "qt-dark-palette=1" in (accent.config / "vlc" / "vlcrc").read_text()
    # unchanged: nothing is written again
    first = accent.settings["gtk-theme"]
    assert accent.apply((0x00, 0x78, 0xD4), "/pic.jpg").startswith("unchanged")
    assert accent.settings["gtk-theme"] == first

    set_mode(accent, "mixed")
    accent.apply((0x00, 0x78, 0xD4), "/pic.jpg")
    assert accent.settings["gtk-theme"] in accent.LIGHT_SLOTS
    assert accent.settings["color-scheme"] == "default"
    css = theme_css(accent)
    assert "mixed mode: the dark sheet's title bars" in css and "background-color: #0078d4" in css
    assert "dark sheet's title bars" not in theme_css(accent, sheet="gtk-dark.css")
    assert "qt-dark-palette=0" in (accent.config / "vlc" / "vlcrc").read_text()

    set_mode(accent, "light")
    accent.apply((0x00, 0x78, 0xD4), "/pic.jpg")
    assert accent.settings["gtk-theme"] in accent.LIGHT_SLOTS
    assert "dark sheet's title bars" not in theme_css(accent)
    # only the copy in use is kept whole
    whole = [s for s in accent.SLOTS
             if os.path.isfile(os.path.join(accent.THEMES, s, "gtk-3.0", "gtk.css"))]
    assert whole == [accent.settings["gtk-theme"]]


def test_a_theme_chosen_in_settings_keeps_only_the_scheme(accent):
    accent.settings["gtk-theme"] = "HighContrast"
    set_mode(accent, "dark")
    assert "left alone" in accent.apply((0x00, 0x78, 0xD4), None)
    assert accent.settings["gtk-theme"] == "HighContrast"
    assert accent.settings["color-scheme"] == "prefer-dark"


def test_vlcrc_is_edited_in_place(accent, tmp_path):
    rc = tmp_path / "vlcrc"
    assert accent.vlc_dark(False, str(rc)) is False and not rc.exists()     # no file made for light
    rc.write_text("[main]\nvolume=1\n[qt] # Qt interface\n#qt-dark-palette=0\nqt-x=1\n")
    assert accent.vlc_dark(True, str(rc))
    assert rc.read_text() == "[main]\nvolume=1\n[qt] # Qt interface\nqt-dark-palette=1\nqt-x=1\n"
    assert accent.vlc_dark(True, str(rc)) is False


def test_print_dark(accent, capsys):
    (accent.config / "kite" / "desktop.json").write_text(json.dumps({"accent": "#0078D4"}))
    assert accent.main(["--print-dark"]) == 0
    assert capsys.readouterr().out.split()[:2] == ["#0078d4", "#53abee"]
