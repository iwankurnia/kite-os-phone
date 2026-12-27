"""A small, careful HTTP client for looking a web app up: it reads a page and
its icons, for a person who has typed the address, and trusts nothing it gets.

Limits: http and https only, TRIPS redirects, so many bytes (also after
unpacking), a time for each request and one for the whole look-up. Cookies are
kept for the look-up only (some sites go round in circles without). What a
site on the internet names inside the home network (a router's pages) is not
fetched, unless the page itself is there. The proxy of Settings > Network is
used. No GTK; on a thread.
"""
import http.client
import http.cookiejar
import ipaddress
import socket
import ssl
import time
import urllib.error
import urllib.request
import zlib
from urllib.parse import urljoin, urlsplit

from . import store

# The address is asked for as the browser asks when a person opens it: some sites (WhatsApp) answer "400" to anything
# less, and others give a page for old browsers. AGENT is what is said when the browser itself has not said who it is yet.
AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
PAGE, MANIFEST, IMAGE = "document", "manifest", "image"
ACCEPT = {PAGE: "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
          MANIFEST: "application/manifest+json,application/json;q=0.9,*/*;q=0.8",
          IMAGE: "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8"}
TRIPS = 8
EACH, ALL = 12, 40              # seconds: one request, a whole look-up

# what went wrong, for words.py
ADDRESS, UNREACHABLE, REFUSED, UNSAFE, TOO_LARGE, CIRCLES, NOT_A_PAGE = (
    "address", "unreachable", "refused", "unsafe", "too-large", "circles", "not-a-page")


class Failed(Exception):
    def __init__(self, why, detail=""):
        super().__init__(why, detail)
        self.why, self.detail = why, str(detail)[:200]


class Answer:
    __slots__ = ("url", "status", "kind", "charset", "body")

    def __init__(self, url, status, kind, charset, body):
        self.url, self.status, self.kind, self.charset, self.body = url, status, kind, charset, body


def is_private(address):
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return not ip.is_global


class _NoTurn(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_more):
        return None                     # each step is looked at by get()


def _guarded(base, fetcher):
    """BASE, a connection class, that looks at whom it has reached before it says anything."""
    class Connection(base):
        def connect(self):
            super().connect()
            if fetcher.public_only and not fetcher.proxied(self.host):
                try:
                    there = self.sock.getpeername()[0]
                except (OSError, AttributeError, IndexError):
                    return
                if is_private(str(there)):
                    self.close()
                    raise Failed(REFUSED, "inside the home network")
    return Connection


class Fetcher:
    """One look-up's requests. PROXIES: {"http": "http://host:port", ...} (kiteproxy.env(), or None: none)."""

    def __init__(self, proxies=None, bypass=(), clock=time.monotonic, seconds=ALL):
        self.clock, self.end = clock, clock() + seconds
        self.proxies, self.bypass = proxies or {}, tuple(bypass)
        self.agent, self.hints, self.page = AGENT, {}, ""       # what brave.learn() says; and the page the rest belongs to
        self.public_only = False        # set once the page itself is known to be on the internet
        me = self

        class Http(urllib.request.HTTPHandler):
            def http_open(self, request):
                return self.do_open(_guarded(http.client.HTTPConnection, me), request)

        class Https(urllib.request.HTTPSHandler):
            def https_open(self, request):
                return self.do_open(_guarded(http.client.HTTPSConnection, me), request, context=me.context)
        self.context = ssl.create_default_context()
        self.jar = http.cookiejar.CookieJar()
        self.direct = urllib.request.build_opener(urllib.request.ProxyHandler({}), Http, Https, _NoTurn,
                                                  urllib.request.HTTPCookieProcessor(self.jar))
        self.through = urllib.request.build_opener(urllib.request.ProxyHandler(self.proxies), Http, Https, _NoTurn,
                                                   urllib.request.HTTPCookieProcessor(self.jar)) if self.proxies else None

    def proxied(self, host):
        """Does HOST go through the proxy? (Then the connection's other end is the proxy's.)"""
        if not self.proxies:
            return False
        host = (host or "").lower().strip("[]")
        proxies = {urlsplit(p).hostname for p in self.proxies.values()}
        return host in proxies or not any(host == b.lower() or host.endswith("." + b.lower().lstrip(".")) for b in self.bypass)

    def headers(self, url, what):
        """Those of a browser that opens a page (WHAT: PAGE), or that fetches a page's manifest or picture."""
        head = {"User-Agent": self.agent, "Accept": ACCEPT[what], "Accept-Encoding": "gzip", "Accept-Language": language()}
        brands = self.hints.get("brands") or []
        if brands and urlsplit(url).scheme == "https":
            head.update({"Sec-CH-UA": ", ".join('"%s";v="%s"' % (b.get("brand"), b.get("version")) for b in brands),
                         "Sec-CH-UA-Mobile": "?0", "Sec-CH-UA-Platform": '"%s"' % (self.hints.get("platform") or "Linux")})
        if what == PAGE:
            head.update({"Upgrade-Insecure-Requests": "1", "Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-User": "?1",
                         "Sec-Fetch-Dest": "document"})
        else:
            a, b = urlsplit(self.page), urlsplit(url)
            here = (a.scheme, a.netloc) == (b.scheme, b.netloc)
            head.update({"Sec-Fetch-Site": "same-origin" if here else "cross-site", "Sec-Fetch-Dest": what,
                         "Sec-Fetch-Mode": "cors" if what == MANIFEST else "no-cors"})
        return head

    def get(self, url, most, what=IMAGE, part=False):
        """An Answer, after redirects. MOST bytes; WHAT it is asked for as; PART: the first MOST bytes are enough."""
        url = url.split("#")[0]
        for _trip in range(TRIPS + 1):
            if store.web_address(url) is None:
                raise Failed(ADDRESS, url)
            left = self.end - self.clock()
            if left <= 0:
                raise Failed(UNREACHABLE, "it took too long")
            status, headers, body = self._one(url, most, what, part, min(EACH, left))
            if status in (301, 302, 303, 307, 308) and headers.get("Location"):
                there = urljoin(url, headers["Location"].strip().encode("latin-1", "replace").decode("utf-8", "replace"))
                there = quoted(there.split("#")[0])
                self.may_go(url, there)
                url = there
                continue
            kind = headers.get_content_type() if headers.get("Content-Type") else ""
            return Answer(url, status, kind, headers.get_content_charset() or "", body)
        raise Failed(CIRCLES, url)

    @staticmethod
    def may_go(here, there):
        """A site may send one on (a redirect, a page that moves on by itself), but not from a safe address to an unsafe one."""
        if urlsplit(here).scheme == "https" and urlsplit(there).scheme == "http":
            raise Failed(UNSAFE, "it leads from a safe address to an unsafe one")

    def _one(self, url, most, what, part, seconds):
        request = urllib.request.Request(url, headers=self.headers(url, what))
        opener = self.through if self.through and self.proxied(urlsplit(url).hostname) else self.direct
        end = self.clock() + seconds
        try:
            try:
                answer = opener.open(request, timeout=seconds)
            except urllib.error.HTTPError as e:
                answer = e
            with answer:
                body = self._read(answer, most, part, end)
                return answer.status, answer.headers, body
        except Failed:
            raise
        except urllib.error.URLError as e:
            if isinstance(e.reason, Failed):
                raise e.reason
            raise Failed(UNSAFE if isinstance(e.reason, ssl.SSLCertVerificationError) else UNREACHABLE, e.reason)
        except (OSError, http.client.HTTPException, ValueError, UnicodeError) as e:
            raise Failed(UNREACHABLE, e)

    def _read(self, answer, most, part, end):
        packed = (answer.headers.get("Content-Encoding") or "").lower() == "gzip"
        length = answer.headers.get("Content-Length") or ""
        if not part and length.isdigit() and int(length) > most:
            raise Failed(TOO_LARGE, length)
        out, opened = bytearray(), zlib.decompressobj(16 + zlib.MAX_WBITS) if packed else None
        while len(out) <= most:
            if self.clock() > end:
                raise Failed(UNREACHABLE, "it took too long")
            piece = answer.read1(1 << 16)
            if not piece:
                break
            if opened is not None:
                try:
                    piece = opened.decompress(piece, most + 1 - len(out))
                except zlib.error as e:
                    raise Failed(UNREACHABLE, e)
            out += piece
        if len(out) > most:
            if not part:
                raise Failed(TOO_LARGE, "")
            del out[most:]
        return bytes(out)


def quoted(url):
    """An address as a site or a person may write it (spaces, accents in it) as it goes over the wire, "#..." and all."""
    from urllib.parse import quote, urlunsplit
    try:
        p = urlsplit(url)
        host = p.netloc
        if any(ord(c) > 127 for c in host):
            host = host.encode("idna").decode()
        return urlunsplit((p.scheme, host, quote(p.path, safe="/%:@!$&'()*+,;=~-._"), quote(p.query, safe="/%:@!$&'()*+,;=~-._?"),
                           quote(p.fragment, safe="/%:@!$&'()*+,;=~-._?#")))
    except (ValueError, UnicodeError):
        return ""


def language():
    import os
    name = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").split(".")[0]
    name = name.replace("_", "-")
    return "%s,%s;q=0.8,en;q=0.5" % (name, name.split("-")[0]) if name[:2].isalpha() and name not in ("C", "POSIX") else "en"


def is_home(host):
    """Is HOST a name or number inside the home network? (Asks the names' server.)"""
    try:
        return all(is_private(a[4][0]) for a in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP))
    except (OSError, UnicodeError):
        return False


