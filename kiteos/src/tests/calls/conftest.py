import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGES = os.path.normpath(os.path.join(HERE, "..", "..", "packages"))
os.environ.setdefault("KITE_UI_DIR", PACKAGES + "/kite-shell/usr/lib/kite/ui")
os.environ.setdefault("KITE_MOBILE_SHARE", PACKAGES + "/kite-mobile/usr/share/kite/mobile")
os.environ.setdefault("KITE_APPS_DIR", PACKAGES + "/kite-shell/usr/lib/kite/apps")
sys.path[:0] = [PACKAGES + "/kite-mobile/usr/lib/kite/mobile", HERE]
