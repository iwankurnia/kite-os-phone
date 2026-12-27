"""Web Apps: a page's name, start address and icons (kitewebapps/lookup.py,
fetch.py, pictures.py), from an honest site and from strangers of every bad
kind. A real server on 127.0.0.1, nothing else."""
import os
import re
import time

import pytest

pytest.importorskip("gi")
import webapps_common  # noqa: E402, F401
from kitewebapps import fetch, lookup, made, pictures, store, words  # noqa: E402
from webapps_site import SVG_OUTSIDE, Site, png  # noqa: E402


@pytest.fixture(scope="module")
def site():
    s = Site()
    yield s
    s.close()


def look(site, path, seconds=40):
    getter = fetch.Fetcher(seconds=seconds)
    return lookup.look_up(site.url(path), getter), getter


# ---- what a person types
@pytest.mark.parametrize("typed,address", [
    ("chat.example.org", "https://chat.example.org/"), ("  https://chat.example.org/a b \n", "https://chat.example.org/a%20b"),
    ("//chat.example.org/x", "https://chat.example.org/x"), ("HTTP://Chat.Example.org", "http://Chat.Example.org/"),
    ("localhost:8000", "https://localhost:8000/"), ("nas:5000/ui", "https://nas:5000/ui"),
    ("192.168.1.5", "https://192.168.1.5/"), ("http://[::1]:8080/", "http://[::1]:8080/"),
    ("münchen.de/größe", "https://xn--mnchen-3ya.de/gr%C3%B6%C3%9Fe"), ("https://app.example.org/#/home", "https://app.example.org/#/home"),
    ("app.example.org#inbox", "https://app.example.org/#inbox"), ("https://a.example/x?y=1#!/z", "https://a.example/x?y=1#!/z")])
def test_an_address(typed, address):
    assert lookup.address(typed) == address


@pytest.mark.parametrize("typed", [
    "", "   ", "foo", "foo bar", "file:///etc/passwd", "javascript:alert(1)", "mailto:a@example.org", "data:text/html,x", "ftp://a.example.org",
    "https://", "https://user:word@example.org/", "https://exa mple.org/", "https://example.org:99999/", "about:blank", "https://a\"b.example"])
def test_no_address(typed):
    with pytest.raises(fetch.Failed) as e:
        lookup.address(typed)
    assert e.value.why == fetch.ADDRESS and words.LOOK_UP[e.value.why]


# ---- an honest site
def test_the_manifest_says_the_name_the_start_and_the_colour(site):
    found, _getter = look(site, "/")
    assert (found.name, found.colour, found.blocked) == ("Chat Example", "#2E9E6B", "")
    assert found.start == site.url("/app?from=manifest") and found.scope == site.url("/")
    assert lookup.starts(found) == [found.start, site.url("/")]     # nothing but the site was typed: its own start first
    assert "Chat Example for everybody" in found.names


def test_the_best_icon_is_first_and_all_are_cropped_pictures_of_ours(site, tmp_path):
    found, getter = look(site, "/")
    icons = lookup.icons(found, str(tmp_path), getter)
    assert [i["kind"] for i in icons][:3] == ["manifest", "maskable", "touch"] and icons[0]["size"] == 512
    assert len(icons) == 5 and len({open(i["file"], "rb").read() for i in icons}) == 5   # the small one is the large one again
    from gi.repository import GdkPixbuf
    for icon in icons:
        px = GdkPixbuf.Pixbuf.new_from_file(icon["file"])
        assert (px.get_width(), px.get_height(), px.get_has_alpha()) == (256, 256, True)
        assert px.get_pixels()[3] == 0                          # the corner is outside the form


def test_a_page_without_a_manifest(site):
    assert look(site, "/refresh")[0].name == "Here after all"   # it sends the browser on by itself
    assert look(site, "/latin")[0].name == "Grüße aus Köln"
    assert lookup.short_title("(3) Inbox - Chat Example | Best of all", "app.chatexample.org") == "Chat Example"
    assert lookup.short_title("Notes – anything", "x.org") == "Notes" and lookup.short_title("", "x.org") == ""


def test_kiteos_has_drawings_of_its_own():
    assert lookup.drawn("https://web.whatsapp.com/") == "whatsapp" and lookup.drawn("https://youtube.com/x") == "youtube"
    assert lookup.drawn("https://docs.google.com/spreadsheets/u/0/") == "google-sheets" and lookup.drawn("https://example.org/") is None
    names = open(os.path.join(webapps_common.HERE, "..", "..", "artwork", "icons", "kite-icons.py")).read()
    assert [n for n in sorted(set(lookup.DRAWN.values())) if not re.search(r"(?<![\w-])%s(?![\w-])" % n, names)] == []


# ---- strangers
def test_round_and_round_ends(site):
    before = len(site.asked)
    assert look(site, "/round")[0].blocked == fetch.CIRCLES
    assert len(site.asked) - before <= fetch.TRIPS + 1


@pytest.mark.parametrize("path", ["/to-file", "/to-script"])
def test_a_redirect_out_of_the_web_is_not_followed(site, path):
    found, _getter = look(site, path)
    assert found.blocked and found.name == "localhost" and found.icons == [] and found.url == site.url(path)


def test_names_with_markup_lines_and_turned_letters(site):
    found, _getter = look(site, "/evil")
    assert "\n" not in found.name and "\u202e" not in found.name and "\x07" not in found.name and len(found.name) <= 60
    assert found.name.startswith("<b>Bank</b> Exec=rm")             # words, wherever they are shown
    assert lookup.starts(found) == [site.url("/evil")]              # start_url was another site's
    assert found.colour == ""


def test_bad_pictures_are_left_out_and_nothing_outside_is_asked_for(site, tmp_path):
    before = len(site.asked)
    found, getter = look(site, "/evil")
    started = time.monotonic()
    icons = lookup.icons(found, str(tmp_path), getter)
    assert time.monotonic() - started < 40
    asked = [p for p, _h in site.asked[before:]]
    assert "/tracker.png" not in asked and not any("passwd" in p for p in asked)
    assert "/bomb.png" in asked and "/huge.png" in asked                # they were looked at, and refused
    assert {i["size"] for i in icons} <= {1000, 180, 32}                # the SVG (without what lies outside), the site's own


def test_an_svg_shows_nothing_of_this_computer(tmp_path):
    out = str(tmp_path / "out.png")
    if pictures.apart(SVG_OUTSIDE, out) is None:
        return                                                      # refused altogether: as good
    from gi.repository import GdkPixbuf
    px = GdkPixbuf.Pixbuf.new_from_file(out)
    middle = px.get_pixels()[128 * px.get_rowstride() + 128 * 4:][:3]
    assert middle == b"\xff\xff\xff"                                # the white ground, no picture and no words


def test_pictures_by_what_they_are_not_by_name():
    assert pictures.kind_of(png(2, 2)) == "png" and pictures.kind_of(b"\xff\xd8\xff\xe0") == "jpeg"
    assert pictures.kind_of(b"<?xml version='1.0'?><svg/>") == "svg" and pictures.kind_of(b"<html><svg/></html>") is None
    assert pictures.kind_of(b"%PDF") is None and pictures.kind_of(b"") is None


def test_a_bomb_costs_little(tmp_path):
    out = str(tmp_path / "x.png")
    started = time.monotonic()
    assert pictures.apart(png(8, 8, claim=(60000, 60000)), out) is None
    assert pictures.apart(b"x" * (pictures.BYTES + 1), out) is None
    assert time.monotonic() - started < 8 and not os.path.exists(out)


@pytest.mark.parametrize("path,name", [("/large-manifest", "Large"), ("/deep", "Deep"), ("/nested", ""), ("/packed", "Packed")])
def test_too_much_of_everything(site, path, name):
    started = time.monotonic()
    found, _getter = look(site, path)
    assert time.monotonic() - started < 15
    assert not name or found.name == name


def test_a_site_on_the_internet_cannot_look_into_the_home_network(site, monkeypatch, tmp_path):
    """The page is taken for one on the internet: what it names on 127.0.0.1 is not fetched."""
    monkeypatch.setattr(fetch, "is_home", lambda host: False)
    found, getter = look(site, "/inside")
    before = len(site.asked)
    assert getter.public_only and lookup.icons(found, str(tmp_path), getter) == []
    assert site.asked[before:] == []
    monkeypatch.undo()
    found, getter = look(site, "/inside")
    lookup.icons(found, str(tmp_path), getter)
    assert "/router-secret.png" in [p for p, _h in site.asked]        # a page of the home network itself may


def test_time_is_limited(site):
    found, _getter = look(site, "/slow?30", seconds=1)
    assert found.blocked == fetch.UNREACHABLE and found.name == "localhost"


def test_refused_and_no_page(site):
    assert look(site, "/refused")[0].blocked == fetch.REFUSED and look(site, "/refused")[0].name == "localhost"
    assert look(site, "/word.pdf")[0].blocked == fetch.NOT_A_PAGE
    assert look(site, "/nothing-here")[0].blocked == fetch.REFUSED


def test_nobody_there():
    found = lookup.look_up("http://127.0.0.1:9/", fetch.Fetcher(seconds=5))
    assert found.blocked == fetch.UNREACHABLE


def test_every_failure_has_words():
    for why in (fetch.ADDRESS, fetch.UNREACHABLE, fetch.REFUSED, fetch.UNSAFE, fetch.TOO_LARGE, fetch.CIRCLES, fetch.NOT_A_PAGE):
        assert words.LOOK_UP[why].endswith((".", "org"))


def test_the_proxy_of_settings_is_used(site):
    getter = made.fetcher({"http_proxy": site.url("").rstrip("/"), "https_proxy": site.url("").rstrip("/"), "no_proxy": "inside.example"})
    before = len(site.asked)
    found = lookup.look_up("http://far.example/", getter)
    assert site.asked[before][0] == "http://far.example/"           # asked of the proxy, by the whole address
    assert getter.proxied("far.example") and not getter.proxied("inside.example") and not getter.proxied("a.inside.example")
    assert found.blocked == fetch.REFUSED                              # (this one is no real proxy)


def test_nothing_personal_goes_out(site):
    before = len(site.asked)
    look(site, "/")
    for _path, headers in site.asked[before:]:
        assert "Referer" not in headers and os.environ.get("USER", "?") not in headers["User-Agent"]


def test_the_page_that_was_typed_stays(site):
    found, _getter = look(site, "/room/7?x=1#/inbox")
    assert found.url == site.url("/room/7?x=1#/inbox") and found.name == "Chat Example"
    assert lookup.starts(found) == [found.url, site.url("/app?from=manifest")]
    assert "/room/7?x=1" in [p for p, _h in site.asked]             # what follows # is the browser's own


def test_it_asks_as_a_browser_does(site):
    """WhatsApp answers 400 to anything less."""
    before = len(site.asked)
    getter = fetch.Fetcher()
    getter.agent, getter.hints = "Engine/1", {"brands": [{"brand": "Brave", "version": "159"}], "platform": "Linux"}
    found = lookup.look_up(site.url("/"), getter)
    asked = {p: {k.lower(): v for k, v in h.items()} for p, h in site.asked[before:]}
    page, manifest = asked["/"], asked["/manifest.json"]
    assert (page["sec-fetch-mode"], page["sec-fetch-dest"], page["sec-fetch-site"], page["sec-fetch-user"]) == ("navigate", "document", "none", "?1")
    assert page["upgrade-insecure-requests"] == "1" and page["accept"].startswith("text/html") and page["accept-language"]
    assert page["user-agent"] == "Engine/1" == manifest["user-agent"]
    assert (manifest["sec-fetch-dest"], manifest["sec-fetch-site"], manifest["sec-fetch-mode"]) == ("manifest", "same-origin", "cors")
    assert "sec-ch-ua" not in page                                      # (as a browser: over https only)
    assert '"Brave";v="159"' in getter.headers("https://a.example/", fetch.PAGE)["Sec-CH-UA"]
    assert found.name and getter.headers("https://b.example/i.png", fetch.IMAGE)["Sec-Fetch-Site"] == "cross-site"


def test_well_known_services_are_called_by_their_names():
    getter = fetch.Fetcher(seconds=0)                                   # nobody can be reached
    for url, name in (("https://web.whatsapp.com/", "WhatsApp"), ("https://calendar.google.com/", "Google Calendar"), ("https://teams.microsoft.com/v2/", "Teams")):
        assert lookup.look_up(url, getter).name == name
    assert set(lookup.DRAWN.values()) - set(lookup.CALLED) <= {"chatgpt", "claude", "github", "netflix", "figma", "trello"}


def test_a_page_that_moves_on_by_itself_has_the_rules_of_a_redirect(monkeypatch):
    with pytest.raises(fetch.Failed) as e:
        fetch.Fetcher.may_go("https://a.example/", "http://a.example/")
    assert e.value.why == fetch.UNSAFE
    fetch.Fetcher.may_go("http://a.example/", "http://b.example/")


def test_a_page_on_the_internet_does_not_lead_into_the_home_network(site, monkeypatch):
    monkeypatch.setattr(fetch, "is_home", lambda host: False)
    before = len(site.asked)
    found, getter = look(site, "/refresh")
    assert getter.public_only and [p for p, _h in site.asked[before:]] == ["/refresh"] and found.blocked == fetch.REFUSED


def test_half_a_character_in_a_manifest(site):
    found = lookup.Found(site.url("/"))
    body = b'{"name": "Chat \\ud83d", "start_url": "/x\\ud83d", "icons": [{"src": "/i\\ud83d.png"}, {"src": "data:image/png,\\ud83d"}], "theme_color": "\\ud83d"}'
    assert lookup.read_manifest(found, body, site.url("/m.json"), site.url("/")) and found.names == ["Chat"]
    lookup.icons(found, "/nonexistent", fetch.Fetcher(seconds=1))


# ---- the letter
def test_a_letter_can_be_read_on_its_colour(tmp_path):
    assert pictures.colour_for("x", "#2E9E6B") == "#2E9E6B" and pictures.colour_for("x", "#FFFF00") in pictures.COLOURS
    assert pictures.colour_for("Chat") == pictures.colour_for("Chat") and pictures.colour_for("x", "red;}") in pictures.COLOURS
    out = pictures.letter("“漢字 Chat”", str(tmp_path / "a.png"))
    assert os.path.getsize(out) > 500


# ---- an app of it
def test_added_while_offline_and_looked_up_later(site, tmp_path, monkeypatch):
    webapps_common.home(tmp_path, monkeypatch)
    app = made.add(site.url("/"), looked_up=False)
    assert (app["name"], app["icon_kind"]) == ("localhost", "letter") and os.path.isfile(store.icon_of(app))
    assert made.look_again(app["id"])
    app = store.load(app["id"])
    assert (app["name"], app["icon_kind"], app["looked_up"]) == ("Chat Example", "site", True)
    assert app["url"] == site.url("/app?from=manifest")
    assert len([n for n in os.listdir(store.data_dir(app["id"])) if n.startswith("icon-")]) == 1
    assert not made.look_again(app["id"])                              # once is enough
    mine = made.add(site.url("/"), name="My own name", looked_up=False)
    made.look_again(mine["id"])
    assert store.load(mine["id"])["name"] == "My own name"
