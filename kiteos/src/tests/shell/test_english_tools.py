"""What KiteOS reads from other programs, it reads in English: under German or
Japanese they would say other words, write 0,5 for 0.5, and put a space in
the month's name. Every call that takes the output of a program which knows
other languages says so (env=... with LC_ALL)."""
import ast
import os

PACKAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages")
SPEAK = {"pactl", "lpstat", "ping", "df", "du", "fprintd-list", "apt", "apt-cache", "flatpak", "nmcli", "git", "wpctl", "free",
         "ps", "date", "virsh", "cryptsetup", "BSDTAR"}
RUNNERS = {"run", "Popen", "check_output", "run_all"}
# Only names or numbers without a decimal point come back, or nothing is read
PLAIN = {("pactl", "get-default-sink"), ("pactl", "short"), ("nmcli", "-t"), ("pactl", "set-"), ("pactl", "move-"),
         ("pactl", "unload-module"), ("pactl", "load-module"), ("nmcli", "modify"), ("git", "show"),
         ("pactl", "name"), ("pactl", "what")}          # (set-sink-volume and the like, get-default-sink or -source)


def programs():
    for folder, _dirs, files in os.walk(PACKAGES):
        for name in files:
            path = os.path.join(folder, name)
            with open(path, "rb") as f:
                head = f.read(60)
            if name.endswith(".py") or head.startswith(b"#!") and b"python" in head.splitlines()[0]:
                yield path


def words(node):
    if not isinstance(node, ast.List):
        node = getattr(node, "left", node)              # ["pactl", ...] + list(args)
    out = []
    for item in getattr(node, "elts", ()):
        out.append(item.value if isinstance(item, ast.Constant) else getattr(item, "id", "") or getattr(item, "attr", ""))
    return [str(w) for w in out]


def test_what_is_read_is_read_in_english():
    wrong = []
    for path in programs():
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or not call.args:
                continue
            name = getattr(call.func, "attr", "") or getattr(call.func, "id", "")
            argv = words(call.args[0])
            if name not in RUNNERS or not argv or argv[0] not in SPEAK:
                continue
            if any(argv[0] == tool and any(w.strip().startswith(word) for w in argv[1:]) for tool, word in PLAIN):
                continue
            given = {k.arg: k.value for k in call.keywords}
            if name == "run_all" or "env" in given:     # (signin.run_all sets it itself)
                continue
            if argv[0] == "BSDTAR" and not any(w.startswith("-t") for w in argv):
                continue
            taken = [k for k in ("stdout", "capture_output") if k in given and
                     getattr(given[k], "attr", "") != "DEVNULL"]
            if taken or name in ("check_output",) or getattr(getattr(call.func, "value", None), "id", "") == "util":
                wrong.append("%s:%d: %s" % (os.path.relpath(path, PACKAGES), call.lineno, " ".join(argv)))
    assert not wrong, "\n".join(wrong)
