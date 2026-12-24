"""The on-screen keyboard's Wayland tables (kiteshell/oskwl.py): the protocol
data and the keymap, checked without a compositor."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
sys.path.insert(0, os.path.join(ROOT, "usr", "lib", "kite", "shell"))
from kiteshell import oskwl  # noqa: E402


def test_every_message_signature_matches_its_argument_list():
    for name, (version, requests, events) in oskwl.INTERFACES.items():
        assert version == 1
        for msg_name, signature, types in requests + events:
            assert oskwl.arg_count(signature) == len(types), (name, msg_name)


def test_request_opcodes_used_are_the_right_requests():
    ctx = oskwl.INTERFACES["zwp_input_method_context_v1"][1]
    assert ctx[oskwl.CTX_DESTROY][0] == "destroy"
    assert ctx[oskwl.CTX_COMMIT_STRING][:2] == ("commit_string", "us")
    vk = oskwl.INTERFACES["zwp_virtual_keyboard_v1"][1]
    assert vk[oskwl.VK_KEYMAP][:2] == ("keymap", "uhu")
    assert vk[oskwl.VK_KEY][:2] == ("key", "uuu")


def test_input_method_events_create_the_context():
    events = oskwl.INTERFACES["zwp_input_method_v1"][2]
    assert [e[0] for e in events] == ["activate", "deactivate"]
    assert events[0][1] == "n" and events[0][2] == ["zwp_input_method_context_v1"]
    ctx_events = [e[0] for e in oskwl.INTERFACES["zwp_input_method_context_v1"][2]]
    assert ctx_events[:6] == ["surrounding_text", "reset", "content_type", "invoke_action",
                              "commit_state", "preferred_language"]


def test_keymap_has_every_key_and_valid_codes():
    text = oskwl.keymap_text()
    assert text.startswith("xkb_keymap {") and text.rstrip().endswith("};")
    for name, (code, sym) in oskwl.KEYS.items():
        assert "<K%d> = %d;" % (code, code + 8) in text, name
        assert "key <K%d> { [ %s ] };" % (code, sym) in text, name
    assert oskwl.KEYS["BackSpace"][0] == 14 and oskwl.KEYS["Enter"][0] == 28
    assert len({c for c, _s in oskwl.KEYS.values()}) == len(oskwl.KEYS)


def test_connecting_without_a_display_says_unavailable(monkeypatch):
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/nonexistent")
    try:
        oskwl.ImeClient(lambda *a: None, lambda: None)
    except oskwl.Unavailable:
        return
    raise AssertionError("expected Unavailable")
