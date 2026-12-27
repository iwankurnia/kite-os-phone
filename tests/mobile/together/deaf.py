"""Slow and deaf listeners on the compositor's socket: tools/local run OUT --deaf. The compositor's half is
patches/wayfire/25; `tools/local plugins` builds it for Debian's Wayfire, which the tests run."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(1, os.path.join(HERE, "../../../kiteos/src/compositor/kite-wayfire/tests/film"))
import inside  # noqa: E402
import listeners  # noqa: E402


def main():
    failed = []

    def check(name, true, more=""):
        print("%s %s %s" % ("ok  " if true else "FAIL", name, more), flush=True)
        if not true:
            failed.append(name)
    s = inside.Session()
    try:
        listeners.look(s.env["WAYFIRE_SOCKET"], s.wayfire.pid, check)
        check("the compositor is there", s.wayfire.poll() is None and s.call("kite-mobile/state")["base"] == "home")
    finally:
        s.close()
    print("%d failed" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
