"""Dates in words, each region in its own form: 27 December 2026, December 27, 2026, 27. Dezember 2026,
27 de diciembre de 2026, 2026年12月27日. No GTK.

    date(day)                   the whole date; DAY: a date, a datetime, a struct_time or Unix time
    date(day, short=True)       the month's short name (27 Dec 2026), for lists
    date(day, year=False)       27 December
    month(2026, 12)             December 2026, as a heading
    with_weekday(day)           Sunday 27 December, on the lock and login screens
    region_order()              "dmy", "mdy" or "ymd", as the region writes a date in figures
    region_twelve()             True where the region's clock has 12 hours

The region is the one whose formats are in use (LC_TIME; a program with GTK has it, one without it says
locale.setlocale first). Without one, and in English, ORDER decides where the day stands: Settings lets
people choose that. A region with a form of its own keeps it whatever the order of its figures is: "2026
Dezember 27" is said nowhere. The names of days and months are the C library's.
"""
import datetime
import locale
import re
import time

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")

# (whole date, day and month, month and year, with the day of the week), as Unicode's CLDR has them.
# {d} the day, {m} the month's number, {B} its name, {Y} the year, {A} the day of the week, {D} day and month.
_PLAIN = ("{d} {B} {Y}", "{d} {B}", "{B} {Y}", "{A} {D}")
_DOT = ("{d}. {B} {Y}", "{d}. {B}", "{B} {Y}", "{A} {D}")
_DOT_COMMA = _DOT[:3] + ("{A}, {D}",)
_DOT_END = ("{d}. {B} {Y}.", "{d}. {B}", "{B} {Y}.", "{A}, {D}")
_DE = ("{d} de {B} de {Y}", "{d} de {B}", "{B} de {Y}", "{A}, {D}")
_HAN = ("{Y}年{m}月{d}日", "{m}月{d}日", "{Y}年{m}月", "{D} {A}")
_R = ("{d} {B} {Y} г.", "{d} {B}", "{B} {Y} г.", "{A}, {D}")
_COMMA = _PLAIN[:3] + ("{A}, {D}",)
FORMS = {
    "de": _DOT_COMMA, "lb": _DOT_COMMA, "hsb": _DOT_COMMA, "dsb": _DOT_COMMA, "nds": _DOT_COMMA, "et": _DOT_COMMA,
    "da": _DOT, "nb": _DOT, "nn": _DOT, "no": _DOT, "fi": _DOT, "fo": _DOT, "is": _DOT, "cs": _DOT, "sk": _DOT,
    "sl": _DOT_COMMA, "hr": _DOT_END, "bs": _DOT_END, "sr": _DOT_END, "se": _DOT,
    "es": _DE, "pt": _DE, "gl": _DE, "ca": _DE, "ast": _DE,
    "ja": _HAN, "zh": _HAN, "yue": _HAN, "cmn": _HAN, "nan": _HAN, "hak": _HAN, "lzh": _HAN,
    "ko": ("{Y}년 {m}월 {d}일", "{m}월 {d}일", "{Y}년 {m}월", "{D} {A}"),
    "hu": ("{Y}. {B} {d}.", "{B} {d}.", "{Y}. {B}", "{D}, {A}"),
    "lt": ("{Y} m. {B} {d} d.", "{B} {d} d.", "{Y} m. {B}", "{D}, {A}"),
    "lv": ("{Y}. gada {d}. {B}", "{d}. {B}", "{Y}. gada {B}", "{A}, {D}"),
    "ru": _R, "bg": _R, "be": _R, "tt": _R,
    "uk": ("{d} {B} {Y} р.", "{d} {B}", "{B} {Y} р.", "{A}, {D}"),
    "vi": ("{d} tháng {m}, {Y}", "{d} tháng {m}", "Tháng {m} năm {Y}", "{A}, {D}"),
    "tr": ("{d} {B} {Y}", "{d} {B}", "{B} {Y}", "{D} {A}"), "az": ("{d} {B} {Y}", "{d} {B}", "{B} {Y}", "{D}, {A}"),
    "pl": _COMMA, "ro": _COMMA, "el": _COMMA, "mk": _COMMA, "sq": _COMMA, "id": _COMMA, "ms": _COMMA, "hi": _COMMA,
    "bn": _COMMA, "he": _COMMA, "eo": _COMMA, "af": _COMMA,
}
# English, and any region without a form above, by the order of the figures
_ORDERS = {"dmy": _PLAIN, "mdy": ("{B} {d}, {Y}", "{B} {d}", "{B} {Y}", "{A}, {D}"),
           "ymd": ("{Y} {B} {d}", "{d} {B}", "{Y} {B}", "{A} {D}")}


def _region():
    """"de" of "de_DE.UTF-8", "" for the C locale."""
    try:
        name = locale.setlocale(locale.LC_TIME) or "C"
    except locale.Error:
        name = "C"
    code = re.split("[_.@]", name)[0]
    return "" if code in ("C", "POSIX") else code


def _form(order):
    code = _region()
    if code in FORMS:
        return FORMS[code]
    order = order or region_order()
    if order == "ymd" == region_order():
        # year first is how the region writes figures (2026-12-07); its words are December 7, 2026 in
        # Canada's English, and begin with the day elsewhere (Persian)
        order = "mdy" if code == "en" else "dmy"
    return _ORDERS.get(order, _PLAIN)


def _day(day):
    if isinstance(day, (int, float)):
        day = time.localtime(day)
    return datetime.date(*day[:3]) if isinstance(day, tuple) else day


def _name(code, day, fallback):
    try:
        return day.strftime(code).strip() or fallback
    except (ValueError, UnicodeError):
        return fallback


def _write(form, day, short=False, alone=False):
    # the month on its own: in a date some languages bend its name (Russian "декабря" for "декабрь")
    code = "%b" if short else "%OB" if alone else "%B"
    name = _name(code, day, MONTHS[day.month - 1][:3 if short else None])
    return form.format(d=day.day, m=day.month, B=name, Y=day.year, A="{A}", D="{D}")


def date(day, order=None, short=False, year=True):
    return _write(_form(order)[0 if year else 1], _day(day), short)


def month(year, number, order=None, short=False):
    text = _write(_form(order)[2], datetime.date(year, number, 1), short, alone=True)
    return text[:1].upper() + text[1:]


def weekday(day):
    """"Sunday", in the region's language."""
    day = _day(day)
    return _name("%A", day, DAYS[day.weekday()])


def with_weekday(day, order=None):
    day = _day(day)
    form = _form(order)
    text = form[3].replace("{D}", _write(form[1], day)).replace("{A}", weekday(day))
    return text[:1].upper() + text[1:]


def _langinfo(name):
    try:
        return locale.nl_langinfo(getattr(locale, name)) if _region() else ""
    except (AttributeError, ValueError, UnicodeError):
        return ""


def order_of(form):
    """"dmy", "mdy" or "ymd" of a date's strftime form; "dmy" for one nobody can tell."""
    form = re.sub("%[-_0^#EO]+", "%", form or "")
    for code, plain in (("%b", "%m"), ("%B", "%m"), ("%h", "%m"), ("%e", "%d"), ("%y", "%Y"), ("%F", "%Y-%m-%d"),
                        ("%D", "%m/%d/%Y")):
        form = form.replace(code, plain)
    places = {letter: form.find("%" + code) for letter, code in (("d", "d"), ("m", "m"), ("y", "Y"))}
    if min(places.values()) < 0:
        return "dmy"
    order = "".join(sorted(places, key=places.get))
    return order if order in _ORDERS else "dmy"


def twelve_in(form):
    """A time's strftime form has 12 hours."""
    return bool(re.search("%[-_0^#EO]*[IlrpP]", form or ""))


def region_order():
    return order_of(_langinfo("D_FMT"))


def region_twelve():
    return twelve_in(_langinfo("T_FMT"))
