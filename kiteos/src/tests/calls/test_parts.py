"""Numbers, words, vCards and the two files: no bus, no clock of its own."""
import array
import json
import math
import os
import sqlite3
import time
import wave

import pytest
from kitecalls import conf, contacts, emergency, numbers, simcard, store, texts, tones, vcard


# ---------------------------------------------------------------- numbers --
@pytest.mark.parametrize("text", ["0812-0000-4417", "+62 812 0000 4417", "6281200004417", "0062 81200004417", "001 62 81200004417",
                                  "+62 (0)812 0000 4417", "(0812) 0000.4417", "٠٨١٢٠٠٠٠٤٤١٧", "＋６２ ８１２ ００００ ４４１７"])
def test_one_number_many_ways(text):
    assert numbers.canonical(text, "ID") == "+6281200004417"
    assert numbers.same(text, "081200004417", "ID")


@pytest.mark.parametrize("text, region, full", [
    ("9123 4567", "SG", "+6591234567"), ("07700 900123", "GB", "+447700900123"), ("(202) 555-0123", "US", "+12025550123"),
    ("1 202 555 0123", "US", "+12025550123"), ("0412 345 678", "AU", "+61412345678"), ("06 5550123", "HU", "+365550123"),
    ("1500", "ID", "1500"), ("112", "ID", "112"), ("*123#", "ID", "*123#"), ("Telkomsel", "ID", "TELKOMSEL"), ("5550123", "ID", "5550123"),
    ("", "ID", ""), (None, "ID", "")])
def test_canonical(text, region, full):
    assert numbers.canonical(text, region) == full


def test_different_numbers_stay_different():
    assert not numbers.same("+6281200004417", "+6581200004417")         # another country
    assert not numbers.same("081200004417", "081200004418")
    assert not numbers.same("1500", "+6281200001500")
    assert not numbers.same("BANK A", "BANK B")
    assert not numbers.same("", "")  or numbers.canonical("") == ""


def test_shown():
    assert numbers.pretty("+6281200004417", "ID") == "0812 0000 4417"
    assert numbers.pretty("+6281200004417", "SG") == "+62 812 0000 4417"
    assert numbers.hidden("+6281200004417", "ID") == "0812 ···· 4417"
    assert numbers.pretty("BANK KITE", "ID") == "BANK KITE"
    assert all(numbers.pretty("+62812000044171"[:n], "ID") for n in range(2, 16))


@pytest.mark.parametrize("line", ["محمد, %s", "%s · محمد", "רינה (%s)", "Text to محمد, %s", "%s"])
@pytest.mark.parametrize("rtl", [False, True])
def test_a_number_beside_an_arabic_name(line, rtl):
    """The digits as they are laid out, from left to right on the screen."""
    import gi
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo
    number = "+62 812 0000 4417"
    context = PangoCairo.FontMap.get_default().create_context()
    context.set_base_dir(Pango.Direction.RTL if rtl else Pango.Direction.LTR)
    layout = Pango.Layout(context)

    def seen(words):
        layout.set_text(words, -1)
        places = [(layout.index_to_pos(len(words[:i].encode())).x, c) for i, c in enumerate(words) if c.isdigit() or c == "+"]
        return "".join(c for _x, c in sorted(places))
    assert seen(line % numbers.apart(number)) == number.replace(" ", "")
    if line == "محمد, %s":
        assert seen(line % number) != number.replace(" ", "")           # what it is good for
    assert numbers.plain(numbers.apart(number)) == number and numbers.apart("") == ""


def test_dialable():
    for text in ("021 555 0100 ext 12", "0215550100,12", "021 555 0100 x12", "0215550100;12", "(021) 555 0100 Ext. 12"):
        assert numbers.dialable(text) == "0215550100", text         # not the number with 12 behind it
    assert numbers.dialable("0812 0000-4417") == "081200004417"
    assert numbers.dialable("Rina") == "" == numbers.dialable("") == numbers.dialable("+") == numbers.dialable("1" * 41)
    assert numbers.is_code("*123#") and numbers.is_code("*#06#") and not numbers.is_code("*21") and not numbers.is_code("#")


def test_emergency(monkeypatch):
    monkeypatch.delenv("KITE_EMERGENCY_TEST", raising=False)
    assert emergency.is_one("112", "ID") and emergency.is_one("112", None) and emergency.is_one("1 1 0", "ID")
    assert emergency.is_one("199", "ID", ["199"]) and not emergency.is_one("199", "ID")
    assert not emergency.is_one("0112", "ID") and not emergency.is_one("1121", "ID") and not emergency.is_one("+62112", "ID")
    monkeypatch.setenv("KITE_EMERGENCY_TEST", "000999")
    assert emergency.is_one("000999") and not emergency.is_one("112", "ID")


# ------------------------------------------------------------------ texts --
def test_emergency_abroad(monkeypatch):
    """Each country that Settings offers has its own numbers: the pad on the lock takes no other."""
    from kitecalls import emergency, numbers
    monkeypatch.delenv("KITE_EMERGENCY_TEST", raising=False)
    assert emergency.is_one("911", "MX") and emergency.is_one("110", "DE") and emergency.is_one("119", "LK")
    for region in emergency.BY_COUNTRY:
        assert region in numbers.COUNTRIES
        assert all(what and len(number) <= 6 for number, what in emergency.known(region)), region


def test_twelve_hours(monkeypatch):
    from kitecalls import conf
    import time
    monkeypatch.setenv("TZ", "Asia/Jakarta")
    time.tzset()
    assert conf.clock(1767250800) == "14:00"
    monkeypatch.setattr(conf, "twelve", lambda: True)
    assert [conf.clock(1767250800 + h * 3600) for h in (0, 10, 22)] == ["2:00 pm", "12:00 am", "12:00 pm"]


def test_parts():
    assert texts.parts("") == (1, 160) and texts.parts("a" * 160) == (1, 0) and texts.parts("a" * 161)[0] == 2
    assert texts.parts("€" * 80) == (1, 0) and texts.parts("é" * 160)[0] == 1
    assert texts.parts("ş") == (1, 69) and texts.parts("😀" * 35) == (1, 0) and texts.parts("😀" * 36)[0] == 2
    assert texts.plain_marks("It’s “fine” …") == "It's \"fine\" ..."
    assert texts.plain_marks("It’s 😀") == "It’s 😀"            # it is long anyway: leave the good marks


@pytest.mark.parametrize("text, code", [
    ("Your code is 482913. Never share it.", "482913"), ("Kode OTP Anda: 4821", "4821"), ("G-123456 is your verification code", "123456"),
    ("123 456 is your login code", "123456"), ("Kode verifikasi 8821, berlaku s/d 25/12/2026", "8821"),
    ("You paid Rp 150000 at Kite Shop, code of the shop 77120", "77120"), ("Call me at 081200004417, code word kite", None),
    ("Lunch at 1230?", None), ("Your package 88213345 is on its way", None), ("The code", None), ("", None),
    ("Password: 99120. Rp150.000 due", "99120")])
def test_code(text, code):
    assert texts.code(text) == code


def test_links():
    assert [a for _s, _e, a in texts.links("See https://kite.example/a?b=1. Or kite.co.id/x, not me@kite.com!")] == [
        "https://kite.example/a?b=1", "http://kite.co.id/x"]
    assert texts.links("v1.2.3 at 10.30") == []
    assert texts.host("https://bank.example@evil.example/login") == "evil.example"


@pytest.mark.parametrize("address, place", [
    ("http://evil.example\\@bank.example/x", "evil.example"), ("https://evil.example#@bank.example", "evil.example"),
    ("http://evil.example?@bank.example", "evil.example"), ("http:///evil.example/a", "evil.example"), ("https://%65vil.example/", "evil.example"),
    ("https://b\u0430nk.example/", "xn--bnk-6cd.example"), ("https://bank.example:8443/x", "bank.example:8443"),
    ("https://evil.example\u3002bank.example.evil", "evil.example.bank.example.evil")])
def test_the_place_a_browser_would_go_to(address, place):
    assert texts.host(address) == place


def test_links_end_where_nothing_can_be_seen():
    found = [a for _s, _e, a in texts.links("http://bank.example/\u202egnp.exe and kite.co.id\u200b.evil.com, http://\u202ex")]
    assert found == ["http://bank.example/", "http://kite.co.id", "http://evil.com"]


def test_a_message_without_words():
    assert texts.readable("Hi", b"x") == ("Hi", False)
    assert "MMS" in texts.readable("", b"\x01\x06\x22application/vnd.wap.mms-message\0")[0]
    assert texts.readable("", b"\x05\x01")[1] and texts.readable("  ")[1]


# ----------------------------------------------------------------- vCards --
OLD_PHONE = """BEGIN:VCARD\r
VERSION:2.1\r
N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Le=C3=B3n;Am=C3=A9lie;;;\r
TEL;CELL;PREF:0812-0000-4417\r
TEL;WORK:021 5550123\r
NOTE;ENCODING=QUOTED-PRINTABLE:one=0D=0A=\r
two\r
END:VCARD\r
"""


def test_vcard_of_an_old_phone():
    one, = vcard.read(OLD_PHONE)
    assert (one.name, one.phones) == ("Amélie León", [["Mobile", "0812-0000-4417"], ["Work", "021 5550123"]])
    assert one.note == "one\ntwo"


def test_vcard_there_and_back():
    one = vcard.Person("Ayu, S.Kom; \\ x", [["Mobile", "+6281200004417"]], [["Work", "ayu@example.org"]], org="Kite, Ltd", note="a\nb" + "é" * 90,
                       birthday="--05-17", groups=["Family", "A,B"], favourite=True, photo=b"\xff\xd8\xff" + bytes(range(256)))
    one.extra = ["X-ANDROID-CUSTOM:something;1"]
    text = vcard.write(one)
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    two, = vcard.read(text)
    for name in ("uid", "name", "phones", "emails", "org", "note", "birthday", "groups", "favourite", "photo", "extra"):
        assert getattr(two, name) == getattr(one, name), name


def test_vcard_that_means_harm():
    # a line of its own through a line break of the old kind, odd character sets, a photo in 200,000 lines
    for coding in ("idna", "undefined", "unicode_escape", "utf-8"):
        one, = vcard.read("BEGIN:VCARD\nVERSION:2.1\nFN;CHARSET=%s;ENCODING=QUOTED-PRINTABLE:Ayu=0DEND:VCARD=0DTEL:1500\nEND:VCARD" % coding)
        again, = vcard.read(vcard.write(one))
        assert again.name == one.name and again.phones == []
    began = time.monotonic()
    one, = vcard.read("BEGIN:VCARD\r\nFN:Big\r\nPHOTO;ENCODING=b:/9j/\r\n" + (" " + "A" * 74 + "\r\n") * 200000 + "END:VCARD")
    assert len(one.photo) > 10_000_000 and time.monotonic() - began < 10
    one, = vcard.read("BEGIN:VCARD\nFN:Many\n" + "X-A:b\n" * 5000 + "END:VCARD")
    assert len(one.extra) == vcard.LINES
    huge = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + (30000).to_bytes(4, "big") * 2 + b"\x08\x02\0\0\0"
    assert contacts.small_photo(huge) == b""


def test_vcard_rubbish():
    assert vcard.read(b"\x00\xff\xfe" * 50) == [] == vcard.read("") == vcard.read("BEGIN:VCARD\nEND:VCARD")
    assert vcard.read("BEGIN:VCARD\nFN:Half") == []
    broken, = vcard.read("BEGIN:VCARD\nTEL\nFN:Ok\nPHOTO;ENCODING=b:%%%\nPHOTO;VALUE=uri:http://example.org/x.jpg\nBDAY:soon\nEND:VCARD")
    assert broken.name == "Ok" and broken.photo == b"" and broken.birthday == ""


# --------------------------------------------------------------- contacts --
@pytest.fixture
def people(tmp_path):
    book = contacts.Contacts(str(tmp_path / "contacts.db"), "ID")
    book.save_all([vcard.Person("Rina", [["Mobile", "0812-0000-4417"]], favourite=True), vcard.Person("Amélie León", [["Home", "+62 813 0000 1111"]]),
                   vcard.Person("Dad", [["Mobile", "+62 811 0000 2222"], ["Work", "021 5550123"]], groups=["Family"]),
                   vcard.Person("", [], [["Home", "x@example.org"]]), vcard.Person("7-Eleven", [["Main", "1500"]])])
    return book


def names(rows):
    return [r["name"] for r in rows]


def test_people(people):
    assert names(people.rows()) == ["Amélie León", "Dad", "Rina", "x@example.org", "7-Eleven"]
    assert people.who("+6281200004417")["name"] == "Rina" == people.who("081200004417")["name"]
    assert people.who("0215550123")["label"] == "Work" and people.who("1500")["name"] == "7-Eleven"
    assert people.who("+6581200004417") is None and people.who("") is None and people.who("1501") is None
    assert names(people.search("leon")) == ["Amélie León"] == names(people.search("AME le")) == names(people.search("+62 813"))
    assert names(people.search("0813")) == ["Amélie León"] == names(people.search("813 0000 1"))
    assert people.search("%") == [] == people.search("zzz") == people.search(" ")
    assert names(people.in_group("Family")) == ["Dad"] and people.groups() == [("Family", 1)]
    assert oct(os.stat(people.file).st_mode & 0o777) == "0o600"


def test_people_go_and_come_back(people):
    uid = people.who("081200004417")["uid"]
    people.delete([uid])
    assert people.who("081200004417") is None and "Rina" not in names(people.rows()) and people.get(uid) is None
    people.put_back([uid])
    assert people.get(uid).favourite
    people.delete([uid])
    people.purge(older=-1)
    people.put_back([uid])
    assert people.get(uid) is None


def test_import_twice_doubles_nobody(people):
    text = "".join(vcard.write(p) for p in (vcard.Person("Rina", [["Mobile", "+62 812 0000 4417"], ["Work", "0217770000"]]),
                                            vcard.Person("Budi", [["Mobile", "0855 0000 1"]])))
    assert people.take_in(text) == (1, 1)
    assert people.take_in(text) == (0, 0)
    assert [n for _l, n in people.get(people.who("081200004417")["uid"]).phones] == ["0812-0000-4417", "0217770000"]
    assert len(vcard.read(people.export())) == people.count() == 6


def test_duplicates_and_merge(people):
    people.save(vcard.Person("Dad mobile", [["Mobile", "0811 0000 2222"]], note="old phone"))
    pair, = people.duplicates()
    keep, gone = people.merge(pair)
    assert keep.name == "Dad" and keep.note == "old phone" and len(gone) == 1 and people.duplicates() == []


def test_another_sim_another_country(people):
    people.set_region("SG")
    assert people.who("+6281300001111")["name"] == "Amélie León"


# ------------------------------------------------------------------ store --
@pytest.fixture
def book(tmp_path):
    return store.Store(str(tmp_path / "phone.db"))


def test_a_text_is_kept_once(book):
    row, thread, new = book.add_in("+6281200004417", "Hi", 5, "1.7|/SMS/1")
    assert new and book.add_in("+6281200004417", "Hi", 5, "1.7|/SMS/1") == (row, thread, False)
    assert book.seen_before("081200004417", "Hi", 5, "1.9") == row and book.seen_before("081200004417", "Hi", 6, "1.9") is None
    book.forgotten(row)
    assert book.seen_before("081200004417", "Hi", 5, "1.9") is None     # the same words sent again are a new text
    assert book.thread("0812 0000 4417") == thread
    assert oct(os.stat(book.file).st_mode & 0o777) == "0o600"


def test_names_of_texts_that_come_again(book):
    """The bus gives out its names anew after a restart of the phone."""
    row, _t, _n = book.add_in("+6281200004417", "Hi", 5, "abc:1.2|/SMS/1")
    other, _t, new = book.add_in("BANK", "Something else", 9, "abc:1.2|/SMS/1")
    assert new and other != row and book.text(row)["text"] == "Hi"
    book.add_in("081200000001", "Early", 7, "abc:1.25|/SMS/1")
    assert book.seen_before("081200000001", "Early", 7, "abc:1.2") is not None      # 1.25 is no part of 1.2
    line, _t, _n = book.add_in("081200000002", "A part is missing", 11, "abc:1.2|/SMS/7", "part")
    assert book.part_of("081200000002", 11, "abc:1.9") == line and book.part_of("081200000002", 12, "abc:1.9") is None
    assert book.part_of("081200000002", 11, "abc:1.2") is None


def test_damage_while_it_is_open(book):
    book.add_in("081200000001", "Before", 5)
    assert not book.damaged()
    other = store.Store(book.file)
    assert not other.replaced()
    book.db.execute("DROP TABLE calls")
    assert book.damaged() and book.broken and not book.temporary and book.threads() == []
    assert other.replaced() and not book.replaced()


def test_part_then_whole(book):
    row, thread, _ = book.add_in("BANK", "Part", None, "m|1", "part")
    assert book.add_in("BANK", "The whole", None, "m|1") == (row, thread, True)
    assert book.text(row)["text"] == "The whole" and book.text(row)["state"] == "in" and len(book.texts(thread)) == 1
    assert [t["id"] for t in book.search("whole")] == [row] and book.search("part") == []


def test_threads(book):
    _r, a, _ = book.add_in("081200000001", "first", now=1000)
    _r, b, _ = book.add_in("081200000002", "second", now=2000)
    out, _t = book.add_out("081200000001", "answer", now=3000)
    assert [t["id"] for t in book.threads()] == [a, b] and book.threads()[0]["snippet"] == "You: answer"
    assert book.unread() == 2 and book.mark_read(a) == 1 and book.unread() == 1
    book.set_draft(b, "half")
    assert book.thread_row(b)["draft"] == "half" and book.waiting()[0]["id"] == out
    ids = book.delete_thread(a)
    assert [t["id"] for t in book.threads()] == [b]
    book.put_back(ids)
    assert len(book.threads()) == 2 and book.thread_row(a)["snippet"] == "You: answer"
    book.set_draft(book.thread("081200000009"), "only a draft")
    assert len(book.threads()) == 3


def test_deleted_words_are_gone_from_the_file(book):
    row, _t, _ = book.add_in("081200000001", "Xylophonsecret")
    book.delete_texts([row])
    book.purge(older=-1)
    book.close()
    with open(book.file, "rb") as f:
        assert b"xylophonsecret" not in f.read().lower()


def test_calls(book):
    a = book.begin_call("081200000001", True, 1000)
    b = book.begin_call("081200000001", False, 2000)
    book.answer_call(b, 2500)
    book.end_call(b, "out", now=9000)
    assert [r["id"] for r in book.calls()] == [b]                       # what goes on is not in the log yet
    assert book.close_calls() == [a] and book.call(a)["result"] == "missed" and len(book.missed()) == 1
    assert book.see_calls() == 1 and book.missed() == []
    book.block("0812-0000-0001")
    assert book.is_blocked("+6281200000001") and not book.is_blocked("") and not book.is_blocked("+6281200000002")
    book.block("+6281200000001", False)
    assert not book.is_blocked("081200000001")


def test_a_broken_file_is_put_aside(tmp_path):
    file = tmp_path / "phone.db"
    file.write_bytes(b"not a database" * 100)
    book = store.Store(str(file))
    assert book.broken and os.path.exists(book.broken) and book.add_in("1", "x")[2]


def test_two_programs_at_once(book):
    other = store.Store(book.file)
    for i in range(20):
        (book if i % 2 else other).add_in("0812000000%02d" % i, "x")
    assert len(book.threads()) == 20 == len(other.threads())


def test_fifty_thousand_texts(tmp_path, capsys):
    """Sizes a phone has after years: every question a screen asks stays far under a frame here, and uses an index."""
    book = store.Store(str(tmp_path / "phone.db"))
    with book:
        book.db.executemany("INSERT INTO threads(id, key, number, last) VALUES (?, ?, ?, ?)",
                            [(i, "+62812%08d" % i, "+62812%08d" % i, i) for i in range(1, 501)])
        book.db.executemany("INSERT INTO texts(thread, out, text, time, state) VALUES (?, ?, ?, ?, 'in')",
                            [(1 + i % 500, i % 2, "kite number %d flies over the beach" % i, i) for i in range(50000)])
    questions = {"threads": lambda: book.threads(), "texts": lambda: book.texts(7), "older": lambda: book.texts(7, before=(20000, 0)),
                 "search": lambda: book.search("kite 4999"), "unread": lambda: book.unread(), "new": lambda: book.add_in("0812", "x")}
    for name, ask in questions.items():
        ask()
        began = time.perf_counter()
        ask()
        took = time.perf_counter() - began
        with capsys.disabled():
            print("50,000 texts, %s: %.1f ms" % (name, took * 1000))
        assert took < 0.1, name
    for sql in ("SELECT * FROM texts WHERE thread = 7 AND deleted IS NULL AND (time < 9 OR (time = 9 AND id < 9)) ORDER BY time DESC, id DESC LIMIT 5",
                "SELECT count(*) FROM texts WHERE thread = 7 AND read = 0 AND deleted IS NULL"):
        plan = " ".join(r[3] for r in book.db.execute("EXPLAIN QUERY PLAN " + sql))
        assert "USING" in plan and "INDEX" in plan and "TEMP B-TREE" not in plan, plan


def test_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("KITE_SHELL_CONFIG_BIN", "/no/such/program")
    conf.write_json(conf.path(), {"region": 7, "vibrate": 1, "replies": ["", 7, "Soon"], "other": 1})
    conf.write_json(conf.folder() + "/sound-levels.json", {"ring": 900, "call": "loud", "music": 3})
    with open(conf.folder() + "/shell.ini", "w") as f:
        f.write("# made by hand\n[other]\nring_mode = silent\n[kite-shell]\nring_mode = loud\nlayout = phone\n")
    found = conf.load()
    assert (found["ring_mode"], found["ring_volume"], found["call_volume"], found["vibrate"], found["replies"]) == ("ring", 100, 70, True, ["Soon"])
    found["voicemail"] = "888"
    conf.save(found)
    assert conf.load()["voicemail"] == "888"
    conf.set_ring_mode("vibrate")
    conf.set_level("call", 20)
    assert conf.ring_mode() == "vibrate" and conf.levels() == {"call": 20, "ring": 100, "alarm": 80}
    assert "layout = phone" in open(conf.folder() + "/shell.ini").read()
    assert '"music": 3' in open(conf.folder() + "/sound-levels.json").read()


def test_without_a_file_it_works_from_memory(tmp_path):
    book = store.Store(str(tmp_path / "no" / "folder.db"))
    call = book.begin_call("081200000001", True, 1000)
    book.end_call(call, "missed")
    assert book.temporary and len(book.missed()) == 1 and not book.recover()
    os.mkdir(tmp_path / "no")
    assert book.recover() and not book.temporary and len(store.Store(book.file).missed()) == 1


def test_a_call_the_disk_has_no_room_for(book, monkeypatch):
    real = book.db

    class Full:
        def execute(self, sql, *args):
            if sql.startswith(("INSERT", "UPDATE")):
                raise sqlite3.OperationalError("database or disk is full")
            return real.execute(sql, *args)
    old = book.begin_call("081200000001", True, 1000)
    book.db = Full()
    new = book.begin_call("081200000002", True, 2000)
    book.answer_call(old, 1500)
    book.end_call(old, "answered")
    book.end_call(new, "missed")
    assert len(book.missed()) == 1 and book.call(new)["number"] == "081200000002" and not book.save_calls()
    book.db = real
    assert book.save_calls()
    assert [(r["number"], r["result"]) for r in book.calls()] == [("081200000002", "missed"), ("081200000001", "answered")]


# ------------------------------------------------------------------ sound --
def test_a_call_and_an_alarm_share_the_loudspeaker(tmp_path, monkeypatch):
    """The end of one must not take the sound from the other."""
    import subprocess
    from kitecalls import sound
    said = tmp_path / "said"
    pactl = tmp_path / "pactl"
    pactl.write_text("""#!/bin/sh
echo "$*" >> %s
case "$*" in
    get-default-sink) echo bluez_output.1 ;;
    *"list sinks"*) echo '[{"name":"bluez_output.1","mute":false,"volume":{"l":{"value_percent":"35%%"}},"ports":[]},
      {"name":"own","mute":true,"volume":{"l":{"value_percent":"5%%"}},"active_port":"[Out] Headphones",
       "ports":[{"name":"[Out] Speaker"},{"name":"[Out] Headphones"}]}]' ;;
esac
""" % said)
    pactl.chmod(0o755)
    monkeypatch.setattr(sound, "PACTL", str(pactl))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    mine = sound.Loud(None)
    assert mine._hold(60) == "own"                      # sound goes to a headset: it rings on the phone as well
    lines = said.read_text().splitlines()
    assert "set-sink-port own [Out] Speaker" in lines and "set-sink-volume own 60%" in lines and "set-sink-mute own 0" in lines
    other = subprocess.Popen(["sleep", "60"])
    try:
        kept = json.loads(open(mine.file).read())
        kept["who"][str(other.pid)] = 80                    # an alarm, in a program of its own
        open(mine.file, "w").write(json.dumps(kept))
        said.write_text("")
        mine.restore()
        assert "set-sink-volume own 80%" in said.read_text() and "set-sink-mute own 1" not in said.read_text()
    finally:
        other.kill()
        other.wait()
    mine.restore()                                      # it died without a word
    lines = said.read_text().splitlines()
    assert {"set-sink-volume own 5%", "set-sink-mute own 1", "set-sink-port own [Out] Headphones", "set-sink-volume bluez_output.1 35%"} <= set(lines)
    assert not os.path.exists(mine.file)


# -------------------------------------------------- among the other windows --
def test_the_calls_window_comes_to_the_front_and_gives_it_back(monkeypatch):
    from kitecalls import screen
    asked = []
    world = {"base": "app", "task": 3, "app_id": "kite-notes", "tasks": [{"task": 3, "app_id": "kite-notes", "kept": False}]}

    def call(method, **data):
        if method == "kite-mobile/state":
            return dict(world)
        asked.append((method, data))
        return {"result": "ok"}
    monkeypatch.setattr(screen, "call", call)
    front = screen.Front()
    front.comes()
    assert front.look() and asked == [("kite-mobile/open", {"app_id": "kite-call-screen"})]     # a finger was at work
    world.update(task=4, app_id="kite-call-screen")
    assert front.look() is False and len(asked) == 1                                            # once is enough
    front.goes()
    assert asked[-1] == ("kite-mobile/open", {"task": 3})
    # somebody has left the call for Home, or the app has gone meanwhile: nothing is moved
    for change in ({"base": "home", "task": 0, "app_id": ""}, {"task": 4, "app_id": "kite-call-screen", "tasks": []}):
        world.update(base="app", task=3, app_id="kite-notes", tasks=[{"task": 3, "app_id": "kite-notes", "kept": False}])
        front.comes()
        world.update(change)
        del asked[:]
        front.goes()
        assert not asked and not front.timer
    monkeypatch.setattr(screen, "call", lambda *_a, **_k: None)                                 # another compositor
    front.comes()
    front.goes()
    assert not front.timer


# ----------------------------------------------------- sounds of one's own --
@pytest.fixture
def song(tmp_path, monkeypatch):
    """A quiet song of 40 s with 3 s of silence before it."""
    gi = pytest.importorskip("gi")
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    Gst.init(None)
    if Gst.ElementFactory.find("flacenc") is None or Gst.ElementFactory.find("flacdec") is None:
        pytest.skip("GStreamer without FLAC")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    raw, path = tmp_path / "raw", tmp_path / "03 - My song.flac"
    tune = [int(2000 * math.sin(i * 0.06)) for i in range(8000)]
    raw.write_bytes(bytes(2 * 8000 * 3) + array.array("h", tune).tobytes() * 40)
    line = Gst.parse_launch("filesrc location=%s ! rawaudioparse sample-rate=8000 num-channels=1 ! audioconvert ! flacenc ! filesink location=\"%s\"" % (raw, path))
    line.set_state(Gst.State.PLAYING)
    line.get_bus().timed_pop_filtered(20 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    line.set_state(Gst.State.NULL)
    return path


def samples(path):
    with wave.open(path, "rb") as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, tones.RATE)
        return array.array("h", f.readframes(f.getnframes()))


def test_a_song_becomes_a_ringtone(song):
    path = tones.take(str(song), "My/song \u2067", "ring")
    assert tones.own("ring") == [(path, "My song")] and tones.title(path, tones.RINGTONES) == "My song"
    sound_ = samples(path)
    assert len(sound_) == 30 * tones.RATE
    assert tones.loudest(sound_[:tones.RATE // 10]) > 5000                      # it begins at once, and four times as loud
    assert abs(sound_[-1]) < 100                                                # and does not break off
    assert tones.take(str(song), "My song", "ring") == path                     # once is enough
    short = tones.take(str(song), "My song", "text")
    assert len(samples(short)) == 5 * tones.RATE and tones.own("text") == [(short, "My song")]
    assert os.stat(path).st_mode & 0o777 == 0o600 or os.stat(os.path.dirname(path)).st_mode & 0o77 == 0
    from kitecalls import sound
    assert sound.tone(path) == path and sound.text_tone(short) == short
    os.unlink(path)
    assert sound.tone(path).endswith("ring-breeze.wav") and tones.title(path, tones.RINGTONES) == "My song (gone)"
    assert all(os.path.isfile(sound.text_tone(name)) for name, _t in tones.TEXTS) and all(os.path.isfile(sound.tone(n)) for n, _t in tones.RINGTONES)


def test_what_is_no_song(song, tmp_path):
    (tmp_path / "x.mp3").write_bytes(b"no music at all " * 400)
    (tmp_path / "raw").write_bytes(bytes(100))
    for name in ("x.mp3", "raw"):
        with pytest.raises(tones.Unplayable):
            tones.take(str(tmp_path / name), "x", "ring")
    with pytest.raises(FileNotFoundError):
        tones.take(str(tmp_path / "gone"), "x", "ring")
    with pytest.raises(tones.Unplayable):
        tones.cut(array.array("h", bytes(2 * tones.RATE)), 30)
    assert tones.own("ring") == []
    assert tones.file_name("../../etc/passwd") == "etc passwd" and tones.file_name("...") == "My sound" and len(tones.file_name("ü" * 300).encode()) <= 120


def test_music_of_the_phone(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("KITE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "Music/Best").mkdir(parents=True)
    for name in ("Best/02 - Zebra.mp3", "apple.ogg", "cover.jpg"):
        (tmp_path / "Music" / name).touch()
    assert [s[1:] for s in tones.songs()] == [("apple", ""), ("Zebra", "")]
    from kiteapps import music
    path = str(tmp_path / "Music/apple.ogg")
    music.save_library({path: {"title": "Kite", "artist": "Wind", "album": "x"}})
    assert (path, "Kite", "Wind") in tones.songs()


def test_settings_for_tones(tmp_path):
    file = str(tmp_path / "calls.json")
    conf.write_json(file, {"tones": {"a": "dawn", "b": 3}, "text_tone": 5})
    found = conf.load(file)
    assert found["tones"] == {"a": "dawn"} and found["text_tone"] == "text"
    assert conf.DEFAULTS["tones"] == {}


# ------------------------------------------------------------ the SIM card --
def record(name, number, room=20):
    return bytes(name).ljust(room, b"\xff") + bytes(number).ljust(14, b"\xff")


@pytest.mark.parametrize("raw, who, number", [
    (record(b"Ada", b"\x05\x91\x99\x00\x00\x10"), "Ada", "+99000001"),
    (record(b"Bob \x1b\x65", b"\x04\x81\x21\x43\xf5"), "Bob €", "12345"),
    (record(b"\x00\x02 A", b"\x03\x81\x1a\xfb"), "@$ A", "*1#"),
    (record(b"\x80\x67\x4e\x5c\x0f", b"\x03\x81\x11\xc2"), b"\x67\x4e\x5c\x0f".decode("utf-16-be"), "112"),
    (record(b"\x81\x04\x08\x90\x91A\x92", b"\x02\x81\xf5"), "\u0410\u0411A\u0412", "5"),
    (record(b"\x82\x02\x06\x20\xa7\xa8", b"\xff"), "\u0647\u0648", ""),
    (record(b"", b"\x03\x81\x21\x43"), "", "1234"),
])
def test_a_contact_on_a_sim_card(raw, who, number):
    found = simcard.person(raw)
    assert (found.name, found.phones) == (who, [["Mobile", number]] if number else [])


def test_a_sim_card_that_makes_no_sense():
    import random
    assert simcard.person(record(b"", b"")) is None and simcard.person(b"") is None and simcard.person(b"\x81" + b"\xff" * 13) is None
    chance = random.Random(3)
    for _ in range(4000):
        raw = bytes(chance.choice((0x80, 0x81, 0x82, 0xff, 0, chance.randrange(256))) for _ in range(chance.randrange(40)))
        found = simcard.person(raw)
        assert found is None or vcard.read(vcard.write(found).encode())


def test_reading_a_sim_card(tmp_path, monkeypatch):
    import socket
    from gi.repository import GLib
    from kitecalls import direct
    monkeypatch.setattr(direct, "EVENTS", str(tmp_path / "events"))
    got = []

    def wait(count):
        end = time.monotonic() + 3
        while len(got) < count and time.monotonic() < end:
            GLib.MainContext.default().iteration(False)
    simcard.Reader(got.append)
    wait(1)
    assert got == [None]                                            # no daemon
    daemon = socket.socket(socket.AF_UNIX)
    daemon.bind(str(tmp_path / "events"))
    daemon.listen()
    for lines, count in ((b"sim no\n", None), (b"sim end\n", 0), (b"call end 1\nsim contact %s\nsim contact zz\nsim contact 00\nsim end\n"
                                                               % record(b"Ada", b"\x03\x81\x21\x43").hex().encode(), 1)):
        del got[:]
        simcard.Reader(got.append)
        peer = daemon.accept()[0]
        assert peer.recv(99) == b"sim contacts\n"
        peer.sendall(b"modem online\n" + lines)
        wait(1)
        assert len(got) == 1 and (got[0] is None if count is None else len(got[0]) == count)
        assert peer.recv(99) == b""                                 # it does not stay connected


# ------------------------------------------------------------ the SIM card --
def record(name, number, room=20):
    return bytes(name).ljust(room, b"\xff") + bytes(number).ljust(14, b"\xff")


@pytest.mark.parametrize("raw, who, number", [
    (record(b"Ada", b"\x05\x91\x99\x00\x00\x10"), "Ada", "+99000001"),
    (record(b"Bob \x1b\x65", b"\x04\x81\x21\x43\xf5"), "Bob €", "12345"),
    (record(b"\x00\x02 A", b"\x03\x81\x1a\xfb"), "@$ A", "*1#"),
    (record(b"\x80\x67\x4e\x5c\x0f", b"\x03\x81\x11\xc2"), b"\x67\x4e\x5c\x0f".decode("utf-16-be"), "112"),
    (record(b"\x81\x04\x08\x90\x91A\x92", b"\x02\x81\xf5"), "\u0410\u0411A\u0412", "5"),
    (record(b"\x82\x02\x06\x20\xa7\xa8", b"\xff"), "\u0647\u0648", ""),
    (record(b"", b"\x03\x81\x21\x43"), "", "1234"),
])
def test_a_contact_on_a_sim_card(raw, who, number):
    found = simcard.person(raw)
    assert (found.name, found.phones) == (who, [["Mobile", number]] if number else [])


def test_a_sim_card_that_makes_no_sense():
    import random
    assert simcard.person(record(b"", b"")) is None and simcard.person(b"") is None and simcard.person(b"\x81" + b"\xff" * 13) is None
    chance = random.Random(3)
    for _ in range(4000):
        raw = bytes(chance.choice((0x80, 0x81, 0x82, 0xff, 0, chance.randrange(256))) for _ in range(chance.randrange(40)))
        found = simcard.person(raw)
        assert found is None or vcard.read(vcard.write(found).encode("utf-8"))


def test_reading_a_sim_card(tmp_path, monkeypatch):
    import socket
    from gi.repository import GLib
    from kitecalls import direct
    monkeypatch.setattr(direct, "EVENTS", str(tmp_path / "events"))
    got = []

    def wait():
        end = time.monotonic() + 3
        while not got and time.monotonic() < end:
            GLib.MainContext.default().iteration(False)
    simcard.Reader(got.append)
    wait()
    assert got == [None]                                            # no daemon
    daemon = socket.socket(socket.AF_UNIX)
    daemon.bind(str(tmp_path / "events"))
    daemon.listen()
    one = record(b"Ada", b"\x03\x81\x21\x43").hex().encode()
    for lines, count in ((b"sim no\n", None), (b"sim end\n", 0), (b"call end 1\nsim contact %s\nsim contact zz\nsim contact 00\nsim end\n" % one, 1)):
        del got[:]
        simcard.Reader(got.append)
        peer = daemon.accept()[0]
        assert peer.recv(99) == b"sim contacts\n"
        peer.sendall(b"modem online\n" + lines)
        wait()
        assert len(got) == 1 and (got[0] is None if count is None else len(got[0]) == count)
        assert peer.recv(99) == b""                                 # it does not stay connected
