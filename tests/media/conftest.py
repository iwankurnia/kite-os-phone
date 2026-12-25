"""The logic of the phone's media and tool apps, without a screen: python3 -m pytest tests/media"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGES = os.path.abspath(os.path.join(HERE, "..", "..", "kiteos", "src", "packages"))
os.environ["KITE_UI_DIR"] = PACKAGES + "/kite-shell/usr/lib/kite/ui"
os.environ["KITE_APPS_DIR"] = PACKAGES + "/kite-shell/usr/lib/kite/apps"
os.environ["KITE_SHELL_LIB"] = PACKAGES + "/kite-shell/usr/lib/kite/shell"
os.environ["KITE_MOBILE_DIR"] = PACKAGES + "/kite-mobile/usr/lib/kite/mobile"
os.environ["KITE_MOBILE_SHARE"] = PACKAGES + "/kite-mobile/usr/share/kite/mobile"
os.environ["KITE_MOBILE"] = "0"             # the kit's phone form of kiteui needs a display
sys.path[:0] = [os.environ["KITE_MOBILE_DIR"], os.environ["KITE_UI_DIR"], os.environ["KITE_APPS_DIR"],
                PACKAGES + "/kite-notes/usr/lib/kite/notes"]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """A home of the test's own: nothing here may touch the real one."""
    place = tmp_path / "home"
    place.mkdir()
    monkeypatch.setenv("HOME", str(place))
    for name, part in (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share"), ("XDG_STATE_HOME", ".local/state"),
                       ("XDG_CACHE_HOME", ".cache")):
        monkeypatch.setenv(name, str(place / part))
    return place
