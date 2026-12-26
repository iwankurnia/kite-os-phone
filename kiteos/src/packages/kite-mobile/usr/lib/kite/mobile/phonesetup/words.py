"""The first page's words in the languages it offers, and the plan of the
steps. No GTK."""
import os

LANGUAGES = (("en_GB.UTF-8", "English (United Kingdom)"), ("en_US.UTF-8", "English (US)"),
             ("id_ID.UTF-8", "Bahasa Indonesia"), ("de_DE.UTF-8", "Deutsch"), ("fr_FR.UTF-8", "Français"))
ZONES = {"GB": "Europe/London", "US": "America/New_York", "ID": "Asia/Jakarta", "DE": "Europe/Berlin", "FR": "Europe/Paris"}
HELLO = {
    "en": ("Welcome to KiteOS", "Let’s get your phone ready. It takes about five minutes.", "Start", "Accessibility",
           "Emergency call", "More languages"),
    "id": ("Selamat datang di KiteOS", "Mari siapkan ponsel Anda. Hanya butuh sekitar lima menit.", "Mulai", "Aksesibilitas",
           "Panggilan darurat", "Bahasa lainnya"),
    "de": ("Willkommen bei KiteOS", "Lass uns dein Telefon einrichten. Das dauert etwa fünf Minuten.", "Starten",
           "Bedienungshilfen", "Notruf", "Weitere Sprachen"),
    "fr": ("Bienvenue dans KiteOS", "Préparons votre téléphone. Cela prend environ cinq minutes.", "Commencer",
           "Accessibilité", "Appel d’urgence", "Autres langues"),
}

# KiteOS has no translation: said where one chooses, in the language that is chosen (docs/functions/shell.md)
ENGLISH_ONLY = {
    "id": "KiteOS sendiri masih berbahasa Inggris. Tanggal, angka, halaman web, dan banyak aplikasi mengikuti bahasa Anda.",
    "de": "KiteOS selbst spricht bisher nur Englisch. Datum, Zahlen, Webseiten und viele Apps folgen deiner Sprache.",
    "fr": "KiteOS lui-même ne parle encore qu’anglais. Les dates, les nombres, les pages web et beaucoup d’applis suivent votre langue.",
}


def english_only(language):
    """What to say under the languages; "" for English."""
    base = (language or "en")[:2]
    return "" if base == "en" else ENGLISH_ONLY.get(
        base, "KiteOS itself speaks only English so far. Dates, numbers, web pages and many apps follow your language.")


def keyboard_for(language, known=()):
    """The layout for a keyboard that somebody connects, and whose letters the one on the screen has: the country's own,
    where KiteOS has one of that name."""
    country = (language or "").split(".")[0].partition("_")[2][:2].lower()
    code = {"id": "us"}.get(country, country)
    return code if code and (code in known or not known) else "us"


def hello(language):
    return HELLO.get((language or "en")[:2], HELLO["en"])


def zone_for(language, zones=()):
    """A time zone to begin with, from the language's country."""
    country = (language or "").split(".")[0].partition("_")[2][:2].upper()
    zone = ZONES.get(country)
    return zone if zone and (not zones or zone in zones) else ""


STEPS = ("hello", "wifi", "clock", "sim", "name", "pin", "recovery", "face", "battery", "apps", "safe", "gestures")
SHOWN = 10                      # the clock is asked only when nothing else can tell the time


def wanted(step, facts):
    """Is STEP shown? FACTS: {"online", "clock_ok", "sim", "sim_done", "face",
    "finger", "extras"}. Nothing that cannot be done here is asked."""
    if step == "clock":
        return not facts.get("clock_ok")
    if step == "sim":
        return facts.get("sim") in ("missing", "pin", "puk", "failed") and not facts.get("sim_done")
    if step == "face":
        return bool(facts.get("face") or facts.get("finger"))
    if step == "recovery":                      # the home is encrypted with the PIN (kitecrypt); not where that is not installed
        return bool(facts.get("crypt"))
    if step == "apps":
        return bool(facts.get("online") and facts.get("extras"))
    return True


# Parts of KiteOS that a phone may lack: package -> the program that shows it is here
EXTRAS = {"kite-notes": "usr/lib/kite/notes/kite-notes", "kite-firewall": "usr/lib/kite/firewall/kite-firewall"}


def missing_extras(root="/"):
    """What the step "Get some apps" can offer: an image has them all, and then nobody is asked."""
    return [p for p, path in EXTRAS.items() if not os.path.exists(os.path.join(root, path))]


def number(step):
    """Which of the ten dashes at the top belongs to STEP (1 to 10)."""
    order = [s for s in STEPS if s not in ("clock", "recovery")]
    return order.index({"clock": "wifi", "recovery": "pin", "finish": "gestures"}.get(step, step)) + 1


def clock_ok(year, build=2026):
    """A phone whose battery was empty wakes in 1970; what cannot be right is asked."""
    return build <= year <= build + 15


def pin_problem(pin):
    """What is wrong with a PIN as somebody's only lock, or ""."""
    if len(pin) != 6 or not pin.isdigit():
        return "A PIN has six digits."
    steps = {(int(b) - int(a)) % 10 for a, b in zip(pin, pin[1:])}
    if steps in ({0}, {1}, {9}):
        return "That one is too easy to guess. Choose another."
    if pin[:3] == pin[3:] or pin in ("112233", "121212", "131313", "102030"):
        return "That one is too easy to guess. Choose another."
    return ""


def month_on(when, by):
    """The same day BY months on, or that month's last."""
    import calendar
    months = when.year * 12 + when.month - 1 + by
    year, month = months // 12, months % 12 + 1
    return when.replace(year=year, month=month, day=min(when.day, calendar.monthrange(year, month)[1]))
