"""Start: KiteOS Phone's apps in a section per phone under All apps (as
macOS lists iPhone apps), never in All apps, folders or the saved order."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import start, startdata as data  # noqa: E402


def app(id_, name, cats=(), phone="", phone_name=""):
    return {"id": id_, "name": name, "generic": "", "keywords": [], "categories": list(cats),
            "exec": "", "phone": phone, "phone_name": phone_name}


def phone_app(pid, pkg, name, phone_name="AQUOS sense10"):
    return app("phone.%s.%s.desktop" % (pid, pkg), name, ("X-KiteOS-Phone",), pid, phone_name)


APPS = [app("org.kiteos.Files.desktop", "Files"), app("brave-browser.desktop", "Brave", ("WebBrowser",)),
        phone_app("aq1", "com.whatsapp", "WhatsApp"), phone_app("aq1", "com.android.settings", "Settings"),
        phone_app("aq1", "org.app10", "App 10"), phone_app("aq1", "org.app9", "App 9")]


def test_classified_apart():
    assert start.classify(APPS[2]) == "phone"
    assert start.classify(APPS[0]) == "app"


def test_one_section_per_phone_sorted_by_name():
    secs = data.phone_sections(APPS + [phone_app("inf", "com.x", "X", "HOT 60")])
    assert [t for t, _ in secs] == ["Apps on AQUOS sense10", "Apps on HOT 60"]
    assert secs[0][1] == ["phone.aq1.org.app9.desktop", "phone.aq1.org.app10.desktop",
                          "phone.aq1.com.android.settings.desktop", "phone.aq1.com.whatsapp.desktop"]
    assert data.phone_sections([phone_app("x", "com.y", "Y", "")])[0][0] == "Phone apps"
    assert data.phone_sections(APPS[:2]) == []


def test_not_in_all_apps_or_folders():
    cfg = start.sync_config(None, APPS)
    keys = set(cfg["order"]) | {i for v in cfg["folders"].values() for i in v} | set(cfg["known"])
    assert not any(k.startswith("phone.") for k in keys)
    # a phone app appearing later is not added to the order either
    cfg2 = start.sync_config(start.sync_config(None, APPS[:2]), APPS)
    assert not any(k.startswith("phone.") for k in cfg2["order"])


def test_search_finds_phone_apps():
    best, _ = data.search(start.visible(APPS), "whats", set())
    assert best == ["phone.aq1.com.whatsapp.desktop"]
