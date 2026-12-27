"""kite-wayfire: the plug-in's metadata, its build script and its easing curve."""
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
XML = os.path.join(SRC, "metadata", "kite-animate.xml")
CPP = os.path.join(SRC, "src", "kite-animate.cpp")
BUILD = os.path.join(REPO, "scripts", "build-compositor.sh")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def declared_options():
    plugin = ET.parse(XML).getroot().find("plugin")
    return plugin, {o.get("name"): o for o in plugin.iter("option")}


def test_metadata_parses_and_names_the_plugin():
    plugin, options = declared_options()
    assert plugin.get("name") == "kite-animate"
    assert options, "no options declared"
    for name, option in options.items():
        assert option.get("type") in {"bool", "int", "double", "string"}, name
        assert option.find("default") is not None, name


def test_every_option_the_code_reads_is_declared():
    _, options = declared_options()
    code = re.sub(r'(?:un)?register_method\([^)]*\)|//[^\n]*', "", read(CPP))       # what it answers to is no option
    read_by_code = set(re.findall(r'"kite-animate/([a-z_]+)"', code))
    assert read_by_code, "the code reads no options"
    assert read_by_code <= set(options), sorted(read_by_code - set(options))
    # and nothing is declared that the code ignores
    assert set(options) <= read_by_code, sorted(set(options) - read_by_code)


def test_brief_defaults():
    _, o = declared_options()
    value = {k: v.find("default").text for k, v in o.items()}
    assert value["enabled"] == "true" and value["reduce_motion"] == "false"
    assert float(value["start_scale"]) == pytest.approx(0.92)
    assert (value["open_duration"], value["close_duration"], value["minimize_duration"],
            value["menu_duration"]) == ("180", "150", "220", "100")


def test_code_and_meson_agree_on_names():
    meson = read(os.path.join(SRC, "meson.build"))
    assert "shared_module('kite-animate'" in meson
    assert "metadata/kite-animate.xml" in meson
    assert "DECLARE_WAYFIRE_PLUGIN" in read(CPP)


def test_place_metadata_declares_what_the_code_reads():
    plugin = ET.parse(os.path.join(SRC, "metadata", "kite-place.xml")).getroot().find("plugin")
    options = {o.get("name"): o.find("default").text for o in plugin.iter("option")}
    read_by_code = set(re.findall(r'"kite-place/([a-z_]+)"\}', read(os.path.join(SRC, "src", "kite-place.cpp"))))
    assert read_by_code == set(options), sorted(read_by_code ^ set(options))
    assert options["whole_pixels"] == "true"
    # its arithmetic is checked when the package is built
    assert "test('pixel-grid', pixel_grid)" in read(os.path.join(SRC, "meson.build"))


DECOR_XML = os.path.join(SRC, "metadata", "kite-decor.xml")
DECOR_CPP = os.path.join(SRC, "src", "kite-decor.cpp")


def test_decor_metadata_declares_what_the_code_reads():
    plugin = ET.parse(DECOR_XML).getroot().find("plugin")
    assert plugin.get("name") == "kite-decor"
    options = {o.get("name"): o for o in plugin.iter("option")}
    for name, option in options.items():
        assert option.get("type") in {"int", "string", "color"}, name
        assert option.find("default") is not None, name
    read_by_code = set(re.findall(r'"kite-decor/([a-z_]+)"', read(DECOR_CPP)))
    assert read_by_code == set(options), sorted(read_by_code ^ set(options))


def test_decor_defaults_match_the_gtk_title_bars():
    plugin = ET.parse(DECOR_XML).getroot().find("plugin")
    value = {o.get("name"): o.find("default").text for o in plugin.iter("option")}
    assert value["title_height"] == "32"
    assert value["font"] == "Inter 10"
    assert value["active_color"].upper() == "#F3F3F3FF"
    assert value["inactive_color"].upper() == "#FAFAFAFF"
    assert value["text_color"].upper() == "#1B1B1BFF"
    assert value["inactive_text_color"].upper() == "#6E6E6EFF"
    assert value["border_color"].upper() == "#0000001A"
    meson = read(os.path.join(SRC, "meson.build"))
    assert "shared_module('kite-decor'" in meson and "metadata/kite-decor.xml" in meson


def test_decor_keeps_no_frame_on_the_edges_a_window_is_tiled_to():
    # The frame's line is see-through: kept on a maximised window, the window
    # behind showed through a 1 px gap all round (owner, 2026-12-16).
    code = read(DECOR_CPP)
    assert "return (tiled_edges & edge) ? 0 : BORDER;" in code
    # the room the window leaves and the place the frame is drawn at agree
    margins = code[code.index("wf::decoration_margins_t margins("):]
    margins = margins[:margins.index("  private:")]
    for side in ("left", "right", "bottom"):
        edge = "WLR_EDGE_" + side.upper()
        assert re.search(r"\.%s\s*= border_on\(state\.tiled_edges, %s\)" % (side, edge), margins), side
        assert "return hidden ? 0 : border_on(tiled, %s);" % edge in code, side
    # from the state on the screen, taken again when only the tiling changes
    assert "v->toplevel()->current().tiled_edges" in code
    tiled = code[code.index("view_tiled_signal> on_tiled"):]
    assert "update_size_state();" in tiled[:tiled.index("};")]
    # nothing but the resize zones of a floating window and border_on() itself
    # takes the frame's width as given
    for line in code.splitlines():
        if re.search(r"\bBORDER\b", line):
            assert ("constexpr int BORDER" in line or "? 0 : BORDER" in line or "const bool near_" in line), line


@pytest.mark.parametrize("name", ["kite-place", "kite-overview"])
def test_other_plugins_declare_what_they_read(name):
    plugin = ET.parse(os.path.join(SRC, "metadata", name + ".xml")).getroot().find("plugin")
    assert plugin.get("name") == name
    options = {o.get("name") for o in plugin.iter("option")}
    code = read(os.path.join(SRC, "src", name + ".cpp"))
    parts = os.path.join(SRC, "src", name + "-parts.hpp")
    if os.path.exists(parts):
        code += re.sub("ipc|method", "", read(parts))
    # (an IPC method is written the same way as an option: those have a "-" or are registered)
    read_by_code = set(re.findall(r'(?:option_wrapper_t<[^>]*(?:<[^>]*>)?[^>]*> \w+|option<[^>]+>)[({]"%s/([a-z_]+)"'
                                  % re.escape(name), code))
    assert read_by_code == options, sorted(read_by_code ^ options)
    meson = read(os.path.join(SRC, "meson.build"))
    assert "'%s'" % name in meson and ("metadata/%s.xml" % name in meson or "'metadata/' + name + '.xml'" in meson)
    assert "DECLARE_WAYFIRE_PLUGIN" in code


def test_unix_line_endings():
    for root, _, files in os.walk(SRC):
        for name in files:
            with open(os.path.join(root, name), "rb") as f:
                assert b"\r\n" not in f.read(), name
    with open(BUILD, "rb") as f:
        assert b"\r\n" not in f.read()


def test_build_script_is_shellcheck_clean():
    if not shutil.which("shellcheck"):
        pytest.skip("shellcheck is not installed")
    r = subprocess.run(["shellcheck", "-x", BUILD], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True)
    assert r.returncode == 0, r.stdout


def test_build_script_depends_on_the_exact_wayfire_abi():
    text = read(BUILD)
    assert text.startswith("#!/bin/bash\n")
    assert "wayfire (>= 0.9.0), wayfire (<< 0.10~)" in text


def test_easing_table(tmp_path):
    cxx = shutil.which("g++") or shutil.which("c++")
    if not cxx:
        pytest.skip("no C++ compiler")
    exe = tmp_path / "easing-table"
    subprocess.run([cxx, "-std=c++17", "-O1", "-I", os.path.join(SRC, "src"),
                    os.path.join(SRC, "tests", "easing-table.cpp"), "-o", str(exe)], check=True)
    assert subprocess.run([str(exe), "--check"]).returncode == 0
    rows = [line.split() for line in subprocess.run([str(exe)], stdout=subprocess.PIPE,
                                                    universal_newlines=True, check=True).stdout.splitlines()]
    ys = [float(y) for _, y in rows]
    assert len(ys) == 101
    assert ys[0] == 0.0 and ys[-1] == 1.0
    assert all(0.0 <= y <= 1.0 for y in ys), "overshoots"
    assert all(b >= a for a, b in zip(ys, ys[1:])), "goes backwards"
    assert ys[10] > 0.5, "not fast at first"
