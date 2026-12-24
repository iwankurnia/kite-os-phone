"""KiteOS Files > Properties: what it can change (kitefiles/attrs.py), the
details it reads (kitefiles/mediainfo.py) and the administrator's helper
(kite-file-access), without GTK and without touching anything outside
tmp_path."""
import json
import os
import stat
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LIB = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(LIB, "apps"))

from kitefiles import attrs, mediainfo  # noqa: E402

HELPER = os.path.join(LIB, "kite-file-access")
POLICY = os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "polkit-1", "actions",
                      "org.kiteos.file-access.policy")


def mode_of(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


# ---------------------------------------------------------------- access --

def test_file_levels():
    assert attrs.level(0o644, 6, False) == "write"
    assert attrs.level(0o644, 3, False) == "read"
    assert attrs.level(0o640, 0, False) == "none"
    assert attrs.level(0o755, 6, False) == "write"          # the run bit is its own switch
    assert attrs.level(0o244, 6, False) == "special"        # write without read


def test_folder_levels():
    assert attrs.level(0o755, 6, True) == "write"
    assert attrs.level(0o755, 3, True) == "access"
    assert attrs.level(0o744, 0, True) == "list"
    assert attrs.level(0o700, 0, True) == "none"
    assert attrs.level(0o733, 0, True) == "special"


def test_set_level_keeps_run_bit_and_other_classes():
    assert attrs.set_level(0o755, 3, "none", False) == 0o705       # None: no running either
    assert attrs.set_level(0o755, 3, "read", False) == 0o755
    assert attrs.set_level(0o644, 0, "write", False) == 0o646
    assert attrs.set_level(0o755, 0, "none", True) == 0o750
    assert attrs.set_level(0o700, 3, "access", True) == 0o750
    assert attrs.set_level(0o4755, 6, "read", False) == 0o4555   # set-uid left alone
    assert attrs.set_level(0o644, 6, "special", False) == 0o644


def test_runnable_follows_read():
    assert attrs.set_runnable(0o644, True) == 0o755
    assert attrs.set_runnable(0o640, True) == 0o750
    assert attrs.set_runnable(0o600, True) == 0o700
    assert attrs.set_runnable(0o755, False) == 0o644
    assert attrs.runnable(0o744) and not attrs.runnable(0o644)


def test_mode_text():
    assert attrs.mode_text(0o644) == "rw-r--r-- (644)"
    assert attrs.mode_text(0o2775) == "rwxrwxr-x (2775)"


def test_inside_mode():
    levels = ("write", "list", "none")
    assert attrs.inside_mode(0o755, levels, True) == 0o740
    assert attrs.inside_mode(0o644, ("write", "access", "access"), False) == 0o644
    assert attrs.inside_mode(0o755, levels, False) == 0o750         # run bit kept where it may read


# ------------------------------------------------------------- read-only --

def test_read_only():
    assert attrs.read_only(0o444) and not attrs.read_only(0o644)
    assert attrs.set_read_only(0o664, True) == 0o444
    assert attrs.set_read_only(0o444, False) == 0o644


def test_change_modes_recursive_never_locks_itself_out(tmp_path):
    top = tmp_path / "top"
    (top / "sub").mkdir(parents=True)
    (top / "sub" / "f").write_text("x")
    (top / "g").write_text("y")
    os.chmod(top / "g", 0o755)
    failed = attrs.change_modes(str(top), lambda old, is_dir: attrs.inside_mode(old, ("none", "none", "none"),
                                                                               is_dir), recursive=True)
    try:
        assert failed == 0
        assert mode_of(top) == 0o000
        os.chmod(top, 0o700)
        assert mode_of(top / "sub") == 0o000
        os.chmod(top / "sub", 0o700)
        assert mode_of(top / "sub" / "f") == 0o000
        assert mode_of(top / "g") == 0o000                  # None takes running away too
    finally:
        for p in (top, top / "sub"):
            os.chmod(p, 0o700)


def test_change_modes_leaves_links(tmp_path):
    target = tmp_path / "t"
    target.write_text("x")
    os.chmod(target, 0o644)
    folder = tmp_path / "d"
    folder.mkdir()
    os.symlink(target, folder / "link")
    attrs.change_modes(str(folder), lambda old, _d: attrs.set_read_only(old, True), recursive=True)
    os.chmod(folder, 0o755)
    assert mode_of(target) == 0o644


# ---------------------------------------------------------------- hidden --

def test_hidden_list(tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("")
    b.write_text("")
    assert not attrs.is_hidden(str(a))
    attrs.set_hidden(str(a), True)
    attrs.set_hidden(str(b), True)
    assert attrs.is_hidden(str(a)) and attrs.is_hidden(str(b))
    assert (tmp_path / ".hidden").read_text() == "a.txt\nb.txt\n"
    attrs.set_hidden(str(a), False)
    assert (tmp_path / ".hidden").read_text() == "b.txt\n"
    attrs.set_hidden(str(b), False)
    assert not (tmp_path / ".hidden").exists()            # an empty list goes


def test_dot_names_stay_hidden(tmp_path):
    p = tmp_path / ".secret"
    p.write_text("")
    assert attrs.is_hidden(str(p))
    attrs.set_hidden(str(p), False)
    assert attrs.is_hidden(str(p)) and not (tmp_path / ".hidden").exists()


def test_hidden_follows_a_rename(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.write_text("")
    attrs.set_hidden(str(old), True)
    os.rename(old, new)
    attrs.rename_in_hidden_list(str(old), str(new))
    assert attrs.read_hidden_list(str(tmp_path)) == ["new"]


def test_gio_honours_the_hidden_list(tmp_path):
    from gi.repository import Gio
    p = tmp_path / "shown-then-hidden"
    p.write_text("")
    attrs.set_hidden(str(p), True)
    info = Gio.File.new_for_path(str(p)).query_info("standard::is-hidden", Gio.FileQueryInfoFlags.NONE, None)
    assert info.get_is_hidden()


# -------------------------------------------------------------- counting --

def test_tree_stats(tmp_path):
    top = tmp_path / "top"
    (top / "a" / "b").mkdir(parents=True)
    (top / "one").write_bytes(b"1" * 10)
    (top / "a" / "two").write_bytes(b"2" * 20)
    os.link(top / "one", top / "a" / "one-again")
    os.symlink(top / "one", top / "link")
    files, folders, size, on_disk = attrs.tree_stats([str(top)])
    assert folders == 3                                    # top, a, b
    assert files == 4                                      # one, two, one-again, link
    assert size == 40                                      # a hard link's size counts in Size...
    unique = {}
    for p in (top, top / "a", top / "a" / "b", top / "one", top / "a" / "two", top / "a" / "one-again", top / "link"):
        st = os.lstat(p)
        unique[(st.st_dev, st.st_ino)] = st.st_blocks * 512
    assert on_disk == sum(unique.values())                 # ...but its room on the disk only once
    assert attrs.contains_words(1, 2) == "1 file, 2 folders"


# ----------------------------------------------------------------- links --

def test_retarget_link(tmp_path):
    link = tmp_path / "l"
    os.symlink("first", link)
    attrs.retarget_link(str(link), "second")
    assert os.readlink(link) == "second"
    assert [n for n in os.listdir(tmp_path)] == ["l"]
    assert attrs.link_destination(str(link)) == str(tmp_path / "second")


def test_is_launcher(tmp_path):
    p = tmp_path / "app.desktop"
    p.write_text("[Desktop Entry]\n")
    assert attrs.is_launcher(str(p)) and not attrs.is_launcher(str(tmp_path))


# ------------------------------------------------------------- mediainfo --

def test_kinds():
    assert mediainfo.kind("image/jpeg") == "picture"
    assert mediainfo.kind("audio/flac") == "music"
    assert mediainfo.kind("video/mp4") == "video"
    assert mediainfo.kind("application/pdf") == "pdf"
    assert mediainfo.kind("text/plain") is None
    assert mediainfo.read("/nonexistent", "text/plain") == []


def test_duration_words():
    assert mediainfo.duration_words(65) == "1:05"
    assert mediainfo.duration_words(3725) == "1:02:05"


def test_damaged_files_have_no_details(tmp_path):
    for name, ct in (("x.png", "image/png"), ("x.pdf", "application/pdf")):
        p = tmp_path / name
        p.write_bytes(b"not really")
        assert mediainfo.read(str(p), ct) == []


def test_picture_details(tmp_path):
    from gi.repository import GdkPixbuf
    p = tmp_path / "p.png"
    GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 30, 20).savev(str(p), "png", [], [])
    sections = dict(mediainfo.read(str(p), "image/png"))
    assert ("Dimensions", "30 × 20") in sections["Image"]


def test_tags_round_trip(tmp_path):
    try:
        import mutagen  # noqa: F401
    except ImportError:
        assert mediainfo.read_tags(str(tmp_path / "none.flac")) is None
        return
    import shutil
    if not shutil.which("gst-launch-1.0"):
        return
    p = tmp_path / "t.flac"
    subprocess.run(["gst-launch-1.0", "-q", "audiotestsrc", "num-buffers=10", "!", "flacenc", "!",
                    "filesink", "location=%s" % p], check=True)
    mediainfo.write_tags(str(p), {"title": "A song", "artist": "One; Two", "tracknumber": "3"})
    tags = mediainfo.read_tags(str(p))
    assert tags["title"] == "A song" and tags["artist"] == "One; Two" and tags["tracknumber"] == "3"
    mediainfo.write_tags(str(p), {"title": ""})
    assert mediainfo.read_tags(str(p))["title"] == ""


# ---------------------------------------------------------- the helper ---

def test_helper_refuses_without_root():
    if os.geteuid() == 0:
        return
    r = subprocess.run([sys.executable, HELPER], input="[]", capture_output=True, text=True)
    assert r.returncode == 2 and "pkexec" in r.stderr


def test_helper_changes_as_root(tmp_path):
    if os.geteuid() != 0:
        return
    top = tmp_path / "top"
    (top / "in").mkdir(parents=True)
    (top / "in" / "f").write_text("x")
    changes = [{"op": "owner", "path": str(top), "user": "nobody", "group": None, "recursive": True},
               {"op": "mode", "path": str(top), "mode": 0o750},
               {"op": "readonly", "path": str(top / "in" / "f"), "on": True, "recursive": False},
               {"op": "mode", "path": "relative/path", "mode": 0o777}]
    env = dict(os.environ, KITE_FILES_LIB=os.path.join(LIB, "apps"))
    r = subprocess.run([sys.executable, HELPER], input=json.dumps(changes), capture_output=True, text=True,
                       env=env)
    assert r.returncode == 1 and "relative/path" in r.stderr       # the bad one told, the rest done
    import pwd
    nobody = pwd.getpwnam("nobody").pw_uid
    assert os.lstat(top / "in" / "f").st_uid == nobody
    assert mode_of(top) == 0o750 and mode_of(top / "in" / "f") == 0o444


def test_policy_names_the_helper_and_asks_every_time():
    text = open(POLICY).read()
    assert "<annotate key=\"org.freedesktop.policykit.exec.path\">/usr/lib/kite/kite-file-access</annotate>" in text
    assert text.count("<allow_active>auth_admin</allow_active>") == 1
    assert "<allow_active>auth_admin_keep" not in text
    assert os.access(HELPER, os.X_OK)


# ------------------------------------------------------------ icon search --

def _icon_search():
    """search_words and icon_matches from properties.py, read without
    importing GTK."""
    import ast
    path = os.path.join(LIB, "apps", "kitefiles", "properties.py")
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("search_words", "icon_matches")]
    space = {}
    exec(compile(ast.Module(body=keep, type_ignores=[]), path, "exec"), space)
    return space["search_words"], space["icon_matches"]


def test_icon_search_matches_parts_of_names():
    words, matches = _icon_search()
    assert words("  Whats-App ") == ["whats", "app"]
    assert matches("whatsapp", words("whats app"))
    assert matches("folder-documents", words("doc fold"))
    assert matches("folder-documents", words("FOLDER_doc"))
    assert not matches("folder-music", words("doc"))
    assert matches("anything", words(""))                   # nothing typed: every icon


def test_icon_dialog_has_the_search():
    with open(os.path.join(LIB, "apps", "kitefiles", "properties.py"), encoding="utf-8") as f:
        text = f.read()
    body = text[text.index("def pick_icon("):]
    assert 'search_entry("Search icons")' in body
    assert "set_filter_func" in body and "No icons match" in body


def test_icon_dialog_offers_the_whole_library():
    """Not only folders for a folder (owner, 2026-12-22, with Windows' Change Icon beside it), and
    filled a row at a time so that it opens at once."""
    with open(os.path.join(LIB, "apps", "kitefiles", "properties.py"), encoding="utf-8") as f:
        text = f.read()
    body = text[text.index("def pick_icon("):]
    assert "library_icons(context)" in body
    assert "GLib.idle_add(add_more)" in body and "GLib.source_remove(filling)" in body
