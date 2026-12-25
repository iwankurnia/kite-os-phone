"""Passwords from and to a CSV file, as Chrome, Brave, Edge, Firefox, Bitwarden and Safari write it. No GTK."""
import csv
import io
import os
import re

from . import address, vault

LARGEST = 32 << 20
# what each column may be called, in small letters
URL, NAME, SECRET = ("url", "login_uri", "website"), ("username", "login_username", "login"), ("password", "login_password")
NOTE, KIND, CODE = ("note", "notes"), ("type",), ("login_totp", "otpauth")


class NotThis(Exception):
    """Why this file is not one, in words for the person."""


def place_from(url):
    """(host or host:port, "") for a site's address, or (None, why not). An address without encryption counts as the
    same site with it: nothing is ever filled in without."""
    url = (url or "").strip()
    if "://" not in url and "." in url and " " not in url:
        url = "https://" + url
    parts = address.split(url)
    if not parts or parts.scheme not in ("http", "https") or not parts.hostname:
        return None, "app" if url.lower().startswith(("android:", "androidapp:", "iosapp:")) else "address"
    host = parts.hostname.lower().rstrip(".")
    if not host.isascii():
        try:
            host = host.encode("idna").decode()
        except UnicodeError:
            return None, "address"
    if ":" in host:
        host = "[%s]" % host
    port = parts.port if parts.port not in (None, 80 if parts.scheme == "http" else 443) else None
    return host + (":%d" % port if port else ""), ""


def read(data):
    """BYTES of a file -> ([(place, name, secret, note)], {"app": n, "address": n, "empty": n, "codes": n, "other": n,
    "broken": n, "letters": 1 when it is not written in UTF-8, "torn": 1 when it ends in the middle})."""
    if len(data) > LARGEST:
        raise NotThis("This file is too large to be a list of passwords.")
    left = dict.fromkeys(("app", "address", "empty", "codes", "other", "broken", "letters", "torn"), 0)
    try:
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            raise NotThis("This file is damaged, or not a CSV file.") from None
        text = data.decode("cp1252", "replace")     # (a guess: nothing in the file says which letters it means)
        left["letters"] = 1
    if "\0" in text:
        raise NotThis("This is not a CSV file.")
    first = text[:4000].partition("\n")[0]
    comma = max(",;\t", key=first.count)            # (a table program has written it anew)
    lines, found = csv.reader(io.StringIO(text, newline=""), strict=False, delimiter=comma), []
    before = csv.field_size_limit(1 << 20)
    try:
        try:                                        # by the letter first: is every quotation mark where it should be, up to the end?
            for _row in csv.reader(io.StringIO(text, newline=""), strict=True, delimiter=comma):
                pass
        except csv.Error:
            left["torn"] = 1
        names = [n.strip().lower() for n in next(lines, [])]

        def column(*wanted):
            return next((names.index(w) for w in wanted if w in names), None)
        url, name, secret, note, kind, code = (column(*w) for w in (URL, NAME, SECRET, NOTE, KIND, CODE))
        if url is None or secret is None:
            raise NotThis("There are no passwords in this file. It has to be a CSV file from Chrome, Brave, Edge, Firefox, Bitwarden or Safari.")

        def cell(row, at):
            return row[at] if at is not None and at < len(row) else ""
        for row in lines:
            if not any(row):
                continue
            if kind is not None and "login_uri" in names and cell(row, kind) not in ("login", ""):
                left["other"] += 1                  # Bitwarden's cards and notes
                continue
            if not cell(row, secret):
                left["empty"] += 1
                continue
            if left["torn"] and any(c in cell(row, secret) for c in "\r\n") or "\ufffd" in cell(row, secret):
                left["broken"] += 1                 # a password of two lines: a quotation mark is missing, and it swallowed the rest
                continue
            if cell(row, code):
                left["codes"] += 1
            places, why = [], "address"
            for one in _several(cell(row, url)) if "login_uri" in names else [cell(row, url)]:     # (Bitwarden: several)
                place, reason = place_from(one)
                if place and not vault.fits(place, cell(row, secret)):
                    place, reason = None, "broken"
                if place and place not in places:
                    places.append(place)
                why = reason or why
            if not places:
                left[why] += 1
            found += [(place, cell(row, name).strip(), cell(row, secret), cell(row, note)) for place in places]
    except csv.Error:
        raise NotThis("This file is damaged, or not a CSV file.") from None
    finally:
        csv.field_size_limit(before)
    return found, left


def _several(text):
    """Bitwarden puts several addresses into one field, with commas between them, and an address may have commas."""
    return re.split(r",(?=\s*[a-z][a-z0-9+.-]*://)", text, flags=re.I) if "://" in text else text.split(",")


def write(path, logins):
    """All passwords for anybody to read, in Chrome's columns. The file is new, and its owner's alone."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            out = csv.writer(f)
            out.writerow(("name", "url", "username", "password", "note"))
            for e in sorted(logins, key=lambda e: (e["host"], e["name"])):
                out.writerow((address.shown_host(e["host"].partition(":")[0]), "https://%s/" % e["host"], e["name"], e["secret"], e["note"]))
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        os.unlink(path)
        raise
