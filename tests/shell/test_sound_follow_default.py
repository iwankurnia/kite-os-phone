"""KiteOS's WirePlumber rule: apps that open the default output by its name
(scrcpy carries the phone's sound; SDL games) follow it when it changes,
with KiteOS's smart filters in front of the outputs (2026-12-10)."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
WP = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "share", "wireplumber")
SCRIPT = os.path.join(WP, "scripts", "kite", "follow-default.lua")
CONF = os.path.join(WP, "wireplumber.conf.d", "60-kite-follow-default.conf")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def code(text, comment):
    """The text without its comment lines."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(comment))


def test_conf_loads_the_script_as_a_soft_want():
    conf = code(read(CONF), "#")
    assert "name = kite/follow-default.lua, type = script/lua" in conf
    assert "provides = kite.follow-default" in conf
    # a want of the standard policy: a broken script never stops the sound
    assert 'provides = "policy.standard"' in conf and "wants = [ kite.follow-default ]" in conf
    assert "merge" in conf
    # not a profile entry ("optional" loads nothing, "required" can stop WirePlumber)
    assert "wireplumber.profiles" not in conf and "required" not in conf
    script = os.path.join(WP, "scripts", re.search(r"name = (\S+\.lua)", conf).group(1))
    assert os.path.isfile(script)


def test_hook_runs_before_the_target_is_looked_up():
    lua = code(read(SCRIPT), "--")
    assert 'name = "linking/kite-follow-default"' in lua
    assert 'before = "linking/find-defined-target"' in lua
    assert 'Constraint { "event.type", "=", "select-target" }' in lua
    assert "}:register ()" in lua
    assert 'Settings.get_boolean ("linking.follow-default-target")' in lua


def test_hook_leaves_filters_and_moved_streams_alone():
    lua = code(read(SCRIPT), "--")
    for guard in ('si_props ["node.link-group"] ~= nil', '"node.dont-reconnect"', '"node.dont-move"',
                  'si_props ["media.type"] ~= "Audio"', 'wanted == "-1"',
                  'metadata:find (id, "target.object") ~= nil', 'metadata:find (id, "target.node") ~= nil'):
        assert guard in lua, guard


def test_hook_compares_with_the_real_default_and_marks_follow():
    lua = code(read(SCRIPT), "--")
    assert "lutils.findDefaultLinkable (si)" in lua
    for key in ("node.name", "object.serial", "node.id", "object.path"):
        assert 'p ["%s"]' % key in lua, key
    # the same mark WirePlumber's own checkFollowDefault gives
    assert 'metadata:set (tonumber (id), "target.node", "Spa:Id", "-1")' in lua


def test_lua_blocks_are_balanced():
    lua = code(read(SCRIPT), "--")
    opens = len(re.findall(r"\b(function|if|for|while)\b", lua)) - len(re.findall(r"\belseif\b", lua))
    assert opens == len(re.findall(r"\bend\b", lua))
    assert lua.count("{") == lua.count("}") and lua.count("(") == lua.count(")")
