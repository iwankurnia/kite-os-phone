"""An attribute the kit sets on a page hides a method of the same name in a
page of ours (page.bar was one): GTK says so only when the page is opened."""
import ast
import glob
import os

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "kiteos", "src", "packages", "kite-mobile", "usr", "lib", "kite",
                    "mobile")
OURS = sorted(glob.glob(ROOT + "/kitemedia/*.py") + glob.glob(ROOT + "/kitemedia/files/*.py"))


HOOKS = {"on_shown", "on_left", "on_back", "quiet_back"}      # these are there to be set


def classes(path):
    """name -> (names of the bases, methods, attributes set on self)"""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            bases = {b.attr if isinstance(b, ast.Attribute) else b.id for b in node.bases if isinstance(b, (ast.Attribute, ast.Name))}
            methods = {n.name for n in node.body if isinstance(n, ast.FunctionDef)}
            fields = {t.attr for n in ast.walk(node) if isinstance(n, (ast.Assign, ast.AnnAssign))
                      for t in ast.walk(n) if isinstance(t, ast.Attribute) and isinstance(t.ctx, ast.Store) and
                      isinstance(t.value, ast.Name) and t.value.id == "self"}
            out[node.name] = (bases, methods, fields)
    return out


def test_no_page_of_ours_has_a_method_the_kit_hides():
    kit = classes(ROOT + "/kitemobile/window.py")
    parts = classes(ROOT + "/kitemedia/parts.py")
    fields = {"Page": kit["Page"][2], "PhoneWindow": kit["PhoneWindow"][2],
              "FootPage": kit["Page"][2] | parts["FootPage"][2]}
    methods = {"Page": kit["Page"][1], "PhoneWindow": kit["PhoneWindow"][1], "FootPage": kit["Page"][1] | parts["FootPage"][1]}
    found, looked = [], 0
    for path in OURS:
        known = classes(path)

        def kinds(name, seen=()):
            for base in known.get(name, ((), (), ()))[0]:
                if base in fields:
                    yield base
                elif base not in seen:
                    yield from kinds(base, (*seen, base))
        for name, (_bases, mine, set_here) in known.items():
            for kind in set(kinds(name)):
                looked += 1
                found += ["%s.%s() is hidden by the kit's %s.%s" % (name, m, kind, m) for m in mine & fields[kind]]
                found += ["%s.%s = replaces the kit's %s.%s" % (name, f, kind, f) for f in (set_here & fields[kind]) - HOOKS
                          if name != "FootPage"]
                found += ["%s.%s = hides the kit's %s.%s()" % (name, f, kind, f) for f in set_here & methods[kind]]
    assert looked > 15 and not found, "\n".join(found)


def test_what_ctrl_and_alt_make_of_a_letter():
    source = ast.parse(open(ROOT + "/kitemedia/terminal.py", encoding="utf-8").read())
    body = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == "controlled"]
    space = {}
    exec(compile(ast.Module(body, []), "terminal.py", "exec"), space)       # without GTK and VTE
    controlled = space["controlled"]
    assert controlled("c", True, False) == b"\x03" and controlled("C", True, False) == b"\x03"
    assert controlled("[", True, False) == b"\x1b" and controlled(" ", True, False) == b"\x00"
    assert controlled("b", False, True) == b"\x1bb" and controlled("d", True, True) == b"\x1b\x04"
    assert controlled("é", False, False) == "é".encode() and controlled("?", True, False) == b"\x7f"
