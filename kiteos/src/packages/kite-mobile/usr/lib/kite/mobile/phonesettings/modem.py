"""The SIM card and the mobile network, as ModemManager and NetworkManager tell
it: numbers into words. No GTK, no D-Bus (tests/mobile/test_system.py)."""
import os
import xml.etree.ElementTree as ElementTree

NAME = "org.freedesktop.ModemManager1"
ROOT = "/org/freedesktop/ModemManager1"
MODEM = NAME + ".Modem"
GPP = MODEM + ".Modem3gpp"
SIM = NAME + ".Sim"
PROVIDERS = "/usr/share/mobile-broadband-provider-info/serviceproviders.xml"

# MMModemState, MMModemLock, MMModem3gppRegistrationState, MMModemMode
FAILED, LOCKED, DISABLED = -1, 2, 3
PIN, PIN2, PUK, PUK2 = 2, 3, 4, 5
HOME, SEARCHING, DENIED, ROAMING, EMERGENCY = 1, 2, 3, 5, 8
ON_NETWORK = (1, 5, 6, 7, 9, 10)
ABROAD = (5, 7, 10)
MODES = ((2, "2G"), (4, "3G"), (8, "4G"), (16, "5G"))
ANY = 0xFFFFFFFF
SIM_LOCK = 1                    # MMModem3gppFacility: the PIN is asked for
TECHNOLOGIES = ((1 << 15, "5G"), (1 << 14, "4G"), (0x3fe0, "3G"), (0x1e, "2G"))


def technology(modem):
    value = modem.get("AccessTechnologies", 0)
    return next((name for bits, name in TECHNOLOGIES if value & bits), "")


def signal(modem):
    """0 to 100."""
    quality = modem.get("SignalQuality") or (0, False)
    return int(quality[0]) if isinstance(quality, (tuple, list)) else int(quality)


def signal_icon(modem, gpp):
    if gpp.get("RegistrationState") not in ON_NETWORK:
        return "network-cellular-offline-symbolic"
    percent = signal(modem)
    for floor, name in ((75, "excellent"), (50, "good"), (25, "ok"), (1, "weak")):
        if percent >= floor:
            return "network-cellular-signal-%s-symbolic" % name
    return "network-cellular-signal-none-symbolic"


def lock_of(modem):
    """"pin", "puk", "other" or ""."""
    lock = modem.get("UnlockRequired", 1)
    if modem.get("State") != LOCKED and lock not in (PIN, PUK):
        return ""
    return {PIN: "pin", PUK: "puk"}.get(lock, "" if lock in (0, 1, PIN2, PUK2) else "other")


def tries(modem, lock):
    """How often a code may still be wrong, or None."""
    return (modem.get("UnlockRetries") or {}).get({"pin": PIN, "puk": PUK}.get(lock))


def tries_words(left, lock="pin"):
    if left is None:
        return ""
    count = "One try left." if left == 1 else "%d tries left." % left
    if lock == "pin":
        return count + " After that, the card needs its PUK code from your mobile provider."
    return count + " After that, the card cannot be used any more: ask your mobile provider for help."


def state(modem, gpp, flight=False):
    """(short word, sentence with what to do) for the page's first card."""
    if flight:
        return "Aeroplane mode", "Turn aeroplane mode off to use the mobile network."
    if not modem:
        return "No modem", "The phone's modem is not ready. It may still be starting; if this stays, restart the phone."
    lock = lock_of(modem)
    if lock == "pin":
        return "SIM card locked", "Enter its PIN to use calls, texts and mobile data."
    if lock == "puk":
        return "SIM card blocked", "The PIN was wrong too often. Your mobile provider has the PUK that opens it."
    if lock:
        return "SIM card locked", "KiteOS cannot open this lock. Ask your mobile provider."
    now = modem.get("State", FAILED)
    if now == FAILED:
        why = modem.get("StateFailedReason", 0)
        if why == 2:
            return "No SIM card", "Put one in to call, text and use mobile data."
        if why == 3:
            return "SIM card does not answer", "Take it out and put it in again."
        return "Modem does not work", "Restart the phone. If that does not help, see Settings › Troubleshoot."
    registration = gpp.get("RegistrationState", 4)
    if registration in ON_NETWORK:
        name = gpp.get("OperatorName") or "Mobile network"
        strength = signal(modem)
        words = "good signal" if strength >= 50 else "fair signal" if strength >= 25 else "weak signal"
        parts = [technology(modem), words, "roaming" if registration in ABROAD else ""]
        words = ", ".join(p for p in parts if p)
        return name, words[:1].upper() + words[1:]
    if registration == DENIED:
        return "Not allowed", "The network refuses this SIM card. Ask your mobile provider."
    if registration == EMERGENCY:
        return "Emergency calls only", "Your mobile provider has no network here."
    if now <= 5 or registration in (0, SEARCHING):
        return "Looking for a network", "This can take a minute."
    return "No network", "There is no coverage here. Try another place."


def short_state(modem, gpp):
    """For the list of Settings."""
    return state(modem, gpp)[0]


# ----------------------------------------------------------- network type --
def modes_words(allowed, preferred=0):
    """(allowed, preferred) of ModemManager as words."""
    if allowed in (0, ANY):
        return "Automatic"
    names = [name for bit, name in MODES if allowed & bit]
    best = next((name for bit, name in reversed(MODES) if allowed & bit), "")
    if len(names) == 1:
        return "%s only" % names[0]
    first = next((name for bit, name in MODES if preferred & bit), "")
    return "%s, else %s" % (first or best, ", ".join(n for n in reversed(names) if n != (first or best)))


def mode_choices(supported):
    """[("allowed preferred", words, second line)], the newest first. SUPPORTED is
    ModemManager's list of (allowed, preferred)."""
    out = {}
    for allowed, preferred in supported or ():
        if not allowed:
            continue
        newest = max((bit for bit, _n in MODES if allowed & bit), default=0)
        key = "%d %d" % (allowed, preferred)
        line = "" if allowed == ANY or allowed & 2 else \
            "Calls only where there is 3G, and many countries have none any more" if allowed & 4 else \
            "No calls, not even in an emergency: KiteOS cannot call over 4G yet"
        words = modes_words(allowed, preferred)
        if words not in [o[1] for o in out.values()]:
            out[key] = (newest, words, line, bin(allowed & 31).count("1"), preferred)
    found = sorted(out.items(), key=lambda i: (-i[1][3], -(i[1][4] or i[1][0])))
    return [(key, words, line) if line else (key, words) for key, (_n, words, line, _c, _p) in found]


# ---------------------------------------------------------- access points --
def read_apns(operator, path=PROVIDERS):
    """[{"name", "apn", "user", "password"}] for internet from the providers' list for
    OPERATOR ("26201": country and network code). [] without the list."""
    if not operator or len(operator) < 5 or not os.path.isfile(path):
        return []
    country, network = operator[:3], operator[3:]
    out = []
    try:
        for _event, provider in ElementTree.iterparse(path):
            if provider.tag != "provider":
                continue
            ids = {(n.get("mcc"), n.get("mnc")) for n in provider.iter("network-id")}
            if (country, network) in ids:
                for apn in provider.iter("apn"):
                    uses = {u.get("type") for u in apn.findall("usage")}
                    if uses and "internet" not in uses:
                        continue
                    out.append({"name": (apn.findtext("name") or provider.findtext("name") or "").strip(),
                                "apn": apn.get("value") or "", "user": (apn.findtext("username") or "").strip(),
                                "password": (apn.findtext("password") or "").strip()})
            provider.clear()
    except (ElementTree.ParseError, OSError):
        return []
    seen, only = set(), []
    for apn in out:
        if apn["apn"] and (apn["apn"], apn["user"]) not in seen:
            seen.add((apn["apn"], apn["user"]))
            only.append(apn)
    return only


def network_names(codes, path=PROVIDERS):
    """{code: name} for those of CODES ("51010") that the providers' list knows. This phone's modem finds networks by their
    numbers only. A country with several names for one number has the first."""
    wanted, out = {(c[:3], c[3:]): c for c in codes if len(c) >= 5}, {}
    if not wanted or not os.path.isfile(path):
        return out
    try:
        for _event, provider in ElementTree.iterparse(path):
            if provider.tag != "provider":
                continue
            name = (provider.findtext("name") or "").strip()
            for ident in provider.iter("network-id"):
                code = wanted.get((ident.get("mcc"), ident.get("mnc")))
                if code and name:
                    out.setdefault(code, name)
            provider.clear()
    except (ElementTree.ParseError, OSError):
        pass
    return out


def check_apn(form):
    apn = (form.get("apn") or "").strip()
    if not apn:
        return "Type the access point's name. Your mobile provider knows it."
    if any(c.isspace() for c in apn) or len(apn) > 100:
        return "An access point's name has no spaces and at most 100 letters."
    return ""


def check_pin(text, what="PIN"):
    if not text:
        return ""
    if not (text.isascii() and text.isdigit()):         # "²" and Arabic digits are digits too, but not to a SIM card
        return "A %s has digits only." % what
    if what == "PUK":
        return "" if len(text) == 8 else "A PUK has 8 digits."
    return "" if 4 <= len(text) <= 8 else "A PIN has 4 to 8 digits."
