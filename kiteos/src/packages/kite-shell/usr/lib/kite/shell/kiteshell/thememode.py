"""Light, dark and mixed mode: the one place that knows what each means.

    kite-shell-action theme-mode light|dark|mixed|toggle|cycle   (the shell's action)
    python3 -m kiteshell.thememode light|dark|mixed|toggle|cycle|status
                                                  (the same without the shell)
    kite-shell-config mode [light|dark|mixed]     what both call: set and apply
    kite-shell-config get kite-shell theme_mode    light, dark or mixed

The modes (owner, 2026-12-02):
  light   everything light, as KiteOS has always been
  dark    everything dark: the shell, the title bars and every app that
          follows the desktop (GTK 3 and 4, libadwaita, Qt through the GTK
          platform theme, Chromium/Brave and Electron through the GTK theme
          or the settings portal)
  mixed   the shell (taskbar, Start, quick settings, notifications), the
          title bars and the compositor's cards dark; the apps' own windows
          light, as Windows' "Choose your default Windows mode: dark, app
          mode: light"

What is kept in ~/.config/kite/shell.ini, section [kite-shell]:
  theme_mode       light | dark | mixed (none: light)
  theme_shell      light | dark: how the shell and the compositor's own
                   surfaces are drawn (dark in dark and mixed); written with
                   theme_mode, read live by the shell (kiteshell.shellconf)
  theme_last_dark  dark | mixed: the dark choice a "toggle" goes back to

The accent on a dark base (dark_accent): the light accent's hue, made
luminous enough to stand out on the darkest card (#2C2C2C) at 4.5:1 and to
carry black text at 4.5:1 or more, as Windows' dark-mode accent (its "light
2" shade) does. Text on the dark accent is black.

This file has no GTK at module level, so kite-accent and kite-shell-config
import its colour code and the tests run it without a screen. Switching
costs nothing while idle: it runs for the moment of a click.
"""
import colorsys
import os
import sys

MODES = ("light", "dark", "mixed")
KEY, SHELL_KEY, LAST_DARK_KEY = "theme_mode", "theme_shell", "theme_last_dark"
SECTION = "kite-shell"
COMMANDS = MODES + ("toggle", "cycle")
NAMES = {"light": "Light", "dark": "Dark", "mixed": "Mixed"}
TILE_TEXT = {"light": "Light mode", "dark": "Dark mode", "mixed": "Mixed mode"}
EXPLAIN = {"light": "Light windows, taskbar and menus",          # quick settings' chooser (short)
           "dark": "Dark everywhere, apps included",
           "mixed": "Dark taskbar, light apps"}
DESCRIBE = {"light": "Windows, apps, the taskbar and menus are light",     # Settings > Appearance
            "dark": "Windows, apps, the taskbar and menus are dark; the accent colour is lighter to suit",
            "mixed": "The taskbar, Start, quick settings and title bars are dark; the apps stay light"}
ICONS = {"light": "kite-theme-light-symbolic", "dark": "kite-theme-dark-symbolic",
         "mixed": "kite-theme-mixed-symbolic"}
SHELL_CONFIG = os.environ.get("KITE_SHELL_CONFIG_BIN", "kite-shell-config")


# ------------------------------------------------------------ the modes --

def normalise(mode):
    """MODE as one of MODES (anything else: light)."""
    mode = str(mode or "").strip().lower()
    return mode if mode in MODES else "light"


def shell_scheme(mode):
    """How the shell, the title bars and the compositor's cards are drawn."""
    return "dark" if normalise(mode) in ("dark", "mixed") else "light"


def apps_scheme(mode):
    """How the apps' windows are drawn (the GTK theme, colour-scheme)."""
    return "dark" if normalise(mode) == "dark" else "light"


def last_dark(value):
    return value if value in ("dark", "mixed") else "dark"


def next_mode(command, current, last=None):
    """The mode COMMAND leads to. toggle: light <-> the last dark choice
    (dark or mixed), as the quick-settings tile does; cycle: light, dark,
    mixed, light. None for a command it does not know."""
    current = normalise(current)
    if command in MODES:
        return command
    if command == "toggle":
        return last_dark(last) if current == "light" else "light"
    if command == "cycle":
        return MODES[(MODES.index(current) + 1) % len(MODES)]
    return None


def choices_for(mode, old=None):
    """The [kite-shell] keys to write for MODE: theme_mode, theme_shell and,
    for a dark choice, theme_last_dark (OLD: the section as it is)."""
    mode = normalise(mode)
    out = {KEY: mode, SHELL_KEY: shell_scheme(mode)}
    if mode in ("dark", "mixed"):
        out[LAST_DARK_KEY] = mode
    elif old is not None and old.get(LAST_DARK_KEY) in ("dark", "mixed"):
        out[LAST_DARK_KEY] = old[LAST_DARK_KEY]
    return out


def read_mode(path=None):
    """theme_mode from shell.ini (light when there is none)."""
    return normalise(read_section(path).get(KEY))


def shell_ini():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "kite", "shell.ini")


def read_section(path=None, section=SECTION):
    out, current = {}, None
    try:
        with open(path or shell_ini(), encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip()
        elif current == section and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


# ------------------------------------------------------------- colours --
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
DARK_CARD = (0x2C, 0x2C, 0x2C)       # the lightest dark surface accent text sits on
DARK_BAR = (0x20, 0x20, 0x20)
ON_DARK_ACCENT = BLACK               # text and symbols on the dark-mode accent


def hexc(rgb):
    return "#%02x%02x%02x" % tuple(int(round(c)) for c in rgb)


def parse(text):
    """"#rrggbb" or "#rgb" as (r, g, b), or None."""
    text = (text or "").strip().replace("\\", "").lstrip("#")
    if len(text) == 3:
        text = "".join(c * 2 for c in text)
    if len(text) == 8:
        text = text[:6]
    if len(text) != 6 or any(c not in "0123456789abcdefABCDEF" for c in text):
        return None
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    """A with T of B mixed in."""
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def luminance(rgb):
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


DARK_TARGET = 5.5          # contrast of the dark accent on the darkest card (#2C2C2C)
DARK_SATURATION = 0.65     # share of the light accent's saturation kept


def dark_accent(rgb):
    """The accent for a dark base, from the light-base accent RGB, the way
    Windows makes its dark-mode accent (its "light 2" shade: #0078D4 ->
    #60CDFF): same hue, brighter, a little less saturated.

    In HSV: keep the hue; saturation x DARK_SATURATION (0.65); value at
    least 0.70. Then, in 0.01 steps, raise the value to 1.0 and after that
    lower the saturation, until the colour reads at DARK_TARGET (5.5:1) on
    the darkest card it sits on (#2C2C2C, so 6.3:1 or more on #202020);
    black text on it then reads at 8:1 or more (text on the dark accent is
    black, as in Windows). Greys stay grey. #0078D4 becomes #53abee.

    A colour that already reads at 4.5:1 on #2C2C2C is a dark-base accent
    and is kept as it is (a light-base accent never does: white text on it
    needs 4.5:1, which keeps it far darker), so applying this twice
    changes nothing."""
    rgb = tuple(int(round(c)) for c in rgb)
    if contrast(rgb, DARK_CARD) >= 4.5:
        return rgb
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    s, v = s * DARK_SATURATION, max(v, 0.70)

    def at():
        return tuple(int(round(c * 255)) for c in colorsys.hsv_to_rgb(h, s, v))
    out = at()
    while contrast(out, DARK_CARD) < DARK_TARGET and (v < 1.0 or s > 0):
        if v < 1.0:
            v = min(1.0, v + 0.01)
        else:
            s = max(0.0, s - 0.01)
        out = at()
    return out


def accent_for(mode_scheme, rgb):
    """The accent a surface drawn in MODE_SCHEME (light/dark) uses."""
    return dark_accent(rgb) if mode_scheme == "dark" else tuple(int(c) for c in rgb)


# libadwaita's nine accent colours (GSettings org.gnome.desktop.interface
# accent-color, GNOME 47+): libadwaita apps take the nearest one, since they
# do not read the GTK theme.
ADWAITA_ACCENTS = (("blue", (0x35, 0x84, 0xE4)), ("teal", (0x21, 0x90, 0xA4)), ("green", (0x3A, 0x94, 0x4A)),
                   ("yellow", (0xC8, 0x88, 0x00)), ("orange", (0xED, 0x5B, 0x00)), ("red", (0xE6, 0x2D, 0x42)),
                   ("pink", (0xD5, 0x61, 0x99)), ("purple", (0x91, 0x41, 0xAC)), ("slate", (0x6F, 0x83, 0x96)))


def adwaita_accent(rgb):
    """The nearest of libadwaita's accent names to RGB, by hue (slate for
    greys)."""
    h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    if s < 0.25 or l < 0.08:
        return "slate"
    best, dist = "blue", 9.0
    for name, ref in ADWAITA_ACCENTS:
        if name == "slate":
            continue
        rh = colorsys.rgb_to_hls(*(c / 255 for c in ref))[0]
        d = min(abs(h - rh), 1 - abs(h - rh))
        if d < dist:
            best, dist = name, d
    return best


# The compositor's own surfaces (agent C's plug-ins read them live from
# wayfire.ini): light = KiteOS's values since 2.0, dark = Windows 11's dark
# greys. Colours as Wayfire wants them, "#RRGGBBAA".
PAGE_GREY, PAGE_TINT, PAGE_LIFT = 0xF2, 0.05, 0.35      # kite-accent's TINT; kite_page in kite-ui.css


def page(accent):
    """The colour of a light window (kite_page) with ACCENT: Fluent's grey
    with a little of the accent, lifted towards white."""
    tinted = [PAGE_GREY + (c - PAGE_GREY) * PAGE_TINT for c in accent]
    return tuple(c + (255 - c) * PAGE_LIFT for c in tinted)


def backdrop(accent):
    """What Task view's cards lie on in light mode: the window colour, a step
    darker, so that a light wallpaper stands out from it."""
    return tuple(c * 0.94 for c in page(accent))


# A title bar is the colour of the window under it, in front and behind (as
# KiteOS's and GTK's own): dark, the page's #202020; light, page() of the
# accent (kite-shell-config look_layer), these greys until there is one.
COMPOSITOR = {
    "light": {"kite-decor": {"active_color": "#F3F3F3FF", "inactive_color": "#FAFAFAFF",
                             "text_color": "#1B1B1BFF", "inactive_text_color": "#6E6E6EFF",
                             "border_color": "#0000001A"},
              "kite-switcher": {"card_color": "#F3F3F3FF", "text_color": "#1B1B1BFF"},
              "kite-peek": {"card_color": "#ECECECFF", "text_color": "#1B1B1BFF"},
              "kite-overview": {"backdrop_color": "#E6E8EBFF", "pill_color": "#FFFFFFFF",
                                "text_color": "#1B1B1BFF"}},
    "dark": {"kite-decor": {"active_color": "#202020FF", "inactive_color": "#202020FF",
                            "text_color": "#FFFFFFFF", "inactive_text_color": "#9A9A9AFF",
                            "border_color": "#FFFFFF14"},
             "kite-switcher": {"card_color": "#2C2C2CFF", "text_color": "#FFFFFFFF"},
             "kite-peek": {"card_color": "#2C2C2CFF", "text_color": "#FFFFFFFF"},
             "kite-overview": {"backdrop_color": "#181818FF", "pill_color": "#2C2C2CFF",
                               "text_color": "#FFFFFFFF"}},
}


def compositor_layer(mode):
    """{section: {key: value}} for wayfire.ini ("#" written "\\#")."""
    colours = COMPOSITOR[shell_scheme(mode)]
    return {section: {k: "\\" + v for k, v in keys.items()} for section, keys in colours.items()}


# ----------------------------------------------------------- switching --

def current():
    from . import shellconf
    return normalise(shellconf.get(KEY))


def target(command):
    from . import shellconf
    return next_mode(command, shellconf.get(KEY), shellconf.get(LAST_DARK_KEY))


def switch(command, done=None):
    """Set and apply the mode COMMAND leads to, without blocking the shell
    (kite-shell-config mode MODE in a child; DONE(mode) when it is done).
    False for a command it does not know."""
    mode = target(command)
    if mode is None:
        return False
    from gi.repository import Gio, GLib
    try:
        proc = Gio.Subprocess.new([SHELL_CONFIG, "mode", mode],
                                  Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error as e:
        print("kiteshell.thememode: %s" % e.message)
        return False
    proc.wait_async(None, lambda *_a: done(mode) if done is not None else None)
    return True


def start(app):
    """The shell's action `theme-mode` (a string: light, dark, mixed, toggle
    or cycle; no parameter toggles) and `theme-mode-toggle`."""
    from gi.repository import Gio, GLib
    action = Gio.SimpleAction.new("theme-mode", GLib.VariantType.new("s"))
    action.connect("activate", lambda _a, param: switch(param.get_string() if param is not None else "toggle"))
    app.add_action(action)
    plain = Gio.SimpleAction.new("theme-mode-toggle", None)
    plain.connect("activate", lambda *_a: switch("toggle"))
    app.add_action(plain)
    return action


def main(argv):
    if len(argv) != 2 or argv[1] not in COMMANDS + ("status",):
        print(__doc__.split("\n\n")[1] if len(argv) == 2 and argv[1] in ("-h", "--help") else __doc__.strip())
        return 0 if len(argv) == 2 and argv[1] in ("-h", "--help") else 2
    section = read_section()
    if argv[1] == "status":
        print(normalise(section.get(KEY)))
        return 0
    mode = next_mode(argv[1], section.get(KEY), section.get(LAST_DARK_KEY))
    import subprocess
    try:
        return subprocess.run([SHELL_CONFIG, "mode", mode], timeout=60, check=False).returncode
    except (OSError, subprocess.SubprocessError) as e:
        print("kiteshell.thememode: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
