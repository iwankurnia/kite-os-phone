"""Web addresses: what was typed, what is shown, what is taken out of a link.

No GTK and no WebKit here, so that every rule has a plain test.
"""
import ipaddress
import re
import unicodedata
import urllib.parse as up

SEARCH = {
    "DuckDuckGo": "https://duckduckgo.com/?q=%s",
    "Brave Search": "https://search.brave.com/search?q=%s",
    "Startpage": "https://www.startpage.com/sp/search?query=%s",
    "Google": "https://www.google.com/search?q=%s",
    "Bing": "https://www.bing.com/search?q=%s",
}
DEFAULT_SEARCH = "DuckDuckGo"

# What only says where a click came from. Names of one meaning only: "ref" or
# "source" are left alone, many sites need them.
TRACKING = frozenset("""
fbclid gclid gclsrc dclid gbraid wbraid msclkid twclid ttclid igshid igsh yclid ysclid _openstat mc_eid mc_cid
_hsenc _hsmi __hssc __hstc __hsfp hsctatracking mkt_tok oly_anon_id oly_enc_id vero_id vero_conv wickedid
rb_clickid s_cid ml_subscriber ml_subscriber_hash irclickid epik srsltid __s guce_referrer guce_referrer_sig
_branch_match_id _branch_referrer cx_click cx_recsorder ck_subscriber_id unicorn_click_id li_fat_id sscid
""".split())
TRACKING_START = ("utm_", "hsa_", "pk_campaign", "pk_kwd", "mtm_", "matomo_")

# Pages that only pass a visitor on, and the field that says where to.
PASS_ON = (
    (r"(www\.)?google\.[a-z.]{2,6}", "/url", ("q", "url")),
    (r"(l|lm|www)\.facebook\.com", "/l.php", ("u",)),
    (r"l\.instagram\.com", "/", ("u",)),
    (r"l\.messenger\.com", "/l.php", ("u",)),
    (r"(www\.|m\.)?youtube\.com", "/redirect", ("q",)),
    (r"out\.reddit\.com", "", ("url",)),
    (r"(www\.)?duckduckgo\.com", "/l/", ("uddg",)),
    (r"t\.umblr\.com", "/redirect", ("z",)),
    (r"steamcommunity\.com", "/linkfilter", ("url", "u")),
    (r"vk\.com", "/away.php", ("to",)),
    (r"click\.linksynergy\.com", "", ("murl",)),
    (r"slack-redir\.net", "/link", ("url",)),
    (r"exit\.sc", "", ("url",)),
)

_HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)*[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.?$", re.I)


def split(url):
    """urlsplit that never raises; None for what is no address."""
    try:
        parts = up.urlsplit(url)
        parts.port                                      # raises for a wrong one
        return parts
    except (ValueError, TypeError):
        return None


def host_of(url):
    """The host behind an address; of a blob: (a page's own making) the site that made it."""
    parts = split((url or "").removeprefix("blob:"))
    return (parts.hostname or "").lower() if parts else ""


def place_of(url):
    """What an answer such as "may use the camera" is kept for: the host, and its port when that is not the usual
    one. Another port can be another server."""
    parts = split((url or "").removeprefix("blob:"))
    if not parts or not parts.hostname:
        return ""
    usual = {"https": 443, "http": 80}.get(parts.scheme)
    return parts.hostname.lower() + (":%d" % parts.port if parts.port and parts.port != usual else "")


def goes_on(before, now):
    """Is the page at NOW still that of BEFORE's server, and as safe? What somebody has typed goes back to nobody else."""
    old, new = split(before or ""), split(now)
    return bool(old and new) and place_of(before) == place_of(now) and new.scheme in (old.scheme, "https")


def without_login(url):
    """The address without a name and password in it, as it is written down."""
    parts = split(url)
    if not parts or "@" not in parts.netloc:
        return url
    return up.urlunsplit(parts._replace(netloc=parts.netloc.rpartition("@")[2]))


def is_local(host):
    """In the house, not on the internet: no HTTPS can be expected there."""
    host = host.strip("[]").rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local", ".lan", ".home.arpa", ".internal")):
        return True
    try:
        return not ipaddress.ip_address(host.split("%")[0]).is_global
    except ValueError:
        return "." not in host


def _looks_like_host(text):
    host = re.split(r"[/?#]", text, maxsplit=1)[0]
    if "@" in host or not host:
        return False
    name, _, port = host.partition(":") if not host.startswith("[") else (host.split("]")[0] + "]", "", "")
    if port and not port.isdigit():
        return False
    if name.startswith("["):
        try:
            ipaddress.ip_address(name.strip("[]"))
            return True
        except ValueError:
            return False
    if name == "localhost":
        return True
    try:
        ascii_name = name.encode("idna").decode() if not name.isascii() else name
    except UnicodeError:
        return False
    if not _HOST.match(ascii_name):
        return False
    try:
        ipaddress.ip_address(ascii_name)
        return True
    except ValueError:
        pass
    last = ascii_name.rstrip(".").rsplit(".", 1)
    # "3.14" and "1.5" are numbers, "readme.md" could be either: a last part of
    # letters is taken for a site, as other browsers do.
    return len(last) == 2 and (last[1].isalpha() or last[1].startswith("xn--"))


def from_typed(text, search=SEARCH[DEFAULT_SEARCH]):
    """The address for what was typed or pasted: itself, or a search for it.
    Only http and https can be typed: javascript: and data: in the address bar
    are how people are talked into attacking themselves."""
    text = "".join(c for c in text if c.isprintable() or c == " ").strip()
    if not text:
        return ""
    match = re.match(r"^([a-z][a-z0-9+.-]*):(.*)$", text, re.I | re.S)
    if match and match[1].lower() in ("http", "https"):
        parts = split(text)
        if parts and parts.hostname and " " not in text:
            return text
    if " " not in text and _looks_like_host(text):
        host = re.split(r"[/?#]", text, maxsplit=1)[0]
        name = host.split("]")[0] if host.startswith("[") else host.partition(":")[0]
        return ("http://" if is_local(name) else "https://") + text
    return search.replace("%s", up.quote_plus(text))


def _script(char):
    try:
        return unicodedata.name(char).split(" ")[0]
    except ValueError:
        return "?"


# Latin letters that look like another one.
_LATIN_TRAPS = frozenset("ıȷɑɡɩʟɴʀʏɪɢʜʙᴀᴄᴅᴇᴊᴋᴍᴏᴘᴛᴜᴠᴡᴢłđħŧƅƨƽɋʋꞌ")
_EAST_ASIA = {"CJK", "HIRAGANA", "KATAKANA", "KATAKANA-HIRAGANA", "BOPOMOFO", "HANGUL"}
_LOOKS_LATIN = {"CYRILLIC", "GREEK", "ARMENIAN", "GEORGIAN", "CHEROKEE", "LISU", "COPTIC", "GLAGOLITIC", "DESERET"}


def _safe_label(label, tld):
    letters = [c for c in label if not (c.isascii() and (c.isdigit() or c == "-"))]
    if any(unicodedata.category(c) not in ("Ll", "Lo", "Lm", "Mn", "Mc", "Nd") for c in letters):
        return False
    scripts = {_script(c) for c in letters if unicodedata.category(c) != "Mn"}
    if "?" in scripts:
        return False
    if scripts <= {"LATIN"}:
        return not any(c in _LATIN_TRAPS or ord(c) > 0x17F for c in letters)
    if scripts <= _EAST_ASIA:
        return True
    if len(scripts) != 1:
        return False                    # two alphabets in one word
    # A whole word of letters that look Latin is only shown under an ending in the same alphabet.
    return not (scripts & _LOOKS_LATIN) or (bool(tld) and {_script(c) for c in tld} == scripts)


def shown_host(host):
    """A host name for people. International names are shown as such only when
    they cannot be mistaken for another; else as the wire has them (xn--)."""
    host = host.lower().rstrip(".")
    labels = host.split(".")
    decoded = []
    for label in labels:
        if label.startswith("xn--"):
            try:
                word = label.encode("ascii").decode("idna")
                decoded.append(word if word.encode("idna").decode() == label else label)
            except UnicodeError:
                decoded.append(label)
        else:
            decoded.append(label)
    tld = decoded[-1] if not decoded[-1].isascii() else ""
    return ".".join(new if new == old or _safe_label(new, tld) else old for old, new in zip(labels, decoded))


def shown(url, site=None):
    """(before, important, after) for the address bar: the important part is
    the site that decides who is behind the page (site: its registrable name,
    from the engine's public suffix list). Never the user name in front of it."""
    parts = split(url or "")
    if not parts or not parts.scheme:
        return "", "", url or ""
    if parts.scheme == "blob" and host_of(url):
        return shown(url[5:], site)[:2] + ("",)
    if parts.scheme not in ("http", "https"):
        return "", parts.scheme + ":", safe_text(up.unquote(url[len(parts.scheme) + 1:]))[:200] if parts.scheme != "blob" else ""
    host = parts.hostname or ""
    full = shown_host(host) if ":" not in host else "[%s]" % host
    try:
        port = ":%d" % parts.port if parts.port else ""
    except ValueError:
        port = ""
    important = shown_host(site) if site else full
    before = full[:-len(important)] if full.endswith(important) else ""
    if not before and full != important:
        important = full
    rest = parts.path + ("?" + parts.query if parts.query else "")
    return before, important + port, "" if rest == "/" else safe_text(rest)


def safe_text(text):
    """Text from a page or an address with nothing in it that turns the line
    around, hides or breaks it (right-to-left marks, zero-width, newlines).
    The joiner stays: many scripts and emoji need it."""
    def one(c):
        kind = unicodedata.category(c)
        if kind == "Cf" and c != "\u200d":
            return "\ufffd"
        return " " if kind in ("Cc", "Co", "Cs", "Zl", "Zp") else c
    return "".join(map(one, text))


def cleaned(url):
    """The address without what follows people from site to site, and without
    the stop in between; the same string when there is nothing to do."""
    for _ in range(3):
        passed = passed_on(url)
        if not passed:
            break
        url = passed
    parts = split(url)
    if not parts or parts.scheme not in ("http", "https") or not parts.query:
        return url
    kept = [piece for piece in parts.query.split("&")
            if not _is_tracking(up.unquote_plus(piece.partition("=")[0]).lower())]
    query = "&".join(kept)
    return url if query == parts.query else up.urlunsplit(parts._replace(query=query))


def _is_tracking(name):
    return name in TRACKING or name.startswith(TRACKING_START)


def passed_on(url):
    """Where a page that only passes a visitor on leads to, or None."""
    parts = split(url)
    if not parts or parts.scheme not in ("http", "https") or not parts.query:
        return None
    host = (parts.hostname or "").lower()
    for pattern, path, names in PASS_ON:
        if re.fullmatch(pattern, host) and (not path or parts.path.rstrip("/") == path.rstrip("/")):
            fields = dict(up.parse_qsl(parts.query))
            for name in names:
                target = split(fields.get(name, ""))
                if target and target.scheme in ("http", "https") and target.hostname and "." in target.hostname:
                    return fields[name]
    return None


def secure(url):
    """The https form of an http address that can have one, else None."""
    parts = split(url)
    if not parts or parts.scheme != "http" or not parts.hostname or is_local(parts.hostname) or parts.port not in (None, 80):
        return None
    host = parts.hostname if ":" not in parts.hostname else "[%s]" % parts.hostname
    return up.urlunsplit(("https", host, parts.path or "/", parts.query, parts.fragment))


def file_name(suggested, url=""):
    """A name for a download: no folder, nothing hidden, no trick with the
    direction of the text, a sensible length with its ending kept."""
    name = safe_text(suggested or up.unquote((split(url) or split("")).path.rsplit("/", 1)[-1]) or "download")
    name = re.sub(r"[\x00-\x1f/\\:*?\"<>|\ufffd]", "_", name).strip(" .") or "download"
    stem, dot, ending = name.rpartition(".")
    if dot and len(ending) <= 10:
        while len((stem + dot + ending).encode()) > 200:
            stem = stem[:-1]
        return stem + dot + ending
    while len(name.encode()) > 200:
        name = name[:-1]
    return name
