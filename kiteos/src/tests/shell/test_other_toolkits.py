"""One look for every toolkit (2026-12-17): KiteOS's controls in the theme
copy for other people's GTK 3 and GTK 4 apps (gtk-plain.css,
gtk4-plain.css), KiteOS's own windows left out (kitetheme.mark_own), the
colours kite-accent writes for Qt apps and what the package kite-qt-style
(qt/kite-qt-style) needs to reach installed computers."""
import importlib.machinery
import importlib.util
import os
import re

from test_gtk4_apps import read, rule_for, rules
from test_theme_mode import accent, set_mode  # noqa: F401 (the fixture)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "..")
USR = os.path.join(REPO, "packages", "kite-shell", "usr")
SHELL = os.path.join(USR, "share", "kite", "shell")
QT = os.path.join(REPO, "qt", "kite-qt-style")


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


def selectors(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for m in re.finditer(r"([^{}]+)\{", css):
        head = m.group(1).split(";")[-1]
        yield from (s.strip() for s in head.split(","))


# ------------------------------------------------- GTK: the theme copy --
def test_every_plain_gtk3_rule_leaves_kite_windows_alone():
    text = read(os.path.join(SHELL, "gtk-plain.css"))
    assert text.count("{") == text.count("}")
    bad = [s for s in selectors(text) if s and ":not(.kite-own)" not in s.split(" ")[0]]
    assert not bad, bad


def test_plain_controls_have_the_kite_measures():
    for name, prefix in (("gtk-plain.css", "window:not(.kite-own) "), ("gtk4-plain.css", "")):
        text = read(os.path.join(SHELL, name))
        button = rule_for(text, prefix + "button")
        assert "border-radius: 4px" in button and "alpha(@theme_fg_color, 0.06)" in button
        assert "alpha(@theme_fg_color, 0.10)" in rule_for(text, prefix + "button:hover")
        assert "@theme_selected_bg_color" in rule_for(text, prefix + "button.suggested-action")
        assert "#c42b1c" in rule_for(text, prefix + "button.destructive-action")


def test_plain_css_by_mode(accent):                          # noqa: F811
    light, dark, mixed = (accent.plain_css("gtk-3.0", *a) for a in ((False, False), (True, False), (False, True)))
    assert "kite_plain_page #202020" in dark and "kite_plain_page mix(" in light
    # mixed mode: the title bar keeps the dark sheet's colour
    assert "> .titlebar" in light.split("toolbar")[0] and "> .titlebar" not in mixed.split("toolbar")[0]
    for text in (light, dark, mixed, accent.plain_css("gtk-4.0")):
        assert "@KITE_SOFT@" not in text and "/*TITLEBAR*/" not in text
        assert text.count("{") == text.count("}")


def test_dialogs_get_the_rules_too(accent):                  # noqa: F811
    out = accent.with_dialogs("window:not(.kite-own) button { a: b; }\nwindow:not(.kite-own) menu > menuitem { c: d; }")
    assert "dialog:not(.kite-own) button" in out and "messagedialog:not(.kite-own) button" in out
    assert "dialog:not(.kite-own) menu" not in out          # a menu is always in a window


def test_theme_copies_carry_the_controls(accent):            # noqa: F811
    accent.PRUNE_AFTER = 0
    accent.apply((0x18, 0x6E, 0x81), "x")
    slot = os.path.join(accent.THEMES, accent.theme_name())
    three, four = (read(os.path.join(slot, g, "gtk.css")) for g in ("gtk-3.0", "gtk-4.0"))
    assert "gtk-plain.css" in three and ":not(.kite-own)" in three
    assert "gtk4-plain.css" in four
    # an account set up before gets its copy made again: the look is in the state
    assert accent.LOOK in read(accent.STATE)


def test_mark_own_wraps_constructors_not_signals():
    """An emission hook ran for every widget, half-made ones too, and crashed
    GtkSourceView (2026-12-17)."""
    text = read(os.path.join(USR, "lib", "kite", "ui", "kitetheme.py"))
    body = text[text.index("def mark_own():"):text.index("class Follower:")]
    code = re.sub(r'""".*?"""', "", body, flags=re.S)
    assert "add_emission_hook" not in code and "__init__" in code
    assert "mark_own()" in text[text.index("class Follower:"):]
    for path in ("lib/kite/shell/kitelock/ui.py", "lib/kite/desktop/kite-auth-overlay",
                 "../../kite-phone/usr/lib/kite/phone/kitephone/client/window.py"):
        assert "mark_own()" in read(os.path.join(USR, path)), path


def test_popup_edges_are_opaque():
    """A see-through line at a pop-up's outer edge picks up junk while it fades in."""
    assert "alpha(" not in rule_for(read(os.path.join(SHELL, "gtk4-apps.css")), "tooltip").split("border:")[1].split(";")[0]
    plain = read(os.path.join(SHELL, "gtk-plain.css"))
    assert "@kite_plain_edge" in rule_for(plain, "window:not(.kite-own) menu")


# ------------------------------------------------------------------ Qt --
def test_qt_colours(accent):                                 # noqa: F811
    def values(text):
        return dict(re.findall(r"(?m)^(\w+) = (.*)$", text))
    light = values(accent.qt_colours((0x18, 0x6E, 0x81), False, "Inter 10", "JetBrains Mono 10", "KiteOS"))
    assert light["scheme"] == "light" and light["accent"] == "#186e81" and light["on_accent"] == "#ffffff"
    assert light["surface"] == "#ffffff" and light["font"] == "Inter 10" and light["icons"] == "KiteOS"
    dark = values(accent.qt_colours((0x18, 0x6E, 0x81), True))
    assert dark["scheme"] == "dark" and dark["page"] == "#202020" and dark["on_accent"] == "#000000"
    assert "font" not in dark                               # nothing known: the style keeps Qt's
    # every key the style reads is one that is written
    read_keys = set(re.findall(r'colour\("(\w+)"', read(os.path.join(QT, "src", "kitelook.cpp"))))
    assert read_keys and read_keys <= set(light)


def test_qt_colours_written_with_the_theme(accent):          # noqa: F811
    set_mode(accent, "dark")
    accent.PRUNE_AFTER = 0
    accent.apply((0x18, 0x6E, 0x81), "x")
    assert "scheme = dark" in read(accent.QT_COLOURS)
    before = os.stat(accent.QT_COLOURS).st_mtime_ns
    accent.write_qt_colours((0x18, 0x6E, 0x81), True)
    assert os.stat(accent.QT_COLOURS).st_mtime_ns == before  # unchanged: not written again


def test_session_uses_the_style_and_compositor_title_bars():
    session = read(os.path.join(USR, "lib", "kite", "shell", "kite-session"))
    assert re.search(r"(?m)^export QT_STYLE_OVERRIDE=kite$", session)
    assert not re.search(r"(?m)^export QT_WAYLAND_DISABLED_INTERFACES", session)
    assert "QT_STYLE_OVERRIDE" in read(os.path.join(USR, "lib", "kite", "shell", "kite-autostart"))
    control = read(os.path.join(REPO, "packages", "kite-shell", "DEBIAN", "control"))
    need = re.search(r"kite-wayfire-plugins \(>= ([\d.]+)\)", control).group(1)
    assert tuple(map(int, need.split("."))) >= (0, 5, 35)   # the first that answers Qt


def test_package_reaches_installed_computers():
    """kite-shell must not DEPEND on kite-qt-style: a kite-update from before
    it does not fetch it, and the whole update would stop there."""
    control = read(os.path.join(REPO, "packages", "kite-shell", "DEBIAN", "control"))
    depends = control[control.index("\nDepends:"):control.index("\nRecommends:")]
    assert "kite-qt-style" not in depends and "kite-qt-style" in control[control.index("\nRecommends:"):]
    update = load(os.path.join(REPO, "packages", "kite-system", "usr", "bin", "kite-update"), "kite_update_qt")
    release = {"assets": [{"name": "kite-qt-style_1.0.0_%s.deb" % update.ARCH}]}
    have = {"kite-shell": "2.1.58"}
    assert [x[0] for x in update.plan(release, have.get, lambda a, b: a > b)] == ["kite-qt-style"]
    for script in ("build.sh", os.path.join("scripts", "build-debs.sh")):
        assert "scripts/build-qt-style.sh" in read(os.path.join(REPO, script))


def test_icon_names(tmp_path):
    icons = load(os.path.join(QT, "icons.py"), "kite_qt_icons")
    for path in ("KiteOS/symbolic/actions/edit-copy-symbolic.svg", "KiteOS/symbolic-16/actions/edit-copy-symbolic.svg", "KiteOS/scalable/places/folder.svg",
                 "Adwaita/symbolic/actions/edit-copy-symbolic.svg", "Adwaita/symbolic/places/folder-symbolic.svg",
                 "Adwaita/symbolic/actions/window-close-symbolic.svg"):
        os.makedirs(os.path.join(str(tmp_path), "in", os.path.dirname(path)), exist_ok=True)
        open(os.path.join(str(tmp_path), "in", path), "w").close()
    out = os.path.join(str(tmp_path), "icons", "KiteOS-Qt")
    assert icons.main([out, os.path.join(str(tmp_path), "in")]) == 0
    link = {f[:-4]: os.readlink(os.path.join(out, "actions", f)) for f in os.listdir(os.path.join(out, "actions"))}
    assert link["edit-copy"] == "../k/symbolic/actions/edit-copy-symbolic.svg"      # KiteOS's before Adwaita's
    assert "folder" not in link                                                     # there in colour
    assert link["application-exit"] == "../a/symbolic/actions/window-close-symbolic.svg"    # KDE's name
    # at 16 px and 100 %: KiteOS's form with its lines on whole pixels, where there is one
    sharp = {f[:-4]: os.readlink(os.path.join(out, "actions16", f)) for f in os.listdir(os.path.join(out, "actions16"))}
    assert sharp["edit-copy"] == "../s/actions/edit-copy-symbolic.svg" and "application-exit" not in sharp
    assert "Directories=actions16,actions\n" in read(os.path.join(out, "index.theme"))
    assert all(len(v) < 60 for v in link.values())          # (a longer link takes a block on the disk)


def test_style_has_no_private_qt_and_watches_instead_of_polling():
    text = "".join(read(os.path.join(QT, "src", f)) for f in ("kitestyle.cpp", "kitelook.cpp", "kiteicon.cpp"))
    assert "_p.h" not in text and "QFileSystemWatcher" in read(os.path.join(QT, "src", "kitestyle.h"))
    assert "startTimer" not in text and ".start(" not in text.replace("clock.start(", "")


def test_qt_text_size_fonts_and_high_contrast(accent, monkeypatch):       # noqa: F811
    assert accent.scaled_font("Inter 10", 1.25) == "Inter 12.5"
    assert accent.scaled_font("JetBrains Mono 10", 1.0) == "JetBrains Mono 10"
    assert accent.scaled_font("Inter", 2) == "Inter" and accent.scaled_font(None, 2) is None
    high = accent.qt_colours((0x18, 0x6E, 0x81), True, contrast=True)
    assert "contrast = on" in high and "scheme = light" in high and "text = #000000" in high
    assert "contrast" not in accent.qt_colours((0x18, 0x6E, 0x81))
    # --qt writes them again with the accent in use, without reading a wallpaper
    os.makedirs(os.path.dirname(accent.STATE), exist_ok=True)
    with open(accent.STATE, "w") as f:
        f.write("#ca5010 light look2 x\n")
    monkeypatch.setattr(accent, "accent_for", lambda *_a: 1 / 0)
    assert accent.main(["--qt"]) == 0
    assert "accent = #ca5010" in read(accent.QT_COLOURS)


def test_title_bar_is_the_window_colour(accent):             # noqa: F811
    config = load(os.path.join(USR, "bin", "kite-shell-config"), "kite_shell_config_qt")
    rgb = (0x18, 0x6E, 0x81)
    page = re.search(r"(?m)^page = #(\w+)$", accent.qt_colours(rgb)).group(1).upper()
    layer = config.look_layer("#186e81", "1", "light")["kite-decor"]
    assert layer["active_color"] == layer["inactive_color"] == "\\#%sFF" % page
    # dark and mixed: the dark page's, from the mode, and never the accent's
    assert "active_color" not in config.look_layer("#186e81", "1", "dark").get("kite-decor", {})
    dark = config.thememode().COMPOSITOR["dark"]["kite-decor"]
    assert dark["active_color"] == dark["inactive_color"] == "#202020FF"
    # the accent's layer comes after the mode's, or it would be lost
    text = read(os.path.join(USR, "bin", "kite-shell-config"))
    build = text[text.index("def build():"):]
    assert build.index("theme_layer(choices)") < build.index("look_file(choices)")


def test_update_adds_what_installed_qt_apps_lack(monkeypatch):
    update = load(os.path.join(REPO, "packages", "kite-system", "usr", "bin", "kite-update"), "kite_update_parts")
    ran = []
    monkeypatch.setattr(update, "retire", lambda: 0)
    monkeypatch.setattr(update, "KITE_STORAGE", "/bin/true")
    monkeypatch.setattr(update, "run", lambda cmd, **_k: ran.append(cmd) or type("R", (), {"returncode": 1})())
    monkeypatch.setattr(update, "installed_version", lambda p: None)
    assert update.finish() == 0 and not ran                 # no Qt app: nothing asked for
    monkeypatch.setattr(update, "installed_version", lambda p: "6.8" if p == "libqt6gui6" else None)
    assert update.finish() == 0 and ran == [["/bin/true", "qt-parts"]]      # a failure does not fail the update
    storage = read(os.path.join(REPO, "packages", "kite-storage", "usr", "sbin", "kite-storage"))
    assert "qt-parts) cmd_qt_parts ;;" in storage


def test_caption_buttons_reach_the_edge_in_every_gtk_app():
    """The red of a close button ran 6 px short of Brave's edge, and 2 px
    short of the top where a title bar holds buttons (owner, 2026-12-17)."""
    three, four = (read(os.path.join(SHELL, n)) for n in ("gtk-apps.css", "gtk4-apps.css"))
    # Chromium and Electron: no padding to pull over, buttons as tall as the tab strip
    assert "padding: 0" in rule_for(three, "headerbar.header-bar")
    assert "min-height: 40px" in rule_for(three, "headerbar.header-bar button.titlebutton")
    assert "margin: 0 0 0 -6px" in rule_for(three, "headerbar.header-bar button.titlebutton")
    assert "margin: 0;" in rule_for(three, "headerbar.header-bar button.titlebutton.close")
    assert "min-height: 40px" in rule_for(four, "headerbar.header-bar windowcontrols > button")
    # what an app puts in its bar fits in 36 px: height, padding and the 3 px of air
    for root in ("window", "dialog"):
        body = rule_for(three, root + ":not(.kite-own) headerbar button:not(.titlebutton)")
        assert "padding-top: 1px" in body and "padding-bottom: 1px" in body
    assert 26 + 2 * 1 + 2 * 3 <= 36


def test_chromium_frame_lands_on_whole_pixels():
    """Brave's maximise glyph lost its left side after a resize (owner,
    2026-12-20). Chromium measures its frame from the window shadow; at 125 %
    only a multiple of 4 is whole screen pixels, and kite-place rounds the
    surface, shadow included, to one. The widest layer sets the frame: twice
    its blur at the sides, minus and plus its drop above and below."""
    three = read(os.path.join(SHELL, "gtk-apps.css"))
    head = [h for h in rules(three) if "> decoration:not(:backdrop)" in h]
    assert len(head) == 1
    for left_alone in (".popup", ".maximized", ".fullscreen", ".tiled", ".solid-csd", ".kite-own"):
        assert ":not(%s)" % left_alone in head[0]
    body = rules(three)[head[0]]
    layers = [m for m in re.findall(r"0 (\d+)px (\d+)px rgba", body)]
    drop, blur = max(((int(d), int(b)) for d, b in layers), key=lambda x: x[1])
    for inset in (2 * blur, 2 * blur - drop, 2 * blur + drop):
        assert inset % 4 == 0 and inset <= 64           # 64: Chromium's largest frame
    assert "alpha(@theme_fg_color, 0.12)" in body       # the theme's ring, light and dark
    assert "0 15px 30px transparent" in body             # GTK windows keep their size
    # the glyphs are the theme's 1 px ones again (2.6.2 made them bolder)
    assert "-gtk-icon-shadow: 1px" not in three
