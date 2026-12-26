"""A drag that begins while the pointer is over no window of the program ends the
whole program (GTK 3.24, gdk_wayland_drag_context_manage_dnd hands the compositor
no surface): the shell went when an icon was dragged as Start opened."""
import os
import re
import types

import pytest

pytest.importorskip("gi")
KITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages")
UI = os.path.join(KITE, "kite-shell", "usr", "lib", "kite", "ui")


def touch():
    import sys
    if UI not in sys.path:
        sys.path.insert(0, UI)
    try:
        import kitetouch
    except (ImportError, ValueError) as e:
        pytest.skip(str(e))
    return kitetouch


def event(window):
    device = types.SimpleNamespace(get_window_at_position=lambda: (window, 0, 0))
    return types.SimpleNamespace(get_device=lambda: device)


def test_a_drag_waits_while_the_pointer_is_over_nothing():
    kt = touch()
    assert kt.pointer_nowhere(event(None))
    assert not kt.pointer_nowhere(event(object()))
    assert not kt.pointer_nowhere(types.SimpleNamespace(get_device=lambda: None))


def test_every_drag_is_guarded():
    """Each place that lets GTK begin a drag calls safe_drag() first; the desktop,
    which begins its own, asks pointer_nowhere()."""
    bare = []
    for folder, _dirs, files in os.walk(KITE):
        for name in files:
            path = os.path.join(folder, name)
            try:
                with open(path, encoding="utf-8") as f:
                    lines = f.read().splitlines()
            except (OSError, UnicodeDecodeError):
                continue
            for n, line in enumerate(lines):
                if re.search(r"\.(drag_source_set|enable_model_drag_source)\(", line) and "def " not in line and not line.strip().startswith(("#", '"')) \
                        and "kitetouch.safe_drag(" not in lines[n - 1] and "Call before" not in line:
                    bare.append("%s:%d" % (os.path.relpath(path, KITE), n + 1))
    assert not bare
    with open(os.path.join(KITE, "kite-shell/usr/lib/kite/shell/kiteshell/desktop.py"), encoding="utf-8") as f:
        assert "if kitetouch.pointer_nowhere(event):" in f.read()
