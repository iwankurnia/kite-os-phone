"""Emergency numbers. 112 works in every GSM network; the SIM card and the network
may name more; the rest is this list, by country.

It is used to recognise such a number and to offer it, never to dial by itself.
The numbers of the list are public knowledge (Indonesia: Kominfo's 112, and the
services' own); the test's come from KITE_EMERGENCY_TEST and replace all others,
so that no test can ever dial a real one."""
import os

from . import numbers

ALWAYS = ("112",)
NO_SIM_HELP = "Without a SIM card that works the phone tries any network in reach, but not every network takes such a call. Use another phone if one is near."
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
    # a country that has only 112 needs no line (ALWAYS)
    "BN": (("993", "Police"), ("991", "Ambulance"), ("995", "Fire")), "KH": (("117", "Police"), ("119", "Ambulance"), ("118", "Fire")),
    "MM": (("199", "Police"), ("192", "Ambulance"), ("191", "Fire")), "LA": (("1191", "Police"), ("1195", "Ambulance"), ("1190", "Fire")),
    "PG": (("112", "Police"), ("111", "Ambulance"), ("110", "Fire")),
    "PK": (("15", "Police"), ("1122", "Ambulance, rescue"), ("115", "Ambulance"), ("16", "Fire")), "BD": (("999", "Emergency"),),
    "LK": (("119", "Police"), ("1990", "Ambulance"), ("110", "Fire")), "NP": (("100", "Police"), ("102", "Ambulance"), ("101", "Fire")),
    "MO": (("999", "Emergency"),), "QA": (("999", "Emergency"),), "BH": (("999", "Emergency"),), "OM": (("9999", "Emergency"),),
    "JO": (("911", "Emergency"),), "EG": (("122", "Police"), ("123", "Ambulance"), ("180", "Fire")),
    "IL": (("100", "Police"), ("101", "Ambulance"), ("102", "Fire")), "IR": (("110", "Police"), ("115", "Ambulance"), ("125", "Fire")),
    "DE": (("112", "Ambulance, fire"), ("110", "Police")), "FR": (("112", "Emergency"), ("17", "Police"), ("15", "Ambulance"), ("18", "Fire")),
    "BE": (("112", "Emergency"), ("101", "Police")), "LU": (("112", "Emergency"), ("113", "Police")),
    "CH": (("112", "Emergency"), ("117", "Police"), ("144", "Ambulance"), ("118", "Fire")),
    "AT": (("112", "Emergency"), ("133", "Police"), ("144", "Ambulance"), ("122", "Fire")),
    "NO": (("112", "Police"), ("113", "Ambulance"), ("110", "Fire")),
    "CZ": (("112", "Emergency"), ("158", "Police"), ("155", "Ambulance"), ("150", "Fire")),
    "SK": (("112", "Emergency"), ("158", "Police"), ("155", "Ambulance"), ("150", "Fire")),
    "GR": (("112", "Emergency"), ("100", "Police"), ("166", "Ambulance"), ("199", "Fire")),
    "UA": (("112", "Emergency"), ("102", "Police"), ("103", "Ambulance"), ("101", "Fire")),
    "RU": (("112", "Emergency"), ("102", "Police"), ("103", "Ambulance"), ("101", "Fire")),
    "MX": (("911", "Emergency"),), "AR": (("911", "Emergency"), ("107", "Ambulance"), ("100", "Fire")), "KE": (("999", "Emergency"),),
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
