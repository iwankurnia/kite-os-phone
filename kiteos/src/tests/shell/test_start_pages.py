"""Start finds every row that Settings' own search finds (kiteshell/startpages.py reads the pages without running them)."""
import importlib
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, os.path.join(sys.path[0], "..", "ui"))
from kitesettings import PAGES, looks  # noqa: E402
from kiteshell import startpages  # noqa: E402

READ = startpages.Index().load()


def test_every_page_and_its_rows():
    for name in PAGES:
        path = os.path.join(startpages.PAGES_DIR, name + ".py")
        with open(path, encoding="utf-8") as f:
            has_rows = "\n    rows = " in f.read()
        page = startpages.read_page(path)
        assert page is not None and bool(page.rows) == has_rows, name


@pytest.mark.parametrize("name", PAGES)
def test_as_settings_has_them(name):
    pytest.importorskip("gi")
    try:
        real = importlib.import_module("kitesettings.pages." + name).Page
    except (ImportError, ValueError) as e:
        pytest.skip("not here: %s" % e)
    page = READ[real.id]
    assert (page.title, tuple(page.keywords), tuple(page.rows)) == (real.title, tuple(real.keywords), tuple(real.rows))


def test_the_standard_apps():
    rows = [row[0] for row in READ["apps"].rows]
    assert [r for r in rows if r.startswith("default-")] == ["default-" + key for key, *_ in looks.DEFAULT_APPS]


def test_what_nobody_found():
    index = startpages.Index()
    for words, page, row in (("night light", "display", "night"), ("flight mode", "network", "flight"), ("proxy", "network", None), ("hidden network", "network", "hidden"),
                             ("resolution", "display", "resolution"), ("blue light", "display", None)):
        found = index.search(words, 1)
        assert found and found[0]["page"] == page and (row is None or found[0]["row"].startswith(row)), (words, found)
