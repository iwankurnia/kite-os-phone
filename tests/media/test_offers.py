"""What the apps offer, and whether the phone's image has what that needs (the last audit, docs/functions/apps.md)."""
import configparser
import errno
import glob
import os
import re
import subprocess
import time

import pytest

from conftest import PACKAGES

ROOT = os.path.abspath(os.path.join(PACKAGES, "..", "..", ".."))
IN_IMAGE = ("kite-shell", "kite-mobile", "kite-storage", "kite-firewall", "kite-browser", "kite-notes", "kite-system")


def launchers():
    out = {}
    for package in IN_IMAGE:
        for path in glob.glob("%s/%s/usr/share/applications/*.desktop" % (PACKAGES, package)):
            entry = configparser.RawConfigParser(interpolation=None, strict=False)
            entry.optionxform = str
            entry.read(path, encoding="utf-8")
            out[os.path.basename(path)] = entry["Desktop Entry"]
    return out


def defaults():
    out = {}
    for path in ("kite-shell/etc/xdg/mimeapps.list", "kite-browser/etc/xdg/kiteos-mimeapps.list"):      # the later one goes first
        entry = configparser.RawConfigParser(interpolation=None, strict=False)
        entry.optionxform = str
        entry.read(os.path.join(PACKAGES, path), encoding="utf-8")
        out.update(entry["Default Applications"])
    return out


def packages():
    with open(os.path.join(ROOT, "image", "packages.list"), encoding="utf-8") as f:
        return {line.split("#")[0].strip() for line in f} - {""}


def test_every_kind_that_a_launcher_names_opens_in_an_app_of_the_image():
    apps, usual = launchers(), defaults()
    for name, entry in apps.items():
        program = entry["Exec"].split()[0]
        found = program.startswith("/") or any(os.path.exists("%s/%s/usr/bin/%s" % (PACKAGES, p, program)) for p in IN_IMAGE)
        assert found, "%s starts %s, which no package has" % (name, program)
        for kind in filter(None, entry.get("MimeType", "").split(";")):
            if kind in usual:
                assert usual[kind] in apps, "%s opens with %s, which is not in the image" % (kind, usual[kind])
    # what is left over belongs to OnlyOffice, which there is no phone form of: "Open with" says so and leads to App Centre
    strangers = {app for kind, app in usual.items() if app not in apps}
    assert strangers == {"onlyoffice-desktopeditors.desktop"}


def test_the_image_has_the_readers_for_the_pictures_preview_is_given():
    usual, has = defaults(), packages()
    for kind, package in (("image/avif", "libavif-gdk-pixbuf"), ("image/heif", "heif-gdk-pixbuf"), ("image/heic", "heif-gdk-pixbuf")):
        assert usual[kind] == "kite-preview.desktop" and package in has


def test_the_image_has_ssh_for_sftp_and_git():
    assert "openssh-client" in packages()


def test_paint_is_neither_in_start_nor_under_open_with():
    import kitemobile
    from kitemedia import launch
    import types
    assert kitemobile.LEFT_OUT == ("kite-paint.desktop",)
    app = types.SimpleNamespace(should_show=lambda: True, get_id=lambda: "kite-paint.desktop")
    assert not launch.offered(app)
    app.get_id = lambda: "kite-preview.desktop"
    assert launch.offered(app)


def test_open_with_offers_no_app_that_cannot():
    import types
    from kitemedia import launch
    entries = launchers()

    def app(name):
        kinds = [t for t in entries[name].get("MimeType", "").split(";") if t]
        return types.SimpleNamespace(get_id=lambda: name, get_supported_types=lambda: kinds, supports_files=lambda: "%F" in entries[name]["Exec"],
                                     supports_uris=lambda: "%u" in entries[name]["Exec"].lower())

    def worth(kind):
        return {n for n in entries if launch.may_open(app(n), kind)}
    assert worth("application/vnd.oasis.opendocument.spreadsheet") == {"kite-text.desktop"}
    assert "kite-music.desktop" in worth("audio/AMR") and "kite-calls.desktop" not in worth("audio/AMR")
    stranger = types.SimpleNamespace(get_id=lambda: "org.example.Sheets.desktop", get_supported_types=lambda: ["text/csv"],
                                     supports_files=lambda: True, supports_uris=lambda: False)
    assert launch.may_open(stranger, "application/vnd.oasis.opendocument.spreadsheet")


# ------------------------------------------------------------ the trash --
@pytest.fixture
def asked(monkeypatch):
    from kitemedia import away
    said = []
    monkeypatch.setattr(away.km, "confirm", lambda _w, title, text, **_how: said.append((title, text)) or True, raising=False)
    monkeypatch.setattr(away.km, "message", lambda _w, title, text=None, **_how: said.append((title, text)), raising=False)
    return said


def refuse(monkeypatch, number):
    from kitemedia import away

    def no(path):
        raise OSError(number, os.strerror(number), path)
    monkeypatch.setattr(away.trash, "trash", no)
    return away


def test_on_a_full_storage_a_photo_can_still_go(tmp_path, monkeypatch, asked):
    away = refuse(monkeypatch, errno.ENOSPC)
    photo = tmp_path / "kite.jpg"
    photo.write_bytes(b"x")
    assert away.throw(None, str(photo)) is True
    assert not photo.exists() and asked[0][0] == "The storage is full" and "for good" in asked[0][1]


def test_no_is_no(tmp_path, monkeypatch, asked):
    away = refuse(monkeypatch, errno.EROFS)
    monkeypatch.setattr(away.km, "confirm", lambda *_a, **_how: False, raising=False)
    photo = tmp_path / "kite.jpg"
    photo.write_bytes(b"x")
    assert away.throw(None, str(photo)) is None and photo.exists()


def test_what_may_not_be_deleted_is_said(tmp_path, monkeypatch, asked):
    away = refuse(monkeypatch, errno.EACCES)
    photo = tmp_path / "kite.jpg"
    photo.write_bytes(b"x")
    assert away.throw(None, str(photo)) is None and photo.exists()
    assert asked == [("Could not move it to the trash", "You do not have permission.")]


# ------------------------------------------------------------ the clock --
def test_a_clock_with_twelve_hours(monkeypatch):
    import kitemedia
    from kiteapps import imglist, recorderdata
    from kitefiles import names
    from kitemedia.files import data
    monkeypatch.setattr(names, "clock", kitemedia.twelve)
    now = time.mktime((2026, 12, 20, 17, 0, 0, 0, 0, -1))
    then = time.mktime((2026, 12, 20, 14, 5, 0, 0, 0, -1))
    night = time.mktime((2026, 12, 20, 0, 5, 0, 0, 0, -1))
    assert data.day(then, now) == "2:05 pm" and data.day(night, now) == "12:05 am"
    assert names.format_date(then, now) == "Today, 2:05 pm"
    assert recorderdata.date_text(then, now) == "Today, 2:05 pm"
    assert imglist.describe_date(then).endswith(", 2:05 pm")


# ---------------------------------------------------------- Notes' sync --
def test_the_address_of_a_repository():
    from kitemedia import notesync
    assert notesync.address(" github.com/sam/notes/ ") == "https://github.com/sam/notes"
    assert notesync.address("https://sam:secret@example.org:8443/a/b.git") == "https://example.org:8443/a/b.git"
    for wrong in ("git@example.org:sam/notes.git", "ssh://example.org/a", "http://example.org/a", "notes", "https://example.org"):
        with pytest.raises(ValueError):
            notesync.address(wrong)


def git(*words, cwd):
    subprocess.run(["git", "-c", "user.name=Sam", "-c", "user.email=sam@example.org", *words], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def server(tmp_path):
    """A repository that another computer has filled."""
    bare, other = tmp_path / "server" / "notes.git", tmp_path / "other"
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    git("clone", "-q", str(bare), str(other), cwd=tmp_path)
    from kitenotes import model
    model.create(str(other), "From the laptop")
    git("add", "-A", cwd=other)
    git("commit", "-q", "-m", "x", cwd=other)
    git("push", "-q", "origin", "HEAD", cwd=other)
    return "file://%s" % bare


def test_sync_is_set_up_and_the_notebooks_go_along(server, home):
    from kitemedia import notesync
    from kitenotes import model, sync
    old = home / "Documents" / "Notes"
    old.mkdir(parents=True)
    model.create(str(old), "On the phone")
    folder = notesync.fetch(server, "sam", "to/ken", str(home / "Documents"))
    assert folder == str(home / "Documents" / "notes")
    kept = notesync.token_file()
    assert os.stat(kept).st_mode & 0o777 == 0o600 and "sam:to%2Fken@" in open(kept).read()
    moved = notesync.move_notebooks(str(old), folder)
    assert sorted(nb.title for nb in model.list_notebooks(folder)) == ["From the laptop", "On the phone"]
    core = sync.Git(folder)
    assert core.commit(moved, "Notebooks from a phone")["committed"] and core.push()["pushed"]
    helpers = subprocess.run(["git", "config", "--local", "--get-all", "credential.helper"], cwd=folder, capture_output=True, text=True).stdout
    assert helpers.splitlines()[0] == "" and kept in helpers


def test_a_repository_that_is_not_there_leaves_nothing_behind(tmp_path, home):
    from kitemedia import notesync
    documents = home / "Documents"
    documents.mkdir()
    notesync.write_token_file("https://sam:one@example.org\n")
    with pytest.raises(ValueError):
        notesync.fetch("file://%s/nothing.git" % tmp_path, "sam", "two", str(documents))
    assert os.listdir(documents) == [] and open(notesync.token_file()).read() == "https://sam:one@example.org\n"


# ------------------------------------------------------ the share sheet --
def test_what_only_exists_to_be_shared_is_saved_in_downloads(home):
    from kitemedia import share as media
    from phoneshell import share
    folder = media.folder_for_now()
    words = os.path.join(folder, "Shopping.txt")
    with open(words, "w") as f:
        f.write("string")
    assert share.made_to_share(words) and not share.made_to_share(str(home / "Shopping.txt"))
    first, second = share.save([words]), share.save([words])
    assert open(first).read() == "string" and os.path.basename(second) == "Shopping (2).txt"
    assert os.path.dirname(first) == str(home / "Downloads")


def test_only_what_a_printer_understands_is_offered_to_it(monkeypatch):
    from phoneshell import share
    monkeypatch.setattr(share.shutil, "which", lambda _p: "/usr/bin/lp")
    assert share.can_print(["/a/ticket.pdf", "/a/kite.jpg"]) and share.can_print(["/a/list.txt"])
    assert not share.can_print(["/a/song.mp3"]) and not share.can_print(["/a/ticket.pdf", "/a/film.mp4"])


def test_words_that_are_read_are_asked_for_in_english():
    """Texts of other programs that the code looks into: with the person's language they would say something else."""
    media = os.path.join(PACKAGES, "kite-mobile/usr/lib/kite/mobile")
    with open(os.path.join(media, "kitemedia/plug.py"), encoding="utf-8") as f:
        assert re.search(r'setenv\("LC_ALL", "C"', f.read())
    with open(os.path.join(media, "phonestore.py"), encoding="utf-8") as f:
        assert re.search(r'start_new_session=True, env=dict\(os.environ, LC_ALL="C.UTF-8"\)', f.read())


def test_a_phone_that_never_looked_does_not_say_that_all_is_new(tmp_path, monkeypatch):
    import phonestore
    monkeypatch.setenv("KITE_APT_LISTS", str(tmp_path))
    assert not phonestore.lists_there()
    (tmp_path / "deb.debian.org_debian_dists_trixie_main_binary-arm64_Packages").write_text("")
    assert phonestore.lists_there()
