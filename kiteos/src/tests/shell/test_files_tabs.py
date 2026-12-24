"""KiteOS Files: the tab model (kitefiles/tabs.py), without GTK."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "apps"))

from kitefiles import tabs  # noqa: E402


def locs(model):
    return [t.location for t in model]


def test_history_visit_back_forward():
    h = tabs.History("/a")
    assert not h.can_go_back and not h.can_go_forward
    assert h.visit("/b") and h.visit("/c")
    assert not h.visit("/c")                       # same place: no step
    assert h.go_back() == "/b" and h.go_back() == "/a"
    assert h.go_back() is None and h.location == "/a"
    assert h.go_forward() == "/b"
    h.visit("/x")                                  # a new step drops forward
    assert not h.can_go_forward and h.back == ["/a", "/b"]


def test_history_is_bounded():
    h = tabs.History("/0")
    for i in range(1, 250):
        h.visit("/%d" % i)
    assert len(h.back) == tabs.HISTORY_LIMIT


def test_new_tab_goes_to_the_end_and_is_chosen():
    m = tabs.Tabs()
    assert m.active is None and m.current == -1
    m.new("/home")
    m.new("/tmp")
    assert locs(m) == ["/home", "/tmp"] and m.current == 1


def test_open_beside_keeps_focus_and_stacks_after_current():
    m = tabs.Tabs()
    m.new("/a")
    m.new("/b")
    m.select(0)
    m.open_beside("/a/1")
    m.open_beside("/a/2")
    assert locs(m) == ["/a", "/a/1", "/a/2", "/b"]
    assert m.active.location == "/a"
    m.select(3)                                    # choosing a tab resets the place
    m.open_beside("/b/1")
    assert locs(m) == ["/a", "/a/1", "/a/2", "/b", "/b/1"]
    t = m.open_beside("/b/2", select=True)
    assert m.active is t and locs(m)[-2:] == ["/b/1", "/b/2"]


def test_each_tab_has_its_own_history():
    m = tabs.Tabs()
    one = m.new("/a")
    two = m.new("/b")
    one.history.visit("/a/x")
    two.history.visit("/b/y")
    two.history.visit("/b/y/z")
    assert one.history.back == ["/a"] and two.history.back == ["/b", "/b/y"]
    assert one.history.go_back() == "/a" and two.location == "/b/y/z"


def test_close_chooses_the_right_neighbour_then_the_left():
    m = tabs.Tabs()
    for p in ("/1", "/2", "/3"):
        m.new(p)
    m.select(1)
    gone = m.close(1)
    assert gone.location == "/2" and m.active.location == "/3"
    m.close(1)                                     # the last one: the left one
    assert m.active.location == "/1"
    m.close(0)
    assert len(m) == 0 and m.active is None and m.current == -1


def test_close_a_tab_before_the_chosen_one_keeps_the_choice():
    m = tabs.Tabs()
    for p in ("/1", "/2", "/3"):
        m.new(p)
    m.close(0)
    assert m.active.location == "/3" and m.current == 1


def test_switching_wraps_and_numbers():
    m = tabs.Tabs()
    for i in range(1, 12):
        m.new("/%d" % i)
    m.select(0)
    assert m.select_next(-1).location == "/11"
    assert m.select_next().location == "/1"
    assert m.select_number(3).location == "/3"
    assert m.select_number(9).location == "/11"    # 9 is always the last
    m2 = tabs.Tabs()
    m2.new("/a")
    assert m2.select_number(5) is None and m2.active.location == "/a"


def test_move_keeps_the_chosen_tab():
    m = tabs.Tabs()
    for p in ("/1", "/2", "/3", "/4"):
        m.new(p)
    m.select(1)
    m.move(0, 3)
    assert locs(m) == ["/2", "/3", "/4", "/1"] and m.active.location == "/2"
    m.move(0, 99)
    assert locs(m) == ["/3", "/4", "/1", "/2"] and m.active.location == "/2"


def test_titles_and_icons():
    home = "/home/kite"
    assert tabs.title_for(home, home) == "Home"
    assert tabs.title_for(home + "/", home) == "Home"
    assert tabs.title_for("trash:", home) == "Trash"
    assert tabs.title_for("recent:", home) == "Recent"
    assert tabs.title_for("/", home) == "File system"
    assert tabs.title_for("computer:", home) == "Computer"
    assert tabs.icon_for("computer:", home) == "computer-symbolic"
    assert tabs.title_for("/media/kite/USB", home, {"/media/kite/USB": "My stick"}) == "My stick"
    assert tabs.title_for(home + "/Documents/Reports", home) == "Reports"
    assert tabs.icon_for(home, home) == "user-home-symbolic"
    assert tabs.icon_for("trash:", home) == "user-trash-symbolic"
    assert tabs.icon_for(home + "/Music", home, {home + "/Music": "folder-music-symbolic"}) \
        == "folder-music-symbolic"
    assert tabs.icon_for("/etc", home) == "folder-symbolic"
