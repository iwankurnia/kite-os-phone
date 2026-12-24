"""kite-wayfire 0.5.4-0.5.7: kite-a11y-keys (Sticky Keys, Slow Keys; two keys, sounds and the
shortcut's question) and Task view's slide."""
import os
import re
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
XML = os.path.join(SRC, "metadata", "kite-a11y-keys.xml")
CPP = os.path.join(SRC, "src", "kite-a11y-keys.cpp")

# The contract the Settings switches use (kite-shell-config set kite-a11y-keys KEY VALUE).
CONTRACT = {"sticky": ("bool", "false"), "slow": ("bool", "false"),
            "slow_delay": ("int", "300"), "shortcut_sticky": ("bool", "true"),
            "off_on_two_keys": ("bool", "true"), "sound": ("bool", "true")}
IPC = {"state", "watch"}
EVENTS = {"state", "sound", "shortcut"}         # what the watchers get (kiteshell/stickykeys.py)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def options():
    plugin = ET.parse(XML).getroot().find("plugin")
    return plugin, {o.get("name"): o for o in plugin.iter("option")}


def test_metadata_is_the_contract():
    plugin, opts = options()
    assert plugin.get("name") == "kite-a11y-keys"
    got = {n: (o.get("type"), o.find("default").text) for n, o in opts.items()}
    assert got == CONTRACT
    delay = opts["slow_delay"]
    assert int(delay.find("min").text) <= 300 <= int(delay.find("max").text)


def test_code_reads_exactly_the_declared_options_and_offers_state():
    code = read(CPP)
    wrapped = set(re.findall(r'option_wrapper_t<\w+> \w+\{"kite-a11y-keys/([a-z_]+)"\}', code))
    assert wrapped == set(CONTRACT), sorted(wrapped ^ set(CONTRACT))
    names = set(re.findall(r'"kite-a11y-keys/([a-z_]+)"', code))
    assert names == set(CONTRACT) | IPC | EVENTS, sorted(names ^ (set(CONTRACT) | IPC | EVENTS))
    for method in IPC:
        assert 'register_method("kite-a11y-keys/%s"' % method in code
    # the state carries the two new options too
    for key in ("off_on_two_keys", "sound"):
        assert 'out["%s"]' % key in code
    assert '"kite-a11y-keys/state"' in code and "DECLARE_WAYFIRE_PLUGIN" in code
    # The state names the four modifiers the way the shell will show them.
    assert '{"shift", "ctrl", "alt", "super"}' in code


def test_battery_first_one_timer_only_for_slow_keys():
    code = read(CPP)
    assert code.count("wf::wl_timer") == 1 and "slow_timer" in code
    assert "wl_idle_call" not in code and "OUTPUT_EFFECT" not in code
    # Nothing is connected while all three switches are off.
    assert "disconnect_all()" in code


def test_meson_builds_and_installs_it_and_version():
    meson = read(os.path.join(SRC, "meson.build"))
    m = re.search(r"version: '0\.5\.(\d+)'", meson)
    assert m and int(m.group(1)) >= 7
    assert "'kite-a11y-keys'" in meson
    # built with the IPC plug-ins, which install their metadata by name
    loop = re.search(r"foreach name : \[([^\]]*'kite-a11y-keys'[^\]]*)\]", meson)
    assert loop and "install_data('metadata/' + name + '.xml'" in meson[loop.end():loop.end() + 400]


def test_readme_documents_options_and_ipc():
    text = read(os.path.join(SRC, "README.md"))
    assert "## kite-a11y-keys" in text
    for name in list(CONTRACT) + ["kite-a11y-keys/%s" % n for n in IPC | EVENTS]:
        assert name in text, name
    assert "two_keys" in text and "stickykeys.py" in text
    assert "Not done: Windows'" not in text


def body_of(code, signature, end="\n    }\n"):
    start = code.index(signature)
    return code[start:code.index(end, start)]


def test_two_keys_together_turn_sticky_keys_off_before_anything_latches():
    code = read(CPP)
    accepted = body_of(code, "void accepted(wlr_keyboard *kbd, wlr_keyboard_key_event *e)")
    press = accepted[accepted.index("// A modifier held"):]
    check = press.index("other_modifier_held(kbd, e->keycode)")
    assert "two_keys &&" in press[:check + 40]
    assert press.index('set_sticky(false, "two_keys")') < press.index("ensure(kbd)")
    held = body_of(code, "bool other_modifier_held(wlr_keyboard *kbd, uint32_t keycode)")
    assert "num_keycodes" in held and "kbd->keycodes[i] != keycode" in held


def test_shortcut_asks_to_turn_on_and_turns_off_at_once():
    code = read(CPP)
    shortcut = body_of(code, "void shortcut_pressed()")
    assert shortcut.index("if (sticky)") < shortcut.index('set_sticky(false, "shortcut")')
    assert "watchers.empty()" in shortcut and 'set_sticky(true, "shortcut")' in shortcut
    assert '"kite-a11y-keys/shortcut"' in shortcut and 'event["ask"]   = "sticky"' in shortcut
    assert "toggle_sticky" not in code


def test_sounds_only_while_wanted_and_never_for_a_used_up_key():
    code = read(CPP)
    play = body_of(code, "void play(const char *what)")
    assert "!sound || watchers.empty()" in play and '"kite-a11y-keys/sound"' in play
    for name in ("latch", "lock", "unlock"):
        assert 'what = "%s";' % name in code
    assert 'play(on ? "on" : "off");' in code
    post = body_of(code, "wf::post_input_event_signal<wlr_keyboard_key_event>> on_post_key", end="\n    };\n")
    assert "play(" not in post


