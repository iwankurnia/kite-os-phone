"""The keyboard's words: what is offered, what is put right, what is left alone, what is learned (kitemobile/typist.py, wordlist.py)."""
import json
import os
import random
import stat
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.join(HERE, "..", "..", "kiteos", "src", "packages", "kite-mobile")
sys.path.insert(0, os.path.join(KIT, "usr", "lib", "kite", "mobile", "kitemobile"))
import keymodel as K  # noqa: E402
import typist as T  # noqa: E402
import wordlist as W  # noqa: E402

FOLDER = os.path.join(KIT, "usr", "share", "kite", "mobile", "words")
PLACES = {k.text: (x + w / 2, y + h / 2) for line in K.places(K.layout(K.LETTERS), 360)[:3] for k, x, y, w, h in line if k.kind == K.CHAR}


class Field:
    """An app with a text field and a keyboard at work on it. LATE: the app says what stands there that many letters later."""

    def __init__(self, tmp_path, late=0, says=True, purpose=K.NORMAL, hints=0, **chosen):
        self.typist = T.Typist(FOLDER, T.Memory(str(tmp_path / "words.json")),
                               {"suggest": True, "correct": True, "learn": True, "languages": ["id", "en"], **chosen})
        self.typist.keys_at(PLACES)
        self.typist.field(purpose, hints)
        self.text, self.behind, self.late, self.says, self.news = "", "", late, says, []
        self.typist.said("" if says else None)

    def tell(self):
        self.news.append((self.text if self.says else None, self.behind))
        while len(self.news) > self.late:
            self.typist.said(*self.news.pop(0))

    def do(self, answer, text=""):
        if answer is not None:
            count, text = answer
            assert count <= len(self.text)
            self.text = self.text[:len(self.text) - count]
        self.text += text
        self.tell()

    def write(self, words, spots=None, by_hand=False):
        for i, c in enumerate(words):
            if c == "\b":
                answer = self.typist.backspace()
                if answer is None:
                    self.text = self.text[:-1]
                    self.tell()
                else:
                    self.do(answer)
                continue
            x, y = spots[i] if spots and spots[i] else (None, None)
            self.do(self.typist.typed(c, x, y, by_hand and c.isupper()), c)
        return self.text

    def words(self):
        return [w for w, _k in self.typist.offers()]


@pytest.mark.parametrize("typed, stands", [
    ("dont worry ", "don't worry "), ("im here ", "I'm here "), ("thabk you ", "thank you "), ("besol pagi ", "besok pagi "),
    ("menyelanatkan ", "menyelamatkan "), ("terimakasih ", "terimakasih "), ("ke jakarta.", "ke Jakarta."), ("recieve ", "receive "),
    ("Tolog kirim ", "Tolong kirim "), ("pengturan, ", "pengaturan, "), ("on monday ", "on Monday "),
])
def test_slips_are_put_right_with_the_space(tmp_path, typed, stands):
    assert Field(tmp_path).write(typed) == stands


@pytest.mark.parametrize("typed", [
    "yg di rumah ", "teh manis ", "nggak apa-apa ", "mau ke warung ", "the font is bad ", "wkwk ", "xkcd ", "rp5000 ", "a1b2 ", "dana ",
    "OTP ", "se ", "di ", "ga ", "pukul 7.30 ", "https://x.org ",
])
def test_what_is_a_word_or_none_of_its_business_stays(tmp_path, typed):
    assert Field(tmp_path).write(typed) == typed


def test_a_name_with_a_capital_by_hand_stays(tmp_path):
    assert Field(tmp_path).write("Besol ", by_hand=True) == "Besol "
    assert Field(tmp_path).write("Besol ") == "Besok "              # the capital at the start of a sentence came by itself


def test_backspace_brings_back_what_was_typed_and_it_is_known_then(tmp_path):
    field = Field(tmp_path)
    assert field.write("besol ") == "besok "
    assert field.write("\b") == "besol"
    assert field.write(" besol ") == "besol besol "
    field.typist.memory.save()
    assert Field(tmp_path).write("besol ") == "besol "              # after a restart, too


def test_backspace_later_is_only_a_backspace(tmp_path):
    field = Field(tmp_path)
    field.write("besol p")
    assert field.write("\b\b") == "besok"


@pytest.mark.parametrize("how", [
    {"purpose": K.PASSWORD}, {"purpose": K.URL}, {"purpose": K.EMAIL}, {"purpose": K.TERMINAL}, {"hints": K.HINT_SENSITIVE},
    {"hints": K.HINT_HIDDEN}, {"suggest": False}, {"languages": []},
])
def test_where_it_has_no_business_it_does_and_learns_nothing(tmp_path, how):
    field = Field(tmp_path, **how)
    assert field.write("besol qwrtx qwrtx qwrtx ") == "besol qwrtx qwrtx qwrtx " and field.words() == []
    assert not field.typist.memory.words and not field.typist.memory.pairs


def test_a_name_field_offers_and_never_corrects(tmp_path):
    field = Field(tmp_path, purpose=K.NAME)
    assert field.write("Besol ") == "Besol " and not field.typist.memory.words


def test_a_search_offers_and_never_corrects(tmp_path):
    field = Field(tmp_path)
    field.typist.field(K.NORMAL, 0, False, search=True)             # what Enter does is told after the field
    assert field.write("besol") == "besol" and "besok" in field.words()
    assert field.write(" ") == "besol "


def test_an_app_that_does_not_say_what_stands_there_gets_letters_only(tmp_path):
    field = Field(tmp_path, says=False)
    assert field.write("besol") == "besol" and field.words() == []
    assert field.write(" \b") == "besol"


def test_an_app_that_is_late_with_its_news_loses_nothing(tmp_path):
    for late in (1, 2, 5):
        field = Field(tmp_path, late=late)
        assert field.write("dont kirim besol thabk ") == "don't kirim besok thank "


def test_an_app_that_changes_the_text_itself_is_believed(tmp_path):
    field = Field(tmp_path)
    field.write("besol")
    field.typist.past = []                                          # a second later
    field.text = ""                                                 # a chat that sent it
    field.tell()
    assert field.write(" ya ") == " ya "


def test_in_the_middle_of_a_word_nothing_is_changed(tmp_path):
    field = Field(tmp_path)
    field.text, field.behind = "bes", "olan"
    field.tell()
    assert field.words() == [] and field.write("o ") == "beso "


def test_words_that_are_offered(tmp_path):
    field = Field(tmp_path)
    field.write("menyelam")
    assert "menyelamatkan" in field.words()
    field.do(field.typist.choose("menyelamatkan"))
    assert field.text == "menyelamatkan "
    assert field.write(".") == "menyelamatkan."                     # the space that came by itself goes for a full stop
    field = Field(tmp_path)
    field.write("besol")
    assert field.typist.offers()[:2] == [("besol", "typed"), ("besok", "sure")]
    field.do(field.typist.choose("besol"))                          # "no, this one"
    assert field.write("besol ") == "besol besol "


def test_what_comes_next(tmp_path):
    field = Field(tmp_path)
    field.write("terima ")
    assert field.words() == ["kasih"]
    for _ in range(2):
        field.write("makan bakso ")
    field.write("makan ")
    assert "bakso" in field.words()


def test_two_spaces_end_a_sentence(tmp_path):
    assert Field(tmp_path).write("sudah  ya") == "sudah. ya"
    assert Field(tmp_path, correct=False).write("sudah  ") == "sudah  "


def test_words_nobody_wants_offered(tmp_path):
    field = Field(tmp_path)
    for c in "fuc":
        field.write(c)
        assert not [w for w in field.words() if w.startswith("fuck")]
    assert Field(tmp_path).write("fuck ") == "fuck "                # and nobody is told how to speak


def test_only_the_chosen_languages(tmp_path):
    field = Field(tmp_path, languages=["en"])
    field.write("menyelam")
    assert "menyelamatkan" not in field.words()
    assert T.usual("de_DE.UTF-8", "Asia/Jakarta") == [] and T.usual("en_GB.UTF-8", "Asia/Jakarta") == ["en", "id"]
    assert T.usual("en_GB.UTF-8", "Europe/London") == ["en"] and T.usual("id_ID.UTF-8", "") == ["id", "en"]


def test_what_is_kept_is_for_its_owner_only(tmp_path):
    field = Field(tmp_path)
    field.write("qwrtx qwrtx ")
    field.typist.memory.save()
    path = tmp_path / "words.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and json.loads(path.read_text())["words"]["qwrtx"] == 2
    path.unlink()                                                   # Settings: forget
    field.typist.memory.again()
    assert not field.typist.memory.words
    off = Field(tmp_path, learn=False)
    off.write("qwrtx qwrtx makan bakso ")
    assert not off.typist.memory.words and not off.typist.memory.pairs


def test_a_private_tab_leaves_nothing(tmp_path):
    for first in (True, False):                                     # the app's word may come before the field's or after it
        field = Field(tmp_path)
        if first:
            field.typist.private()
            field.typist.field()
            field.tell()
        else:
            field.typist.private()
        assert field.write("besol qwrtx qwrtx makan bakso ").startswith("besok ")
        assert not field.typist.memory.words and not field.typist.memory.pairs
        field.typist.kept_out = -9.0
        field.typist.field()
        assert field.typist.learns()


def test_a_private_tab_whose_compositor_is_slow(tmp_path):
    """The app's word comes at once, what the field is for two seconds later: a compositor that is busy is waited for."""
    field = Field(tmp_path)
    field.typist.private()
    since, field.typist.kept_out = field.typist.kept_out + 0.1, field.typist.kept_out
    T.time, clock = type("Later", (), {"monotonic": staticmethod(lambda: since + 2.5)}), T.time
    try:
        field.typist.field(since=since)
        assert not field.typist.learns()
        field.typist.field(since=since + 2)
        assert field.typist.learns()
    finally:
        T.time = clock


def test_what_was_typed_once_is_not_on_the_disk(tmp_path):
    """A page that shows the password one types says nothing of it to the keyboard."""
    field = Field(tmp_path)
    field.write("hunterzwo qwrtx qwrtx ")
    field.typist.memory.save()
    kept = (tmp_path / "words.json").read_text()
    assert "qwrtx" in kept and "hunterzwo" not in kept
    field.write("hunterzwo ")                                       # it counts as long as the keyboard runs
    assert field.typist.memory.knows("hunterzwo")


@pytest.mark.parametrize("typed", ["x7kqzt9pwrt ", "kqzt7 ", "name@kqzt ", "a/kqzt ", "a_kqzt ", "kqzt@name ", "ab.kqzt#1 "])
def test_a_piece_of_something_else_is_no_word(tmp_path, typed):
    field = Field(tmp_path)
    field.write(typed * 3)
    assert not field.typist.memory.words, field.typist.memory.words


@pytest.mark.parametrize("typed", ["foo_besol ", "/home/besol ", "7besol ", "me@besol "])
def test_a_piece_of_something_else_stays_as_it_is(tmp_path, typed):
    assert Field(tmp_path).write(typed) == typed
    assert Field(tmp_path).write("(besol ") == "(besok "


def test_a_hidden_field_that_does_not_say_so(tmp_path):
    """GTK 3 tells what a hidden field shows, and not that it is hidden, when the program forgot its purpose."""
    field = Field(tmp_path)
    typist = field.typist
    for i, letter in enumerate("besol qwrtx "):
        assert typist.typed(letter) is None
        typist.said("\u25cf" * (i + 1))
        assert not typist.offers()
    assert not typist.memory.words
    typist.field()
    typist.said("")
    field.text = ""
    assert field.write("* besol ") == "* besok "                    # a star somebody typed is none of these


def test_a_field_nobody_knows_yet(tmp_path):
    """From field to field: the letters go out as they are until somebody says what the new one is for."""
    field = Field(tmp_path)
    field.write("beso")
    field.typist.left()
    assert field.typist.typed("l") is None and field.typist.typed(" ") is None and not field.typist.offers()
    field.typist.field(fresh=True)
    field.typist.said("beso")
    assert field.typist.typed("l") is None and field.typist.typed(" ") is None and not field.typist.offers()
    field.typist.unsure = False
    field.typist.field(fresh=False)
    assert field.typist.on


def test_a_finger_has_moved_the_cursor(tmp_path):
    """The app is busy and has not said so yet: "besol" stands somewhere else, and five other letters before the cursor."""
    field = Field(tmp_path)
    field.write("besol")
    field.typist.tapped(T.time.monotonic() + 1)
    assert field.typist.typed(" ") is None
    again = Field(tmp_path)
    again.typist.said("somewhere else")                             # the app was quicker than the news of the tap
    again.typist.tapped(T.time.monotonic())
    assert again.typist.told


def test_words_that_cannot_be_read_are_not_written_over(tmp_path):
    path = tmp_path / "words.json"
    field = Field(tmp_path)
    field.write("qwrtx qwrtx ")
    field.typist.memory.save()
    before = path.read_text()
    real, T.open = open, lambda *a, **k: (_ for _ in ()).throw(OSError(24, "Too many open files"))
    try:
        memory = T.Memory(str(path))
    finally:
        del T.open
    memory.heard("other", 2)
    memory.save()
    assert path.read_text() == before
    memory.again()
    assert memory.knows("qwrtx")


def test_a_text_without_an_end(tmp_path):
    field = Field(tmp_path)
    began = T.time.monotonic()
    for text in ("a" * 4000, "\u4f60\u597d" * 2000, "besok" * 800, "-'" * 2000):
        field.typist.said(text)
        field.typist.offers()
    assert T.time.monotonic() - began < 1.0


def test_the_names_of_people_are_no_slips(tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "contacts.db"
    book = sqlite3.connect(path)
    book.execute("CREATE TABLE people (name TEXT, deleted TEXT)")
    book.executemany("INSERT INTO people VALUES (?, ?)", [("Besol Wrtono", None), ("Gone Qwrtx", "x")])
    book.commit()
    monkeypatch.setenv("KITE_CONTACTS_DB", str(path))
    field = Field(tmp_path)
    field.typist.names = T.names()
    assert field.typist.names == {"besol", "wrtono"} and T.names(field.typist.names) is field.typist.names
    assert field.write("besol ") == "besol "
    field.write("wrt")
    assert "wrtono" in [w.lower() for w in field.words()]


def test_words_people_wrote_themselves_have_a_limit(tmp_path):
    memory = T.Memory(str(tmp_path / "w.json"))
    for i in range(T.KNOWN_AT_MOST + 500):
        memory.heard("word%d" % i)
        memory.followed("word%d" % i, "x")
    assert len(memory.words) <= T.KNOWN_AT_MOST and len(memory.pairs) <= T.PAIRS_AT_MOST


SAID = """besok pagi kita berangkat jam tujuh dari rumah ya
tolong kirim alamat lengkap dan nomor telepon yang bisa dihubungi
maaf saya terlambat karena jalanan macet dan hujan deras
nanti malam kita makan bakso di warung dekat stasiun
apakah sudah ada kabar dari dokter tentang hasil pemeriksaan ibu
saya sudah transfer uangnya tadi siang silakan dicek kembali
jangan lupa membawa payung dan jaket kalau pergi keluar
aku nggak bisa datang hari ini soalnya masih banyak kerjaan
selamat ulang tahun semoga panjang umur dan sehat selalu
can you send me the address of the hotel please
i will be there in about twenty minutes sorry for the delay
the meeting tomorrow has been moved to the afternoon
thank you very much for your help with the computer
please remember to buy some milk and bread on the way home
let me know when you have finished reading the report
she said that the weather would be better next week"""


def test_a_quick_thumb(tmp_path):
    """Touches that scatter around the keys as a thumb's do (3 to 4 mm wide, 1.6 times a key's half): how many words arrive as they
    were meant, without and with the words. This is what all the rest is for."""
    chance = random.Random(8)
    board = K.places(K.layout(K.LETTERS), 360)
    plain = put = total = 0
    for line in SAID.splitlines():
        field = Field(tmp_path, learn=False)
        without = []
        for word in line.split():
            letters, spots = [], []
            for c in word:
                x, y = PLACES[c]
                tx, ty = chance.gauss(x, 10.5), chance.gauss(y, 11) + K.LOWER_BY
                ty = max(ty, K.STRIP + K.LOWER_BY)
                at = K.key_at(board, tx, ty, letters[-1] if letters else "")
                key = board[at[0]][at[1]][0]
                letters.append(key.text if key.kind == K.CHAR else c)
                spots.append((tx, ty - K.LOWER_BY))
            without.append("".join(letters))
            field.write(without[-1] + " ", [*spots, None])
        want, got = line.split(), field.text.lower().split()
        total += len(want)
        plain += sum(a == b for a, b in zip(want, without))
        put += sum(a == b for a, b in zip(want, got))
    print("%d words: %d right as touched, %d with the keyboard's help" % (total, plain, put))
    assert plain / total < 0.80 and put / total > 0.90


def test_nothing_that_was_typed_right_is_made_wrong(tmp_path):
    for line in SAID.splitlines():
        assert Field(tmp_path).write(line + " ").lower().replace("i'm", "im") == line + " "


def test_it_is_quick_enough(tmp_path):
    """A letter costs 2 ms on the laptop, five to eight times that on the phone's small cores: after the letter is out, not before."""
    import time
    field = Field(tmp_path)
    took = []
    for c in "menyelamatkannya terimakasih pengembangan":
        began = time.perf_counter()
        field.write(c)
        field.words()
        took.append(time.perf_counter() - began)
    assert sorted(took)[len(took) // 2] < 0.012


def test_after_a_tap_words_are_put_right_again(tmp_path):
    field = Field(tmp_path)
    field.write("makan ")
    field.typist.tapped(T.time.monotonic() + 1)
    assert not field.words() and field.write("besol ").endswith("besok ")
