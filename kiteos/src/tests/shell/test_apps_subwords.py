"""Subtitles that are words: kiteapps/subwords.py (letters, .ass) and lines that are on together (no GTK, no GStreamer)."""
import os
import random
import sys

import pytest

SHELL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell")
sys.path.insert(0, os.path.join(SHELL, "usr", "lib", "kite", "apps"))

from kiteapps import picsub, subwords  # noqa: E402

S = picsub.SECOND
HEAD = """[Script Info]
PlayResY: 720

[V4+ Styles]
Format: Name, Fontname, Fontsize, Alignment
Style: Default,Arial,20,2
Style: Note,Arial,20,8
Style: Sign,Arial,20,5

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def line(text, start=2, end=5, style="Default"):
    return "Dialogue: 0,0:00:%05.2f,0:00:%05.2f,%s,,0,0,0,,%s\n" % (start, end, style, text)


def on(steps, seconds):
    known = picsub.Timeline()
    known.add(steps)
    step, _after, change = known.at(int(seconds * S))
    return (step.picture.low, step.picture.high) if step else None, change


# --------------------------------------------------------------- styles --
@pytest.mark.parametrize("text, style, low, high", [
    (r"{\p1}m 0 0 l 100 0 100 100 0 100{\p0}", "Default", (), ()),
    (r"{\an5\p4}m 0 0 l 100 0", "Default", (), ()),
    (r"{\p1}m 0 0 l 1 1{\p0}said", "Default", ("said",), ()),
    (r"{\pbo5\fs20}said", "Default", ("said",), ()),                       # (not a drawing)
    (r"{\i1}one{\i0}\Ntwo\hthree {a remark}", "Default", ("one\ntwo three",), ()),
    (r"SHOP", "Sign", (), ("SHOP",)), (r"above", "Note", (), ("above",)), (r"{\an2}below", "Note", ("below",), ()),
    (r"{\an8}above", "Default", (), ("above",)), (r"{\pos(640,100)}SHOP", "Default", (), ("SHOP",)),
    (r"{\move(640,300,10,20)}CAR", "Default", (), ("CAR",)), (r"{\pos(640,650)}said a little higher", "Default", ("said a little higher",), ()),
    (r"a < b & c", "Default", ("a &lt; b &amp; c",), ()), (r"{\an8}", "Default", (), ()),
])
def test_what_is_said_and_what_is_written(text, style, low, high):
    steps = subwords.Styled().file(HEAD + line(text, style=style))
    assert (on(steps, 3)[0] or ((), ())) == (low, high)
    inside = subwords.Styled(HEAD).feed(("7,0,%s,,0,0,0,,%s" % (style, text)).encode(), 2 * S, 3 * S)      # as Matroska has it
    assert (on(inside, 3)[0] or ((), ())) == (low, high)


def test_a_sign_does_not_take_the_words_away():
    steps = subwords.Styled().file(HEAD + line("a long sentence", 2, 9) + line(r"{\pos(9,9)}SHOP", 3, 5) + line(r"{\p1}m 0 0 l 9 9", 3, 9) +
                                   line(r"{\pos(9,9)\bord5}SHOP", 3, 5))      # its shadow, a line of its own
    assert on(steps, 4) == ((("a long sentence",), ("SHOP",)), 5 * S)
    assert on(steps, 6) == ((("a long sentence",), ()), 9 * S)


def test_lines_that_are_on_together():
    words = subwords.Lines()
    steps = [s for text, start, long in ((b"long", 5, 4), (b"inside", 6, 1), (b"with it", 6, 2)) for s in words.feed(text, start * S, long * S)]
    known = picsub.Timeline()
    known.add(steps + steps)                            # told again after a jump
    said = [known.at(int(t * S)) for t in (5, 6.5, 7.5, 8.5, 9.5)]
    assert [s[0] and s[0].picture.text for s in said] == ["long", "long\ninside\nwith it", "long\nwith it", "long", None]
    assert [s[2] for s in said] == [6 * S, 7 * S, 8 * S, 9 * S, None]
    known.forget(int(8.5 * S))
    assert known.at(int(8.5 * S))[0].picture.text == "long"
    known.forget(20 * S)
    assert len(known.steps) == 1


def test_lines_that_only_touch_do_not_flash():
    """End 3.08 s, the next one from 3.00 s: files are full of it, and both stood there for a moment."""
    steps = subwords.subrip("1\n00:00:01,000 --> 00:00:03,080\none\n\n2\n00:00:03,000 --> 00:00:05,000\ntwo\n\n"
                            "3\n00:00:04,000 --> 00:00:07,000\nsaid with it\n\n4\n00:00:08,000 --> 00:00:09,000\n- both\n\n5\n00:00:08,000 --> 00:00:09,000\n- of them\n")
    assert [on(steps, t)[0][0] for t in (2.9, 3.04, 4.9, 6, 8.5)] == [("one",), ("two",), ("two", "said with it"), ("said with it",), ("- both", "- of them")]
    assert on(steps, 3.04)[1] == 4 * S


def test_a_long_line_does_not_keep_the_short_ones_that_are_over():
    known = picsub.Timeline(100)
    known.add([picsub.Step(0, picsub.Words("a sign", True), 600 * S)])
    for n in range(1, 3000):
        known.forget(n * S // 10)
        assert known.add([picsub.Step(n * S // 10, picsub.Words("line %d" % n), (n + 1) * S // 10)])
    assert len(known.steps) < 5 and on(known.steps, 299.95)[0] == (("line 2999",), ("a sign",))


def test_animated_letters_are_no_column():
    letters = "".join(line(r"{\pos(%d,40)\fad(9,9)}%s" % (n * 9, c), 2 + n * 0.1, 5, "Sign") for n, c in enumerate("karaoke"))
    parts = "".join(line(r"{\pos(%d,40)}%s" % (n * 9, c), 2 + n * 0.1, 5, "Sign") for n, c in enumerate(("ki", "mi", "no", "koto", "ga")))
    said = line("what is said", 1, 6)
    for pieces in (letters, parts):
        steps = subwords.Styled().file(HEAD + said + pieces)
        assert [on(steps, t)[0] for t in (2.1, 3, 4.9)] == [(("what is said",), ())] * 3
    alone = subwords.Styled().file(HEAD + said + line(r"{\pos(9,40)}BAR", 2, 5, "Sign") + line(r"{\pos(9,90)}No", 2, 5, "Sign"))
    assert on(alone, 3)[0] == (("what is said",), ("BAR", "No"))


def test_subrip():
    text = ("\n\n1\n00:00:01,000 --> 00:00:09,000\n<font color=\"#ff0000\">the <b>long</b></font> one\n\n2\n00:00:02,000 --> 00:00:03,000  X1:1 X2:2\n{\\an8}inside\n\n"
            "00:00:04.500-->00:00:05.000\n12\n\nwith a gap <i>& no end\n3\n0:00:10,0 --> 0:00:11,0\nEstrag&oacute;n &lt;3 a < b </i>\n\n4\n00:00:13,000 --> 00:00:12,000\nback\n")
    for file in (text, text.replace("\n", "\r\n"), text.rstrip()):
        steps = subwords.subrip(file)
        assert [(s.start / S, s.end / S, s.picture.low or s.picture.high) for s in steps] == [
            (1, 9, ("the <b>long</b> one",)), (2, 3, ("inside",)), (4.5, 5, ("12\nwith a gap <i>&amp; no end</i>",)), (10, 11, ("Estragón &lt;3 a &lt; b",))]
        assert on(steps, 2.5)[0] == (("the <b>long</b> one",), ("inside",)) and on(steps, 6)[0][0] == ("the <b>long</b> one",)
    assert subwords.subrip("no such file") == [] and subwords.clean("<i><b>x</i></b> &eacute;") == "<i><b>x</b></i> é"


def test_too_many_lines_are_a_few():
    steps = [picsub.Step(S + n, picsub.Words("line %d" % n, n % 2), 9 * S) for n in range(5000)]
    known = picsub.Timeline(9999)
    known.add(steps)
    words = known.at(5 * S)[0].picture
    low, high = words.low, words.high
    assert low[-1] == "line 4998" and len(low) == picsub.LOW and len(high) == picsub.HIGH


def test_orders_in_other_files():
    step = subwords.Lines().feed(br"{\an8}<i>above</i>", S, S)[0]
    assert step.picture.high == ("<i>above</i>",) and subwords.Lines().feed(b"{braces} stay", S, S)[0].picture.text == "{braces} stay"
    assert subwords.Lines().feed(b"nil\0 and \x01 bell", S, S)[0].picture.text == "nil and  bell"


WEB = """WEBVTT - a film
Language: en

STYLE
::cue(.loud) { color: red }

NOTE
a remark --> of
two lines

intro
00:02.000 --> 00:05.000 line:0 position:50% align:center
<v Roger Bingham>We are in <c.loud.x>New York</c> City

00:00:06.000 --> 00:00:09.000
- <i.foreign>Tom &amp; Jerry</i>
- <00:00:07.000>second&nbsp;line

3
00:00:11.000 --> 00:00:14.000 line:85%,end
<lang en><b>low</b></lang>

00:00:16.000\t-->\t00:00:18.000\tline:10%
h&iacute;gh
"""


def test_web_subtitles():
    for text in (WEB, WEB.replace("\n", "\r\n")):
        steps = subwords.Web().file(text)
        assert [on(steps, t)[0] for t in (3, 8, 12, 17)] == [
            ((), ("We are in New York City",)), (("- <i>Tom &amp; Jerry</i>\n- second line",), ()), (("<b>low</b>",), ()), ((), ("h\u00edgh",))]
        assert len(steps) == 4
    words = subwords.Web(headed=True).feed(b"intro\nline:0 align:start\n<v A>one\ntwo", S, S)[0].picture      # as ffmpeg has it
    assert (words.low, words.high) == ((), ("one\ntwo",))
    assert subwords.Web(headed=True).feed(b"\n\nwords", S, S)[0].picture.text == "words" and subwords.Web(True).feed(b"\n\n", S) == []
    assert subwords.Web().feed(b"a line\nof two", S, S)[0].picture.text == "a line\nof two"


def test_damaged_styles_never_raise():
    whole = HEAD + line(r"{\an8\pos(3,4)\p1}m 0 0{\p0}x", style="Sign") + line("a, b")
    dice = random.Random(2)
    for _ in range(3000):
        text = list(whole)
        for _n in range(dice.randint(1, 8)):
            text[dice.randrange(len(text))] = dice.choice("{}\\,:()0123456789\n[]pan\0\ud7a3")
        subwords.Styled().file("".join(text))
        subwords.Styled("".join(text)).feed("".join(text[-80:]).encode(), S, S)
        subwords.Web().file("".join(text) + WEB[dice.randrange(200):])


# -------------------------------------------------------------- letters --
TEXTS = {
    "cp1251": "Привет, как дела? Я не знаю, что это такое.", "koi8-r": "Привет, как дела? Я не знаю, что это такое.",
    "cp1253": "Καλημέρα, τι κάνεις σήμερα; Δεν ξέρω τι είναι αυτό.", "cp1255": "שלום, מה שלומך היום? אני לא יודע מה זה.",
    "cp1256": "مرحبا، كيف حالك اليوم؟ لا أعرف ما هذا.", "cp874": "สวัสดีครับ วันนี้เป็นอย่างไรบ้าง ผมไม่รู้ว่านี่คืออะไร",
    "gb18030": "你好，今天天气很好。我不知道这是什么。", "big5hkscs": "你好，今天天氣很好。我不知道這是什麼。",
    "cp932": "こんにちは、今日はいい天気ですね。これは何ですか。", "euc_jp": "こんにちは、今日はいい天気ですね。これは何ですか。",
    "cp949": "안녕하세요, 오늘 날씨가 좋네요. 이게 뭔지 모르겠어요.",
    "cp1250": "Příliš žluťoučký kůň úpěl ďábelské ódy. Dobrý den, co děláš?", "cp1254": "Günaydın, bugün nasılsın? Bunun ne olduğunu bilmiyorum, şimdi değil.",
    "cp1252": "Ça va très bien – où est la fenêtre ? Mañana, über, søster, «déjà vu»…",
}


@pytest.mark.parametrize("name", TEXTS)
def test_letters_are_guessed(name):
    for turn in (1, 40):
        text = "".join("%d\r\n00:00:%02d,000 --> 00:00:%02d,500\r\n%s\r\n\r\n" % (n + 1, n, n, TEXTS[name]) for n in range(turn))
        assert subwords.decoded(text.encode(name)) == text


ORDINARY = {
    "cp1252": ["¶¶ la la la ¶¶|Hello there, what is it?|¶¶", "Wait –– no!|I…… do not know", "“Hello,” she said. “It’s me…”|– Yes. – No.|café", "Dov’è",
               "Dov’è andato? È già l’età dell’oro.|Perché c’è così poca città?", "« Où est-elle ? »|L’été, à l’école… «»|Ça m’étonne ¶¶",
               "„Schöne Grüße“ – ÄÖÜß|Er heißt Jürgen…", "¿¡Qué!? ¡¡Año!!|«¿Qué pasó, señor?»", "¶¶|“…”|––", "Tere õhtust, mis sa teed?|Šokolaad on žürii töö, nõu ja jõud.",
               "Það er gott að sjá þig.|Hvað ertu að gera? Ég veit það ekki.", "Não, não é possível. As ações são três.|Você está aí, irmã?"],
    "cp1250": ["Jó napot! Hogy vagy? Őszintén szólva jól.|Nem tudom, mi történt az esőben, a tűz előtt.", "Bună ziua, ce mai faci? Nu ştiu.|Aşa că am plecat în oraş şi ţara.",
               "Cześć, jak się masz?|Nie wiem, może później."],
    "cp1254": ["Günaydın, nasılsın?|Bilmiyorum, şimdi değil."], "cp1253": ["Καλημέρα, τι κάνεις;|Δεν ξέρω."],
    "cp1251": ["Привет, как дела?|Я не знаю.", "Привет, как дела?|Hello, how are you today?|Я не знаю.|I do not know."],
    "cp949": ["안녕하세요, 이게 뭐예요?|나는 몰라요."], "cp932": ["こんにちは、元気ですか。|何も分かりません。"], "euc_jp": ["こんにちは、元気ですか。|何も分かりません。"],
    "gb18030": ["你好，今天怎么样？|我不知道。", "你好", "你好，今天怎么样？|Hello, how are you today?|我不知道。|I do not know."], "big5hkscs": ["你好，今天怎麼樣？|我不知道。", "你好"],
}


@pytest.mark.parametrize("name", ORDINARY)
def test_ordinary_files_keep_their_letters(name):
    """An English film with "¶¶" for a song got Korean signs (audit, 27 December 2026)."""
    def file(lines):
        return "".join("%d\n00:%02d:%02d,000 --> 00:%02d:%02d,500\n%s\n\n" % (n + 1, n // 60, n % 60, n // 60, n % 60, line) for n, line in enumerate(lines))
    for lines in ORDINARY[name]:
        lines = lines.split("|")
        for text in (file(lines), file(lines * 60)) + ((file(lines + ["And an <i>ordinary</i> line."] * 200),) if name in ("cp1252", "cp1250", "cp1254") else ()):
            assert subwords.decoded(text.encode(name)) == text


def test_letters_that_say_what_they_are():
    text = "1\n00:00:01,000 --> 00:00:02,000\nПривет, café 你好\n\n"
    for data in (text.encode(), text.encode("utf-8-sig"), text.encode("utf-16"), text.encode("utf-16-le"), text.encode("utf-16-be")):
        assert subwords.decoded(data) == text
    assert subwords.decoded("ß é".encode("cp1252")) == "ß é" and subwords.decoded(b"") == ""
    assert isinstance(subwords.decoded(bytes(range(256)) * 9), str)
