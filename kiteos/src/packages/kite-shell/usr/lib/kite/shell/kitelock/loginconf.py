"""The login screen's background and accent colour.

The choice is one line, `background=/path/to/picture`, in /etc/kite/login.conf
(written by kite-login-theme; Settings runs it through pkexec). Computers set
up before the KiteOS login screen existed keep their choice: when login.conf
names nothing, the LightDM greeter's files are read the way that greeter read
them (/usr/share, then /etc; the last `background=` wins). A picture that is
missing or unreadable is skipped: the KiteOS default, then the default
wallpaper, then a plain colour.

The accent colour of the login screen comes from its background:
kite-login-theme writes /var/lib/kite/login-accent.css
(`@define-color theme_selected_bg_color ...`), loaded over the theme.
"""
import glob
import os

CONF = "etc/kite/login.conf"
LEGACY = ("usr/share/lightdm/lightdm-gtk-greeter.conf.d/*.conf",
          "etc/lightdm/lightdm-gtk-greeter.conf.d/*.conf",
          "etc/lightdm/lightdm-gtk-greeter.conf")
DEFAULTS = ("usr/share/backgrounds/kite/login-frosted.jpg", "usr/share/backgrounds/kite/bloom.jpg")
ACCENT = "var/lib/kite/login-accent.css"


def read_keys(text):
    """key=value lines of a configuration text ([section] lines and comments
    are skipped; a later line wins)."""
    keys = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in "#;[" or "=" not in line:
            continue
        key, value = line.split("=", 1)
        keys[key.strip()] = value.strip().strip('"')
    return keys


def _keys_of(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return read_keys(f.read())
    except OSError:
        return {}


def chosen(root="/"):
    """The background someone chose, or None: login.conf, else the LightDM
    greeter's configuration."""
    value = _keys_of(os.path.join(root, CONF)).get("background")
    if value:
        return value
    for pattern in LEGACY:
        for path in sorted(glob.glob(os.path.join(root, pattern))):
            value = _keys_of(path).get("background") or value
    return value or None


def background(root="/"):
    """The picture file to show behind the login screen, or None."""
    candidates = [chosen(root)] + [os.path.join(root, d) for d in DEFAULTS]
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.R_OK):
            return path
    return None


def accent_css(root="/"):
    """The accent colour's style sheet, or None when there is none."""
    path = os.path.join(root, ACCENT)
    return path if os.path.isfile(path) and os.access(path, os.R_OK) else None
