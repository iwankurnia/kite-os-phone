"""A notification's body is markup. Names from outside (a network's, a file's,
a device's) are not: the shell escapes what it sends itself, once, in the
server (notify.py); every other program of KiteOS escapes its own."""
import ast
import os

from test_english_tools import PACKAGES, programs

ESCAPES = {"markup_escape_text", "escape", "note_body"}
SAFE = {"pages"}            # numbers


def bodies(tree):
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        name = getattr(call.func, "attr", "") or getattr(call.func, "id", "")
        if name == "set_body" and call.args:
            yield call.args[0]
        if name == "Variant" and len(call.args) == 2 and getattr(call.args[0], "value", "") == "(susssasa{sv}i)":
            yield call.args[1].elts[4]
        argv = call.args[0] if call.args else None
        if isinstance(argv, ast.List) and argv.elts and getattr(argv.elts[0], "value", "") == "notify-send":
            yield argv.elts[-1]


def outside(node):
    """Names in NODE that no escaping function has gone over."""
    if isinstance(node, ast.Call) and (getattr(node.func, "attr", "") or getattr(node.func, "id", "")) in ESCAPES:
        return []
    if isinstance(node, ast.Name):
        return [] if node.id in SAFE else [node.id]
    if isinstance(node, ast.Call):
        return ["a call"]
    return [n for child in ast.iter_child_nodes(node) for n in outside(child)]


def test_names_from_outside_are_escaped():
    wrong, seen = [], 0
    for path in programs():
        name = os.path.relpath(path, PACKAGES)
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for body in bodies(tree):
            seen += 1
            if "/kiteshell/" in name and not name.endswith("sessionend.py"):
                continue
            if name.endswith("sessionend.py") and body.lineno < 40:     # (Gio.Notification from the shell itself)
                continue
            if outside(body):
                wrong.append("%s:%d: %s" % (name, body.lineno, ast.unparse(body)))
    assert seen > 15 and not wrong, "\n".join(wrong)
