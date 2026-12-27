"""Countries, time zones, languages, formats and keyboard layouts, from the
system's own lists. No GTK here; every function takes ROOT ("/" or a test
folder) so the helper can check names against the system it changes.

  countries        /usr/share/iso-codes/json/iso_3166-1.json (common names),
                   else /usr/share/zoneinfo/iso3166.tab
  time zones       /usr/share/zoneinfo/zone.tab and zone1970.tab
  languages        /usr/share/i18n/SUPPORTED (UTF-8 only), named from each
                   locale's source file (LC_IDENTIFICATION): nothing needs
                   to be compiled first
  keyboard layouts /usr/share/X11/xkb/rules/evdev.lst

Reading all of it takes a fraction of a second on a slow computer: the app
does it once, off the main loop.
"""
import datetime
import json
import os
import re

ISO_JSON = "usr/share/iso-codes/json/iso_3166-1.json"
ISO_TAB = "usr/share/zoneinfo/iso3166.tab"
ISO_LANGUAGES = ("usr/share/iso-codes/json/iso_639-2.json", "usr/share/iso-codes/json/iso_639-3.json")
ZONE_TABS = ("usr/share/zoneinfo/zone.tab", "usr/share/zoneinfo/zone1970.tab")
ZONEINFO = "usr/share/zoneinfo"
SUPPORTED = "usr/share/i18n/SUPPORTED"
LOCALES = "usr/share/i18n/locales"
EVDEV = "usr/share/X11/xkb/rules/evdev.lst"
# iso3166.tab's own words where people say it otherwise
NAME_FIXES = {"GB": "United Kingdom", "KR": "South Korea", "KP": "North Korea", "TW": "Taiwan",
              "RU": "Russia", "VN": "Vietnam", "IR": "Iran", "SY": "Syria", "LA": "Laos",
              "BO": "Bolivia", "VE": "Venezuela", "TZ": "Tanzania", "MD": "Moldova", "CZ": "Czechia"}


def _read(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


# ------------------------------------------------------------ countries --
def countries(root="/"):
    """{code: name} of every country."""
    text = _read(root, ISO_JSON)
    out = {}
    if text:
        try:
            for item in json.loads(text).get("3166-1", []):
                code = item.get("alpha_2")
                if code:
                    out[code] = item.get("common_name") or item.get("name") or code
        except (ValueError, AttributeError):
            out = {}
    if not out:
        for line in _read(root, ISO_TAB).splitlines():
            if line and not line.startswith("#") and "\t" in line:
                code, name = line.split("\t", 1)
                out[code.strip()] = name.strip()
    for code, name in NAME_FIXES.items():
        if code in out:
            out[code] = name
    return out


def sorted_countries(names):
    """[(code, name)] by name."""
    return sorted(names.items(), key=lambda item: item[1].lower())


# ----------------------------------------------------------- time zones --
def zone_table(root="/"):
    """{country code: [zone, ...]} in the tables' order (the main city first)."""
    out = {}
    for rel in ZONE_TABS:
        for line in _read(root, rel).splitlines():
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            for code in parts[0].split(","):
                zones = out.setdefault(code.strip(), [])
                if parts[2] not in zones:
                    zones.append(parts[2])
    return out


def all_zones(root="/"):
    """Every zone name the tables know, plus UTC."""
    names = {"UTC"}
    for zones in zone_table(root).values():
        names.update(zones)
    return sorted(names)


def zone_ok(name, root="/"):
    """NAME is a zone in the tables and its file is there."""
    if not name or ".." in name.split("/") or name.startswith("/"):
        return False
    if name not in all_zones(root):
        return False
    return os.path.isfile(os.path.join(root, ZONEINFO, name))


def zone_offset(name, when=None):
    """"GMT+7", "GMT+5:30", "GMT-3", "GMT" for NAME now; "" when unknown."""
    try:
        import zoneinfo
        tz = zoneinfo.ZoneInfo(name)
    except Exception:                       # noqa: BLE001 - no tzdata, a bad name
        return ""
    now = when or datetime.datetime.now(datetime.timezone.utc)
    offset = now.astimezone(tz).utcoffset()
    minutes = int(offset.total_seconds() // 60) if offset is not None else 0
    if minutes == 0:
        return "GMT"
    sign = "+" if minutes > 0 else "-"
    hours, rest = divmod(abs(minutes), 60)
    return "GMT%s%d%s" % (sign, hours, ":%02d" % rest if rest else "")


def zone_city(name):
    """"America/Argentina/Buenos_Aires" -> "Buenos Aires"."""
    return name.rsplit("/", 1)[-1].replace("_", " ")


def zone_label(name, when=None):
    offset = zone_offset(name, when)
    return "%s (%s)" % (zone_city(name), offset) if offset else zone_city(name)


def country_of_zone(zone, root="/"):
    for code, zones in zone_table(root).items():
        if zone in zones:
            return code
    return None


def current_zone(root="/"):
    """The zone the system is set to now, or None (UTC counts as none)."""
    try:
        target = os.readlink(os.path.join(root, "etc/localtime"))
    except OSError:
        target = ""
    zone = target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else ""
    if not zone:
        zone = _read(root, "etc/timezone").strip()
    return zone if zone and zone not in ("UTC", "Etc/UTC", "Universal", "Zulu") else None


# ------------------------------------------------------------ languages --
def lang_name(gen_name):
    """SUPPORTED's name -> the value of LANG: "be_BY@latin" -> "be_BY.UTF-8@latin"."""
    if ".UTF-8" in gen_name:
        return gen_name
    base, at, modifier = gen_name.partition("@")
    return base + ".UTF-8" + (at + modifier if at else "")


def supported(root="/"):
    """{LANG value: locale.gen line} of the UTF-8 locales Debian can make."""
    out = {}
    for line in _read(root, SUPPORTED).splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == "UTF-8":
            out[lang_name(parts[0])] = line.strip()
    return out


def source_name(lang):
    """"en_GB.UTF-8" -> "en_GB"; "be_BY.UTF-8@latin" -> "be_BY@latin"."""
    base, _dot, rest = lang.partition(".")
    _codeset, at, modifier = rest.partition("@")
    return base + (at + modifier if at else "")


def territory_of(lang):
    """"en_GB.UTF-8" -> "GB"."""
    base = lang.split(".")[0].split("@")[0]
    return base.split("_", 1)[1] if "_" in base else ""


def _unescape(value, escape="\\"):
    value = re.sub(r"<U([0-9A-Fa-f]{4,8})>", lambda m: chr(int(m.group(1), 16)), value)
    return value.replace(escape + escape, escape)


def _category(root, name, category, depth=0):
    """{keyword: value} of CATEGORY (LC_TIME, ...) in a locale's source
    file, following `copy "other"`."""
    text = _read(root, os.path.join(LOCALES, name))
    if not text or depth > 4:
        return {}
    escape = "\\"
    head = re.search(r"^escape_char\s+(\S)", text, re.M)
    if head:
        escape = head.group(1)
    block = re.search(r"^%s\s*$(.*?)^END %s" % (category, category), text, re.M | re.S)
    if not block:
        return {}
    out = {}
    for line in block.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith(("%", "#")):
            continue
        key, _sep, value = line.partition(" ")
        value = value.strip()
        if key == "copy":
            out = dict(_category(root, value.strip('"'), category, depth + 1), **out)
            continue
        if value.startswith('"'):
            first = re.match(r'"((?:[^"])*)"', value)
            value = _unescape(first.group(1), escape) if first else ""
        out.setdefault(key, value)
    return out


_language_names = {}
# iso-codes' names where people say it otherwise
LANGUAGE_FIXES = {"el": "Greek", "nb": "Norwegian Bokmål", "nn": "Norwegian Nynorsk", "oc": "Occitan", "ia": "Interlingua",
                  "to": "Tongan", "pa": "Punjabi", "yuw": "Yau", "brx": "Bodo", "km": "Khmer", "ps": "Pashto",
                  "ug": "Uyghur", "ky": "Kyrgyz", "or": "Odia", "nr": "Southern Ndebele", "st": "Southern Sotho",
                  "unm": "Lenape", "ha": "Hausa", "ht": "Haitian Creole", "nds": "Low German", "fy": "Frisian", "si": "Sinhala"}
# Two ways of writing one language: named with it, as people ask for it
SCRIPT_FIXES = {"zh_CN": "Simplified Chinese", "zh_SG": "Simplified Chinese", "zh_TW": "Traditional Chinese",
                "zh_HK": "Traditional Chinese", "cmn_TW": "Mandarin Chinese", "yue_HK": "Cantonese"}
TERRITORY_FIXES = {"Hong Kong SAR China": "Hong Kong", "Myanmar (Burma)": "Myanmar", "malta": "Malta",
                   "Antigua & Barbuda": "Antigua and Barbuda", "Bosnia & Herzegovina": "Bosnia and Herzegovina",
                   "Russian Federation": "Russia", "Czech Republic": "Czechia", "Macedonia": "North Macedonia",
                   "Tonga Islands": "Tonga"}
COUNTRY_OF_NONE = {"tt": "Russia"}           # (the file of tt_RU@iqtelif names none)
# What stands after the @ in a locale's name
MODIFIERS = {"latin": "Latin letters", "cyrillic": "Cyrillic letters", "devanagari": "Devanagari letters",
             "iqtelif": "Latin letters", "abegede": "Abegede order", "valencia": "Valencian"}


def language_names(root="/"):
    """{ISO 639 code: "English"} from iso-codes (empty without it)."""
    if root not in _language_names:
        names = {}
        for rel in ISO_LANGUAGES:
            text = _read(root, rel)
            try:
                items = next(iter(json.loads(text).values())) if text else []
            except (ValueError, StopIteration, AttributeError):
                items = []
            for item in items:
                name = (item.get("common_name") or item.get("name") or "").split(";")[0].strip()
                for key in ("alpha_2", "alpha_3"):
                    if item.get(key) and name:
                        names.setdefault(item[key], name)
        _language_names[root] = names
    return _language_names[root]


def describe(lang, root="/"):
    """(language, territory): the language's plain name (iso-codes: "English",
    not the locale's own "British English"), the territory from the
    locale's LC_IDENTIFICATION."""
    info = _category(root, source_name(lang), "LC_IDENTIFICATION")
    language, territory = info.get("language", ""), info.get("territory", "")
    code = source_name(lang).split("@")[0].split("_")[0]
    language = LANGUAGE_FIXES.get(code) or language_names(root).get(code) or language
    if not language:
        base = source_name(lang).split("@")[0]
        language, _sep, territory = base.partition("_")
    language = SCRIPT_FIXES.get(source_name(lang), language)
    territory = TERRITORY_FIXES.get(territory, territory)
    if "@" in source_name(lang):
        modifier = source_name(lang).split("@", 1)[1]
        territory = ", ".join(part for part in (territory or COUNTRY_OF_NONE.get(code, ""), MODIFIERS.get(modifier, modifier))
                              if part)
    return language, territory


def locale_labels(root="/"):
    """{LANG: (language, territory)} of every supported UTF-8 locale."""
    return {lang: describe(lang, root) for lang in supported(root) if lang != "C.UTF-8"}


# Where glibc's own files say no name of the language or the country
NATIVE_FIXES = {"zh_CN": ("简体中文", "中国"), "zh_TW": ("繁體中文", "台灣"), "zh_HK": ("繁體中文", "香港"),
                "ps_AF": ("پښتو", "افغانستان"), "tr_TR": ("Türkçe", "Türkiye"), "tr_CY": ("Türkçe", "Kıbrıs"),
                "de_LI": ("Deutsch", "Liechtenstein"), "id_ID": ("Bahasa Indonesia", "Indonesia"),
                "ms_MY": ("Bahasa Melayu", "Malaysia"), "ca_ES@valencia": ("Valencià", "Espanya"),
                "eu_FR": ("Euskara", "Frantzia"), "tt_RU@iqtelif": ("Tatar tele", "Rusiä")}


def native(lang, root="/"):
    """(language, territory) as the people who speak it write them
    ("Deutsch", "Deutschland"), from the locale's LC_ADDRESS; "" for what
    the file does not say."""
    name = source_name(lang)
    fixed = NATIVE_FIXES.get(name) or NATIVE_FIXES.get(name.split("@")[0])
    if fixed:
        return fixed
    info = _category(root, name, "LC_ADDRESS")
    language, territory = info.get("lang_name", ""), info.get("country_name", "")
    if language and language[0] < "\u0530" and not language.startswith("isi"):    # Latin, Greek, Cyrillic
        language = language[0].upper() + language[1:]
    return language, territory


def native_labels(root="/"):
    """{LANG: "Deutsch (Deutschland)"} of every supported UTF-8 locale; its
    English words where the file has none of its own."""
    out = {}
    for lang in supported(root):
        if lang == "C.UTF-8":
            continue
        language, territory = native(lang, root)
        english = describe(lang, root)
        territory = territory or english[1].split(", ")[0]      # (its own letters show which writing it is)
        out[lang] = language_label((language or english[0], territory))
    return out


def language_label(names):
    language, territory = names
    return "%s (%s)" % (language, territory) if territory else language


def format_label(names):
    language, territory = names
    return "%s (%s)" % (territory, language) if territory else language


def _date(fmt, day):
    """Today in a locale's d_fmt (the common directives only); None when it
    uses one this does not know."""
    table = {"d": "%02d" % day.day, "e": "%2d" % day.day, "m": "%02d" % day.month, "Y": str(day.year),
             "y": "%02d" % (day.year % 100), "F": day.isoformat(), "D": day.strftime("%m/%d/%y"), "%": "%"}
    out, i = [], 0
    while i < len(fmt):
        if fmt[i] == "%" and i + 1 < len(fmt):
            code = fmt[i + 1]
            if code in "-_0^#" and i + 2 < len(fmt):        # glibc's flags: drop the padding
                code = fmt[i + 2]
                value = table.get(code)
                if value is None:
                    return None
                out.append(value.lstrip("0 ") or "0")
                i += 3
                continue
            value = table.get(code)
            if value is None:
                return None
            out.append(value)
            i += 2
        else:
            out.append(fmt[i])
            i += 1
    return "".join(out)


def _group(digits, sep):
    parts = []
    while len(digits) > 3:
        parts.insert(0, digits[-3:])
        digits = digits[:-3]
    parts.insert(0, digits)
    return sep.join(parts)


def format_example(lang, root="/", day=None):
    """"21/12/2026 · 1.234,56 · Rp" for the locale LANG, from its source
    file; "" when it cannot be worked out."""
    name = source_name(lang)
    parts = []
    time_info = _category(root, name, "LC_TIME")
    date = _date(time_info.get("d_fmt", ""), day or datetime.date.today()) if time_info.get("d_fmt") else None
    if date:
        parts.append(date.strip())
    numeric = _category(root, name, "LC_NUMERIC")
    if numeric.get("decimal_point"):
        parts.append(_group("1234", numeric.get("thousands_sep", "")) + numeric["decimal_point"] + "56")
    money = _category(root, name, "LC_MONETARY")
    if money.get("currency_symbol"):
        parts.append(money["currency_symbol"])
    return " · ".join(parts)


def default_format(country, langs, language="en_GB.UTF-8"):
    """The formats for COUNTRY: the language's own locale there if there is
    one, else English there, else the country's first."""
    base = language.split("_")[0]
    found = sorted(lang for lang in langs if territory_of(lang) == country and "@" not in lang)
    for want in (base, "en"):
        for lang in found:
            if lang.startswith(want + "_"):
                return lang
    return found[0] if found else language


# ------------------------------------------------------------- keyboards --
def layouts(root="/"):
    """{code: description} of the keyboard layouts ("gb": "English (UK)")."""
    return _evdev_section(root, "layout")


def variants(root="/"):
    """{layout: {variant: description}}."""
    out = {}
    for code, words in _evdev_section(root, "variant").items():
        layout, _sep, description = words.partition(": ")
        out.setdefault(layout.strip(), {})[code] = description.strip()
    return out


def _evdev_section(root, section):
    out, inside = {}, False
    for line in _read(root, EVDEV).splitlines():
        if line.startswith("! "):
            inside = line[2:].strip() == section
            continue
        if inside and line.strip():
            parts = line.split(None, 1)
            if len(parts) == 2:
                out[parts[0]] = parts[1].strip()
    return out


def keyboard_file(root="/"):
    """{KEY: value} of /etc/default/keyboard."""
    out = {}
    for line in _read(root, "etc/default/keyboard").splitlines():
        match = re.match(r'^\s*([A-Z]+)\s*=\s*"?([^"]*)"?\s*$', line)
        if match:
            out[match.group(1)] = match.group(2)
    return out


def suggested_layouts(country, current, names):
    """Layout codes worth showing first: what is in use, the country's own,
    then English (US) and English (UK)."""
    out = []
    for code in list(current) + [(country or "").lower(), "us", "gb"]:
        if code and code in names and code not in out:
            out.append(code)
    return out[:5]


def chassis_by_name(root="/"):
    """The same for a computer without SMBIOS (phones, ARM boards): what
    /etc/machine-info or the device tree calls it."""
    word = ""
    try:
        with open(os.path.join(root, "etc/machine-info")) as f:
            for line in f:
                if line.startswith("CHASSIS="):
                    word = line.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    if not word:
        try:
            with open(os.path.join(root, "sys/firmware/devicetree/base/chassis-type")) as f:
                word = f.read().strip("\0 \n")
        except (OSError, ValueError):
            pass
    return {"handset": "phone", "tablet": "tablet", "desktop": "desktop", "server": "desktop"}.get(word, "laptop")


def chassis(root="/"):
    """"laptop", "tablet", "phone" or "desktop" from the firmware's chassis type."""
    try:
        with open(os.path.join(root, "sys/class/dmi/id/chassis_type")) as f:
            kind = int(f.read().strip() or 0)
    except (OSError, ValueError):
        return chassis_by_name(root)
    if kind in (8, 9, 10, 14, 31, 32):
        return "laptop"
    if kind == 30:
        return "tablet"
    if kind in (3, 4, 5, 6, 7, 13, 15, 16, 24, 35, 36):
        return "desktop"
    return "laptop"
