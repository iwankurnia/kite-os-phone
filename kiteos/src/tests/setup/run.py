#!/usr/bin/python3
"""Run the KiteOS setup tests without pytest (the Chromebook has none).

    python3 tests/setup/run.py [NAME-FILTER]

Every test_*.py here is loaded and every function named test_* in it is
called. A test that takes an argument called `tmp` gets a fresh scratch
folder. Before ANY import, HOME and every XDG folder point into a scratch
folder of their own, so no test can read or change the real account's
settings (a stand-in runner once wrote into the real ~/.config, 2026-12-13).
"""
import os
import sys
import tempfile

sys.dont_write_bytecode = True          # no __pycache__ left in the packages or tests
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

SANDBOX = tempfile.mkdtemp(prefix="kite-setup-tests-")
for var, sub in (("HOME", "home"), ("XDG_CONFIG_HOME", "home/.config"), ("XDG_DATA_HOME", "home/.local/share"),
                 ("XDG_CACHE_HOME", "home/.cache"), ("XDG_STATE_HOME", "home/.local/state")):
    os.environ[var] = os.path.join(SANDBOX, sub)
    os.makedirs(os.environ[var], exist_ok=True)
# never the accessibility bus, never a theme or setting of the real account
os.environ["NO_AT_BRIDGE"] = "1"
os.environ["GTK_A11Y"] = "none"
os.environ["GSETTINGS_BACKEND"] = "memory"
os.environ.pop("SUDO_USER", None)

import importlib.util  # noqa: E402
import inspect  # noqa: E402
import shutil  # noqa: E402
import traceback  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite")
sys.path[:0] = [HERE, os.path.join(SHELL, "setup"), os.path.join(SHELL, "ui"), os.path.join(SHELL, "shell")]


def main(argv):
    pattern = argv[1] if len(argv) > 1 else ""
    passed = failed = 0
    for name in sorted(os.listdir(HERE)):
        if not (name.startswith("test_") and name.endswith(".py")):
            continue
        spec = importlib.util.spec_from_file_location(name[:-3], os.path.join(HERE, name))
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception:               # noqa: BLE001
            print("FAIL %s (import)" % name)
            traceback.print_exc()
            failed += 1
            continue
        for fname, func in sorted(vars(module).items()):
            if not fname.startswith("test_") or not callable(func):
                continue
            label = "%s::%s" % (name, fname)
            if pattern and pattern not in label:
                continue
            kwargs = {}
            tmp = None
            if "tmp" in inspect.signature(func).parameters:
                tmp = tempfile.mkdtemp(prefix="t-", dir=SANDBOX)
                kwargs["tmp"] = tmp
            try:
                func(**kwargs)
                passed += 1
                print("ok   " + label)
            except Exception:           # noqa: BLE001
                failed += 1
                print("FAIL " + label)
                traceback.print_exc()
            finally:
                if tmp:
                    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(SANDBOX, ignore_errors=True)
    print("%d passed, %d failed" % (passed, failed))
    return 1 if failed or not passed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
