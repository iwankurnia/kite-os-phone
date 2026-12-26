"""Light, dark and mixed mode for KiteOS's own surfaces (phase 2, owner
2026-12-02): the keys, which style sheets each process puts on, the dark
accent, the palette's contrast, and that the light style sheets name every
colour dark mode has to change (ui/kitetheme.py, ui/kite-palette.css,
kite-dark.css, kite-chrome-dark.css, shell/shell-dark.css)."""
import os
import re
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr")
LIB = os.path.join(ROOT, "lib", "kite")
UI_CSS = os.path.join(ROOT, "share", "kite", "ui")
SHELL_CSS = os.path.join(ROOT, "share", "kite", "shell")
APPS_CSS = os.path.join(ROOT, "share", "kite", "apps")
sys.path.insert(0, os.path.join(LIB, "ui"))

import kitetheme as kt  # noqa: E402

DEFINE = re.compile(r"@define-color\s+([A-Za-z0-9_]+)\s+([^;]+);")
REF = re.compile(r"@(?!define-color)([A-Za-z_][A-Za-z0-9_]*)")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def strip_comments(text):
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def defines(text):
    return dict(DEFINE.findall(strip_comments(text)))


def palette():
    return defines(read(UI_CSS, "kite-palette.css"))


def rgb(value, pal=None):
    """A palette value as (r, g, b), following @names in PAL."""
    value = value.strip()
    if value.startswith("@") and pal is not None:
        return rgb(pal[value[1:]], pal)
    out = kt.parse_colour(value)
    assert out is not None, value
    return out


# ------------------------------------------------------------- the keys --
@pytest.mark.parametrize("values, expected", [
    ({}, ("light", "light")),
    ({"theme_mode": "dark"}, ("dark", "dark")),
    ({"theme_mode": "mixed"}, ("mixed", "dark")),
    ({"theme_mode": "Dark "}, ("dark", "dark")),
    ({"theme_mode": "light", "theme_shell": "dark"}, ("light", "dark")),
    ({"theme_mode": "mixed", "theme_shell": "light"}, ("mixed", "light")),
    ({"theme_mode": "sepia"}, ("light", "light")),
    ({"theme_mode": "dark", "theme_shell": "grey"}, ("dark", "dark")),
])
def test_modes(values, expected):
    assert kt.modes(values) == expected


def test_parse_ini_reads_only_the_shell_section():
    text = "[input]\ntheme_mode = dark\n\n[kite-shell]\n# a note\ntheme_mode = mixed\ntheme_shell=dark\n"
    assert kt.parse_ini(text) == {"theme_mode": "mixed", "theme_shell": "dark"}


def test_layers_per_process():
    # the shell follows theme_shell; an app follows theme_mode
    assert kt.layers("shell", "light", "light") == (False, [])
    assert kt.layers("shell", "mixed", "dark") == (True, [kt.DARK, kt.SHELL_DARK])
    assert kt.layers("shell", "dark", "dark") == (True, [kt.DARK, kt.SHELL_DARK])
    assert kt.layers("app", "light", "dark") == (False, [])
    assert kt.layers("app", "dark", "dark") == (True, [kt.DARK])
    # mixed: the title bar only, the content in the light theme variant
    assert kt.layers("app", "mixed", "dark") == (False, [kt.CHROME])


def test_files_exist_and_priorities_order():
    for name in (kt.PALETTE, kt.DARK, kt.CHROME):
        assert os.path.isfile(os.path.join(UI_CSS, name)), name
    assert os.path.isfile(os.path.join(SHELL_CSS, kt.SHELL_DARK))
    # above gtk-apps.css (GTK's user priority); the shell's names over
    # kite-dark.css's; the accent over all
    assert 1 <= kt.PRIORITY[kt.DARK] < kt.PRIORITY[kt.SHELL_DARK] < kt.PRIORITY["accent"]


# ------------------------------------------------------------ the accent --
WALLPAPER_ACCENTS = ["#0078d4", "#2d7d9a", "#038387", "#107c10", "#986f0b", "#ca5010", "#d13438",
                     "#c30052", "#b146c2", "#744da9", "#515c6b", "#1a73e8", "#000080", "#3d0000",
                     "#111111", "#ffffff", "#9fd3ff"]


@pytest.mark.parametrize("light", WALLPAPER_ACCENTS)
def test_dark_accent_reads_on_every_dark_surface(light):
    accent = kt.parse_colour(kt.dark_accent(light))
    pal = palette()
    for surface in ("kite_dark_page", "kite_dark_card", "kite_dark_raised", "kite_dark_raised2"):
        assert kt.contrast(accent, rgb(pal[surface])) >= 4.5, (light, surface)
    on = kt.parse_colour(kt.on_colour(accent))
    assert kt.contrast(accent, on) >= 4.5, light       # words and ticks on an accent fill


def test_dark_accent_keeps_the_hue_and_lightens_only_as_needed():
    a = kt.parse_colour(kt.dark_accent("#0078d4"))
    assert a[2] > a[1] > a[0]                           # still blue
    assert kt.dark_accent("#9fd3ff") == "#9fd3ff"       # light enough already


def test_theme_accents_prefers_kite_accents_named_pair(tmp_path):
    # kite-accent's copies (light and dark alike) name both accents: the
    # light one stays the wallpaper's (desktop icons), the dark one is the
    # engine's, used as it is
    folder = tmp_path / "themes" / "KiteOS-Accent-Dark-A" / "gtk-3.0"
    folder.mkdir(parents=True)
    (folder / "gtk.css").write_text("@define-color theme_selected_bg_color #76b9ed;\n"
                                    "@define-color kite_accent_light #0b5cad;\n"
                                    "@define-color kite_accent_dark #76b9ed;\n")
    light, dark = kt.theme_accents("KiteOS-Accent-Dark-A", [str(tmp_path / "themes")])
    assert (light, dark) == ("#0b5cad", "#76b9ed")
    assert kt.dark_accent(light, dark) == "#76b9ed"


def test_dark_accent_prefers_the_engines_own_but_not_fluents_stock_blue():
    assert kt.dark_accent("#0078d4", "#76b9ed") == "#76b9ed"
    assert kt.dark_accent("#0078d4", kt.FLUENT_DARK_ACCENT) == kt.dark_accent("#0078d4")


def test_on_colour_is_black_on_a_light_accent():
    assert kt.on_colour("#60cdff") == "#000000"
    assert kt.on_colour("#0b3d91") == "#ffffff"


def test_accent_css_defines_both_names():
    css = kt.accent_css("#60cdff")
    assert defines(css) == {"kite_dark_accent": "#60cdff", "kite_dark_on_accent": "#000000"}


def test_theme_accents_from_the_theme_files(tmp_path):
    folder = tmp_path / "themes" / "KiteOS-Accent-A" / "gtk-3.0"
    folder.mkdir(parents=True)
    (folder / "gtk.css").write_text("@define-color theme_selected_bg_color #1A73E8;\n"
                                    "@define-color theme_selected_bg_color #0b5cad;\n")
    (folder / "gtk-dark.css").write_text("@define-color theme_selected_bg_color #3281EA;\n")
    light, dark = kt.theme_accents("KiteOS-Accent-A", [str(tmp_path / "themes")])
    assert light == "#0b5cad"                    # the last definition wins, as in GTK
    assert dark == "#3281ea"
    assert kt.theme_accents("Missing", [str(tmp_path / "themes")]) == (None, None)


# ------------------------------------------------------------ contrast --
TEXT_ON = {
    "kite_dark_text": ("kite_dark_page", "kite_dark_card", "kite_dark_raised", "kite_dark_raised2",
                       "kite_dark_tabbar"),
    "kite_dark_text_secondary": ("kite_dark_page", "kite_dark_card", "kite_dark_raised", "kite_dark_raised2"),
    "kite_dark_placeholder": ("kite_dark_card", "kite_dark_raised", "kite_dark_raised2"),
    "kite_dark_danger_text": ("kite_dark_page", "kite_dark_card", "kite_dark_raised2"),
    "kite_dark_warning_text": ("kite_dark_page", "kite_dark_card", "kite_dark_raised2"),
    "kite_dark_success_text": ("kite_dark_page", "kite_dark_card", "kite_dark_raised2"),
}


@pytest.mark.parametrize("text", sorted(TEXT_ON))
def test_palette_text_reads(text):
    pal = palette()
    for surface in TEXT_ON[text]:
        assert kt.contrast(rgb(pal[text], pal), rgb(pal[surface], pal)) >= 4.5, (text, surface)


def test_see_through_text_and_fills_on_dark():
    pal = palette()
    white = (255, 255, 255)
    raised = rgb(pal["kite_dark_raised"])
    # the shell's muted words: secondary; its quiet ones alpha(white, 0.68)
    assert kt.contrast(kt.over(white, 0.68, raised), raised) >= 4.5
    # Task view, the OSD and notifications' muted words over their cards
    card = kt.mix(raised, rgb(pal["kite_dark_raised2"]), 0.5)
    for a in (0.55, 0.62, 0.7, 0.82):
        assert kt.contrast(kt.over(white, a, card), card) >= 4.5, a
    # the close button keeps white on red
    assert kt.contrast(white, rgb(pal["kite_dark_danger"])) >= 4.5


def test_app_centre_words_read_on_dark():
    pal = palette()
    card = rgb(pal["kite_dark_card"])
    assert kt.contrast(kt.parse_colour("#b9a3ff"), card) >= 4.5          # kite_violet in dark mode
    assert kt.contrast(rgb(pal["kite_dark_danger_text"]), card) >= 4.5   # kite_red in dark mode


def test_mixed_title_bar_words_read():
    pal = palette()
    for bg in ("kite_dark_page", "kite_dark_tabbar"):
        surface = rgb(pal[bg])
        assert kt.contrast(kt.over((255, 255, 255), 0.86, surface), surface) >= 4.5   # unchosen tabs
        assert kt.contrast(rgb(pal["kite_dark_text_secondary"]), surface) >= 4.5     # subtitles


# ------------------------------------------- names, one source of truth --
THEME_NAMES = {"theme_bg_color", "theme_base_color", "theme_fg_color", "theme_text_color",
               "theme_selected_bg_color", "theme_selected_fg_color", "theme_unfocused_bg_color",
               "theme_unfocused_base_color", "theme_unfocused_fg_color", "theme_unfocused_text_color",
               "theme_unfocused_selected_bg_color", "theme_unfocused_selected_fg_color",
               "insensitive_bg_color", "insensitive_base_color", "insensitive_fg_color",
               "unfocused_insensitive_color", "borders", "unfocused_borders", "content_view_bg",
               "text_view_bg", "placeholder_text_color", "error_color", "warning_color", "success_color"}


def light_names():
    names = set(THEME_NAMES)
    for folder, files in ((UI_CSS, ("kite-ui.css",)),
                          (SHELL_CSS, ("shell.css", "start.css", "notify.css", "taskview.css",
                                       "desktop.css", "sysdialog.css", "polkitagent.css", "settings.css")),
                          (APPS_CSS, ("files.css", "apps.css", "tasks.css"))):
        for name in files:
            names |= set(defines(read(folder, name)))
    # App Centre (kite-storage) keeps its style sheet in the program
    names |= set(defines(read(ROOT, "..", "..", "kite-storage", "usr", "bin", "kite-app-centre")))
    return names


@pytest.mark.parametrize("folder, name", [(UI_CSS, "kite-dark.css"), (UI_CSS, "kite-chrome-dark.css"),
                                          (SHELL_CSS, "shell-dark.css")])
def test_dark_files_point_real_names_at_the_palette(folder, name):
    text = strip_comments(read(folder, name))
    pal = palette()
    known = light_names()
    for defined, value in defines(text).items():
        # every name a dark file sets is one a light style sheet uses
        assert defined in known, "%s sets @%s, which no light style sheet names" % (name, defined)
    for ref in REF.findall(re.sub(r"url\([^)]*\)", "", text)):
        assert ref in pal or ref in known, "%s uses @%s, defined nowhere" % (name, ref)


def test_palette_holds_only_the_dark_names():
    assert all(n.startswith("kite_dark_") for n in palette())


@pytest.mark.parametrize("folder, name", [(SHELL_CSS, "shell.css"), (SHELL_CSS, "start.css"),
                                          (SHELL_CSS, "notify.css"), (SHELL_CSS, "desktop.css"),
                                          (SHELL_CSS, "taskview.css")])
def test_shell_shadows_and_pills_are_named(folder, name):
    """Dark mode changes them by name: no literal shadow black or white
    pill left in a rule (only in an @define-color line)."""
    rules = "\n".join(line for line in strip_comments(read(folder, name)).splitlines()
                      if not line.strip().startswith("@define-color"))
    assert "alpha(black, 0.14)" not in rules, name
    assert "alpha(white, 0.40)" not in rules, name
    if name == "taskview.css":
        assert "#ffffff;\n    color: #1b1b1b" not in rules
        assert not re.search(r"background-color:\s*#ffffff", rules)


def test_kite_ui_names_what_dark_mode_changes():
    rules = "\n".join(line for line in strip_comments(read(UI_CSS, "kite-ui.css")).splitlines()
                      if not line.strip().startswith("@define-color"))
    assert "alpha(white, 0.40)" not in rules and "alpha(white, 0.30)" not in rules
    assert "#9d5d00" not in rules
    assert not re.search(r"(?<![-\w])color: @kite_danger;", rules)    # red words: @kite_danger_text


def test_dark_ticks_are_black():
    for name in ("kite-check-dark.svg", "kite-dash-dark.svg", "kite-dot-dark.svg"):
        svg = read(UI_CSS, "assets", name)
        assert "#000000" in svg and "#ffffff" not in svg, name


def test_every_kiteos_process_follows_the_mode():
    kiteui = read(LIB, "ui", "kiteui.py")
    assert "kitetheme.follow(\"app\"" in kiteui
    app = read(LIB, "shell", "kiteshell", "app.py")
    assert "kitetheme.follow(\"shell\", watch=shellconf.watch" in app


def test_css_parses_in_gtk():
    """Each style sheet loads in GTK (skipped where GTK is not there)."""
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
    except (ImportError, ValueError):
        pytest.skip("no GTK 3")
    for folder, name in ((UI_CSS, "kite-palette.css"), (UI_CSS, "kite-dark.css"),
                         (UI_CSS, "kite-chrome-dark.css"), (SHELL_CSS, "shell-dark.css"),
                         (UI_CSS, "kite-ui.css"), (SHELL_CSS, "shell.css"), (SHELL_CSS, "taskview.css"),
                         (SHELL_CSS, "notify.css"), (SHELL_CSS, "start.css")):
        provider = Gtk.CssProvider()
        provider.load_from_path(os.path.join(folder, name))         # raises on a syntax error


def test_high_contrast_is_light_for_apps_whatever_the_mode():
    """Dark mode's colour names on GTK's black-on-white HighContrast theme
    gave black words on a dark page."""
    class Settings:
        name = "HighContrast"

        def get_property(self, _key):
            return self.name

    f = kt.Follower.__new__(kt.Follower)
    f.scope, f._settings = "app", Settings()
    assert f.high_contrast()
    f.scope = "shell"
    assert not f.high_contrast()
    f.scope, f._settings.name = "app", "KiteOS-Accent-A"
    assert not f.high_contrast()
