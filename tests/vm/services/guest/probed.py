
# KiteOS's test of services (tests/vm/services): each of KiteOS's programs with a window runs in tests/mobile/probe.py, so
# that the test can ask it where a control is. The finger is the machine's own touch screen.
def _kite_probed():
    import os
    import sys
    programs = ("/usr/lib/kite/shell/kite-settings", "/usr/lib/kite/mobile/kite-mobile-shell", "/usr/lib/kite/notes/kite-notes",
                "/usr/bin/kite-app-centre") + tuple("/usr/lib/kite/apps/kite-" + name for name in (
                    "apphost", "files", "text", "music", "preview", "terminal"))
    words, folder = sys.orig_argv, "/run/user/%d/kite-probe" % os.getuid()
    at = next((i for i, w in enumerate(words[1:3], 1) if os.path.realpath(w) in programs), 0)
    if not at or os.environ.get("KITE_PROBE", "").endswith("/%d" % os.getpid()) or not os.path.isdir("/run/user/%d" % os.getuid()) or os.getuid() < 1000:
        return
    os.makedirs(folder, exist_ok=True)
    os.environ["KITE_PROBE"] = "%s/%d" % (folder, os.getpid())
    os.execv(sys.executable, [sys.executable, "/usr/share/kite-test/probe.py"] + words[at:])


_kite_probed()
