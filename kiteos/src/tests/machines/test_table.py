"""What the pages' code decides without a screen: natural order, and what Ctrl+K finds first."""
import ast
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(os.path.dirname(os.path.dirname(HERE)), "packages", "kite-machines", "usr", "lib", "kite", "machines", "kitemachines")


def function(module, name):
    """One function out of a module that needs GTK."""
    with open(os.path.join(LIB, module + ".py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    space = {"re": re}
    exec(compile(ast.Module([node], []), module, "exec"), space)       # noqa: S102 (our own source)
    return space[name]


def test_names_sort_as_people_count():
    natural = function("ui_table", "natural")
    names = ["web-10", "web-2", "web", "2-a", "10-a", "a²", ""]
    assert sorted(names, key=natural) == ["", "2-a", "10-a", "a²", "web", "web-2", "web-10"]


def test_what_is_found_first():
    matches = function("ui_find", "matches")
    entries = [("my-nginx", "Container", "nginx:alpine"), ("nginx:alpine", "Image", "1ee6"), ("web", "Container", "nginx:alpine"), ("db", "Volume", "")]
    assert [e[0] for e in matches(entries, "nginx")] == ["nginx:alpine", "my-nginx", "web"]
    assert [e[0] for e in matches(entries, "nginx container")] == ["my-nginx", "web"]
    assert len(matches(entries, "")) == 4 and matches(entries, "zz") == []
