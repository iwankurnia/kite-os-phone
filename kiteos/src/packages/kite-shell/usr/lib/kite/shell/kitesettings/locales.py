"""Region and language: the languages installed on this computer, your
language and formats, and the clock's format. No GTK here.

Debian keeps the languages a computer can use in its compiled locales
(`locale -a`, made by locale-gen from /etc/locale.gen); only those are
offered, so nothing chosen here can fail to load.

Your choices, read by the session when you sign in (kite-session sources
~/.config/kite/locale.conf before it starts the desktop):

    ~/.config/kite/locale.conf    LANG=...           your language
                                   LC_TIME=... LC_NUMERIC=... LC_MONETARY=...
                                   LC_MEASUREMENT=... LC_PAPER=...   your formats

The whole computer's language (the login screen, new accounts) is
/etc/default/locale, set through systemd-localed (polkit asks for an
administrator's password).

The clock on the taskbar: 12 or 24 hours is GSettings
org.gnome.desktop.interface clock-format ("24h" / "12h"); the order of the
short date is `kite-shell-config set kite-shell date_order dmy|mdy|ymd`
(day first 02/12/2026, the default; month first 12/02/2026; year first
2026-12-02), kept in ~/.config/kite/shell.ini, which the shell watches.
"""
import os
import re

from . import util

FORMAT_KEYS = ("LC_TIME", "LC_NUMERIC", "LC_MONETARY", "LC_MEASUREMENT", "LC_PAPER")
DATE_ORDERS = ("dmy", "mdy", "ymd")
DEFAULT_DATE_ORDER = "dmy"


def conf_path():
    return os.path.join(util.config_dir(), "locale.conf")


def system_conf():
    return os.environ.get("KITE_SYSTEM_LOCALE", "/etc/default/locale")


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
    """"de_DE.UTF-8" -> "de (DE)" when the locale cannot describe itself."""
    base = name.split(".")[0]
    language, _sep, country = base.partition("_")
    return "%s (%s)" % (language, country) if country else language


def label_for(info, name):
    """"English (United Kingdom)" from LC_IDENTIFICATION's words."""
    language, territory = info.get("language", ""), info.get("territory", "")
    if not language:
        return fallback_words(name)
    if name.split(".")[0].endswith("@euro"):
        territory += ", euro"
    return "%s (%s)" % (language, territory) if territory else language


def describe(names):
    """[(locale, "English (United Kingdom)")] sorted by the words."""
    out = [(name, label_for(keywords(name, "LC_IDENTIFICATION"), name)) for name in names]
    return sorted(out, key=lambda item: item[1].lower())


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
    import time
    info = keywords(name, "LC_TIME", "LC_NUMERIC", "LC_MONETARY", "LC_MEASUREMENT")
    fmt = info.get("d_fmt") or "%d/%m/%Y"
    stamp = time.localtime(when) if when is not None else time.localtime()
    try:
        date = time.strftime(fmt.replace("%y", "%Y") if "%Y" not in fmt else fmt, stamp)
    except ValueError:
        date = time.strftime("%d/%m/%Y", stamp)
    measurement = "Metric" if info.get("measurement", "1") == "1" else "US (inches, pounds)"
    return {"date": date, "number": number_example(info), "money": money_example(info),
            "measurement": measurement, "order": date_order_of(fmt)}


def date_order_of(fmt):
    """"dmy", "mdy" or "ymd" from a strftime date format (d_fmt)."""
    positions = {key: fmt.find(code) for key, code in (("d", "%d"), ("m", "%m"), ("y", "%Y"))}
    if positions["y"] < 0:
        positions["y"] = fmt.find("%y")
    if positions["d"] < 0:
        positions["d"] = fmt.find("%e")
    if min(positions.values()) < 0:
        return DEFAULT_DATE_ORDER
    order = "".join(sorted(positions, key=positions.get))
    return order if order in DATE_ORDERS else DEFAULT_DATE_ORDER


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


def localed_args(language, formats=None):
    """The list SetLocale takes: LANG and the format categories."""
    args = ["LANG=%s" % language]
    if formats and formats != language:
        args += ["%s=%s" % (key, formats) for key in FORMAT_KEYS]
    return args


# ------------------------------------------------------------ clock format --
def date_order():
    value = (util.wf_get("kite-shell", "date_order") or "").strip().lower()
    return value if value in DATE_ORDERS else DEFAULT_DATE_ORDER


def set_date_order(order):
    if order not in DATE_ORDERS:
        raise ValueError(order)
    return util.wf_set("kite-shell", "date_order", order)


def short_date(order, year, month, day):
    """The short date as the taskbar's clock writes it for ORDER."""
    if order == "mdy":
        return "%02d/%02d/%04d" % (month, day, year)
    if order == "ymd":
        return "%04d-%02d-%02d" % (year, month, day)
    return "%02d/%02d/%04d" % (day, month, year)


def is_valid_locale_name(name):
    return bool(re.match(r"^[a-z]{2,3}(_[A-Z]{2})?\.UTF-8(@[a-z]+)?$", name or ""))
