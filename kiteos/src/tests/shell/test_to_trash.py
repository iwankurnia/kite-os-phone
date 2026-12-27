"""kiteapps.common.to_trash: what Preview, Sound Recorder and Screenshot do where the Trash cannot take a file."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, "packages/kite-shell/usr/lib/kite")
sys.path[:0] = [os.path.join(LIB, "apps"), os.path.join(LIB, "ui")]
pytest.importorskip("gi")
from gi.repository import Gio, GLib  # noqa: E402


@pytest.mark.parametrize("quark, code, words", [
    (Gio.io_error_quark(), Gio.IOErrorEnum.NO_SPACE, "The drive is full"),
    (GLib.file_error_quark(), GLib.FileError.NOSPC, "The drive is full"),       # writing the note of where it came from
    (Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED, "This drive has no Trash"),
    (Gio.io_error_quark(), Gio.IOErrorEnum.PERMISSION_DENIED, None)],
    ids=["no space", "no space for the note", "no trash here", "not allowed"])        # (a quark is another number in each process)
@pytest.mark.parametrize("yes", [True, False])
def test_what_the_trash_does_not_take(tmp_path, monkeypatch, quark, code, words, yes):
    from kiteapps import common
    import kiteui
    asked, told = [], []

    class Refusing:
        def trash(self, _cancellable):
            raise GLib.Error.new_literal(quark, "no", int(code))
    monkeypatch.setattr(Gio.File, "new_for_path", staticmethod(lambda _p: Refusing()))
    monkeypatch.setattr(kiteui, "confirm", lambda _w, title, text, **k: (asked.append((title, text, k)), yes)[1])
    monkeypatch.setattr(kiteui, "message", lambda *a, **_k: told.append(a[1:]))
    path = tmp_path / "a.png"
    path.write_text("x")
    gone = common.to_trash(None, str(path), "a.png")
    if words is None:
        assert not gone and not asked and len(told) == 1 and path.exists()
    else:
        assert gone == yes and path.exists() != yes and not told
        assert asked[0][1].startswith(words) and asked[0][2]["destructive"]
