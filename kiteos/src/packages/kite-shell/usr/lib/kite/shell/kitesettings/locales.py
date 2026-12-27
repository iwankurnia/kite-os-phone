"""Region and language: the languages installed on this computer, your
language and formats, and the clock's format. No GTK here.

Every language Debian knows is offered (/usr/share/i18n/SUPPORTED), named as
its own speakers write it. A computer has only a few of them ready
(`locale -a`); another is made ready first by kite-language, as root
(pkexec), which also fetches the letters it needs and the translations that
apps have in packages of their own.

Your choices, read by the session when you sign in (kite-session sources
~/.config/kite/locale.conf before it starts the desktop):

    ~/.config/kite/locale.conf    LANG=...           your language
                                   LC_TIME=... LC_NUMERIC=... LC_MONETARY=...
                                   LC_MEASUREMENT=... LC_PAPER=...   your formats

The whole computer's language (the login screen, new accounts) is
/etc/locale.conf, which kite-language writes too (/etc/default/locale is a
link to it).

The clock on the taskbar: 12 or 24 hours is GSettings
org.gnome.desktop.interface clock-format ("24h" / "12h"); the order of the
short date is `kite-shell-config set kite-shell date_order dmy|mdy|ymd`
(day first 02/12/2026, the default; month first 12/02/2026; year first
2026-12-02), kept in ~/.config/kite/shell.ini, which the shell watches. The
calendar's first day of the week: `week_start` monday|sunday|saturday there,
the region's own when it is not set.
"""
import json
import os
import re
import signal
import subprocess
import sys

from . import util  # (puts /usr/lib/kite/ui on the path)

import kitedate  # noqa: E402

_SETUP = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "setup")
if _SETUP not in sys.path:
    sys.path.append(_SETUP)

from kitesetup import world  # noqa: E402  (the languages Debian knows, also of the first-start setup)

FORMAT_KEYS = ("LC_TIME", "LC_NUMERIC", "LC_MONETARY", "LC_MEASUREMENT", "LC_PAPER")
DATE_ORDERS = ("dmy", "mdy", "ymd")


def conf_path():
    return os.path.join(util.config_dir(), "locale.conf")


def system_conf():
    return os.environ.get("KITE_SYSTEM_LOCALE", "/etc/locale.conf")


def tool():
    return os.environ.get("KITE_LANGUAGE_TOOL", "/usr/lib/kite/kite-language")


# ---------------------------------------------------------------- the list --
def normalise(name):
    """"en_GB.utf8" -> "en_GB.UTF-8"; None for C, POSIX and non-UTF-8 ones."""
    name = (name or "").strip()
    if not name or name.split(".")[0] in ("C", "POSIX"):
        return None
    base, _dot, rest = name.partition(".")
    codeset, _at, modifier = rest.partition("@")
    if codeset.lower().replace("-", "") != "utf8":
        return None
    return base + ".UTF-8" + ("@" + modifier if modifier else "")


def parse_installed(text):
    """The UTF-8 locales in `locale -a`'s output, sorted, no repeats."""
    seen = []
    for line in (text or "").splitlines():
        name = normalise(line)
        if name and name not in seen:
            seen.append(name)
    return sorted(seen)


def installed():
    rc, out = util.run(["locale", "-a"], timeout=10)
    return parse_installed(out) if rc == 0 else []


def parse_keywords(text):
    """{keyword: value} from `locale -k ...`: quoted strings unquoted,
    numbers as text."""
    out = {}
    for line in (text or "").splitlines():
        key, sep, value = line.partition("=")
        if not sep:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        out[key.strip()] = value
    return out


def keywords(name, *categories):
    """What the compiled locale NAME says (`locale -k`), {} if it cannot."""
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("LC_") or key in ("LANG", "LANGUAGE"):
            del env[key]
    env["LC_ALL"] = name
    rc, out = util.run(["locale", "-k"] + list(categories), timeout=10, env=env)
    return parse_keywords(out) if rc == 0 else {}


def fallback_words(name):
    """"de_DE.UTF-8" -> "de (DE)" for one that is on no list."""
    base = name.split(".")[0]
    language, _sep, country = base.partition("_")
    return "%s (%s)" % (language, country) if country else language


def known():
    """{locale: (its own words, English words)}: {"de_DE.UTF-8": ("Deutsch
    (Deutschland)", "German (Germany)")}, of every language there is."""
    english = world.locale_labels()
    own = world.native_labels()
    return {name: (own[name], world.language_label(english[name])) for name in english}


# "Hebrew ... (Israel)" and its like run from the right: each name keeps to
# itself, the line stays in order
_LRM, _FSI, _PDI = "\u200e", "\u2068", "\u2069"


# What people type who do not know the list's words: other names of a language
# (by its code) or a country (by the locale's name), whole words.
EVERYDAY = {
    "ar": "arab", "bn": "bengali", "ca": "catalonia", "cs": "czechia bohemian", "cy": "wales", "da": "danmark", "de": "deutsch",
    "el": "hellas ellinika", "es": "castilian castellano espanol", "eu": "euskadi", "fa": "farsi dari", "fi": "suomi",
    "fil": "tagalog pilipino", "ga": "gaelic irish", "gd": "gaelic scottish scotland", "he": "ivrit", "hi": "bharat",
    "hu": "magyar", "hy": "hayastan", "id": "bahasa", "ja": "nihongo nippon", "ka": "kartuli", "km": "cambodian",
    "ko": "hangul hanguk", "ku": "kurmanji", "ckb": "sorani", "mk": "makedonski", "ms": "bahasa malaysia", "my": "burma",
    "nb": "norwegian norge", "nl": "holland dutch", "nn": "norwegian norge", "or": "oriya", "pa": "panjabi", "ps": "pashtu",
    "pt": "portugues", "ro": "moldovan", "ru": "russkiy", "si": "sinhalese ceylon", "sr": "srpski", "sv": "svenska",
    "th": "siam", "tl": "filipino", "tr": "turkiye turkey", "ug": "uighur", "uk": "ukrayinska", "ur": "pakistani",
    "vi": "tieng viet", "yi": "jewish", "yue": "cantonese guangdong", "zh": "chinese mandarin zhongwen hanyu",
    "de_CH": "swiss", "fr_CH": "swiss", "it_CH": "swiss", "nl_BE": "flemish vlaams flanders", "zh_CN": "simplified prc",
    "zh_SG": "simplified", "zh_TW": "traditional formosa", "zh_HK": "traditional cantonese", "en_US": "america american usa us",
    "es_US": "america usa us", "en_GB": "england britain british uk great", "ar_AE": "uae emirates dubai", "pt_BR": "brazilian",
    "en_AU": "aussie", "en_NZ": "kiwi", "fr_CA": "quebec", "en_ZA": "rsa",
}


def everyday(name):
    """More words the list finds the locale NAME by."""
    base = name.split(".")[0].split("@")[0]
    return "%s %s" % (EVERYDAY.get(base.split("_")[0], ""), EVERYDAY.get(base, ""))


def apart(text):
    """TEXT for the middle of an English line, whichever way it runs."""
    return text if text.isascii() else _LRM + _FSI + text + _PDI


def label_for(words):
    """One line of the list: "Deutsch (Deutschland)  ·  German (Germany)"."""
    own, english = words
    if own == english:
        return own
    return "%s  ·  %s" % (apart(own), english)


# ---------------------------------------------------------------- examples --
def group_digits(digits, sep, grouping=3):
    if not sep or grouping <= 0:
        return digits
    parts = []
    while len(digits) > grouping:
        parts.insert(0, digits[-grouping:])
        digits = digits[:-grouping]
    parts.insert(0, digits)
    return sep.join(parts)


def number_example(info, whole="1234567", fraction="89"):
    point = info.get("decimal_point") or "."
    sep = info.get("thousands_sep", ",")
    return group_digits(whole, sep) + point + fraction


def money_example(info, whole="1234", fraction="50"):
    symbol = info.get("currency_symbol") or ""
    point = info.get("mon_decimal_point") or info.get("decimal_point") or "."
    sep = info.get("mon_thousands_sep", info.get("thousands_sep", ","))
    amount = group_digits(whole, sep) + point + fraction
    if not symbol:
        return amount
    before = info.get("p_cs_precedes", "1") == "1"
    space = " " if info.get("p_sep_by_space", "0") == "1" else ""
    return symbol + space + amount if before else amount + space + symbol


def format_examples(name, when=None):
    """{"date", "number", "money", "measurement"} as the locale writes them."""
    info = keywords(name, "LC_TIME", "LC_NUMERIC", "LC_MONETARY", "LC_MEASUREMENT")
    fmt = info.get("d_fmt") or "%d/%m/%Y"
    env = dict(os.environ, LC_ALL=name)     # date writes it as every app will, names of months included
    rc, date = util.run(["date"] + (["-d", "@%d" % when] if when is not None else [])
                        + ["+" + (fmt if "Y" in fmt else fmt.replace("y", "Y"))], timeout=10, env=env)
    if rc != 0:
        date = "%s" % fmt
    measurement = "Metric" if info.get("measurement", "1") == "1" else "US (inches, pounds)"
    return {"date": date.strip(), "number": number_example(info), "money": money_example(info),
            "measurement": measurement, "order": date_order_of(fmt), "week": week_start_of(info),
            "clock": "12h" if kitedate.twelve_in(info.get("t_fmt")) else "24h"}


DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def week_start_of(info):
    """"monday", "sunday" ... from LC_TIME's first_weekday, which counts from
    the day the locale's weeks are dated by (19971130 was a Sunday)."""
    try:
        base = {"19971130": 6, "19971201": 0}[info.get("week-1stday", "19971130")]
        return DAYS[(base + int(info["first_weekday"]) - 1) % 7]
    except (KeyError, ValueError):
        return "monday"


date_order_of = kitedate.order_of           # "dmy", "mdy" or "ymd" from a strftime date form (d_fmt)


# ------------------------------------------------------------ your choices --
def read_choice():
    """{"LANG": ..., "LC_TIME": ...} from locale.conf, else the session's."""
    conf = util.read_conf(conf_path())
    current = dict(conf)
    if not current.get("LANG"):
        current["LANG"] = normalise(os.environ.get("LANG", "")) or ""
    for key in FORMAT_KEYS:
        if not current.get(key):
            current[key] = normalise(os.environ.get(key, "")) or current.get("LANG", "")
    return current


def write_choice(language=None, formats=None):
    """Set your language and/or formats in locale.conf (read at sign-in)."""
    changes = {}
    if language:
        changes["LANG"] = language
    if formats:
        for key in FORMAT_KEYS:
            changes[key] = formats
    if changes:
        util.write_conf(conf_path(), **changes)
    return changes


def system_language():
    return util.read_conf(system_conf()).get("LANG", "")


def pending():
    """A language or format is chosen that this session does not have yet: it
    takes signing out and in (kite-session reads locale.conf only then)."""
    conf = util.read_conf(conf_path())
    for key in ("LANG",) + FORMAT_KEYS:
        value = normalise(conf.get(key, ""))
        now = os.environ.get("LC_ALL") or os.environ.get(key) or os.environ.get("LANG", "")
        if value and value != normalise(now):
            return True
    return False


# --------------------------------------------- making a language ready (root) --
def missing(language, formats=None):
    """[{"kind", "package", "name", "bytes"}]: letters and translations this
    computer lacks for LANGUAGE (kite-language says; nothing is changed)."""
    rc, out = util.run([tool(), "missing", language] + ([formats] if formats else []), timeout=60)
    try:
        found = json.loads(out) if rc == 0 else []
    except ValueError:
        return []
    return [item for item in found if isinstance(item, dict) and item.get("name")]


def missing_words(items):
    """"the letters of Thai and the translation of Firefox (1.8 MB)"."""
    parts = ["the letters of %s" % i["name"] for i in items if i["kind"] == "letters"]
    apps = [i["name"] for i in items if i["kind"] == "translation"]
    if apps:
        parts.append("the translation%s of %s" % ("s" if len(apps) > 1 else "", " and ".join(apps)))
    size = sum(i.get("bytes") or 0 for i in items)
    return " and ".join(parts) + (" (%.1f MB)" % (size / 1e6) if size else "")


class Work:
    """One run of kite-language as root. run() is for a thread: it calls
    TOLD(kind, words) with each line and answers (went well, words): words
    are what went on without, or why nothing was changed."""

    def __init__(self, command, language, formats=None, letters=True):
        self.argv = ["pkexec", tool(), command] + (["--letters"] if letters else []) + ["--watch", language]
        if formats and formats != language:
            self.argv.append(formats)
        self.proc = None
        self.stopped = False

    def stop(self):
        """Cancel: everything is put back. Before the password is given there
        is nothing to stop but the question."""
        self.stopped = True
        if self.proc is None:
            return
        try:
            self.proc.stdin.write(b"stop\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            pass
        try:
            self.proc.terminate()       # pkexec while it asks; root's program may not be signalled, and heard the line
        except OSError:
            pass

    def run(self, told):
        notes, error, done = [], "", False
        try:
            proc = self.proc = subprocess.Popen(self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL)
        except OSError as e:
            return False, str(e)
        if self.stopped:                # (before it had begun)
            self.stop()
        with proc.stdout as out:
            for raw in out:
                kind, _sep, words = raw.decode("utf-8", "replace").strip().partition(" ")
                if kind == "note":
                    notes.append(words)
                elif kind == "error":
                    error = words
                elif kind == "done":
                    done = True
                elif kind in ("step", "percent"):
                    told(kind, words)
        rc = proc.wait()
        if self.stopped and not done:
            return False, ""
        if done:
            return True, ". ".join(notes)
        if rc in (126, 127) and not error:      # the password question was put away
            return False, ""
        if rc == -signal.SIGTERM or not error:
            error = error or "The language tool stopped"
        return False, error


# ------------------------------------------------------------ clock format --
def date_order():
    value = (util.wf_get("kite-shell", "date_order") or "").strip().lower()
    return value if value in DATE_ORDERS else kitedate.region_order()


def set_date_order(order):
    if order not in DATE_ORDERS:
        raise ValueError(order)
    return util.wf_set("kite-shell", "date_order", order)


def week_start():
    """"" (as the region has it), "monday", "sunday" or "saturday"."""
    value = (util.wf_get("kite-shell", "week_start") or "").strip().lower()
    return value if value in DAYS else ""


def set_week_start(day):
    if day and day not in DAYS:
        raise ValueError(day)
    return util.wf_set("kite-shell", "week_start", day) if day else util.wf_unset("kite-shell", "week_start")


def short_date(order, year, month, day):
    """The short date as the taskbar's clock writes it for ORDER."""
    if order == "mdy":
        return "%02d/%02d/%04d" % (month, day, year)
    if order == "ymd":
        return "%04d-%02d-%02d" % (year, month, day)
    return "%02d/%02d/%04d" % (day, month, year)

