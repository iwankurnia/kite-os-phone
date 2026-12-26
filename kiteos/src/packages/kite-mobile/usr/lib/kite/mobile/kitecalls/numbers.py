"""Telephone numbers: one form for all the ways one is written, so that a caller
is found in the contacts and texts stand in one conversation.

    canonical("0812-3456-7890", "ID")  -> "+6281234567890"
    same("+62 812 3456 7890", "081234567890", "ID") -> True
    pretty("+6281234567890", "ID")     -> "0812 3456 7890"

Short numbers, names ("TELKOMSEL") and codes (*123#) stay what they are. REGION
is where a number without a country code is from: the SIM's network."""
import re
import unicodedata

# ISO letters -> (country code, what is put before a number at home, before one abroad, mobile country codes)
COUNTRIES = {
    "ID": ("62", "0", ("001", "007", "008", "01017"), (510,)), "MY": ("60", "0", ("00",), (502,)),
    "SG": ("65", "", ("000", "001", "002", "008"), (525,)), "TH": ("66", "0", ("001", "007", "008", "009"), (520,)),
    "PH": ("63", "0", ("00",), (515,)), "VN": ("84", "0", ("00",), (452,)), "TL": ("670", "", ("00",), (514,)),
    "BN": ("673", "", ("00",), (528,)), "KH": ("855", "0", ("001", "007", "008"), (456,)),
    "MM": ("95", "0", ("00",), (414,)), "LA": ("856", "0", ("00",), (457,)), "PG": ("675", "", ("00",), (537,)),
    "IN": ("91", "0", ("00",), (404, 405, 406)), "PK": ("92", "0", ("00",), (410,)), "BD": ("880", "0", ("00",), (470,)),
    "LK": ("94", "0", ("00",), (413,)), "NP": ("977", "0", ("00",), (429,)), "CN": ("86", "0", ("00",), (460, 461)),
    "HK": ("852", "", ("001",), (454,)), "MO": ("853", "", ("00",), (455,)), "TW": ("886", "0", ("002",), (466,)),
    "JP": ("81", "0", ("010",), (440, 441)), "KR": ("82", "0", ("001", "002"), (450,)),
    "AU": ("61", "0", ("0011",), (505,)), "NZ": ("64", "0", ("00",), (530,)),
    "SA": ("966", "0", ("00",), (420,)), "AE": ("971", "0", ("00",), (424, 430, 431)), "QA": ("974", "", ("00",), (427,)),
    "KW": ("965", "", ("00",), (419,)), "BH": ("973", "", ("00",), (426,)), "OM": ("968", "", ("00",), (422,)),
    "JO": ("962", "0", ("00",), (416,)), "EG": ("20", "0", ("00",), (602,)), "TR": ("90", "0", ("00",), (286,)),
    "IL": ("972", "0", ("00",), (425,)), "IR": ("98", "0", ("00",), (432,)),
    "GB": ("44", "0", ("00",), (234, 235)), "IE": ("353", "0", ("00",), (272,)), "DE": ("49", "0", ("00",), (262,)),
    "FR": ("33", "0", ("00",), (208,)), "NL": ("31", "0", ("00",), (204,)), "BE": ("32", "0", ("00",), (206,)),
    "LU": ("352", "", ("00",), (270,)), "CH": ("41", "0", ("00",), (228,)), "AT": ("43", "0", ("00",), (232,)),
    "IT": ("39", "", ("00",), (222,)), "ES": ("34", "", ("00",), (214,)), "PT": ("351", "", ("00",), (268,)),
    "SE": ("46", "0", ("00",), (240,)), "NO": ("47", "", ("00",), (242,)), "DK": ("45", "", ("00",), (238,)),
    "FI": ("358", "0", ("00",), (244,)), "PL": ("48", "", ("00",), (260,)), "CZ": ("420", "", ("00",), (230,)),
    "SK": ("421", "0", ("00",), (231,)), "HU": ("36", "06", ("00",), (216,)), "RO": ("40", "0", ("00",), (226,)),
    "GR": ("30", "", ("00",), (202,)), "UA": ("380", "0", ("00",), (255,)), "RU": ("7", "8", ("810",), (250,)),
    "US": ("1", "1", ("011",), (310, 311, 312, 313, 316)), "CA": ("1", "1", ("011",), (302,)),
    "MX": ("52", "", ("00",), (334,)), "BR": ("55", "0", ("00",), (724,)), "AR": ("54", "0", ("00",), (722,)),
    "ZA": ("27", "0", ("00",), (655,)), "NG": ("234", "0", ("009",), (621,)), "KE": ("254", "0", ("000",), (639,)),
}
NAMES = {"ID": "Indonesia", "MY": "Malaysia", "SG": "Singapore", "TH": "Thailand", "PH": "Philippines", "VN": "Vietnam",
         "TL": "Timor-Leste", "BN": "Brunei", "KH": "Cambodia", "MM": "Myanmar", "LA": "Laos", "PG": "Papua New Guinea",
         "IN": "India", "PK": "Pakistan", "BD": "Bangladesh", "LK": "Sri Lanka", "NP": "Nepal", "CN": "China",
         "HK": "Hong Kong", "MO": "Macau", "TW": "Taiwan", "JP": "Japan", "KR": "South Korea", "AU": "Australia",
         "NZ": "New Zealand", "SA": "Saudi Arabia", "AE": "United Arab Emirates", "QA": "Qatar", "KW": "Kuwait",
         "BH": "Bahrain", "OM": "Oman", "JO": "Jordan", "EG": "Egypt", "TR": "Turkey", "IL": "Israel", "IR": "Iran",
         "GB": "United Kingdom", "IE": "Ireland", "DE": "Germany", "FR": "France", "NL": "Netherlands", "BE": "Belgium",
         "LU": "Luxembourg", "CH": "Switzerland", "AT": "Austria", "IT": "Italy", "ES": "Spain", "PT": "Portugal",
         "SE": "Sweden", "NO": "Norway", "DK": "Denmark", "FI": "Finland", "PL": "Poland", "CZ": "Czechia",
         "SK": "Slovakia", "HU": "Hungary", "RO": "Romania", "GR": "Greece", "UA": "Ukraine", "RU": "Russia",
         "US": "United States", "CA": "Canada", "MX": "Mexico", "BR": "Brazil", "AR": "Argentina",
         "ZA": "South Africa", "NG": "Nigeria", "KE": "Kenya"}
DEFAULT = "ID"
_CODES = sorted({c[0] for c in COUNTRIES.values()}, key=len, reverse=True)
SHORT = 6                       # digits; a number this short is a service, not somebody's
TAIL = 8                        # as many last digits decide when one of two numbers does not say its country
_DIAL = re.compile(r"[+]?[0-9*#]+")
# What comes after the number itself: an extension, or keys to press once somebody answers
_AFTER = re.compile(r"(?<=\d)[\s)]*(?:[,;]|(?:ext(?:ension|n)?|x|int|w|p)\b\.?|x(?=\s*\d))", re.I)


def region_of(operator):
    """ISO letters for a network's code ("51010"), or None."""
    mcc = int(operator[:3]) if operator and operator[:3].isdigit() else 0
    return next((iso for iso, c in COUNTRIES.items() if mcc in c[3]), None)


def clean(text):
    """What a person typed or pasted, as the digits to dial: other scripts'
    digits become ours, letters and marks go. A "+" only counts in front, and an
    extension ("ext. 12", ",12") is no part of the number."""
    out = []
    for c in _AFTER.split(unicodedata.normalize("NFKC", str(text or "")), maxsplit=1)[0]:
        if c in "*#":
            out.append(c)
        elif c == "+" and not out:
            out.append(c)
        elif c.isdigit():
            value = unicodedata.digit(c, None)
            if value is not None:
                out.append(str(value))
    return "".join(out)


def is_number(text):
    """Digits with the usual marks between them, not a name a text can come from."""
    text = str(text or "").strip()
    return bool(text) and not any(c.isalpha() for c in text) and any(c.isdigit() for c in text)


def is_code(text):
    """A code for the network, such as *123#: it is sent, not called."""
    text = clean(text)
    return len(text) > 2 and text[0] in "*#" and text[-1] == "#"


def canonical(text, region=DEFAULT):
    if not is_number(text):
        return " ".join(str(text or "").split()).upper()
    number = clean(text.replace("(0)", "") if "+" in text else text)
    if "*" in number or "#" in number:
        return number
    code, trunk, abroad, _mcc = COUNTRIES.get(region) or COUNTRIES[DEFAULT]
    if number.startswith("+"):
        if trunk and number.startswith("+" + code + trunk) and region not in ("IT", "US", "CA", "RU"):
            return "+" + code + number[1 + len(code) + len(trunk):]
        return number
    if len(number) <= SHORT:
        return number
    for prefix in sorted(set(abroad) | {"00"}, key=len, reverse=True):
        if number.startswith(prefix) and len(number) >= len(prefix) + 9 and number[len(prefix)] != "0":
            return "+" + number[len(prefix):]
    if trunk and number.startswith(trunk):
        return "+" + code + number[len(trunk):]
    if number.startswith(code) and len(number) >= len(code) + 9:
        return "+" + number                         # written with the country, without the plus
    if trunk and len(number) < 9:
        return number                               # a local number without its area: nobody can say whose
    return "+" + code + number


def tail(text):
    digits = re.sub(r"\D", "", canonical(text))
    return digits[-TAIL:] if len(digits) >= TAIL else digits


def same(a, b, region=DEFAULT):
    a, b = canonical(a, region), canonical(b, region)
    if a == b:
        return True
    if a.startswith("+") and b.startswith("+") or not (is_number(a) and is_number(b)):
        return False
    da, db = re.sub(r"\D", "", a), re.sub(r"\D", "", b)
    return min(len(da), len(db)) >= TAIL and da[-TAIL:] == db[-TAIL:]


def home(number, region=DEFAULT):
    """The form used at home: 0812..., or with the + when it is from elsewhere."""
    number = canonical(number, region)
    code, trunk, _abroad, _mcc = COUNTRIES.get(region) or COUNTRIES[DEFAULT]
    if number.startswith("+" + code):
        rest = number[1 + len(code):]
        return (trunk if region not in ("US", "CA") else "") + rest
    return number


def _groups(digits, first, size):
    parts = [digits[:first]] + [digits[i:i + size] for i in range(first, len(digits), size)]
    if len(parts) > 2 and len(parts[-1]) == 1:                      # never one digit alone
        last = parts.pop()
        parts[-1] += last
    return " ".join(p for p in parts if p)


def pretty(number, region=DEFAULT):
    """For reading: in groups. Names and codes as they are."""
    if not is_number(number):
        return str(number or "")
    full = canonical(number, region)
    if "*" in full or "#" in full or len(full) <= SHORT:
        return full
    code = (COUNTRIES.get(region) or COUNTRIES[DEFAULT])[0]
    if full.startswith("+" + code):
        local = home(full, region)
        if region in ("US", "CA") and len(local) == 10:
            return "(%s) %s-%s" % (local[:3], local[3:6], local[6:])
        if local.startswith("021") or local.startswith("022") or local.startswith("031") and region == "ID":
            return _groups(local, 3, 4)
        return _groups(local, 4, 4)
    if full.startswith("+"):
        other = next((c for c in _CODES if full[1:].startswith(c)), "")
        if other:
            return "+%s %s" % (other, _groups(full[1 + len(other):], 3, 4))
    return full if full.startswith("+") else _groups(full, 4, 4)


# Beside an Arabic or a Hebrew name, in whatever language the phone speaks, the groups of a number would be laid from
# right to left: "4417 0000 0812". Between these two marks (Unicode's left-to-right isolate and its end) it stays.
_APART = "\u2066%s\u2069"
_MARKS = dict.fromkeys(range(0x2066, 0x206a))


def apart(words):
    """A number for the screen, whatever stands beside it. Not for copying, dialling or comparing: plain()."""
    return _APART % words if words else ""


def plain(words):
    return words.translate(_MARKS)


def hidden(number, region=DEFAULT):
    """For a screen others can see: the ends only, "0812 ···· 4417"."""
    words = pretty(number, region)
    digits = [i for i, c in enumerate(words) if c.isdigit()]
    if len(digits) < 9:
        return words
    middle = set(digits[4:-4])
    return "".join("·" if i in middle else c for i, c in enumerate(words))


def search_forms(number, region=DEFAULT):
    """Everything a person may type to find NUMBER, digits only, one string."""
    full = canonical(number, region)
    forms = {re.sub(r"\D", "", full), re.sub(r"\D", "", home(full, region)), re.sub(r"\D", "", clean(number))}
    return " ".join(sorted(f for f in forms if f))


def typed(text, region=DEFAULT):
    """TEXT typed into a search, as digits to look for in search_forms; "" when
    it is no number."""
    if not is_number(text):
        return ""
    return re.sub(r"\D", "", clean(text))


def dialable(text):
    """What can go to the modem, or ""."""
    number = clean(text)
    return number if _DIAL.fullmatch(number) and any(c.isdigit() for c in number) and len(number) <= 40 else ""


def country(number):
    """The country's name for a number with one, or ""."""
    if not number.startswith("+"):
        return ""
    code = next((c for c in _CODES if number[1:].startswith(c)), None)
    return "" if code is None or code == "1" else next(NAMES[i] for i, c in COUNTRIES.items() if c[0] == code)
