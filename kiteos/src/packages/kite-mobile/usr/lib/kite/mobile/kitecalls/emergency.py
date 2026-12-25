"""Emergency numbers. 112 works in every GSM network; the SIM card and the network
may name more; the rest is this list, by country.

It is used to recognise such a number and to offer it, never to dial by itself.
The numbers of the list are public knowledge (Indonesia: Kominfo's 112, and the
services' own); the test's come from KITE_EMERGENCY_TEST and replace all others,
so that no test can ever dial a real one."""
import os

from . import numbers

ALWAYS = ("112",)
BY_COUNTRY = {
    "ID": (("112", "Emergency"), ("110", "Police"), ("118", "Ambulance"), ("119", "Ambulance, health"), ("113", "Fire"),
           ("115", "Search and rescue")),
    "MY": (("999", "Emergency"), ("112", "Emergency")), "SG": (("995", "Ambulance, fire"), ("999", "Police"), ("112", "Emergency")),
    "TH": (("191", "Police"), ("1669", "Ambulance"), ("199", "Fire"), ("112", "Emergency")),
    "PH": (("911", "Emergency"), ("112", "Emergency")),
    "VN": (("113", "Police"), ("114", "Fire"), ("115", "Ambulance"), ("112", "Search and rescue")),
    "IN": (("112", "Emergency"), ("100", "Police"), ("101", "Fire"), ("108", "Ambulance")),
    "CN": (("110", "Police"), ("120", "Ambulance"), ("119", "Fire"), ("112", "Emergency")),
    "HK": (("999", "Emergency"), ("112", "Emergency")), "TW": (("110", "Police"), ("119", "Ambulance, fire"), ("112", "Emergency")),
    "JP": (("110", "Police"), ("119", "Ambulance, fire"), ("112", "Emergency")),
    "KR": (("112", "Police"), ("119", "Ambulance, fire")),
    "AU": (("000", "Emergency"), ("112", "Emergency")), "NZ": (("111", "Emergency"), ("112", "Emergency")),
    "GB": (("999", "Emergency"), ("112", "Emergency")), "IE": (("112", "Emergency"), ("999", "Emergency")),
    "US": (("911", "Emergency"), ("112", "Emergency")), "CA": (("911", "Emergency"), ("112", "Emergency")),
    "SA": (("112", "Emergency"), ("997", "Ambulance"), ("999", "Police"), ("998", "Fire")),
    "AE": (("999", "Police"), ("998", "Ambulance"), ("997", "Fire"), ("112", "Emergency")),
    "BR": (("190", "Police"), ("192", "Ambulance"), ("193", "Fire"), ("112", "Emergency")),
    "ZA": (("112", "Emergency"), ("10111", "Police"), ("10177", "Ambulance")),
}


def known(region=None, from_sim=()):
    """[(number, what it is)], what matters most first."""
    test = os.environ.get("KITE_EMERGENCY_TEST")
    if test:
        return [(n, "Emergency (test)") for n in test.split(",")]
    out = list(BY_COUNTRY.get(region or "", ()))
    for number in tuple(from_sim) + ALWAYS:
        number = numbers.clean(number)
        if number and number not in [n for n, _w in out]:
            out.append((number, "Emergency"))
    return out


def is_one(number, region=None, from_sim=()):
    number = numbers.clean(number)
    return any(number == n for n, _w in known(region, from_sim))
