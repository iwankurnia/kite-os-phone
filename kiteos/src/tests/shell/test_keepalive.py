"""Who keeps the computer awake (kiteshell/keepalive.py): holds, cookies, a
vanished sender, the ScreenSaver and portal mapping, the logind mirror, and
what Settings shows (kitesettings/power.awake_rows). No D-Bus."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)

from kiteshell import keepalive as K  # noqa: E402


def test_holds_and_what_they_keep():
    r = K.Registry()
    assert not r.screen_on() and not r.stay_awake()
    video = r.add("screen", "org.kiteos.Video", "Playing a video", ":1.5")
    copy = r.add("awake", "org.kiteos.Files", "Copying files", ":1.7")
    assert video.cookie == 1 and copy.cookie == 2
    assert r.screen_on() and r.stay_awake()
    assert r.rows() == [(1, "screen", "org.kiteos.Video", "Playing a video", 0),
                        (2, "awake", "org.kiteos.Files", "Copying files", 0)]
    assert r.release(1).app_id == "org.kiteos.Video" and not r.screen_on() and r.stay_awake()


def test_only_the_owner_releases():
    r = K.Registry()
    hold = r.add("screen", "a", "", ":1.5")
    assert r.release(hold.cookie, ":1.9") is None and r.get(hold.cookie) is not None
    assert r.release(hold.cookie, ":1.5") is hold
    assert r.release(hold.cookie, ":1.5") is None            # twice: nothing
    assert r.release(12345) is None


def test_a_sender_that_leaves_takes_its_holds():
    r = K.Registry()
    r.add("screen", "firefox", "video-playing", ":1.5")
    r.add("awake", "firefox", "download", ":1.5")
    r.add("screen", "mpv", "", ":1.6")
    gone = r.vanished(":1.5")
    assert sorted(h.kind for h in gone) == ["awake", "screen"]
    assert r.senders() == {":1.6"} and r.screen_on() and not r.stay_awake()
    assert r.vanished(":1.99") == []


def test_cookies_are_not_given_again_until_they_wrap():
    r = K.Registry()
    first = r.add("screen", "a", "", ":1.1").cookie
    r.release(first)
    second = r.add("screen", "a", "", ":1.1").cookie
    assert second != first and second != 0
    r.last = K.MAX_COOKIE - 1
    assert r.add("screen", "b", "", ":1.2").cookie == K.MAX_COOKIE
    wrapped = r.add("screen", "c", "", ":1.3").cookie
    assert wrapped not in (0, second) and wrapped >= 1        # 1 is free again, the one in use is skipped


def test_one_program_cannot_fill_memory():
    r = K.Registry()
    for n in range(K.MAX_PER_SENDER):
        r.add("screen", "loop%d" % (n // K.MAX_PER_APP), "", ":1.9")
    with pytest.raises(K.Full):
        r.add("screen", "fresh", "", ":1.9")
    r.add("screen", "other", "", ":1.10")                     # others still can


def test_one_app_behind_a_shared_caller_is_limited_and_all_or_none():
    """The portal is one sender for every sandboxed app: a limit per app, and
    a request for two kinds takes both or neither (no hold left behind)."""
    r = K.Registry()
    for _ in range(K.MAX_PER_APP - 1):
        r.add("screen", "org.example.Loop", "", ":1.2")
    with pytest.raises(K.Full):
        r.add_all(["screen", "suspend"], "org.example.Loop", "", ":1.2")
    assert len(r.holds) == K.MAX_PER_APP - 1
    assert [h.kind for h in r.add_all(["screen", "suspend"], "org.example.Other", "x", ":1.2")] == ["screen",
                                                                                                     "suspend"]
    assert [h.kind for h in r.add_all(["screen"], "org.example.Loop", "", ":1.2")] == ["screen"]


def test_holds_carried_over_a_restart_keep_their_cookies():
    old = K.Registry()
    old.add("screen", "video", "playing", ":1.5")
    old.add("wake", "mail", "check", ":1.6", due=1000.0, window=60)
    new = K.Registry()
    for item in old.saved():
        assert new.restore(item["cookie"], item["kind"], item["app_id"], item["reason"], item["sender"],
                           item["due"], item["window"]) is not None
    assert new.rows() == old.rows()
    assert new.add("screen", "x", "", ":1.7").cookie == 3            # no cookie given twice
    assert new.restore(1, "screen", "dup", "", ":1.8") is None       # already in use
    assert new.restore(0, "screen", "zero", "", ":1.8") is None and new.restore(5, "bogus", "", "", ":1") is None


def test_names_and_reasons_are_tidied():
    r = K.Registry()
    hold = r.add("screen", "", "  two\nlines   " + "x" * 500, ":1.1")
    assert hold.app_id == "an app" and "\n" not in hold.reason and len(hold.reason) <= 200
    with pytest.raises(ValueError):
        r.add("everything", "a", "", ":1.1")


def test_wake_times_are_not_shown_as_holds_and_go_when_due():
    r = K.Registry()
    r.add("wake", "mail", "check", ":1.4", due=1000.0, window=600)
    r.add("wake", "mail", "later", ":1.4", due=5000.0)
    r.add("screen", "video", "", ":1.5")
    assert [h.kind for h in r.shown()] == ["screen"]
    assert not r.stay_awake() and r.rows()[0][4] == 1000
    assert [h.reason for h in r.due_wakes(999)] == []
    assert [h.reason for h in r.due_wakes(1000)] == ["check"]
    assert [h.reason for h in r.wakes()] == ["later"]


@pytest.mark.parametrize("flags,want", [
    (8, ["screen"]), (4, ["suspend"]), (12, ["screen", "suspend"]),
    (1, []), (2, []), (3, []), (15, ["screen", "suspend"]), (0, [])])
def test_portal_flags(flags, want):
    assert K.portal_kinds(flags) == want


def test_logind_mirror_never_blocks_shutdown():
    assert K.logind_inhibit("screen", "firefox", "video") == ("idle", "firefox", "video", "block")
    assert K.logind_inhibit("awake", "files", "") == ("idle", "files", "Keeping the computer awake", "block")
    what, _who, _why, mode = K.logind_inhibit("suspend", "flat", "download")
    assert what == "sleep" and mode == "block-weak"           # never a strong block on sleep
    assert K.logind_inhibit("suspend", "flat", "x", block_weak=False) is None
    assert K.logind_inhibit("wake", "mail", "x") is None
    for kind in K.KINDS:
        spec = K.logind_inhibit(kind, "a", "b")
        assert spec is None or "shutdown" not in spec[0]
        assert spec is None or not (spec[3] == "block" and "sleep" in spec[0])


# ------------------------------------------------------------ Settings' card --
def test_settings_lists_who_keeps_it_awake():
    sys.path.insert(0, os.path.join(os.path.dirname(SHELL), "ui"))
    from kitesettings import power
    rows = [(1, "screen", "org.kiteos.Video", "Playing a video", 0),
            (2, "wake", "mail", "check", 1000),
            (3, "awake", "brave-browser", "", 0),
            (4, "suspend", "org.example.Flat", "Downloading", 0),
            (5, "screen", "org.kiteos.Video", "Playing a video", 0)]          # the same twice: once
    names = {"brave-browser": "Brave"}
    assert power.awake_rows(rows, names.get) == [
        ("Video", "Keeps the screen on: Playing a video"),
        ("Brave", "Keeps the computer awake"),
        ("Flat", "Keeps the computer awake: Downloading")]
    assert power.awake_rows([]) == [] and power.awake_rows(None) == []
    assert power.app_name("") == "An app" and power.app_name("firefox") == "firefox"



# ---------------------------------------------------- carried over a restart --
def saved(**over):
    data = {"boot_id": "b1", "saved_at": 100.0, "requests": {"/req/1": [2]},
            "holds": [{"cookie": 1, "kind": "screen", "app_id": "video", "reason": "", "sender": ":1.5",
                       "due": 0, "window": 0},
                      {"cookie": 2, "kind": "screen", "app_id": "flat", "reason": "", "sender": ":1.9",
                       "due": 0, "window": 0}]}
    data.update(over)
    return data


def test_saved_holds_within_the_gap_without_portal_ones():
    got = K.parse_saved(saved(), "b1", 120.0, 30)
    assert [h["cookie"] for h in got] == [1]                  # the portal's request is left out


@pytest.mark.parametrize("data,now", [
    (saved(), 131.0),                                         # older than 30 s
    (saved(), 99.0),                                          # from the future
    (saved(boot_id="b2"), 120.0),                             # another boot
    (saved(saved_at=float("nan")), 120.0),
    (saved(saved_at=float("inf")), 120.0),
    (saved(saved_at=True), 120.0),
    (saved(holds=None), 120.0),
    (saved(requests=[]), 120.0),
    ([1, 2], 120.0),
    (None, 120.0),
    (saved(holds=[{"cookie": 1, "kind": "screen", "app_id": "a", "reason": "", "sender": ":1.1",
                   "due": float("nan"), "window": 0}]), 120.0),
    (saved(holds=[{"cookie": True, "kind": "screen", "app_id": "a", "reason": "", "sender": ":1.1",
                   "due": 0, "window": 0}]), 120.0),
    (saved(holds=[{"cookie": 3, "kind": "everything", "app_id": "a", "reason": "", "sender": ":1.1",
                   "due": 0, "window": 0}]), 120.0),
    (saved(holds=[{"cookie": 3, "kind": "screen", "app_id": None, "reason": "", "sender": ":1.1",
                   "due": 0, "window": 0}]), 120.0),
    (saved(holds=[{"cookie": 3, "kind": "screen", "app_id": "a", "reason": "", "sender": "org.x",
                   "due": 0, "window": 0}]), 120.0),
    (saved(holds=["x"]), 120.0)])
def test_odd_saved_holds_are_refused(data, now):
    with pytest.raises(ValueError):
        K.parse_saved(data, "b1", now, 30)
