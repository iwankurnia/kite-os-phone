"""KiteOS styling for GTK 4 apps (owner, 2026-12-02: pavucontrol still had the
stock title bar): gtk4-apps.css (title bars, 46 px caption buttons edge to
edge, corners, tabs, check boxes), the imports kite-shell-init puts in the
account's gtk-4.0/gtk.css, and kite-colours.css, which kite-accent writes for
libadwaita (accent in light and dark, mixed mode's dark title bars)."""
import importlib.machinery
import importlib.util
import os
import re

from test_theme_mode import accent, set_mode  # noqa: F401 (the fixture)

HERE = os.path.dirname(os.path.abspath(__file__))
USR = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr")
CSS4 = os.path.join(USR, "share", "kite", "shell", "gtk4-apps.css")
CSS3 = os.path.join(USR, "share", "kite", "shell", "gtk-apps.css")
INIT = os.path.join(USR, "lib", "kite", "shell", "kite-shell-init")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def rules(text):
    """{selector list: declarations} of a style sheet, comments left out."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return {m.group(1).strip(): m.group(2) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text)}


def rule_for(text, selector):
    """The declarations of every rule whose selector list has SELECTOR."""
    out = ""
    for head, body in rules(text).items():
        if selector in [s.strip() for s in head.split(",")]:
            out += body
    return out


# --------------------------------------------------------- gtk4-apps.css --
def test_gtk4_sheet_is_installed_beside_the_gtk3_one():
    assert os.path.isfile(CSS4) and os.path.isfile(CSS3)
    text = read(CSS4)
    assert "@media" not in text and "@import" not in text      # GTK 4.18 has no @media
    assert text.count("{") == text.count("}")


def test_caption_buttons_46px_full_height_edge_to_edge():
    text = read(CSS4)
    button = rule_for(text, "headerbar windowcontrols > button")
    assert "min-width: 46px" in button and "min-height: 36px" in button
    assert "padding: 0" in button and "margin: 0" in button and "border-radius: 0" in button
    assert "min-height: 30px" in rule_for(text, "headerbar.default-decoration windowcontrols > button")
    # no space between them, nothing to the right of the last one
    assert "border-spacing: 0" in rule_for(text, "headerbar windowcontrols")
    assert "padding-right: 0" in rule_for(text, "headerbar")
    assert "padding-right: 0" in rule_for(text, "headerbar > windowhandle > box")
    assert "padding: 0" in rule_for(text, "headerbar.default-decoration > windowhandle > box")
    assert "padding-top: 0" in rule_for(text, "toolbarview > .top-bar .collapse-spacing")
    assert "border-top-right-radius: 8px" in rule_for(text, "headerbar windowcontrols.end > button:last-child")


def test_caption_button_colours_match_gtk3_and_kite_decor():
    text, gtk3 = read(CSS4), read(CSS3)
    assert "#c42b1c" in rule_for(text, "headerbar windowcontrols > button.close:hover")
    assert "#ffffff" in rule_for(text, "headerbar windowcontrols > button.close:hover")
    assert "#c42b1c" in gtk3                                    # the same red as GTK 3 apps
    assert "0.06" in rule_for(text, "headerbar windowcontrols > button:hover")
    assert "0.10" in rule_for(text, "headerbar windowcontrols > button:active")
    # the themes' round patch on the glyph is gone
    image = rule_for(text, "headerbar windowcontrols > button:hover > image")
    assert "background-color: transparent" in image and "border-radius: 0" in image


def test_title_bar_heights_match_gtk3():
    text, gtk3 = read(CSS4), read(CSS3)
    assert "min-height: 36px" in rule_for(text, "headerbar")
    assert "min-height: 36px" in rule_for(gtk3, "headerbar")
    assert "min-height: 30px" in rule_for(text, "headerbar.default-decoration")
    assert "min-height: 30px" in rule_for(gtk3, "headerbar.default-decoration")
    assert "font-size: 10pt" in rule_for(text, "headerbar.default-decoration .title")


def test_tabs_and_check_boxes():
    text = read(CSS4)
    assert "@theme_base_color" in rule_for(text, "tabbar tab:selected")
    assert "kite-check.svg" in rule_for(text, "check:checked")
    assert "kite-dot.svg" in rule_for(text, "radio:checked")
    # the pictures are found from the style sheet's folder, as gtk-apps.css's
    assert os.path.isfile(os.path.join(USR, "share", "kite", "ui", "assets", "kite-check.svg"))


def test_switch_is_the_gtk3_pill_and_round_thumb_however_tall():
    """Owner, 2026-12-03 ("why switches looks weird?"): libadwaita stretches a
    switch to its row, and a 999 px radius on the stretched thumb's box drew a
    tall oval. The track (44 x 22) and the thumb (12 px) are fixed-size
    gradients centred in their boxes, as the Fluent theme's GTK 3 switch."""
    text = read(CSS4)
    track = rule_for(text, "switch")
    assert "background-color: transparent" in track and "box-shadow: none" in track
    assert "padding: 0" in track                                      # libadwaita's 3 px gone
    assert "background-repeat: no-repeat" in track
    assert "background-size: 11px 22px, 11px 22px, calc(100% - 22px) 22px" in track
    assert "background-position: left center, right center, center" in track
    # two half circles (radius 11) and a band: off a hair line in the text colour
    assert track.count("radial-gradient(circle 11px") == 2
    assert "alpha(@theme_fg_color, 0.5)" in track
    assert "alpha(@theme_fg_color, 0.7)" in rule_for(text, "switch:hover")
    on = rule_for(text, "switch:checked")
    assert on.count("@theme_selected_bg_color") == 4                 # the accent, filled
    assert "alpha(@theme_selected_bg_color, 0.9)" in rule_for(text, "switch:checked:hover")
    thumb = rule_for(text, "switch > slider")
    for decl in ("min-width: 12px", "min-height: 12px", "margin: 5px", "background-color: transparent",
                 "box-shadow: none", "background-size: 12px 12px", "background-position: center",
                 "radial-gradient(circle 6px at center, alpha(@theme_fg_color, 0.7)"):
        assert decl in thumb, decl
    assert "@theme_selected_fg_color" in rule_for(text, "switch:checked > slider")
    # no rule draws the thumb's (stretchable) box itself any more
    for head, body in rules(text).items():
        if "slider" in head and "switch" in head:
            assert set(re.findall(r"background-color:\s*([^;]+);", body)) <= {"transparent"}, head
    # the old pill radius on the thumb's box alone is gone; libadwaita's marks hidden
    assert "switch, switch slider" not in text
    assert "color: transparent" in rule_for(text, "switch > image")
    assert "-8px" not in rule_for(text, "switch > image")


# -------------------------------------------------------- kite-shell-init --
def load_init(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("KITE_GTK3_APPS_CSS", CSS3)
    monkeypatch.setenv("KITE_GTK4_APPS_CSS", CSS4)
    loader = importlib.machinery.SourceFileLoader("kite_shell_init_gtk4_%d" % id(tmp_path), INIT)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_shell_init_imports_gtk4_sheet_first(tmp_path, monkeypatch):
    init = load_init(tmp_path, monkeypatch)
    gtk4 = tmp_path / "config" / "gtk-4.0"
    gtk4.mkdir(parents=True)
    (gtk4 / "gtk.css").write_text("window { color: red; }\n")
    init.apps_css()
    lines = (gtk4 / "gtk.css").read_text().splitlines()
    assert lines[0] == '@import url("%s");' % CSS4                 # GTK 4: imports before any rule
    assert lines[1] == '@import url("kite-colours.css");'
    assert lines[2] == "window { color: red; }"                     # the user's own rules kept
    assert (gtk4 / "kite-colours.css").is_file()                    # the import never dangles
    gtk3 = (tmp_path / "config" / "gtk-3.0" / "gtk.css").read_text()
    assert gtk3.strip().endswith('@import url("%s");' % CSS3)
    before = (gtk4 / "gtk.css").read_text()
    init.apps_css()                                                 # every login: no second copy
    assert (gtk4 / "gtk.css").read_text() == before


def test_shell_init_keeps_colours_kite_accent_wrote(tmp_path, monkeypatch):
    init = load_init(tmp_path, monkeypatch)
    gtk4 = tmp_path / "config" / "gtk-4.0"
    gtk4.mkdir(parents=True)
    (gtk4 / "kite-colours.css").write_text("@define-color accent_bg_color #123456;\n")
    init.apps_css()
    assert "#123456" in (gtk4 / "kite-colours.css").read_text()


# ------------------------------------------------- kite-accent, libadwaita --
def colours(module):
    with open(module.GTK4_COLOURS, encoding="utf-8") as f:
        return f.read()


def test_libadwaita_accent_light_dark_mixed(accent):          # noqa: F811
    blue = (0x00, 0x78, 0xD4)
    dark = accent.hexc(accent.thememode.dark_accent(blue))
    set_mode(accent, "light")
    accent.apply(blue, "/pic.jpg")
    text = colours(accent)
    assert "@define-color accent_bg_color #0078d4;" in text
    assert "@define-color accent_fg_color #ffffff;" in text
    assert "headerbar_bg_color" not in text
    set_mode(accent, "dark")
    accent.apply(blue, "/pic.jpg")
    text = colours(accent)
    assert "@define-color accent_bg_color %s;" % dark in text      # the dark-base accent
    assert "@define-color accent_fg_color #000000;" in text        # black text on it
    set_mode(accent, "mixed")
    accent.apply(blue, "/pic.jpg")
    text = colours(accent)
    assert "@define-color accent_bg_color #0078d4;" in text        # light contents
    assert "@define-color headerbar_bg_color #202020;" in text     # the compositor's dark bar
    assert "@define-color headerbar_fg_color #ffffff;" in text
    assert "toolbarview > .top-bar" in text
    assert "--accent-bg-color: %s;" % dark in text                 # dark-base accent in the bars
    assert "@media" not in text and text.count("{") == text.count("}")


def test_libadwaita_colours_follow_a_theme_chosen_elsewhere(accent):   # noqa: F811
    accent.settings["gtk-theme"] = "Adwaita"
    set_mode(accent, "dark")
    assert "left alone" in accent.apply((0xCA, 0x50, 0x10), None)
    assert "accent_bg_color %s;" % accent.hexc(accent.thememode.dark_accent((0xCA, 0x50, 0x10))) \
        in colours(accent)


def test_libadwaita_colours_written_only_on_change(accent):   # noqa: F811
    set_mode(accent, "light")
    accent.apply((0x00, 0x78, 0xD4), "/pic.jpg")
    stamp = os.stat(accent.GTK4_COLOURS).st_mtime_ns
    os.utime(accent.GTK4_COLOURS, ns=(1, 1))
    accent.apply((0x00, 0x78, 0xD4), "/pic.jpg")                   # "unchanged"
    assert os.stat(accent.GTK4_COLOURS).st_mtime_ns == 1 != stamp
