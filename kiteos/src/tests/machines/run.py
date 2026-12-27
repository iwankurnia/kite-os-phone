#!/usr/bin/python3
"""Run the KiteOS Machines tests without pytest (the Chromebook has none).

    python3 tests/machines/run.py [NAME-FILTER]

Every test_*.py here is loaded and every function named test_* in it is
called. A test that takes an argument called `tmp` gets a fresh scratch
folder. Before ANY import, HOME and every XDG folder point into a scratch
folder of their own, so no test can read or change the real account's
settings (a stand-in runner once wrote into the real ~/.config, 2026-12-13).
"""
import os
import sys
import tempfile

SANDBOX = tempfile.mkdtemp(prefix="kite-machines-tests-")
for var, sub in (("HOME", "home"), ("XDG_CONFIG_HOME", "home/.config"), ("XDG_DATA_HOME", "home/.local/share"),
                 ("XDG_CACHE_HOME", "home/.cache"), ("XDG_STATE_HOME", "home/.local/state")):
    os.environ[var] = os.path.join(SANDBOX, sub)
    os.makedirs(os.environ[var], exist_ok=True)
os.environ["GIT_CONFIG_GLOBAL"] = os.path.join(SANDBOX, "home", ".gitconfig")
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
# No test may reach a real engine, a real docker context or real VMs: the
# runtime folder (the engines' sockets), the docker CLI's config and the
# libvirt URI all point into the sandbox. A test that needs an engine starts
# its own fake on a socket there.
os.environ["XDG_RUNTIME_DIR"] = os.path.join(SANDBOX, "run")
os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700, exist_ok=True)
os.environ["DOCKER_CONFIG"] = os.path.join(SANDBOX, "home", ".docker")
for var in ("DOCKER_HOST", "DOCKER_CONTEXT", "CONTAINER_HOST", "LIBVIRT_DEFAULT_URI"):
    os.environ.pop(var, None)
os.environ["KITE_MACHINES_NO_ENGINES"] = "1"      # engine.connect / virt.Manager refuse real ones
os.environ.pop("GIT_DIR", None)
os.environ.pop("GIT_WORK_TREE", None)

import importlib.util  # noqa: E402
import inspect  # noqa: E402
import shutil  # noqa: E402
import traceback  # noqa: E402
import unittest  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
MACHINES = os.path.join(REPO, "packages", "kite-machines", "usr", "lib", "kite", "machines")
sys.path.insert(0, MACHINES)
sys.path.insert(0, HERE)
sys.path.append(os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "ui"))      # kitetime


def main(argv):
    pattern = argv[1] if len(argv) > 1 else ""
    passed = failed = 0
    skipped = {}                        # why -> how many: said at the end, or nobody knows what was not tried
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
            except unittest.SkipTest as e:
                skipped[str(e)] = skipped.get(str(e), 0) + 1
                print("skip " + label)
            except Exception:           # noqa: BLE001
                failed += 1
                print("FAIL " + label)
                traceback.print_exc()
            finally:
                if tmp:
                    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(SANDBOX, ignore_errors=True)
    print("%d passed, %d failed%s" % (passed, failed, "".join(", %d passed over (%s)" % (n, why) for why, n in sorted(skipped.items()))))
    return 1 if failed or not passed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
