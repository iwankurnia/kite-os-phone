"""QR codes: made by ours and found again, turned, small, pale and in the camera's own kinds of pictures; what each says; and what
a stranger's code cannot do."""
import os
import random
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mobile", "data"))
from qrcode_picture import KNOWN, image  # noqa: E402  (tests/mobile/data)

from kitecalls import vcard  # noqa: E402
from kiteqr import draw, find, words  # noqa: E402


def look(picture, **how):
    grey = picture.convert("L")
    return find.find(grey.tobytes(), grey.width, grey.height, **how)


# ---------------------------------------------------------- made and found --
@pytest.mark.parametrize("text", list(KNOWN.values()) + ["Ω日本語 😀", "x" * 1200])
def test_made_and_found_again(text):
    assert look(image(text, 4)) == [text]


def test_turned_pale_and_in_a_corner():
    from PIL import Image, ImageFilter
    code = image(KNOWN["link"], 6)
    for degrees in (90, 180, 270, 15, 40):
        assert look(code.rotate(degrees, expand=True, fillcolor=255)) == [KNOWN["link"]], degrees
    pale = Image.new("L", (1152, 864), 150)
    pale.paste(code.point(lambda p: 170 if p else 90), (700, 400))
    assert look(pale.filter(ImageFilter.GaussianBlur(1.5))) == [KNOWN["link"]]
    several = Image.new("L", (900, 450), 255)
    several.paste(image("one", 6), (20, 20))
    several.paste(image("two", 6), (500, 100))
    assert sorted(look(several)) == ["one", "two"]


@pytest.mark.parametrize("mode", ("RGB", "RGBA"))
def test_in_a_photo(tmp_path, mode):
    """330 points wide: a row of GdkPixbuf's has two bytes of filling, but the last one."""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    for size in (330, 331, 333):
        path = str(tmp_path / ("%d.png" % size))
        image(KNOWN["words"], 10).convert(mode).resize((size, size)).save(path)
        assert find.in_pixbuf(GdkPixbuf.Pixbuf.new_from_file(path)) == [KNOWN["words"]], size


def test_nothing_there():
    noise = random.Random(7).randbytes(640 * 480)
    assert find.find(noise, 640, 480) == [] == find.find(bytes(640 * 480), 640, 480)
    assert find.find(b"", 0, 0) == [] == find.find(b"\0" * 100, 640, 480) == find.find(noise, 640, 480, stride=9999)
    assert draw.points("x" * 5000) is None


def test_a_missing_library_is_no_error(monkeypatch):
    monkeypatch.setattr(find, "_library", [])
    monkeypatch.setattr(find, "LIBRARY", "libnothing-of-that-name.so")
    assert look(image("x")) == []


# ----------------------------------------------------------- what it says --
@pytest.mark.parametrize("raw, kind, title", [
    (KNOWN["link"], "link", "kite.example"), ("HTTP://Example.ORG:8080/a", "link", "example.org:8080"), ("example.org/menu", "link", "example.org"),
    ("https://bank.example@evil.example/", "link", "evil.example"), ("https://bank.example\\@evil.example/", "link", "bank.example"),
    ("https://xn--80ak6aa92e.com/", "link", "xn--80ak6aa92e.com"), ("https://аррӏе.com/", "link", "xn--80ak6aa92e.com"),
    ("https://a b.example/", "words", None), ("https:///x", "link", "x"), ("javascript:alert(1)", "words", None), ("file:///etc/passwd", "words", None),
    ("intent://x#Intent;end", "words", None), ("market://details?id=x", "words", None), ("kite-contact:1", "words", None),
    (KNOWN["wifi"], "wifi", "Kite Café"), ("WIFI:S:Open;;", "wifi", "Open"), ("WIFI:T:WPA;P:12345678;;", "words", None), ("WIFI:T:WPA;S:x;P:short;;", "words", None),
    ("WIFI:T:WPA;S:%s;P:12345678;;" % ("x" * 33), "words", None),
    (KNOWN["person"], "person", "Laras Wulandari"), ("MECARD:N:Wulandari,Laras;TEL:0855;EMAIL:l@example.org;;", "person", "Laras Wulandari"), ("MECARD:;;", "words", None),
    ("tel:+6281200004417", "call", "0812 0000 4417"), ("tel:*21*0812%23", "words", None), ("tel:*123#", "words", None), ("tel:%2A%2306%23", "words", None),
    ("SMSTO:0812:Hi there", "text", "Text to 0812"), ("sms:0812?body=Hi%20there", "text", "Text to 0812"), ("sms:*123#:x", "words", None),
    ("mailto:a@example.org?subject=Hi", "mail", "a@example.org"), ("mailto:x", "words", None), (KNOWN["pay"], "pay", "WARUNG AYU"), ("00020101", "words", None),
    ("0002010102", "words", None), ("otpauth://totp/x?secret=ABC", "key", None), ("  ", "words", None), ("\x1b[2J\u202egnp.exe", "words", "[2Jgnp.exe")])
def test_kinds(raw, kind, title):
    code = words.parse(raw)
    assert code.kind == kind, vars(code)
    assert title is None or code.title == title
    assert code.title and code.title.isprintable()


def test_whats_in_them():
    wifi = words.parse(KNOWN["wifi"])
    assert (wifi.ssid, wifi.password, wifi.security, wifi.hidden) == ("Kite Café", "paper;sky 12", "psk", False)
    assert "paper" not in str(wifi.rows)                        # it is on the screen before anybody asked
    assert words.parse("WIFI:T:WEP;S:x;P:abcde;;").security == "old" and words.parse("WIFI:T:WPA2-EAP;S:x;I:me;P:p;;").security == "company"
    pay = words.parse(KNOWN["pay"])
    assert pay.rows == [("City", "JAKARTA"), ("Amount", "Rp 25,000")]
    text = words.parse("SMSTO:0812:Hi: you")
    assert (text.number, text.words) == ("0812", "Hi: you")
    assert "secret" not in vars(words.parse("otpauth://totp/x?secret=ABC"))["title"]


def test_ours_and_back():
    for name, password, kind in (("Kite Café", "paper;sky\\ \"12:,", "psk"), ("a;b\\", "", "open"), ("x", "12345678", "sae")):
        raw = words.wifi_words(name, password, kind, True)
        code = words.parse(look(image(raw))[0])
        assert (code.ssid, code.password, code.security, code.hidden) == (name, password, kind, True)
    person = vcard.Person("Rina Example", [["Mobile", "0812-0000-4417"]], [["Home", "rina@example.org"]], note="Has my blue kite", birthday="1990-05-17",
                          photo=b"\xff" * 999, favourite=True)
    raw = words.person_words(person)
    assert "blue" not in raw and "BDAY" not in raw and "PHOTO" not in raw and "UID" not in raw and "FAVOURITE" not in raw
    code = words.parse(look(image(raw))[0])
    assert code.kind == "person" and code.title == "Rina Example" and ("Email", "rina@example.org") in code.rows


# ------------------------------------------------------------ the camera --
def pipeline(tmp_path, kind, size=(1152, 864), text=KNOWN["link"]):
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    Gst.init(None)
    path = str(tmp_path / "code.png")
    image(text, 10).convert("RGB").save(path)
    pipe = Gst.parse_launch("videotestsrc is-live=true pattern=ball ! video/x-raw,width=%d,height=%d,framerate=30/1 ! videoconvert ! gdkpixbufoverlay location=%s "
                            "offset-x=20 offset-y=20 ! videoconvert ! video/x-raw,format=%s ! tee name=t ! fakesink" % (*size, path, kind))
    pipe.set_state(Gst.State.PLAYING)
    return pipe, Gst


def spin(until, seconds=8):
    from gi.repository import GLib
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        GLib.MainContext.default().iteration(False)
        time.sleep(.005)


@pytest.mark.parametrize("kind, size", [("NV12", (2304, 1728)), ("YUY2", (1282, 962)), ("I420", (1002, 750)), ("RGB", (1001, 751)), ("BGRx", (640, 480)),
                                        ("UYVY", (640, 480))])
def test_every_kind_of_picture(tmp_path, kind, size):
    from kiteqr import look as looking
    pipe, Gst = pipeline(tmp_path, kind, size)
    seen = []
    one = looking.Looking(pipe.get_by_name("t"), seen.append)
    spin(lambda: seen and seen[-1])
    one.stop()
    pipe.set_state(Gst.State.NULL)
    assert seen and seen[-1] == [KNOWN["link"]], (kind, seen)


def test_a_few_looks_a_second_and_none_after(tmp_path, monkeypatch):
    from kiteqr import look as looking
    pipe, Gst = pipeline(tmp_path, "NV12", (640, 480))
    before = threading.active_count()
    one = looking.Looking(pipe.get_by_name("t"), lambda _f: None)
    spin(lambda: False, 2)
    assert 3 <= one.looks <= 7, one.looks                       # of sixty pictures
    # a slow phone: it rests eight times as long as a look takes
    monkeypatch.setattr(looking.find, "find", lambda *_a: time.sleep(.12) or [])
    spin(lambda: False, .5)
    slow = one.looks
    spin(lambda: False, 2)
    assert one.looks - slow <= 3
    one.stop()
    spin(lambda: threading.active_count() <= before, 3)
    done = one.looks
    spin(lambda: False, .7)
    pipe.set_state(Gst.State.NULL)
    assert one.looks <= done and threading.active_count() <= before


def test_a_broken_look_does_not_stop_the_viewfinder(tmp_path, monkeypatch):
    from kiteqr import look as looking
    monkeypatch.setattr(looking.find, "find", lambda *_a: 1 / 0)
    pipe, Gst = pipeline(tmp_path, "NV12", (640, 480))
    seen = []
    one = looking.Looking(pipe.get_by_name("t"), seen.append)
    spin(lambda: len(seen) > 1)
    one.stop()
    pipe.set_state(Gst.State.NULL)
    assert seen[:2] == [[], []]


@pytest.mark.parametrize("end, fine", [("ACTIVATED", True), ("DEACTIVATED", False)])
def test_the_phone_hears_how_the_joining_went(monkeypatch, end, fine):
    """libnm says nothing more about a connection once its client has gone; a network that was not joined is forgotten again."""
    import enum
    import gc
    import types
    import weakref

    import gi.repository
    from kiteqr import wifi, words
    states = enum.Enum("ActiveConnectionState", "ACTIVATING ACTIVATED DEACTIVATED")
    clients, forgotten, told, tell = [], [], [], []

    class Active:
        state, client = states.ACTIVATING, None

        def get_state(self):
            return self.state

        def get_connection(self):
            return types.SimpleNamespace(delete_async=lambda _cancel, _done, held: forgotten.append(1) if held is self.client() else None) if self.client() else None

        def connect(self, _what, call):
            tell.append(call)
            return 1

        def disconnect(self, _which):
            tell.clear()

    class Wifi:
        def get_access_points(self):
            return [types.SimpleNamespace(get_ssid=lambda: gi.repository.GLib.Bytes.new(b"Cafe"), get_strength=lambda: 50, get_path=lambda: "/ap",
                                          get_rsn_flags=lambda: 0)]

        def get_active_access_point(self):
            return None

    active = Active()

    class Client:
        new_async = staticmethod(lambda _cancel, ready: ready(None, None))

        @classmethod
        def new_finish(cls, _result):
            it = cls()
            clients.append(weakref.ref(it))
            return it

        def get_devices(self):
            return [Wifi()]

        def wireless_get_enabled(self):
            return True

        def add_and_activate_connection_async(self, _made, _device, _path, _cancel, begun, data):
            active.client = weakref.ref(self)
            begun(self, None, data)

        def add_and_activate_connection_finish(self, _result):
            return active
    nm = types.SimpleNamespace(Client=Client, DeviceWifi=Wifi, ActiveConnectionState=states)
    setattr(nm, "80211ApSecurityFlags", types.SimpleNamespace(KEY_MGMT_SAE=1, KEY_MGMT_PSK=2))
    monkeypatch.setattr(gi, "require_version", lambda *_a: None)
    monkeypatch.setattr(gi.repository, "NM", nm, raising=False)
    monkeypatch.setattr(wifi, "make", lambda *_a: None)
    wifi.join(words.parse("WIFI:T:WPA;S:Cafe;P:long enough;;"), lambda _words, over: told.append(over))
    gc.collect()
    assert clients[0]() is not None, "the client has gone"
    active.state = states[end]
    tell[0]()
    assert told[-1] is fine and forgotten == ([] if fine else [1])
    gc.collect()
    assert clients[0]() is None, "it stays for good"
