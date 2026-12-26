"""Music: desktop file, tags and library, queue (shuffle, repeat), MPRIS data (no GTK, no GStreamer)."""
import configparser
import os
import random
import sys
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
PKG = os.path.join(ROOT, "packages", "kite-shell")
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "apps"))
from kiteapps import music  # noqa: E402


# ---------------------------------------------------------------- packaging --
def test_desktop_file():
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read(os.path.join(PKG, "usr", "share", "applications", "kite-music.desktop"), encoding="utf-8")
    e = cp["Desktop Entry"]
    assert e["Exec"] == "kite-music %F" and e["Icon"] == "kite-music"
    assert e["StartupWMClass"] == "kite-music"            # the window's app id (kiteui.init name)
    mimes = [m for m in e["MimeType"].split(";") if m]
    assert all(m.startswith("audio/") for m in mimes)
    for m in ("audio/mpeg", "audio/flac", "audio/ogg", "audio/opus", "audio/mp4", "audio/x-wav", "audio/x-ms-wma"):
        assert m in mimes
    assert set(mimes) <= set(music.MIME_TYPES)            # what MPRIS says it plays, too


def test_launcher_and_app_names():
    with open(os.path.join(PKG, "usr", "bin", "kite-music"), encoding="utf-8") as f:
        launcher = f.read()
    assert "exec /usr/lib/kite/apps/kite-music" in launcher and "kite-app " not in launcher   # own process
    with open(os.path.join(PKG, "usr", "lib", "kite", "apps", "kite-music"), encoding="utf-8") as f:
        app = f.read()
    assert 'APP_ID = "org.kiteos.Music"' in app and 'PRGNAME = "kite-music"' in app
    assert os.path.isfile(os.path.join(PKG, "usr", "share", "icons", "KiteOS", "scalable", "apps", "kite-music.svg"))
    assert os.path.isfile(os.path.join(PKG, "usr", "share", "kite", "apps", "music.css"))


# --------------------------------------------------------------------- tags --
def test_numbers_and_years():
    assert music.parse_number("3/12") == 3
    assert music.parse_number(" 07 of 10") == 7
    assert music.parse_number(5) == 5
    assert music.parse_number(None) == 0 and music.parse_number("x") == 0
    assert music.parse_year("2019-05-01") == 2019
    assert music.parse_year(SimpleNamespace(year=1999)) == 1999
    assert music.parse_year("") == 0


def test_title_from_name():
    assert music.title_from_name("/m/03 - Blue Song.mp3") == "Blue Song"
    assert music.title_from_name("/m/07_Plain_Wave.flac") == "Plain Wave"
    assert music.title_from_name("/m/1999.mp3") == "1999"            # a name that is only a number stays


def test_make_track():
    st = SimpleNamespace(st_mtime=100.7, st_size=2048)
    t = music.make_track("/m/a/01 x.flac", {"title": "Harbour", "artist": ["A", "B"], "album": "Coast",
                                             "track-number": 1, "album-disc-number": 2, "datetime": "2021"},
                         12.3456, stat=st)
    assert t["title"] == "Harbour" and t["artist"] == "A, B" and t["album_artist"] == "A, B"
    assert (t["track"], t["disc"], t["year"], t["duration"]) == (1, 2, 2021, 12.346)
    assert (t["mtime"], t["size"]) == (100, 2048)
    bare = music.make_track("/m/02 - Song.mp3", {})
    assert bare["title"] == "Song" and bare["artist"] == music.UNKNOWN_ARTIST
    assert bare["album"] == music.UNKNOWN_ALBUM


def test_walk_and_cover(tmp_path):
    (tmp_path / "B").mkdir()
    (tmp_path / ".hidden").mkdir()
    for name in ("B/track10.mp3", "B/track2.FLAC", "B/notes.txt", "B/Folder.JPG", "B/cover.png",
                 ".hidden/x.mp3", "a.opus", ".dot.mp3"):
        (tmp_path / name).write_bytes(b"x")
    got = [os.path.relpath(p, tmp_path) for p in music.walk([str(tmp_path), str(tmp_path)])]
    assert got == ["a.opus", os.path.join("B", "track2.FLAC"), os.path.join("B", "track10.mp3")]
    assert os.path.basename(music.find_cover(str(tmp_path / "B"))) == "cover.png"     # cover before folder
    assert music.find_cover(str(tmp_path)) is None
    assert music.find_cover(str(tmp_path / "nope")) is None
    assert str(tmp_path / ".hidden") not in music.folders_of([str(tmp_path)])


def test_image_ext():
    assert music.image_ext(b"\x89PNG\r\n\x1a\nxx") == ".png"
    assert music.image_ext(b"RIFF1234WEBPxx") == ".webp"
    assert music.image_ext(b"\xff\xd8\xff") == ".jpg"


def test_plan_scan_and_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    stats = {"/m/a.mp3": SimpleNamespace(st_mtime=1, st_size=10), "/m/b.mp3": SimpleNamespace(st_mtime=2, st_size=20),
             "/m/c.mp3": SimpleNamespace(st_mtime=3, st_size=30)}

    def stat(p):
        if p not in stats:
            raise OSError(p)
        return stats[p]
    cached = {"/m/a.mp3": {"path": "/m/a.mp3", "mtime": 1, "size": 10},
              "/m/b.mp3": {"path": "/m/b.mp3", "mtime": 1, "size": 20},       # changed since
              "/m/gone.mp3": {"path": "/m/gone.mp3", "mtime": 1, "size": 1}}
    to_read, keep = music.plan_scan(["/m/a.mp3", "/m/b.mp3", "/m/c.mp3", "/m/missing.mp3"], cached, stat)
    assert to_read == ["/m/b.mp3", "/m/c.mp3"] and list(keep) == ["/m/a.mp3"]
    music.save_library(keep)
    assert music.load_library() == keep
    assert music.library_path().startswith(str(tmp_path / "cache"))
    (tmp_path / "cache" / "kite" / "music" / "library.json").write_text('{"version": 0, "tracks": {}}')
    assert music.load_library() == {}                                       # an old cache is read again


def test_music_folder(tmp_path):
    assert music.music_folder(str(tmp_path)) == os.path.join(str(tmp_path), "Music")
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "user-dirs.dirs").write_text('XDG_MUSIC_DIR="$HOME/Muziek"\n')
    assert music.music_folder(str(tmp_path)) == os.path.join(str(tmp_path), "Muziek")


# -------------------------------------------------------------------- views --
def lib():
    def t(title, artist, album, track=0, year=0, art="", album_artist=None, duration=60):
        return {"path": "/m/%s.mp3" % title, "title": title, "artist": artist, "album": album,
                "album_artist": album_artist or artist, "track": track, "disc": 0, "year": year,
                "art": art, "duration": duration, "genre": ""}
    return [t("Song 10", "Zed", "Late", 2, 2020), t("song 2", "Zed", "Late", 1, 2020, "/c.jpg"),
            t("Alpha", "Amy", "First", 1, 2001), t("Beta", "Amy", "Second", 1, 2005),
            t("Loose", music.UNKNOWN_ARTIST, music.UNKNOWN_ALBUM)]


def test_songs_albums_artists():
    tracks = lib()
    assert [x["title"] for x in music.songs(tracks)] == ["Alpha", "Beta", "Loose", "song 2", "Song 10"]
    albums = music.albums(tracks)
    assert [a["title"] for a in albums] == ["First", "Late", "Second", music.UNKNOWN_ALBUM]
    late = albums[1]
    assert [x["title"] for x in late["tracks"]] == ["song 2", "Song 10"]     # track order
    assert late["art"] == "/c.jpg" and late["year"] == 2020
    artists = music.artists(tracks)
    assert [a["name"] for a in artists] == ["Amy", "Zed", music.UNKNOWN_ARTIST]   # unknown last
    assert [a["title"] for a in artists[0]["albums"]] == ["First", "Second"]       # by year


def test_share_album_art():
    tracks = lib()
    music.share_album_art(tracks)
    assert {t["title"]: t["art"] for t in tracks}["Song 10"] == "/c.jpg"
    assert {t["title"]: t["art"] for t in tracks}["Alpha"] == ""


def test_search_and_times():
    tracks = lib()
    assert [t["title"] for t in music.search(tracks, "amy sec")] == ["Beta"]
    assert len(music.search(tracks, "  ")) == len(tracks)
    assert music.fmt_time(187) == "3:07" and music.fmt_time(3723) == "1:02:03" and music.fmt_time(-4) == "0:00"
    assert music.total_time(tracks) == "5 min"
    assert music.total_time([{"duration": 4500}]) == "1 h 15 min"
    assert music.count(1, "song", "songs") == "1 song" and music.count(3, "song", "songs") == "3 songs"


# -------------------------------------------------------------------- queue --
def q(n=5, seed=1):
    queue = music.Queue(random.Random(seed))
    queue.set(["s%d" % i for i in range(n)], 0)
    return queue


def test_queue_plays_in_order_and_stops():
    queue = q(3)
    assert queue.current() == "s0" and queue.peek_next() == "s1"
    assert [queue.next(auto=True), queue.next(auto=True)] == ["s1", "s2"]
    assert queue.peek_next() is None and queue.next(auto=True) is None
    assert queue.current() == "s2" and not queue.has_next()
    assert queue.previous() == "s1" and queue.has_previous()


def test_repeat_all_and_one():
    queue = q(2)
    assert queue.cycle_repeat() == "all"
    queue.next()
    assert queue.peek_next() == "s0" and queue.next(auto=True) == "s0"
    assert queue.previous() == "s1"                                     # wraps backwards too
    assert queue.cycle_repeat() == "one"
    assert queue.peek_next(auto=True) == "s1" and queue.next(auto=True) == "s1"   # the song again
    assert queue.next(auto=False) == "s0"                               # Next by hand moves on
    assert queue.cycle_repeat() == "off"


def test_shuffle_keeps_current_and_covers_all():
    queue = q(8)
    queue.next()
    queue.set_shuffle(True)
    assert queue.current() == "s1" and queue.pos == 0
    assert sorted(queue.view()) == sorted(queue.items) and queue.view()[0] == "s1"
    seen = [queue.current()] + [queue.next(auto=True) for _ in range(7)]
    assert sorted(seen) == sorted(queue.items) and queue.next(auto=True) is None
    queue.set_shuffle(False)
    assert queue.view() == queue.items and queue.current() == seen[-1]


def test_shuffle_repeat_all_reshuffles_without_repeating_a_song():
    for seed in range(20):
        queue = music.Queue(random.Random(seed))
        queue.shuffle, queue.repeat = True, "all"
        queue.set(["a", "b", "c"], 2)
        assert queue.current() == "c"
        last = [queue.next(auto=True) for _ in range(2)][-1]
        assert queue.peek_next() is None                               # a new round: not known yet
        first = queue.next(auto=True)
        assert first is not None and first != last and sorted(queue.view()) == ["a", "b", "c"]


def test_queue_edits():
    queue = q(4)
    queue.next()                                                       # at s1
    queue.insert_next(["n"])
    assert queue.view() == ["s0", "s1", "n", "s2", "s3"] and queue.peek_next() == "n"
    queue.append(["z"])
    assert queue.view()[-1] == "z"
    queue.remove(0)                                                    # before the current one
    assert queue.current() == "s1" and queue.view() == ["s1", "n", "s2", "s3", "z"]
    queue.remove(0)                                                    # the current one: the next plays
    assert queue.current() == "n"
    assert queue.jump(2) == "s3"
    queue.remove(len(queue.view()) - 1)
    queue.remove(len(queue.view()) - 1)
    assert queue.current() == "s2"
    queue.clear()
    assert queue.current() is None and queue.next() is None and queue.previous() is None


def test_queue_state_round_trip():
    queue = q(4)
    queue.set_shuffle(True)
    queue.next()
    queue.repeat = "one"
    data = queue.state()
    back = music.Queue()
    back.restore(data, exists=lambda p: p != "s3")
    assert "s3" not in back.items and back.repeat == "one" and back.shuffle
    if queue.current() != "s3":
        assert back.current() == queue.current()
    empty = music.Queue()
    empty.restore({"items": ["x"], "order": [5], "pos": 9, "repeat": "bad"}, exists=lambda p: True)
    assert empty.current() == "x" and empty.repeat == "off"


# -------------------------------------------------------------------- MPRIS --
def test_mpris_names():
    assert music.MPRIS_NAME.startswith("org.mpris.MediaPlayer2.")
    assert music.MPRIS_PATH == "/org/mpris/MediaPlayer2"
    assert music.DESKTOP_ENTRY == "kite-music" and music.IDENTITY == "Music"
    assert music.LOOP_OF_REPEAT == {"off": "None", "all": "Playlist", "one": "Track"}
    assert music.REPEAT_OF_LOOP["Track"] == "one"


def test_mpris_metadata():
    t = {"path": "/m/a b.mp3", "title": "A", "artist": "X", "album_artist": "X", "album": "Al", "track": 3,
         "disc": 1, "duration": 2.5, "art": "/c/cover 1.jpg", "genre": "Jazz"}
    md = music.mpris_metadata(t)
    assert md["mpris:trackid"][0] == "o" and md["mpris:trackid"][1].startswith("/org/kiteos/Music/track/")
    assert md["mpris:length"] == ("x", 2_500_000)
    assert md["xesam:artist"] == ("as", ["X"]) and md["xesam:trackNumber"] == ("i", 3)
    assert md["mpris:artUrl"] == ("s", "file:///c/cover%201.jpg")
    assert md["xesam:url"] == ("s", "file:///m/a%20b.mp3")
    bare = music.mpris_metadata({"path": "/m/x.mp3", "artist": music.UNKNOWN_ARTIST, "album": music.UNKNOWN_ALBUM})
    assert "xesam:artist" not in bare and "xesam:album" not in bare and "mpris:artUrl" not in bare
    assert music.mpris_metadata(None) == {"mpris:trackid": ("o", music.NO_TRACK)}
    assert music.track_id("/m/a.mp3") == music.track_id("/m/a.mp3") != music.track_id("/m/b.mp3")
    assert music.path_of_uri(music.file_uri("/m/a b#.mp3")) == "/m/a b#.mp3"


def test_media_keys_choose_the_playing_player():
    sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))
    from kiteshell import mediakeys
    a, b, c = "org.mpris.MediaPlayer2.a", "org.mpris.MediaPlayer2.b", "org.mpris.MediaPlayer2.c"
    assert mediakeys.choose([(a, "Paused", True), (b, "Playing", True)]) == b
    assert mediakeys.choose([(a, "Stopped", True), (b, "Paused", True)]) == b
    assert mediakeys.choose([(a, "Playing", False), (c, "Stopped", True)]) == c
    assert mediakeys.choose([]) is None
    assert mediakeys.METHODS["play-pause"] == "PlayPause"


def test_media_keys_bound():
    with open(os.path.join(PKG, "usr", "share", "kite", "shell", "wayfire.ini"), encoding="utf-8") as f:
        ini = f.read()
    for key, action in (("KEY_PLAYPAUSE", "media-play-pause"), ("KEY_NEXTSONG", "media-next"),
                        ("KEY_PREVIOUSSONG", "media-previous")):
        assert key in ini and "kite-shell-action " + action in ini


# ------------------------------------------------- what titles may hold --
def test_no_title_can_empty_the_library():
    titles = ["²", "a²3", "9" * 6000, "", "\u0663 songs", "10 b", "9 a"]
    tracks = [music.make_track("/m/%d.mp3" % n, {"title": t}) for n, t in enumerate(titles)]
    assert len(music.songs(tracks)) == len(titles)
    assert [t["title"] for t in music.songs(tracks[-2:])] == ["9 a", "10 b"]


def test_songs_of_no_album_have_no_cover_in_common():
    one, two = music.make_track("/m/1.mp3", {}, art="/c.jpg"), music.make_track("/m/2.mp3", {})
    assert music.share_album_art([one, two])[1]["art"] == ""
    tags = {"album": "A"}
    one, two = music.make_track("/m/1.mp3", tags, art="/c.jpg"), music.make_track("/m/2.mp3", tags)
    assert music.share_album_art([one, two])[1]["art"] == "/c.jpg"


def test_songs_that_were_given_one_cover_are_read_again(tmp_path):
    lone, album = music.make_track("/m/1.mp3", {}), music.make_track("/m/2.mp3", {"album": "A"})
    own = music.make_track("/m/3.mp3", {}, art="/m/cover.jpg")
    lone["art"], album["art"] = (music.art_cache_path(music.album_key(t)) for t in (lone, album))
    path = str(tmp_path / "library.json")
    music.save_library({t["path"]: t for t in (lone, album, own)}, path)
    assert sorted(music.load_library(path)) == ["/m/2.mp3", "/m/3.mp3"]


def test_a_long_scan_keeps_what_it_has():
    with open(os.path.join(PKG, "usr", "lib", "kite", "apps", "kite-music"), encoding="utf-8") as f:
        app = f.read()
    assert "GLib.idle_add(part, dict(keep))" in app and "SCAN_STEP" in app


def test_a_name_that_is_no_utf8_can_be_shown_and_played():
    path = "/m/caf\udce9 01 - na\udcefve.mp3"
    track = music.make_track(path, {})
    track["title"].encode("utf-8")
    assert track["path"] == path and music.path_of_uri(music.file_uri(path)) == path
