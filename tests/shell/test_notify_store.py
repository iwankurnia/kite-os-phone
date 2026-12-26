"""Notifications (work package B): the store and queue, the body's markup,
actions, timeouts, image checks and do-not-disturb's file. No screen."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import notify  # noqa: E402
from kiteshell.notify import CRITICAL, LOW, NORMAL, Note, Store  # noqa: E402


def note(summary="s", **kw):
    return Note(app=kw.pop("app", "Test"), summary=summary, **kw)


# ---------------------------------------------------------------- markup --
def test_markup_keeps_allowed_tags():
    assert notify.clean_markup("From <b>Anna</b>: <i>hi</i> <u>u</u>") == "From <b>Anna</b>: <i>hi</i> <u>u</u>"


def test_markup_escapes_and_drops_unknown():
    assert notify.clean_markup("1 < 2 & <span>x</span>") == "1 &lt; 2 &amp; x"
    assert notify.clean_markup("<script>alert(1)</script>ok") == "alert(1)ok"


def test_markup_closes_open_tags_and_mismatches():
    assert notify.clean_markup("<b>bold") == "<b>bold</b>"
    assert notify.clean_markup("<b><i>x</b> y") == "<b><i>x</i></b> y"
    assert notify.clean_markup("stray </i> end") == "stray  end"


def test_markup_links_images_breaks():
    out = notify.clean_markup('<a href="https://kite.example/?a=1&b=2">site</a>')
    assert out == '<a href="https://kite.example/?a=1&amp;b=2">site</a>'
    assert notify.clean_markup('<img src="x.png" alt="a picture"/>') == "a picture"
    assert notify.clean_markup("one<br>two") == "one\ntwo"


def test_plain_text():
    assert notify.plain_text("From <b>Anna</b> &amp; co<br/>bye") == "From Anna & co\nbye"


# --------------------------------------------------------------- actions --
def test_parse_actions():
    assert notify.parse_actions(["default", "Open", "yes", "Yes", "no", "No"]) == (True, [("yes", "Yes"), ("no", "No")])
    assert notify.parse_actions(["a", "A", "odd"]) == (False, [("a", "A")])
    assert notify.parse_actions(["b", ""]) == (False, [])          # no label: no button
    assert notify.parse_actions([]) == (False, [])


def test_timeouts():
    assert notify.timeout_ms(-1, NORMAL) == notify.DEFAULT_MS
    assert notify.timeout_ms(0, NORMAL) is None                    # never
    assert notify.timeout_ms(12000, LOW) == 12000
    assert notify.timeout_ms(10, NORMAL) == notify.MIN_MS
    assert notify.timeout_ms(3000, CRITICAL) is None               # critical stays


def test_image_ok():
    assert notify.image_ok(2, 2, 8, True, 8, 4, 16)
    assert notify.image_ok(2, 2, 6, False, 8, 3, 12)
    assert not notify.image_ok(2, 2, 8, True, 8, 3, 16)            # channels do not match alpha
    assert not notify.image_ok(2, 2, 8, True, 8, 4, 10)            # too few bytes
    assert not notify.image_ok(0, 2, 8, True, 8, 4, 16)
    assert not notify.image_ok(2, 2, 8, True, 16, 4, 16)
    assert not notify.image_ok(4096, 4096, 16384, True, 8, 4, 4096 * 16384)   # over the limit


def test_icon_path():
    assert notify.icon_path("file:///tmp/a%20b.png") == "/tmp/a b.png"
    assert notify.icon_path("/usr/share/x.svg") == "/usr/share/x.svg"
    assert notify.icon_path("mail-unread") is None
    assert notify.icon_path("") is None


# ----------------------------------------------------------------- store --
def test_three_shown_rest_queued_newest_last():
    s = Store(burst=0)                    # one app's burst folds (test_shell_xsh.py): not here
    results = [s.add(note(str(i))) for i in range(5)]
    assert results == ["shown"] * 3 + ["queued"] * 2
    assert [n.summary for n in s.shown] == ["0", "1", "2"]
    gone, promoted = s.close(s.shown[0].id)
    assert gone.summary == "0" and [n.summary for n in promoted] == ["3"]
    assert [n.summary for n in s.shown] == ["1", "2", "3"]


def test_critical_jumps_the_queue():
    s = Store(burst=0)
    for i in range(3):
        s.add(note(str(i)))
    s.add(note("a"))
    s.add(note("b"))
    s.add(note("crit", urgency=CRITICAL))
    assert [n.summary for n in s.waiting] == ["crit", "a", "b"]


def test_ids_never_zero_and_replace():
    s = Store()
    s.last_id = 0xFFFFFFFF
    first = note("one")
    s.add(first)
    assert first.id == 1
    newer = note("two")
    assert s.add(newer, replaces_id=first.id) == "replaced"
    assert newer.id == first.id and s.shown == [newer]
    assert [r["summary"] for r in s.history()] == ["two"]          # replaced in the history too


def test_replace_unknown_id_keeps_it():
    s = Store()
    n = note("x")
    assert s.add(n, replaces_id=42) == "shown"
    assert n.id == 42 and s.new_id() == 43


def test_cards_too_tall_for_the_screen_leave_oldest_first():
    s = Store()
    s.add(note("battery", urgency=CRITICAL))
    for n in ("2", "3", "waits"):
        s.add(note(n))
    gone = s.first_to_go()
    assert gone.summary == "2"
    s.full = True
    assert s.close(gone.id) == (gone, [])                      # none comes up from the queue into the room just made
    s.full = False
    assert s.first_to_go().summary == "battery" and [n.summary for n in s.waiting] == ["waits"]


def test_few_lines():
    assert notify.few_lines("a word") == ("a word", 4)
    assert notify.few_lines("x" * 90) == ("x" * 90, 4)
    assert notify.few_lines("Iwan\n" + "x" * 90) == ("Iwan\n" + "x" * 90, 3)
    assert notify.few_lines("a\n\nb\nc\nd\ne\nf") == ("a\nb\nc\nd e f", 1)
    text, lines = notify.few_lines("\n".join(["y" * 90] * 4))
    assert lines == 1


def test_replace_queued_stays_queued():
    s = Store(show_max=1)
    s.add(note("a"))
    b = note("b")
    s.add(b)
    c = note("c")
    assert s.add(c, replaces_id=b.id) == "queued"
    assert s.waiting == [c]


def test_tag_replaces_same_app():
    s = Store()
    a = note("vol 10", tag="volume")
    s.add(a)
    b = note("vol 20", tag="volume")
    assert s.add(b) == "replaced" and b.id == a.id
    c = note("other app", tag="volume", app="Other")
    assert s.add(c) == "shown"


def test_close_queued_and_unknown():
    s = Store(show_max=1)
    s.add(note("a"))
    b = note("b")
    s.add(b)
    assert s.close(b.id) == (b, [])
    assert s.close(999) == (None, [])


def test_do_not_disturb_goes_to_history_only():
    s = Store()
    s.dnd = True
    assert s.add(note("quiet")) == "silent"
    assert s.add(note("loud", urgency=CRITICAL)) == "shown"
    assert [r["summary"] for r in s.history()] == ["loud", "quiet"]
    assert [n.summary for n in s.shown] == ["loud"]
    assert s.add(note("The computer did not restart", category="x-kite.answer")) == "shown"      # it answers a button


def test_quiet_goes_to_history_only():
    """x-kite-quiet (the phone's earlier notifications): the list, no card,
    as under do not disturb; a critical one still comes up."""
    s = Store()
    assert s.add(note("earlier", quiet=True)) == "silent"
    assert s.add(note("urgent", quiet=True, urgency=CRITICAL)) == "shown"
    assert [n.summary for n in s.shown] == ["urgent"]
    assert [r["summary"] for r in s.history()] == ["urgent", "earlier"]


def test_history_kept_in_order_of_time():
    """A notification that happened earlier (x-kite-time) goes below newer
    ones, not on top of the list."""
    s = Store(keep=3)
    s.add(note("now", when=1000.0))
    s.add(note("an hour ago", when=1000.0 - 3600, quiet=True))
    s.add(note("a minute ago", when=1000.0 - 60, quiet=True))
    assert [r["summary"] for r in s.history()] == ["now", "a minute ago", "an hour ago"]
    # full: an older one than all kept is not kept; a newer one pushes the oldest out
    s.add(note("a day ago", when=1000.0 - 86400, quiet=True))
    assert [r["summary"] for r in s.history()] == ["now", "a minute ago", "an hour ago"]
    s.add(note("ten minutes ago", when=1000.0 - 600, quiet=True))
    assert [r["summary"] for r in s.history()] == ["now", "a minute ago", "ten minutes ago"]


def test_quiet_replacement_keeps_one_row():
    """The phone sends one again (it connected again): the same row, not two."""
    s = Store()
    first = note("chat", when=500.0, quiet=True)
    s.add(first)
    again = note("chat 2", when=600.0, quiet=True)
    s.add(again, first.id)
    assert again.id == first.id
    assert [r["summary"] for r in s.history()] == ["chat 2"]


def test_quiet_one_already_listed_is_not_listed_twice():
    """The phone's sender lost our ids (a sign-out) but the list was kept:
    the same words from the same app quietly again take the row they have."""
    s = Store()
    live = note("Ann", body="see you at 5", app="WhatsApp", when=100.0)
    s.add(live)
    again = note("Ann", body="see you at 5", app="WhatsApp", when=100.0, quiet=True)
    assert s.add(again) == "silent" and again.id == live.id
    other = note("Ann", body="and bring the cake", app="WhatsApp", when=110.0, quiet=True)
    s.add(other)
    assert other.id != live.id
    assert [r["body"] for r in s.history()] == ["and bring the cake", "see you at 5"]


def test_history_newest_first_capped_and_transient():
    s = Store(keep=3)
    for i in range(5):
        s.add(note(str(i)))
    s.add(note("t", transient=True))
    assert [r["summary"] for r in s.history()] == ["4", "3", "2"]
    first = s.history()[0]
    assert s.forget(first["id"]) and not s.forget(first["id"])
    s.clear()
    assert s.history() == []


def test_history_record_fields():
    s = Store()
    n = note("Meeting", body="Room <b>2</b>", icon="x-office-calendar",
             actions=["default", "Open", "snooze", "Snooze"], image_path="/tmp/p.png",
             desktop_entry="org.gnome.Calendar", when=1000.0)
    s.add(n)
    r = s.history()[0]
    assert r["id"] == n.id and r["app_name"] == "Test" and r["app_icon"] == "x-office-calendar"
    assert r["summary"] == "Meeting" and r["body"] == "Room 2" and r["markup"] == "Room <b>2</b>"
    assert r["time"] == 1000.0 and r["image"] == "/tmp/p.png" and r["pixbuf"] is None
    assert r["actions"] == [("default", ""), ("snooze", "Snooze")]
    assert r["desktop_entry"] == "org.gnome.Calendar"
    assert s.past_record(n.id) is not None and s.past_record(12345) is None
    # history() hands out copies: changing one does not change the store
    r["summary"] = "changed"
    assert s.history()[0]["summary"] == "Meeting"


def test_opened_stays_in_the_history():
    # owner, 2026-12-16: "keep notification until I clear or delete"
    s = Store()
    a, b = note("a", desktop_entry="org.kiteos.Files"), note("b")
    s.add(a)
    s.add(b)
    assert all(notify.is_unread(r) for r in s.history())
    s.close(a.id)                                                  # its card goes (opened, timed out, withdrawn)
    assert s.mark_opened(a.id) and not s.mark_opened(a.id) and not s.mark_opened(999)
    assert [(r["summary"], r["opened"]) for r in s.history()] == [("b", False), ("a", True)]
    assert [r["summary"] for r in s.history() if notify.is_unread(r)] == ["b"]
    assert s.forget(a.id) and [r["summary"] for r in s.history()] == ["b"]        # its x
    s.clear()
    assert s.history() == []


def test_mark_as_read():
    # owner, 2026-12-16: the badges count unread ones; read is opened or marked
    from kiteshell import clock
    s = Store()
    a = note("a", actions=["default", "Open", "yes", "Yes"])
    s.add(a)
    s.add(note("b"))
    assert s.mark_read([a.id, 999]) and not s.mark_read([a.id])
    rec = s.past_record(a.id)
    assert rec["read"] and not rec["opened"] and not notify.finished(rec)
    assert clock.note_buttons(rec) == [("yes", "Yes")] and clock.note_clickable(rec)      # its sender still listens
    assert s.mark_read([r["id"] for r in s.history()]) and len(s.history()) == 2
    assert not any(notify.is_unread(r) for r in s.history())
    s.add(note("c"))
    assert [r["summary"] for r in s.history() if notify.is_unread(r)] == ["c"]


def test_new_content_under_a_read_id_is_unread_again():
    s = Store()
    n = note("Ann", body="hi", app="Chat")
    s.add(n)
    s.close(n.id)
    s.mark_opened(n.id)
    s.add(note("Ann", body="hi", app="Chat", quiet=True), n.id)     # the phone connected again
    assert [r["read"] for r in s.history()] == [True]
    s.add(note("Ann", body="and bye", app="Chat", quiet=True), n.id)
    assert [(r["body"], r["read"]) for r in s.history()] == [("and bye", False)]
    s.mark_opened(n.id)
    s.add(note("Ann", body="and bye", app="Chat"), n.id)           # sent as a new one
    assert [r["read"] for r in s.history()] == [False]


def test_finished_records_and_their_buttons():
    from kiteshell import clock
    acts = [("default", ""), ("yes", "Yes"), ("no", "No"), ("a", "A"), ("b", "B")]
    rec = {"actions": acts, "opened": False}
    assert not notify.finished(rec) and clock.note_clickable(rec)
    assert clock.note_buttons(rec) == [("yes", "Yes"), ("no", "No"), ("a", "A")]
    rec["opened"] = True
    assert notify.finished(rec) and not clock.note_clickable(rec) and clock.note_buttons(rec) == []
    assert clock.note_clickable(dict(rec, desktop_entry="org.kiteos.Files"))       # its app still opens
    for lasting in ({"resident": True}, {"file": "/home/x/shot.png"}):
        kept = dict(rec, **lasting)
        assert not notify.finished(kept) and clock.note_clickable(kept) and len(clock.note_buttons(kept)) == 3


def test_opened_and_resident_are_saved(tmp_path):
    path = str(tmp_path / "list.json")
    s = Store()
    s.add(note("a", resident=True))
    s.add(note("b"))
    s.mark_opened(s.history()[0]["id"])
    assert notify.save_list(list(s.past), path)
    back = notify.load_list(path)
    assert [(r["summary"], r["read"], r["opened"], r["resident"]) for r in back] == \
        [("b", True, True, False), ("a", False, False, True)]
    old = notify.from_saved({"id": 4, "summary": "from before 2.3.19", "opened": "yes"})
    assert old["read"] is False and old["opened"] is False and old["resident"] is False


def test_temporary_pictures(monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    assert notify.temporary("/run/user/1000/kite/phone-notes/a.png") and notify.temporary("/tmp/x.png")
    assert not notify.temporary("/home/x/Pictures/a.png") and not notify.temporary("/tmp/../home/a.png")
    assert not notify.temporary("") and not notify.temporary("/tmpfile.png")


def test_dnd_file(tmp_path):
    path = str(tmp_path / "kite" / "notifications.json")
    assert notify.load_dnd(path) is False
    notify.save_dnd(True, path)
    assert notify.load_dnd(path) is True
    with open(path, "w") as f:
        f.write("[1, 2]")
    assert notify.load_dnd(path) is False


def test_module_functions_without_server():
    assert notify.server() is None or notify.history() is not None
    if notify.server() is None:
        assert notify.history() == []
        assert notify.connect_history_changed(lambda *_: None) == 0
        notify.dismiss(1)
        notify.clear_history()
        notify.invoke(1, "default")


def test_stale_id_from_another_app_keeps_that_apps_notification():
    # found 2026-12-08: the shell started again (ids from 1), the phone agent
    # still held an id from before and "replaced" another app's notification,
    # which left the list
    s = Store()
    mine = note("mine", app="Test")
    s.add(mine)
    s.close(mine.id)                                    # its card gone, still in the list
    phone = note("from the phone", app="WhatsApp")
    s.add(phone, replaces_id=mine.id)
    assert phone.id != mine.id
    assert sorted(r["summary"] for r in s.history()) == ["from the phone", "mine"]
    # the same app replacing its own (no card any more): kept as before
    again = note("from the phone, again", app="WhatsApp")
    s.add(again, replaces_id=phone.id)
    assert again.id == phone.id


# ------------------------------------- the list outlives the shell (2026-12-15) --
def test_list_saved_and_read_back(tmp_path):
    path = str(tmp_path / "kite" / "notification-list.json")
    s = Store()
    s.add(note("hello", app="Chat", body="<b>hi</b> there", desktop_entry="chat",
               actions=["default", "", "reply", "Reply"], urgency=CRITICAL))
    s.add(note("second", app="Mail"))
    records = s.history()
    records[0]["pixbuf"] = object()                     # never written
    assert notify.save_list(records, path)
    assert os.stat(path).st_mode & 0o777 == 0o600
    back = notify.load_list(path)
    assert [r["summary"] for r in back] == ["second", "hello"]
    hello = back[1]
    assert hello["app_name"] == hello["app"] == "Chat"
    assert hello["body"] == "hi there" and hello["markup"] == "<b>hi</b> there"
    assert hello["actions"] == [("default", ""), ("reply", "Reply")]
    assert hello["urgency"] == CRITICAL and hello["desktop_entry"] == "chat"
    assert hello["pixbuf"] is None and hello["image"] is None


def test_restored_list_keeps_ids_apart(tmp_path):
    path = str(tmp_path / "list.json")
    s = Store()
    for i in range(3):
        s.add(note("n%d" % i))
    notify.save_list(s.history(), path)
    fresh = Store()                                     # the shell started again
    fresh.restore(notify.load_list(path))
    new = note("after the restart")
    fresh.add(new)
    assert new.id == 4
    assert [r["summary"] for r in fresh.history()] == ["after the restart", "n2", "n1", "n0"]


def test_bad_list_file_is_ignored(tmp_path):
    path = tmp_path / "list.json"
    assert notify.load_list(str(path)) == []            # none yet
    path.write_text("{not json")
    assert notify.load_list(str(path)) == []
    path.write_text('{"notes": [{"id": "x"}, {"id": 0}, {"id": true}, 5, '
                    '{"id": 7, "summary": 3, "actions": [["a"], ["k", "Label"]]}, {"id": 7}]}')
    back = notify.load_list(str(path))
    assert [r["id"] for r in back] == [7]
    assert back[0]["summary"] == "" and back[0]["actions"] == [("k", "Label")]


def test_kept_pictures_tidied(tmp_path):
    folder = tmp_path / "pictures"
    folder.mkdir()
    keep, old = folder / "1-1.png", folder / "2-2.png"
    keep.write_bytes(b"x")
    old.write_bytes(b"x")
    notify.tidy_pictures([{"id": 1, "picture": str(keep)}], str(folder))
    assert keep.exists() and not old.exists()


def test_numbers_are_not_given_again_after_a_sign_in():
    first, second = Store(), Store()
    first.begin_ids(now=1735689600 + 1000)
    given = [first.new_id() for _ in range(3)]
    second.begin_ids(now=1735689600 + 1060)         # signed in again a minute later, the list had been cleared
    second.restore([])
    assert second.new_id() > max(given) and given[0] == 1001
    second.restore([{"id": 5000}])                  # the clock was wrong meanwhile: the list's are higher
    assert second.new_id() == 5001
