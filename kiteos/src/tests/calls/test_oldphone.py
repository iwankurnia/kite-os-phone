"""Texts and calls from an old Android phone: files of "SMS Backup & Restore", as that app writes them and as nobody should."""
import random
import time

import pytest
from kitecalls import oldphone, store
from kitecalls.oldphone import NotOne, read

DAY = 1700000000000
HEAD = "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>\n<!--File Created By SMS Backup & Restore v10.24.003 on 14/11/2026 10:00:00-->\n" \
       "<?xml-stylesheet type=\"text/xsl\" href=\"sms.xsl\"?>\n"


def sms(address, body, kind=1, date=DAY, more=""):
    quote = "'" if '"' in body else '"'                 # as Android's writer of XML does
    return '<sms protocol="0" address="%s" date="%s" type="%s" subject="null" body=%s%s%s toa="null" read="1" status="-1" %s/>\n' % (
        address, date, kind, quote, body, quote, more)


def mms(address, parts, box=1, date=DAY + 5000, kind=132, sender="+6281300001111"):
    return '<mms address="%s" date="%d" msg_box="%d" m_type="%d" ct_t="application/vnd.wap.multipart.related"><parts>%s</parts><addrs>' \
           '<addr address="%s" type="137" charset="106" /><addr address="insert-address-token" type="151" charset="106" /></addrs></mms>\n' % (
               address, date, box, kind, "".join(parts), sender)


def words(text):
    return '<part seq="0" ct="text/plain" name="null" chset="106" cl="text.txt" text="%s" />' % text


def picture(size, mark="A"):
    return '<part seq="0" ct="image/jpeg" name="p.jpg" cl="p.jpg" text="null" data="%s" />' % (mark * size)


SMIL = '<part seq="-1" ct="application/smil" text=\'<smil a="b" data="no"></smil>\' />'.replace("<smil a", "&lt;smil a").replace("no\"></smil>", "no\"&gt;")


def call(number, kind, lasted=0, date=DAY, shown=1):
    return '<call number="%s" duration="%d" date="%d" type="%d" presentation="%d" subscription_id="1" contact_name="(Unknown)" />\n' % (
        number, lasted, date, kind, shown)


@pytest.fixture
def file(tmp_path):
    def write(*inside, root="smses", head=HEAD, tail=None):
        path = tmp_path / "old.xml"
        text = head + '<%s count="%d" backup_set="x" backup_date="1">\n' % (root, len(inside)) + "".join(inside)
        path.write_bytes((text + ("</%s>" % root if tail is None else tail)).encode())
        return str(path)
    return write


def test_texts(file):
    found = read(file(sms("+62 812-0000-4417", "Hi! 5 &gt; 3 &amp; &quot;yes&quot;&#10;two lines"), sms("081200004417", 'say data="x" \' <'.replace("<", "&lt;").replace("'", "&apos;"), 2, DAY + 1000),
                      sms("KITEBANK", "Your code", 1, DAY + 2000), sms("0813", "never sent", 5), sms("0813", "still waits", 6, DAY + 1), sms("0813", "a draft", 3),
                      sms("", "from nobody"), sms("0813", "when?", 1, "soon"), sms("0813", "in 1950", 1, 5), sms("0813", "", 1), sms("0813", "null", 1), sms("0813", "x", 9)))
    assert [tuple(t) for t in found.texts] == [
        ("+6281200004417", 0, 'Hi! 5 > 3 & "yes"\ntwo lines', DAY, "in"), ("081200004417", 1, 'say data="x" \' <', DAY + 1000, "sent"),
        ("KITEBANK", 0, "Your code", DAY + 2000, "in"), ("0813", 1, "never sent", DAY, "failed"), ("0813", 1, "still waits", DAY + 1, "failed")]
    assert (found.drafts, found.unread, found.cut) == (1, 6, False)
    assert not any(t.state == "waiting" for t in found.texts)           # this phone would send it


def test_emoji_in_halves(file):
    """Versions of the app wrote them as two numbers that are no letters: a reader of XML stops there."""
    assert read(file(sms("0813", "Hi &#55357;&#56832;!"), sms("0813", "&#55357; &#0;x&#x1F600;"))).texts[0].text == "Hi \U0001F600!"
    assert read(file(sms("0813", "&#55357;x&#0;&#x1F600;&#xD83D;"))).texts[0].text == "\ufffdx\ufffd\U0001F600\ufffd"


def test_pictures_and_groups(file):
    found = read(file(mms("0813", [SMIL, picture(3000), words("Look &#55357;&#56832;")]), mms("0813", [SMIL, picture(9), picture(9)]),
                      mms("0813~0814", [words("to all"), picture(5)]), mms("0813", [words("a long one"), words("in two")], 2, DAY, 128),
                      mms("", [words("without")], 1, DAY + 9), mms("0813", [], 1, DAY, 134), mms("0813", [words("d")], 3), sms("0813", "after it")))
    assert [(t.number, t.out, t.text) for t in found.texts] == [
        ("0813", 0, "Look \U0001F600"), ("0813", 1, "a long one\nin two"), ("+6281300001111", 0, "without"), ("0813", 0, "after it")]
    assert (found.pictures, found.groups, found.drafts, found.unread) == (3, 1, 1, 0)


def test_whatever_the_pieces(file, monkeypatch):
    """The file is read in pieces: a cut anywhere gives the same."""
    path = file(sms("0813", "a &#55357;&#56832; b"), mms("0813", [SMIL, picture(700, "/+<>"[0]), words("one")]), sms("0813", 'x data="1"', 2),
                mms("0814", ["<part ct='image/png' data = '%s' cl='it\"s.png'/>" % ("B" * 90), words("two")]), sms("0815", "end"))
    whole = read(path)
    assert [t.text for t in whole.texts] == ["a \U0001F600 b", "one", 'x data="1"', "two", "end"] and whole.pictures == 2
    for size in list(range(1, 60)) + [97, 500, 1021]:
        monkeypatch.setattr(oldphone, "CHUNK", size)
        assert vars(read(path)) == vars(whole), size


def test_a_large_picture_costs_no_memory(file):
    import tracemalloc
    path = file(mms("0813", [picture(40 << 20), words("huge")]))
    tracemalloc.start()
    found = read(path)
    assert tracemalloc.get_traced_memory()[1] < 6 << 20 and [t.text for t in found.texts] == ["huge"]
    tracemalloc.stop()


def test_calls(file):
    found = read(file(call("0812 0000 4417", 1, 65), call("+6281", 2, 5, DAY + 1), call("0813", 2, 0), call("0813", 3), call("0813", 1, 0, DAY + 7), call("0813", 5),
                      call("0813", 6), call("", 3, shown=2), call("-1", 1, 9), call("", 2), call("*123#", 77), call("0813", 1, 5, 3), root="calls"))
    assert [(c.number, c.incoming, c.result) for c in found.calls] == [
        ("081200004417", 1, "answered"), ("+6281", 0, "out"), ("0813", 0, "noanswer"), ("0813", 1, "missed"), ("0813", 1, "missed"), ("0813", 1, "declined"),
        ("0813", 1, "blocked"), ("", 1, "missed"), ("", 1, "answered")]
    assert found.calls[0][2:5] == (DAY, DAY, DAY + 65000) and found.unread == 3


BOMB = '<!DOCTYPE s [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>\n'


@pytest.mark.parametrize("how", ["bomb", "outside", "html", "nothing", "photo", "long", "whitespace", "deep"])
def test_what_is_no_such_file(file, tmp_path, how, monkeypatch):
    path = file(sms("0813", "&b;" if how == "bomb" else "&x;"), head={"bomb": BOMB, "outside": '<!DOCTYPE s [<!ENTITY x SYSTEM "file:///etc/passwd">]>'}.get(how, HEAD))
    if how in ("html", "nothing", "photo"):
        (tmp_path / "old.xml").write_bytes({"html": b"<html><body>No</body></html>", "nothing": b"", "photo": random.Random(1).randbytes(500000)}[how])
    elif how == "long":
        path = file('<sms address="0813" x="' + "y" * (9 << 20) + '"/>')
    elif how == "whitespace":
        path = file(" " * (9 << 20))
    elif how == "deep":
        path = file("<a>" * 400000 + " " * (5 << 20))
    with pytest.raises(NotOne) as e:
        read(path)
    assert str(e.value).endswith(".")


def test_limits(file, monkeypatch):
    monkeypatch.setattr(oldphone, "MOST_RECORDS", 5)
    with pytest.raises(NotOne):
        read(file(*[sms("0813", "x")] * 6))
    monkeypatch.setattr(oldphone, "MOST_RECORDS", 50)
    monkeypatch.setattr(oldphone, "MOST_WORDS", 50)
    with pytest.raises(NotOne):
        read(file(*[sms("0813", "x" * 10)] * 6))
    monkeypatch.setattr(oldphone, "MOST_WORDS", 1 << 20)
    assert len(read(file(sms("0813", "x" * 100000))).texts[0].text) == oldphone.LONGEST
    with pytest.raises(NotOne):
        read(file(sms("0813", "x")), stopped=lambda: True)


def test_cut_off(file):
    """A copy that was interrupted: what is whole in it comes over, and it says that there was more."""
    found = read(file(sms("0813", "one"), sms("0813", "two", 1, DAY + 1), '<sms address="08', tail=""))
    assert [t.text for t in found.texts] == ["one", "two"] and found.cut


# -------------------------------------------------------- into phone.db --
@pytest.fixture
def book(tmp_path):
    one = store.Store(str(tmp_path / "phone.db"), region="ID")
    yield one
    one.close()


def test_twice_makes_nothing_double(file, book):
    here, thread, _new = book.add_in("+6281200004417", "I was here", now=DAY - 5, read=True)
    found = read(file(sms("0812-0000-4417", "one"), sms("+6281200004417", "two", 2, DAY + 1), sms("0813", "gone", 5, DAY + 9), sms("+6281200004417", "I was here", 1, DAY - 5)))
    calls = read(file(call("0812 0000 4417", 1, 65), call("", 3, shown=2), root="calls")).calls
    texts, logged = book.bring(found.texts, calls)
    assert len(texts) == 3 and len(logged) == 2 and here not in texts
    assert [t["text"] for t in book.texts(thread)] == ["I was here", "one", "two"]
    row = book.thread_row(thread)
    assert (row["snippet"], row["last"], row["unread"]) == ("You: two", DAY + 1, 0) and book.unread() == 0 and not book.waiting()
    assert [c["result"] for c in book.calls()] and not book.missed()
    assert book.bring(found.texts, calls) == ([], [])
    # taken back, and once more after all: the same ones, not new ones beside them
    book.delete_texts(texts)
    book.delete_calls(logged)
    assert [t["text"] for t in book.texts(thread)] == ["I was here"] and not book.calls()
    assert book.bring(found.texts, calls) == (texts, logged)
    assert [t["text"] for t in book.texts(thread)] == ["I was here", "one", "two"]


def test_a_call_finds_room_meanwhile(file, book, tmp_path):
    """Twenty thousand in steps: the service can write between them, and somebody can stop it."""
    found = read(file(*[sms("0813%07d" % (i % 300), "text %d" % i, 1 + i % 2, DAY + i) for i in range(20000)]))
    other, waits, seen = store.Store(str(tmp_path / "phone.db"), region="ID", patience=1), [], []

    def told(done):
        begun = time.monotonic()
        other.begin_call("0899", True)
        waits.append(time.monotonic() - begun)
        seen.append(done)
        return done < 12000
    texts, _calls = book.bring(found.texts, [], told)
    other.close()
    assert len(texts) == 12000 == seen[-1] and max(waits) < 0.5 and not book.kept
    assert len(book.bring(found.texts, [])[0]) == 8000


def test_what_would_fill_the_memory(file):
    """Elements in one another without end, and one text of a hundred thousand parts."""
    with pytest.raises(NotOne):
        read(file("<a>" * 200000))
    found = read(file(mms("0813", [words("y" * 1000)] * 100000)))
    assert len(found.texts) == 1 and len(found.texts[0].text) <= 2 * oldphone.LONGEST
