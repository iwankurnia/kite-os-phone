"""Clipboard history (Super+V): the hook wl-paste runs for each copy
(kite-clipboard-hook, with a stand-in wl-paste), the store the pop-up reads
(kiteshell/cliphist.py), the paste keys per app (kiteshell/insert.py), the
shell's virtual keyboard's keymap (kiteshell/vkbd.py), and the keys and
actions that open it. No compositor, no clipboard: nothing here touches the
real session."""
import ctypes
import os
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
SHARE = os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "kite", "shell")
BIN = os.path.join(ROOT, "packages", "kite-shell", "usr", "bin")
HOOK = os.path.join(SHELL, "kite-clipboard-hook")
sys.path.insert(0, SHELL)

from kiteshell import cliphist, insert, vkbd  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


# ------------------------------------------------------------ the hook --
@pytest.fixture
def hook(tmp_path):
    """Run the hook as wl-paste --watch would: DATA on stdin, STATE in
    CLIPBOARD_STATE, TYPES offered (a stand-in wl-paste answers
    --list-types and --type image/png)."""
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    (fakebin / "wl-paste").write_text(
        "#!/bin/sh\n"
        "case \"$*\" in\n"
        "  *--list-types*) printf '%s\\n' \"$FAKE_TYPES\" | tr ',' '\\n' ;;\n"
        "  *image/png*) cat \"$FAKE_PNG\" ;;\n"
        "esac\n")
    (fakebin / "wl-paste").chmod(0o755)
    store = tmp_path / "clip"
    png = tmp_path / "picture.png"
    png.write_bytes(PNG)

    def run(data=b"", state="data", types="text/plain;charset=utf-8,text/plain", **limits):
        env = dict(os.environ, PATH="%s:%s" % (fakebin, os.environ.get("PATH", "/usr/bin:/bin")),
                   KITE_CLIPBOARD_DIR=str(store), CLIPBOARD_STATE=state, FAKE_TYPES=types, FAKE_PNG=str(png))
        for key, value in limits.items():
            env["KITE_CLIPBOARD_%s" % key.upper()] = str(value)
        done = subprocess.run(["sh", HOOK], input=data, env=env, capture_output=True, timeout=20)
        assert done.returncode == 0, done.stderr
        time.sleep(0.01)                       # copies in a row get times far enough apart to order
        return cliphist.items(str(store / "items"))
    run.store = store
    return run


def test_text_is_kept_by_its_hash(hook):
    [item] = hook(b"hello world")
    assert item["kind"] == "txt" and item["mime"] == "text/plain;charset=utf-8"
    assert item["hash"] == cliphist.content_hash(b"hello world")
    assert open(item["path"], "rb").read() == b"hello world"


def test_newest_first_and_a_copy_again_moves_to_the_top(hook):
    hook(b"one")
    hook(b"two")
    items = hook(b"three")
    assert [open(i["path"], "rb").read() for i in items] == [b"three", b"two", b"one"]
    items = hook(b"one")
    assert [open(i["path"], "rb").read() for i in items] == [b"one", b"three", b"two"]
    assert len(items) == 3                     # the same text is one item


def test_at_most_the_newest_are_kept(hook):
    for n in range(7):
        items = hook(b"item %d" % n, keep=5)
    assert [open(i["path"], "rb").read() for i in items] == [b"item %d" % n for n in (6, 5, 4, 3, 2)]


def test_twenty_five_by_default():
    assert cliphist.KEEP == 25
    assert "KEEP=${KITE_CLIPBOARD_KEEP:-25}" in open(HOOK).read()


@pytest.mark.parametrize("state", ["sensitive", "nil", "clear"])
def test_passwords_and_empty_clipboards_are_never_kept(hook, state):
    assert hook(b"hunter2", state=state) == []


def test_a_password_managers_mark_is_enough(hook):
    """wl-paste 2.2.1 says "data" of it, not "sensitive"."""
    assert hook(b"hunter2", types="UTF8_STRING,text/plain,x-kde-passwordManagerHint") == []
    assert len(hook(b"no secret", types="UTF8_STRING,text/plain")) == 1


def test_size_limits(hook):
    assert hook(b"x" * 11, text_max=10) == []
    assert hook(b"", text_max=10) == []                     # an empty copy is nothing to keep
    assert len(hook(b"x" * 10, text_max=10)) == 1


def test_a_picture_is_kept_as_png_and_too_big_is_not(hook):
    [item] = hook(b"ignored", types="image/png,text/html")
    assert item["kind"] == "png" and item["mime"] == "image/png"
    assert open(item["path"], "rb").read() == PNG
    hook.store.joinpath("items", item["name"]).unlink()
    assert hook(b"ignored", types="image/png", image_max=10) == []


def test_text_wins_over_a_picture_and_other_types_are_skipped(hook):
    assert hook(b"<b>x</b>", types="text/html") == []
    assert hook(b"file:///x", types="text/uri-list,x-special/gnome-copied-files") == []
    [item] = hook(b"caption", types="image/png,text/plain")
    assert item["kind"] == "txt"


def test_items_are_private(hook):
    [item] = hook(b"secret-ish")
    assert os.stat(item["path"]).st_mode & 0o077 == 0


# ------------------------------------------------------------ the store --
def test_store_lists_only_the_hooks_files(tmp_path):
    folder = tmp_path / "items"
    folder.mkdir()
    good = "0123456789abcdef0123456789abcdef"
    (folder / (good + ".txt")).write_text("a")
    (folder / (good[::-1] + ".png")).write_bytes(PNG)
    for stray in ("notes.txt", good + ".exe", ".incoming.1", "ZZZZ456789abcdef0123456789abcdef.txt"):
        (folder / stray).write_text("x")
    names = sorted(i["name"] for i in cliphist.items(str(folder)))
    assert names == sorted([good + ".txt", good[::-1] + ".png"])
    assert cliphist.clear(str(folder)) == 2 and cliphist.items(str(folder)) == []
    assert cliphist.items(str(tmp_path / "missing")) == []


def test_store_lives_in_the_runtime_folder():
    env = {"XDG_RUNTIME_DIR": "/run/user/1000"}
    assert cliphist.items_dir(env) == "/run/user/1000/kite/clipboard/items"
    assert cliphist.pid_path(env) == "/run/user/1000/kite/clipboard/watch.pid"


def test_preview(tmp_path):
    f = tmp_path / "t"
    f.write_text("first\n\n\tsecond\nthird\nfourth\n")
    assert cliphist.preview(str(f)) == "first\n    second\nthird…"
    f.write_text("short")
    assert cliphist.preview(str(f)) == "short"
    f.write_text("y" * 5000)
    assert cliphist.preview(str(f), max_chars=20) == "y" * 20 + "…"
    f.write_bytes(b"caf\xc3\xa9 \xff")
    assert cliphist.preview(str(f)).startswith("café")


def test_choice_is_off_unless_set():
    assert cliphist.chosen({}) is False
    assert cliphist.chosen({"clipboard_history": "false"}) is False
    assert cliphist.chosen({"clipboard_history": "true"}) is True


def test_the_watch_and_a_leftover_one(tmp_path, monkeypatch):
    assert cliphist.watcher_argv() == [cliphist.WL_PASTE, "--watch", cliphist.HOOK]
    proc = tmp_path / "proc"
    (proc / "4242").mkdir(parents=True)
    (proc / "4242" / "cmdline").write_bytes(b"wl-paste\0--watch\0%s\0" % cliphist.HOOK.encode())
    (proc / "77").mkdir()
    (proc / "77" / "cmdline").write_bytes(b"wl-paste\0--watch\0/bin/cat\0")
    assert cliphist.is_watcher(4242, str(proc)) and not cliphist.is_watcher(77, str(proc))
    env = {"XDG_RUNTIME_DIR": str(tmp_path / "run")}
    os.makedirs(cliphist.store_dir(env))
    killed = []
    for pid, expect in ((4242, [4242]), (77, [])):
        killed.clear()
        with open(cliphist.pid_path(env), "w") as f:
            f.write("%d\n" % pid)
        cliphist.end_leftover(env, str(proc), kill=lambda p, s: killed.append(p))
        assert killed == expect and not os.path.exists(cliphist.pid_path(env))


# --------------------------------------------------------- the paste keys --
@pytest.mark.parametrize("app_id, keys", [
    ("org.kiteos.Terminal", "ctrl+shift+v"), ("foot", "ctrl+shift+v"), ("Alacritty", "ctrl+shift+v"),
    ("org.gnome.Console", "ctrl+shift+v"), ("xfce4-terminal", "ctrl+shift+v"), ("kitty", "ctrl+shift+v"),
    ("brave-browser", "ctrl+v"), ("org.kiteos.Text", "ctrl+v"), ("", "ctrl+v"), (None, "ctrl+v")])
def test_paste_keys_per_app(app_id, keys):
    assert insert.paste_keys(app_id) == keys


def test_paste_sequence_holds_control_round_v():
    seq = vkbd.paste_sequence()
    assert seq[0] == ("key", vkbd.CTRL, 1) and seq[-2] == ("key", vkbd.CTRL, 0) and seq[-1] == ("mods", 0)
    assert ("mods", vkbd.MOD_CONTROL) in seq and ("key", vkbd.V, 1) in seq
    assert seq.index(("key", vkbd.V, 1)) < seq.index(("key", vkbd.V, 0)) < seq.index(("key", vkbd.CTRL, 0))
    shifted = vkbd.paste_sequence(shift=True)
    assert ("mods", vkbd.MOD_CONTROL | vkbd.MOD_SHIFT) in shifted
    assert shifted.index(("key", vkbd.SHIFT, 1)) < shifted.index(("key", vkbd.V, 1))
    assert shifted.index(("key", vkbd.SHIFT, 0)) > shifted.index(("key", vkbd.V, 0))
    assert (vkbd.CTRL, vkbd.SHIFT, vkbd.V) == (29, 42, 47)          # the usual evdev codes


def _xkb():
    try:
        lib = ctypes.CDLL("libxkbcommon.so.0")
    except OSError:
        pytest.skip("no libxkbcommon")
    lib.xkb_context_new.restype = ctypes.c_void_p
    lib.xkb_keymap_new_from_string.restype = ctypes.c_void_p
    lib.xkb_keymap_new_from_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    lib.xkb_state_new.restype = ctypes.c_void_p
    lib.xkb_state_new.argtypes = [ctypes.c_void_p]
    lib.xkb_state_key_get_one_sym.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.xkb_state_key_get_one_sym.restype = ctypes.c_uint32
    lib.xkb_keymap_mod_get_index.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.xkb_keymap_mod_get_index.restype = ctypes.c_uint32
    lib.xkb_state_update_key.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int]
    lib.xkb_state_serialize_mods.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.xkb_state_serialize_mods.restype = ctypes.c_uint32
    for name in ("xkb_state_unref", "xkb_keymap_unref", "xkb_context_unref"):
        getattr(lib, name).argtypes = [ctypes.c_void_p]
    return lib


def test_the_keymap_compiles_with_control_and_emoji():
    """The keymap the shell sends, compiled by xkbcommon as the compositor
    would: Ctrl is a real Control modifier on its usual code, and an emoji's
    key gives its keysym (0x1000000 + the code point)."""
    lib = _xkb()
    chars = vkbd.oskwl.CharKeys()
    code, _ = chars.code("\U0001F44D")
    text = vkbd.keymap_text(chars.symbols()).encode()
    ctx = lib.xkb_context_new(0)
    keymap = lib.xkb_keymap_new_from_string(ctx, text, 1, 0)
    assert keymap, text.decode()
    state = lib.xkb_state_new(keymap)
    assert lib.xkb_state_key_get_one_sym(state, vkbd.V + 8) == 0x76                 # v
    assert lib.xkb_state_key_get_one_sym(state, code + 8) == 0x1000000 + 0x1F44D
    control = lib.xkb_keymap_mod_get_index(keymap, b"Control")
    assert (1 << control) == vkbd.MOD_CONTROL
    lib.xkb_state_update_key(state, vkbd.CTRL + 8, 1)                               # XKB_KEY_DOWN
    assert lib.xkb_state_serialize_mods(state, 1) & vkbd.MOD_CONTROL                # XKB_STATE_MODS_DEPRESSED
    lib.xkb_state_unref(state)
    lib.xkb_keymap_unref(keymap)
    lib.xkb_context_unref(ctx)


def test_no_compositor_says_unavailable(monkeypatch, tmp_path):
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    with pytest.raises(vkbd.oskwl.Unavailable):
        vkbd.VirtualKeyboard()


# ------------------------------------------------- the keys and actions --
def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_the_new_shortcuts_are_bound():
    sys.path.insert(0, SHELL)
    from kitesettings import xkb
    command = xkb.parse_ini(read(os.path.join(SHARE, "wayfire.ini")))["command"]
    pairs = {command[k]: command["command_" + k[len("binding_"):]] for k in command if k.startswith("binding_")}
    assert pairs["<super> KEY_V"] == "kite-shell-action clipboard"
    assert pairs["<super> KEY_DOT"] == "kite-shell-action emoji"
    assert pairs["<super> KEY_SEMICOLON"] == "kite-shell-action emoji"
    assert pairs["<ctrl> <super> KEY_ENTER"] == "kite-shell-action screen-reader"
    for other in ("wayfire-chromebook.ini", "wayfire-standard.ini"):
        text = read(os.path.join(SHARE, other))
        for key in ("<super> KEY_V", "<super> KEY_DOT", "<super> KEY_SEMICOLON", "<super> KEY_ENTER"):
            assert key not in text, (other, key)
    words = {w: k for _g, w, k in xkb.shortcuts(read(os.path.join(SHARE, "wayfire.ini")))}
    assert words["Clipboard history"] == "Super + V"
    assert words["Screen reader on or off"] == "Ctrl + Super + Enter"
    assert words["Emoji"] in ("Super + .", "Super + ;")


def test_the_actions_are_in_the_help_and_registered():
    help_text = subprocess.run(["sh", os.path.join(BIN, "kite-shell-action"), "--help"],
                               capture_output=True, text=True).stdout
    for name in ("clipboard", "emoji", "screen-reader"):
        assert "\n  %s " % name in help_text, name
    assert help_text.rstrip().endswith("2 wrong use.")
    from kiteshell import app
    for module in ("cliphist", "emoji", "screenreader"):
        assert module in app.MODULES and module not in app.FIRST
    assert 'Gio.SimpleAction.new("clipboard", None)' in read(os.path.join(SHELL, "kiteshell", "cliphist.py"))
    assert 'Gio.SimpleAction.new("emoji", None)' in read(os.path.join(SHELL, "kiteshell", "emoji.py"))
    assert 'Gio.SimpleAction.new("screen-reader", None)' in read(os.path.join(SHELL, "kiteshell",
                                                                              "screenreader.py"))


def test_the_hook_is_executable_and_the_tools_are_dependencies():
    assert os.access(HOOK, os.X_OK)
    control = read(os.path.join(ROOT, "packages", "kite-shell", "DEBIAN", "control"))
    assert "wl-clipboard" in control and "fonts-noto-color-emoji" in control
