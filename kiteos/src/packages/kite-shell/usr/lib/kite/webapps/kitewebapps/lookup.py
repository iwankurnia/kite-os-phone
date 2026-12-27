"""What a web app is called, where it starts and what icons it has: from the
page a person named, its manifest and its links. No GTK, no browser; on a
thread. Everything a site says is a stranger's: cut, counted, checked.

    address("chat.example.org")     -> "https://chat.example.org/"   (fetch.Failed when it is none)
    found = look_up(url, fetcher)   -> Found
    icons(found, folder, fetcher)   -> [{"file", "kind", "size"}], the best one first
"""
import base64
import html.parser
import json
import os
import re
from urllib.parse import unquote_to_bytes, urljoin, urlsplit

from . import fetch, pictures, share, store

PAGE, MANIFEST = 1 << 20, 1 << 20       # bytes read at most (a page's head is all that counts)
LINKS, TRIED, OFFERED = 40, 8, 6        # icons looked at in the page, fetched, offered
MOVES = 2                               # pages that send the browser on by themselves (<meta refresh>)

# What well-known services are called where their own page does not say it ("Teams (PWA)", "Google Workspace", or nothing at all)
CALLED = {
    "whatsapp": "WhatsApp", "gmail": "Gmail", "google-calendar": "Google Calendar", "google-drive": "Google Drive",
    "google-keep": "Google Keep", "google-photos": "Google Photos", "google-maps": "Google Maps", "google-docs": "Google Docs",
    "google-sheets": "Google Sheets", "google-slides": "Google Slides", "google-contacts": "Google Contacts",
    "google-chat": "Google Chat", "youtube-music": "YouTube Music", "youtube": "YouTube", "spotify": "Spotify",
    "outlook": "Outlook", "teams": "Teams", "telegram": "Telegram", "discord": "Discord", "slack": "Slack", "messenger": "Messenger",
    "instagram": "Instagram", "facebook": "Facebook", "x-twitter": "X", "linkedin": "LinkedIn", "reddit": "Reddit",
    "onedrive": "OneDrive", "element": "Element", "notion": "Notion",
}
# KiteOS's own drawings of well-known services (artwork/icons), by where they live
DRAWN = {
    "web.whatsapp.com": "whatsapp", "mail.google.com": "gmail", "calendar.google.com": "google-calendar",
    "drive.google.com": "google-drive", "keep.google.com": "google-keep", "photos.google.com": "google-photos",
    "maps.google.com": "google-maps", "www.google.com/maps": "google-maps", "docs.google.com/document": "google-docs",
    "docs.google.com/spreadsheets": "google-sheets", "docs.google.com/presentation": "google-slides",
    "contacts.google.com": "google-contacts", "chat.google.com": "google-chat", "music.youtube.com": "youtube-music",
    "www.youtube.com": "youtube", "open.spotify.com": "spotify", "outlook.live.com": "outlook",
    "outlook.office.com": "outlook", "outlook.office365.com": "outlook", "outlook.cloud.microsoft": "outlook",
    "teams.microsoft.com": "teams", "teams.live.com": "teams", "teams.cloud.microsoft": "teams", "web.telegram.org": "telegram",
    "discord.com": "discord", "app.slack.com": "slack", "chatgpt.com": "chatgpt", "claude.ai": "claude",
    "www.instagram.com": "instagram", "www.facebook.com": "facebook", "www.messenger.com": "messenger", "x.com": "x-twitter",
    "www.linkedin.com": "linkedin", "www.reddit.com": "reddit", "github.com": "github", "www.notion.so": "notion",
    "www.netflix.com": "netflix", "www.figma.com": "figma", "trello.com": "trello", "app.element.io": "element",
    "onedrive.live.com": "onedrive",
}


def drawn(url):
    """The name KiteOS's icon theme may have for the service at URL, or None (the theme is asked by who shows it)."""
    parts = urlsplit(url)
    host, first = (parts.hostname or "").lower(), "/".join(parts.path.split("/")[:2])
    return DRAWN.get(host + first) or DRAWN.get(host) or DRAWN.get("www." + host)


def address(text):
    """What a person typed or pasted as a whole address: https when nothing is said."""
    text = re.sub(r"[\r\n\t]", "", text or "").strip()
    if not text:
        raise fetch.Failed(fetch.ADDRESS, "")
    if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)", text):
        text = "https://" + text.lstrip("/")
    text = fetch.quoted(text)
    parts = urlsplit(text) if text else None
    host = parts.hostname if parts else None
    if not host or store.web_address(text) is None or not (
            "." in host or ":" in host or host == "localhost" or re.fullmatch(r"[a-z0-9-]+", host) and parts.port):
        raise fetch.Failed(fetch.ADDRESS, text)
    return text if parts.path else parts._replace(path="/").geturl()


# ------------------------------------------------------------- the page --
class _Head(html.parser.HTMLParser):
    """The head of a page: its name, its links."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.meta, self.links, self.base, self.over = "", {}, [], "", False
        self.inside, self.move = False, ""

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "title" and not self.title:
            self.inside = True
        elif tag == "base" and not self.base:
            self.base = a.get("href", "")
        elif tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name and name not in self.meta and len(self.meta) < 200:
                self.meta[name] = a.get("content", "")
            if a.get("http-equiv", "").lower() == "refresh":
                found = re.match(r"\s*(\d+)[\s;,]*url\s*=\s*['\"]?([^'\"]+)", a.get("content", ""), re.I)
                if found and int(found.group(1)[:4]) <= 5:
                    self.move = found.group(2).strip()
        elif tag == "link" and len(self.links) < LINKS:
            rel = set(a.get("rel", "").lower().split())
            if a.get("href") and rel & {"icon", "apple-touch-icon", "apple-touch-icon-precomposed", "mask-icon", "manifest",
                                        "fluid-icon"}:
                self.links.append((rel, a))
        elif tag == "body":
            self.over = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.inside = False
        elif tag == "head":
            self.over = True

    def handle_data(self, data):
        if self.inside and len(self.title) < 2000:
            self.title += data


def words_of(body, charset):
    """The text of a page: the charset the server says, else what the page says, else UTF-8."""
    if not charset:
        found = re.search(rb"<meta[^>]{0,200}charset\s*=\s*[\"']?([a-zA-Z0-9_-]{2,30})", body[:4096], re.I)
        charset = found.group(1).decode() if found else "utf-8"
    try:
        return body.decode(charset, "replace")
    except (LookupError, ValueError):
        return body.decode("utf-8", "replace")


def read_head(text):
    head = _Head()
    for at in range(0, len(text), 8192):
        try:
            head.feed(text[at:at + 8192])
        except (AssertionError, ValueError, RecursionError):
            break
        if head.over and at > 65536 or len(head.rawdata) > 262144:      # (a tag without an end)
            break
    return head


class Found:
    """What a look-up brought: url (as it was asked for), start (the address the site itself wants to start at, or ""),
    scope, name, names (others it goes by), colour, icons (addresses), blocked (why the site could not be read, or "")."""

    def __init__(self, url):
        self.start = ""
        self.url, self.scope, self.name, self.names, self.colour = url, "", "", [], ""
        self.icons, self.blocked = [], ""
        self.share = None                       # where the site takes shared words (share.py)


def host_name(url):
    """"https://chat.example.org/" -> "chat.example.org": the name when nothing else is known."""
    host = urlsplit(url).hostname or ""
    try:
        host = host.encode("ascii").decode("idna") if "xn--" in host else host
    except UnicodeError:
        pass
    return store.clean(host[4:] if host.startswith("www.") else host, 60)


def short_title(title, host=""):
    """"Inbox (3) - Chat Example | The chat" -> its shortest useful part is not known: the last part that is the host's name,
    else the first."""
    title = re.sub(r"^\(\d+\+?\)\s*", "", store.clean(title, 200))
    parts = [p.strip() for p in re.split(r"\s+[-|–—·•:]\s+|\s*\|\s*", title) if p.strip()]
    if not parts:
        return ""
    plain = re.sub(r"[^a-z0-9]", "", host.lower())
    for part in parts:
        key = re.sub(r"[^a-z0-9]", "", part.lower())
        if len(key) > 2 and key in plain:
            return store.clean(part, 60)
    return store.clean(parts[0], 60)


def _list(value, kind=dict, most=60):
    return [v for v in value[:most] if isinstance(v, kind)] if isinstance(value, list) else []


def _text(value):
    return value if isinstance(value, str) else ""


def _largest(sizes):
    """"48x48 192x192" -> 192; "any" -> 1000; else 0."""
    found = [int(a) for a, b in re.findall(r"(\d{1,5})[xX](\d{1,5})", _text(sizes)[:500])]
    return 1000 if "any" in _text(sizes).lower().split() else max(found, default=0)


def _same_site(a, b):
    a, b = urlsplit(a), urlsplit(b)
    return (a.scheme, a.hostname, a.port) == (b.scheme, b.hostname, b.port)


def read_manifest(found, body, url, page):
    """A manifest's part of FOUND. False when it is none."""
    try:
        data = json.loads(body.decode("utf-8-sig", "replace"))
    except (ValueError, RecursionError):
        return False
    if not isinstance(data, dict):
        return False
    names = [store.clean(_text(data.get(k)), 60) for k in ("short_name", "name")]
    found.names = [n for n in dict.fromkeys(names) if n] + found.names
    start = fetch.quoted(urljoin(url, _text(data.get("start_url")))) if _text(data.get("start_url")) else ""
    if start and store.web_address(start) and _same_site(start, page):
        found.start = start
        scope = fetch.quoted(urljoin(url, _text(data.get("scope")) or urljoin(start, ".")))
        if store.web_address(scope) and _same_site(scope, start) and urlsplit(start).path.startswith(urlsplit(scope).path):
            found.scope = scope
        else:
            found.scope = urljoin(start, ".")
    found.share = share.of_manifest(data, url) if _same_site(url, page) else None
    colour = _text(data.get("theme_color")) or _text(data.get("background_color"))
    if re.fullmatch(r"#[0-9a-fA-F]{6}", colour.strip()):
        found.colour = colour.strip().upper()
    for icon in _list(data.get("icons")):
        purpose = _text(icon.get("purpose")).lower().split() or ["any"]
        src = _text(icon.get("src"))
        if not src:
            continue
        size = 1000 if "svg" in _text(icon.get("type")) or urlsplit(src).path.endswith(".svg") else _largest(icon.get("sizes"))
        kind = "manifest" if "any" in purpose else "maskable" if "maskable" in purpose else "mono"
        found.icons.append((kind, size, src if src.startswith("data:") else fetch.quoted(urljoin(url, src))))
    return True


def has_a_place(url):
    """Does URL name a page of its own, not just the site?"""
    parts = urlsplit(url)
    return parts.path not in ("", "/") or bool(parts.query) or bool(parts.fragment)


def starts(found):
    """The addresses the app may start at, the one to choose first: what a person typed stays when it names a page of its
    own; else the site's own start."""
    both = [found.url, found.start] if has_a_place(found.url) else [found.start, found.url]
    return list(dict.fromkeys(u for u in both if u))


def look_up(url, fetcher):
    """Found for URL. What cannot be read leaves the host's name and no icons, and "blocked" says why; only an address
    that is none raises."""
    if store.web_address(url) is None:
        raise fetch.Failed(fetch.ADDRESS, url)
    found = Found(url)
    found.name = host_name(url)
    known = CALLED.get(drawn(url) or "")
    found.name = known or found.name
    page, head = url, None
    try:
        for _move in range(MOVES + 1):
            answer = fetcher.get(page, PAGE, fetch.PAGE, part=True)
            page = fetcher.page = answer.url
            # Before anything the page names is followed: a site on the internet does not lead into the home network.
            host = urlsplit(page).hostname or ""
            fetcher.public_only = not fetcher.proxied(host) and not fetch.is_home(host)
            if answer.kind not in ("text/html", "application/xhtml+xml", ""):
                found.blocked = fetch.NOT_A_PAGE
                break
            head = read_head(words_of(answer.body, answer.charset))
            onward = fetch.quoted(urljoin(page, head.move)) if head.move else ""
            if answer.status >= 400:
                found.blocked = fetch.REFUSED
            if not onward or store.web_address(onward) is None or onward.split("#")[0] == page:
                break
            fetcher.may_go(page, onward)
            page = onward
    except fetch.Failed as e:
        if e.why == fetch.ADDRESS:
            e = fetch.Failed(fetch.REFUSED, e.detail)
        found.blocked = e.why
        if head is None:
            return found
    if head is None or found.blocked == fetch.REFUSED:
        return found
    base = fetch.quoted(urljoin(page, head.base)) if head.base else page
    base = base if store.web_address(base) else page
    host = urlsplit(page).hostname or ""
    found.names = [store.clean(head.meta.get(k), 60) for k in ("application-name", "apple-mobile-web-app-title", "og:site_name")]
    found.names = [n for n in found.names + [short_title(head.title, host)] if n]
    colour = (head.meta.get("theme-color") or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
        found.colour = colour.upper()
    manifest = next((a["href"] for rel, a in head.links if "manifest" in rel), "")
    if manifest:
        there = fetch.quoted(urljoin(base, manifest))
        try:
            answer = fetcher.get(there, MANIFEST, fetch.MANIFEST)
            if answer.status < 400:
                read_manifest(found, answer.body, answer.url, page)
        except fetch.Failed:
            pass
    for rel, a in head.links:
        if "manifest" in rel:
            continue
        href = a["href"].strip()
        kind = "touch" if any(r.startswith("apple") for r in rel) else "mask" if "mask-icon" in rel else "link"
        size = 1000 if "svg" in a.get("type", "") or urlsplit(href).path.endswith(".svg") else \
            _largest(a.get("sizes")) or (180 if kind == "touch" else 0)
        found.icons.append((kind, size, href if href.startswith("data:") else fetch.quoted(urljoin(base, href))))
    for kind, size, path in (("touch", 180, "/apple-touch-icon.png"), ("link", 32, "/favicon.ico")):
        found.icons.append((kind, size, urljoin(page, path)))
    if known:
        found.names.insert(0, known)
    found.name = next(iter(found.names), "") or found.name
    found.names = list(dict.fromkeys(found.names + [host_name(page)]))
    return found


# ------------------------------------------------------------ the icons --
RANK = {"manifest": 0, "touch": 1, "maskable": 1, "link": 2, "mask": 5, "mono": 6}


def _worth(icon):
    """To sort by: the best kind that is large enough for the desktop first."""
    kind, size, _url = icon
    return (0 if size >= 128 else 1 if size >= 64 else 2, RANK.get(kind, 9), -min(size, 512))


def _data(url):
    """The bytes of a data: address, small ones only."""
    head, _, rest = url[5:].partition(",")
    if len(rest) > 1 << 20:
        return b""
    try:
        raw = unquote_to_bytes(rest)
        return base64.b64decode(raw, validate=False) if head.endswith(";base64") else raw
    except ValueError:
        return b""


def icons(found, folder, fetcher, stop=lambda: False):
    """The site's icons as PNG files in FOLDER, the best first; those that cannot be read are left out."""
    import hashlib
    out, seen, tried = [], set(), 0
    for kind, size, url in sorted(dict.fromkeys(found.icons), key=_worth):
        if len(out) >= OFFERED or tried >= TRIED or stop():
            break
        if kind == "mono" or url in seen or (kind == "mask" and out):
            continue                        # a drawing for a panel in one colour
        seen.add(url)
        tried += 1
        if url.startswith("data:"):
            raw = _data(url)
        else:
            try:
                answer = fetcher.get(url, pictures.BYTES)
            except fetch.Failed:
                continue
            raw = answer.body if answer.status < 400 else b""
        file = os.path.join(folder, "found-%d.png" % len(out))
        what = pictures.apart(raw, file)
        if what is None:
            continue
        with open(file, "rb") as f:
            print_ = hashlib.sha256(f.read()).digest()
        if print_ in seen:
            os.unlink(file)
            continue
        seen.add(print_)
        real = 1000 if what["kind"] == "svg" else min(what["width"], what["height"])
        out.append({"file": file, "kind": kind, "size": real})
    out.sort(key=lambda i: _worth((i["kind"], i["size"], "")))
    return out
