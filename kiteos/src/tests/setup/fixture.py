"""A scratch system for the setup's tests: a root folder with the files
kite-setup-apply reads and writes (small lists of its own, so the tests run
in a bare container too), a bin folder of stand-in programs (standin.py),
and the environment that points the helper and the app at them.
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PKG = os.path.join(REPO, "packages", "kite-shell")
SETUP = os.path.join(PKG, "usr", "lib", "kite", "setup")
HELPER = os.path.join(SETUP, "kite-setup-apply")
STANDIN = os.path.join(HERE, "standin.py")
PROGRAMS = ("useradd", "usermod", "userdel", "chpasswd", "localedef", "locale-gen", "nmcli", "kite-update",
            "kite-session-switch", "systemctl", "systemd-run", "visudo", "hostname", "timedatectl",
            "kite-face", "kite-signin", "fprintd-enroll", "kite-language")

SUPPORTED = """en_GB.UTF-8 UTF-8
en_GB ISO-8859-1
en_US.UTF-8 UTF-8
id_ID.UTF-8 UTF-8
de_DE.UTF-8 UTF-8
be_BY@latin UTF-8
"""
ZONE_TAB = "ID\t-0610+10648\tAsia/Jakarta\tJava, Sumatra\nID\t-0002+10920\tAsia/Pontianak\tBorneo\n" \
           "GB\t+513030-0000731\tEurope/London\nUS\t+404251-0740023\tAmerica/New_York\tEastern\n"
EVDEV = """! model
  pc105           Generic 105-key PC

! layout
  us              English (US)
  gb              English (UK)
  de              German
  fr              French

! variant
  dvorak          us: English (Dvorak)
  extd            gb: English (UK, extended)

! option
  grp                  Switching to another layout
"""
LOCALE_SRC = """comment_char %
escape_char /
LC_IDENTIFICATION
language   "{language}"
territory  "{territory}"
END LC_IDENTIFICATION

LC_NUMERIC
decimal_point "{point}"
thousands_sep "{sep}"
END LC_NUMERIC

LC_MONETARY
currency_symbol "{money}"
END LC_MONETARY

LC_TIME
d_fmt "%d//%m//%Y"
END LC_TIME
"""


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    if mode is not None:
        os.chmod(path, mode)


def make_root(tmp):
    """TMP/root: a tiny system."""
    root = os.path.join(tmp, "root")
    write(os.path.join(root, "etc/passwd"), "root:x:0:0:root:/root:/bin/bash\n"
          "_greetd:x:101:103::/var/lib/greetd:/usr/sbin/nologin\n"
          "old:x:1000:1000:Old Owner:/home/old:/bin/bash\n")
    write(os.path.join(root, "etc/group"), "root:x:0:\nsudo:x:27:\naudio:x:29:\nvideo:x:44:\nnetdev:x:101:\n"
          "plugdev:x:46:\nusers:x:100:\nold:x:1000:\n")
    write(os.path.join(root, "etc/shadow"), "")
    write(os.path.join(root, "etc/hosts"), "127.0.0.1\tlocalhost\n127.0.1.1\tkiteos\n::1\tlocalhost ip6-localhost\n")
    write(os.path.join(root, "etc/hostname"), "kiteos\n")
    write(os.path.join(root, "etc/locale.gen"), "# en_GB.UTF-8 UTF-8\n# en_US.UTF-8 UTF-8\n")
    write(os.path.join(root, "etc/default/keyboard"),
          '# KEYBOARD CONFIGURATION FILE\nXKBMODEL="pc105"\nXKBLAYOUT="us"\nXKBVARIANT=""\nXKBOPTIONS=""\n'
          'BACKSPACE="guess"\n')
    # the live system's greetd file (automatic login of the live account), as the installer leaves it
    write(os.path.join(root, "etc/kite/greetd.toml"),
          '# KiteOS live session\n[default_session]\ncommand = "x"\nuser = "_greetd"\n'
          '[initial_session]\ncommand = "/usr/lib/kite/shell/kite-session"\nuser = "kite"\n')
    shutil.copy(os.path.join(PKG, "usr/share/kite/shell/greetd.toml"),
                os.path.join(root, "etc", "packaged-greetd.toml"))
    write(os.path.join(root, "usr/share/kite/shell/greetd.toml"),
          open(os.path.join(PKG, "usr/share/kite/shell/greetd.toml"), encoding="utf-8").read())
    write(os.path.join(root, "usr/share/i18n/SUPPORTED"), SUPPORTED)
    for name, language, territory, point, sep, money in (
            ("en_GB", "British English", "United Kingdom", ".", ",", "£"),
            ("en_US", "American English", "United States", ".", ",", "$"),
            ("id_ID", "Indonesian", "Indonesia", ",", ".", "Rp"),
            ("de_DE", "German", "Germany", ",", ".", "€"),
            ("be_BY@latin", "Belarusian", "Belarus", ",", ".", "Rub")):
        write(os.path.join(root, "usr/share/i18n/locales", name),
              LOCALE_SRC.format(language=language, territory=territory, point=point, sep=sep, money=money))
    write(os.path.join(root, "usr/share/zoneinfo/zone.tab"), ZONE_TAB)
    write(os.path.join(root, "usr/share/zoneinfo/iso3166.tab"),
          "GB\tBritain (UK)\nID\tIndonesia\nUS\tUnited States\nDE\tGermany\n")
    for zone in ("Asia/Jakarta", "Asia/Pontianak", "Europe/London", "America/New_York", "UTC"):
        write(os.path.join(root, "usr/share/zoneinfo", zone), "TZif2 stand-in\n")
    write(os.path.join(root, "usr/share/X11/xkb/rules/evdev.lst"), EVDEV)
    # KiteOS's own account pictures (the helper takes only these)
    shutil.copytree(os.path.join(PKG, "usr/share/kite/avatars"), os.path.join(root, "usr/share/kite/avatars"))
    os.makedirs(os.path.join(root, "var/lib/kite"), exist_ok=True)
    return root


def make_bin(tmp):
    """TMP/bin: a wrapper per program, each running standin.py."""
    folder = os.path.join(tmp, "bin")
    os.makedirs(folder, exist_ok=True)
    for name in PROGRAMS:
        write(os.path.join(folder, name), "#!/bin/sh\nexec %s %s %s \"$@\"\n" % (sys.executable, STANDIN, name),
              0o755)
    return folder


def helper_env(tmp, root=None, extra=None):
    env = dict(os.environ)
    env.pop("SUDO_USER", None)
    env["KITE_SETUP_ROOT"] = root or os.path.join(tmp, "root")
    env["KITE_SETUP_BIN"] = os.path.join(tmp, "bin")
    env.update(extra or {})
    return env


def calls(tmp):
    """The stand-ins' log: [{"cmd", "args"}]."""
    try:
        with open(os.path.join(tmp, "calls.jsonl"), encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except OSError:
        return []


def read(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8") as f:
        return f.read()
