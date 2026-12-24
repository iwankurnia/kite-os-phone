"""The emoji picker (Super+.): GTK's emoji list, the search and its order,
skin tones, the recent list (kiteshell/emoji.py), and the way the text
reaches kite-osk when the on-screen keyboard holds the input method
(kiteshell/insert.py, oskmodel.parse_type_request). No display needed: GTK
registers its emoji data when it is imported."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)

from kiteshell import emoji, insert, oskmodel  # noqa: E402

ROWS = [
    ((128512,), "grinning face", ("cheerful", "face", "grin", "happy", "smile"), 0),
    ((128515,), "grinning face with big eyes", ("face", "mouth", "open", "smile"), 0),
    ((128522,), "smiling face with smiling eyes", ("blush", "eye", "face", "smile"), 0),
    ((128077, 0), "thumbs up", ("+1", "good", "hand", "like", "thumb", "up", "yes"), 1),
    ((0,), "light skin tone", (), 2),
    ((129456,), "red hair", (), 2),
    ((10084, 65039), "red heart", ("heart", "love"), 8),
    ((128152,), "heart with arrow", ("cupid", "heart"), 8),
    ((128571,), "smiling cat with heart-eyes", ("cat", "heart", "love"), 3),
    ((127988, 917607, 917602, 917623, 917612, 917619, 917631), "flag: Wales", ("flag", "gbwls"), 9),
]


@pytest.fixture
def emojis():
    return emoji.parse(ROWS)


def by_name(found):
    return [e.name for e in found]


# ------------------------------------------------------------- the data --
def test_components_are_left_out_and_order_is_kept(emojis):
    assert "light skin tone" not in by_name(emojis) and "red hair" not in by_name(emojis)
    assert [e.index for e in emojis] == list(range(len(emojis)))
    assert by_name(emoji.in_group(emojis, 8)) == ["red heart", "heart with arrow"]


def test_skin_tones(emojis):
    thumbs = next(e for e in emojis if e.name == "thumbs up")
    assert thumbs.toned
    assert thumbs.text(0) == "\U0001F44D"
    assert thumbs.text(3) == "\U0001F44D\U0001F3FD"
    assert thumbs.text(99) == "\U0001F44D"
    heart = next(e for e in emojis if e.name == "red heart")
    assert not heart.toned and heart.text(5) == "\u2764\ufe0f"
    assert emoji.strip_tones(thumbs.text(5)) == thumbs.text(0)
    assert emoji.names_by_text(emojis)[thumbs.text(0)] == "thumbs up"


def test_gtk_data_loads():
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk  # noqa: F401  (registers GTK's resources)
    found = emoji.load()
    assert len(found) > 1500
    assert {e.group for e in found} == {0, 1, 3, 4, 5, 6, 7, 8, 9}
    assert found[0].text() == "\U0001F600" and found[0].name == "grinning face"
    assert any(e.toned for e in found)
    assert emoji.search(found, "thumbs up")[0].name == "thumbs up"


def test_unreadable_data_is_an_empty_list():
    gi = pytest.importorskip("gi")
    from gi.repository import GLib

    def missing(*_a):
        raise GLib.Error("no such resource")
    assert emoji.load(lookup=missing) == []


# ------------------------------------------------------------ the search --
def test_whole_name_first_then_names_that_begin_with_it(emojis):
    assert by_name(emoji.search(emojis, "red heart"))[0] == "red heart"
    found = by_name(emoji.search(emojis, "heart"))
    assert found[0] == "heart with arrow"               # the name begins with the word
    assert found.index("red heart") < found.index("smiling cat with heart-eyes")


def test_name_words_rank_above_keywords(emojis):
    found = by_name(emoji.search(emojis, "smiling"))
    assert found[0] == "smiling face with smiling eyes"
    found = by_name(emoji.search(emojis, "smile"))      # a keyword of all three: GTK's order
    assert found == ["grinning face", "grinning face with big eyes", "smiling face with smiling eyes"]
    assert by_name(emoji.search(emojis, "heart-eyes")) == ["smiling cat with heart-eyes"]


def test_as_you_type_and_every_word_must_match(emojis):
    assert by_name(emoji.search(emojis, "gri")) == ["grinning face", "grinning face with big eyes"]
    assert by_name(emoji.search(emojis, "grinning big")) == ["grinning face with big eyes"]
    assert emoji.search(emojis, "grinning zebra") == []
    assert by_name(emoji.search(emojis, "  THUMBS  ")) == ["thumbs up"]
    assert by_name(emoji.search(emojis, "+1")) == ["thumbs up"]
    assert by_name(emoji.search(emojis, "wales")) == ["flag: Wales"]
    assert emoji.search(emojis, "") == [] and emoji.search(emojis, "   ") == []
    assert len(emoji.search(emojis, "face", limit=2)) == 2


# ------------------------------------------------------ recent and tone --
def test_recent_list(tmp_path):
    path = str(tmp_path / "state" / "kite" / "emoji-recent")
    assert emoji.read_recent(path) == []
    recent = []
    for text in ("a", "b", "c", "a"):
        recent = emoji.push_recent(recent, text)
    assert recent == ["a", "c", "b"]
    many = []
    for n in range(30):
        many = emoji.push_recent(many, chr(0x1F600 + n))
    assert len(many) == emoji.RECENT_MAX == 24 and many[0] == chr(0x1F600 + 29)
    assert emoji.write_recent(many, path)
    assert emoji.read_recent(path) == many
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n" + many[0] + "\n" + "x" * 40 + "\n")        # a repeat and a line too long: left out
    assert emoji.read_recent(path) == many


def test_recent_and_tone_live_in_the_state_folder():
    env = {"XDG_STATE_HOME": "/s", "HOME": "/h"}
    assert emoji.recent_path(env) == "/s/kite/emoji-recent"
    assert emoji.tone_path({"HOME": "/h"}) == "/h/.local/state/kite/emoji-tone"


def test_tone_is_remembered(tmp_path):
    path = str(tmp_path / "tone")
    assert emoji.read_tone(path) == 0
    assert emoji.write_tone(4, path) and emoji.read_tone(path) == 4
    with open(path, "w") as f:
        f.write("9\n")
    assert emoji.read_tone(path) == 0


# ------------------------------------------------------- typing the pick --
def test_kite_osk_request_round_trip():
    request = insert.type_request("\U0001F44D\U0001F3FD", now=1000.0)
    assert oskmodel.parse_type_request(request, 1000.5) == "\U0001F44D\U0001F3FD"
    assert oskmodel.parse_type_request(request, 1003.0) is None          # stale: never typed later
    assert oskmodel.parse_type_request("garbage", 1000.0) is None
    assert oskmodel.parse_type_request("1000.0\n", 1000.0) is None
    assert len(oskmodel.parse_type_request("1000\n" + "x" * 500, 1000.0)) == oskmodel.TYPE_MAX
    assert oskmodel.type_path({"XDG_RUNTIME_DIR": "/run/user/7"}) == "/run/user/7/kite/osk-type"


def test_ask_osk_writes_the_request(tmp_path):
    env = {"XDG_RUNTIME_DIR": str(tmp_path)}
    assert insert.ask_osk("\U0001F600", env)
    with open(oskmodel.type_path(env), encoding="utf-8") as f:
        text = f.read()
    import time
    assert oskmodel.parse_type_request(text, time.time()) == "\U0001F600"


def test_without_the_keyboard_the_shell_types_it_itself(monkeypatch):
    """kite-osk not running: the shell's own virtual keyboard (here a stand-in)."""
    typed = []

    class FakeKeys:
        def __init__(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def type_text(self, text):
            typed.append(text)
    from kiteshell import vkbd
    monkeypatch.setattr(vkbd, "VirtualKeyboard", FakeKeys)
    monkeypatch.setattr(insert, "osk_running", lambda: False)
    asked = []
    monkeypatch.setattr(insert, "ask_osk", lambda text, env=None: asked.append(text) or True)
    assert insert.type_text("\U0001F600")
    assert typed == ["\U0001F600"] and asked == []
    monkeypatch.setattr(insert, "osk_running", lambda: True)
    assert insert.type_text("\U0001F601")
    assert asked == ["\U0001F601"] and typed == ["\U0001F600"]
    assert insert.type_text("") is False


def test_kite_osk_watches_for_requests():
    with open(os.path.join(SHELL, "kiteshell", "oskview.py"), encoding="utf-8") as f:
        text = f.read()
    assert "watch_type_requests(client)" in text and "M.parse_type_request" in text
    assert "client.commit_text(text)" in text
