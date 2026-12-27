"""A badge on the apps with notifications in the list (owner, 2026-12-15):
Start's tiles (kiteshell/start.py) and the Phone app's Apps tab (kite-phone,
from the shell's saved list). No screen."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
PHONE = os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone")
sys.path.insert(0, SHELL)
sys.path.insert(0, PHONE)

from kiteshell import start, startdata  # noqa: E402
from kitephone import sessions  # noqa: E402


def read(*parts):
    with open(os.path.join(ROOT, *parts)) as f:
        return f.read()


APPS = [{"id": "org.kiteos.Files.desktop", "name": "Files"},
        {"id": "brave-browser.desktop", "name": "Brave"},
        {"id": "phone.aq1.com.whatsapp.desktop", "name": "WhatsApp"},
        {"id": "org.kiteos.Screenshot.desktop", "name": "Screenshot"}]


def note(app_name, entry=""):
    return {"app_name": app_name, "desktop_entry": entry, "summary": "s", "time": 1.0}


def test_start_counts_by_desktop_entry_then_name():
    history = [note("WhatsApp", "phone.aq1.com.whatsapp"), note("WhatsApp", "phone.aq1.com.whatsapp"),
               note("Brave", "brave-browser.desktop"),
               note("Screenshot"),                          # no entry: by the app's name
               note("files", "unknown-entry"),              # an entry not installed: by name, any case
               note("Someone else"), note("", "")]          # neither: no app's
    assert start.note_counts(history, APPS) == {"phone.aq1.com.whatsapp.desktop": 2, "brave-browser.desktop": 1,
                                                "org.kiteos.Screenshot.desktop": 1,
                                                "org.kiteos.Files.desktop": 1}
    assert start.note_counts([], APPS) == {}
    # one that was read stays in the list but is not counted
    assert start.note_counts([dict(note("Brave"), read=True), note("Brave")], APPS) == {"brave-browser.desktop": 1}
    assert startdata.note_key(" Org.KiteOS.Files.desktop ") == "org.kiteos.files"


def test_badge_text_as_the_bells():
    for f in (start.badge_text, sessions.badge_text):
        assert [f(n) for n in (0, 1, 9, 10, 52)] == ["", "1", "9", "9+", "9+"]


def test_start_tiles_and_folders_carry_a_badge():
    source = read("packages", "kite-shell", "usr", "lib", "kite", "shell", "kiteshell", "start.py")
    apps = read("packages", "kite-shell", "usr", "lib", "kite", "shell", "kiteshell", "startapps.py")
    card = apps[apps.index("    def card(self"):apps.index("    def line(self")]
    assert 'members = s.cfg["folders"].get(key, []) if kind == "folder" else [key]' in card    # a folder counts its apps
    assert "s.badged(face, members)" in card
    assert "s.badge(members)" in apps[apps.index("    def row(self"):apps.index("    def open_folder(self")]
    # follows the list by its signal, never a timer
    watch = source[source.index("        def watch_notes"):source.index("        def count_notes")]
    assert '"history-changed"' in watch and "timeout_add" not in watch
    assert ".tile-badge" in read("packages", "kite-shell", "usr", "share", "kite", "shell", "start.css")


def test_phone_counts_from_the_saved_list(tmp_path, monkeypatch):
    path = tmp_path / "kite" / "notification-list.json"
    os.makedirs(str(path.parent))
    path.write_text(json.dumps({"version": 1, "notes": [
        note("WhatsApp", "phone.aq1.com.whatsapp"), note("WhatsApp", "phone.aq1.com.whatsapp.desktop"),
        note("Gmail", "phone.aq1.com.google.android.gm"), note("Telegram", "phone.other.org.telegram"),
        note("Files", "org.kiteos.Files"), dict(note("Gmail", "phone.aq1.com.google.android.gm"), read=True),
        "junk"]}))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert sessions.note_list_path() == str(path)
    records = sessions.read_note_list()
    assert len(records) == 6
    assert sessions.note_counts(records, "aq1") == {"com.whatsapp": 2, "com.google.android.gm": 1}
    assert sessions.note_counts(records, "other") == {"org.telegram": 1}
    path.write_text("not json")
    assert sessions.read_note_list() == []
    assert sessions.read_note_list(str(tmp_path / "none.json")) == []


def test_phone_picture_choices_beside_the_tabs():
    # owner, 2026-12-16: "on the front page on the top right, align with tab"
    source = read("packages", "kite-phone", "usr", "lib", "kite", "phone", "kite-phone")
    assert "self.header.pack_end(self.build_picture())" in source
    settings = source[source.index("        def build_settings"):source.index("        def open_settings")]
    assert "Picture quality" not in settings and "frame rate" not in settings
    assert "self.picture.set_visible(on_apps)" in source


def test_phone_app_tiles_badged_and_the_list_watched():
    source = read("packages", "kite-phone", "usr", "lib", "kite", "phone", "kite-phone")
    assert "kite-phone-badge" in source and "child.badge = badge" in source
    watch = source[source.index("        def watch_note_list"):source.index("        def read_note_list")]
    assert "monitor_file" in watch and "timeout_add" not in watch
