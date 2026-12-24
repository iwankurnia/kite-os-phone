"""VS Code keeps its secrets in the GNOME keyring (kite-shell-init): it knows
KiteOS by no name, so ~/.vscode/argv.json tells it, once per account."""
import importlib.machinery
import importlib.util
import json
import os
import re

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell", "kite-shell-init")
STORE = '"password-store": "gnome-libsecret"'
# as VS Code writes it at its first start
OWN = """// This configuration file allows you to pass permanent command line arguments to VS Code.
// Example: { "password-store": "basic" }
{
\t// Use software rendering instead of hardware accelerated rendering.
\t// "disable-hardware-acceleration": true,

\t"enable-crash-reporter": true,
\t"crash-reporter-id": "0e1f https://a.b // no comment"%s
}
"""


@pytest.fixture
def init(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("KITE_CODE", str(tmp_path / "code"))
    (tmp_path / "code").write_text("")
    loader = importlib.machinery.SourceFileLoader("kite_shell_init_under_test", TOOL)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def plain(text):
    """argv.json without its comments, read as JSON (as VS Code does)."""
    return json.loads(re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", text, flags=re.S))


def test_a_new_account_gets_the_file_before_the_first_start(init, tmp_path):
    init.code_keyring()
    assert plain((tmp_path / ".vscode" / "argv.json").read_text()) == {"password-store": "gnome-libsecret"}


def test_vs_codes_own_file_keeps_all_it_has(init):
    new = init.code_argv(OWN % "")
    was, now = plain(OWN % ""), plain(new)
    assert now.pop("password-store") == "gnome-libsecret" and now == was
    assert new.replace("\n\t" + STORE + ",", "", 1) == OWN % ""


@pytest.mark.parametrize("old", ["basic", "gnome", "gnome-keyring"])
def test_weaker_or_old_values_are_replaced(init, old):
    new = init.code_argv(OWN % (',\n\t"password-store" : "%s"' % old))
    assert plain(new)["password-store"] == "gnome-libsecret" and new.count("basic") == 1   # the comment's


@pytest.mark.parametrize("text", [
    OWN % (",\n\t" + STORE), OWN % ',\n\t"password-store": "kwallet6"',      # right already; somebody's choice
    "[]", "not json", '{ "locale": "en"', "// only a comment\n"])            # nothing we understand
def test_the_rest_is_left_alone(init, text):
    assert init.code_argv(text) is None


def test_an_empty_object_and_a_nested_name(init):
    assert plain(init.code_argv("{}")) == {"password-store": "gnome-libsecret"}
    new = plain(init.code_argv('{ "x": { "password-store": "basic" } }'))
    assert new == {"password-store": "gnome-libsecret", "x": {"password-store": "basic"}}


def test_once_only_and_only_with_vs_code(init, tmp_path):
    argv = tmp_path / ".vscode" / "argv.json"
    (tmp_path / "code").unlink()
    init.code_keyring()
    assert not argv.exists() and not os.path.exists(init.CODE_MARKER)       # installed later: told then
    (tmp_path / "code").write_text("")
    init.code_keyring()
    argv.write_text('{ "password-store": "basic" }')                        # changed by hand afterwards
    init.code_keyring()
    assert plain(argv.read_text())["password-store"] == "basic"


def test_a_folder_on_a_disk_that_is_away_waits(init, tmp_path):
    os.symlink(str(tmp_path / "disk" / ".vscode"), str(tmp_path / ".vscode"))
    init.code_keyring()
    assert not os.path.exists(init.CODE_MARKER) and not (tmp_path / "disk").exists()
    (tmp_path / "disk" / ".vscode").mkdir(parents=True)
    init.code_keyring()
    assert "gnome-libsecret" in (tmp_path / "disk" / ".vscode" / "argv.json").read_text()


def test_a_sign_in_never_fails_on_it(init, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(init, "window_buttons", lambda: None)
    monkeypatch.setattr(init, "apps_css", lambda: None)
    monkeypatch.setattr(init, "accent", lambda wait: None)
    os.makedirs(init.KITE)
    open(init.MARKER, "w").close()
    (tmp_path / ".vscode").write_text("a file where the folder should be")
    assert init.main([]) == 0
    assert "VS Code's keyring" in capsys.readouterr().err
