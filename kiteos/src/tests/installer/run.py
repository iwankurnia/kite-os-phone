#!/usr/bin/python3 -I
"""A small stdlib runner for the installer back end's tests (pytest is not
on every machine that runs tests/run-all.sh). Home and XDG folders point
into a scratch folder before anything is imported, so no test can reach
the real ones; every disk tool the back end calls is a stand-in.

  python3 -I tests/installer/run.py [-v] [name-filter]
"""
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True  # nothing left beside the back end in the image's tree
HERE = os.path.dirname(os.path.realpath(__file__))
SANDBOX = tempfile.mkdtemp(prefix="kite-installer-tests-")
os.environ["HOME"] = SANDBOX
for var, sub in (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share"),
                 ("XDG_CACHE_HOME", ".cache"), ("XDG_STATE_HOME", ".local/state"),
                 ("XDG_RUNTIME_DIR", "run")):
    os.environ[var] = os.path.join(SANDBOX, sub)
    os.makedirs(os.environ[var], exist_ok=True)
for var in [v for v in os.environ if v.startswith("KITE_INSTALL_")]:
    del os.environ[var]

sys.path.insert(0, HERE)
sys.path.insert(0, os.path.realpath(os.path.join(HERE, "../../live/config/includes.chroot/usr/lib/kite/installer")))


def main(argv):
    verbose = "-v" in argv
    names = [a for a in argv if not a.startswith("-")]
    suite = unittest.defaultTestLoader.discover(HERE, pattern="test_*.py", top_level_dir=HERE)
    if names:
        def keep(s):
            out = unittest.TestSuite()
            for t in s:
                if isinstance(t, unittest.TestSuite):
                    out.addTests(keep(t))
                elif any(n in t.id() for n in names):
                    out.addTest(t)
            return out
        suite = keep(suite)
    result = unittest.TextTestRunner(verbosity=2 if verbose else 1, stream=sys.stdout).run(suite)
    import shutil
    shutil.rmtree(SANDBOX, ignore_errors=True)
    print("installer back end: %d passed, %d failed" % (
        result.testsRun - len(result.failures) - len(result.errors), len(result.failures) + len(result.errors)))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
