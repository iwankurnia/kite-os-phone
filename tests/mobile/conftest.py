import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGES = os.path.abspath(os.path.join(HERE, "..", "..", "kiteos", "src", "packages"))
os.environ.setdefault("KITE_UI_DIR", PACKAGES + "/kite-shell/usr/lib/kite/ui")
os.environ.setdefault("KITE_SHELL_LIB", PACKAGES + "/kite-shell/usr/lib/kite/shell")
os.environ.setdefault("KITE_MOBILE_SHARE", PACKAGES + "/kite-mobile/usr/share/kite/mobile")
sys.path[:0] = [PACKAGES + "/kite-mobile/usr/lib/kite/mobile", os.environ["KITE_UI_DIR"], HERE]
