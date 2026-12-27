"""KiteOS Files' Sort and View menus, as Windows 11's (owner, 2026-12-15:
"make this two menu popup more nice and more complete like windows"):
every choice with its picture and its key, Ctrl before Shift, the chosen one
marked with a dot and nothing in front of the others, Date created among the
sort keys, Extra large icons and Tiles among the layouts, Compact view, and
View > Show for the panes, item tick boxes, file name extensions and hidden
items. The toolbar's menus and the right-click menu's are the same.

Pure rules and source checks run anywhere; the menus and the folder view are
real GTK widgets in off-screen windows when there is a display."""
import os
import sys
from types import SimpleNamespace as E

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
LIB = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite")
SHARE = os.path.join(ROOT, "packages", "kite-shell", "usr", "share")
for part in ("ui", "apps", "shell"):
    sys.path.insert(0, os.path.abspath(os.path.join(LIB, part)))

import gi  # noqa: E402
import pytest  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from kitefiles import names  # noqa: E402


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def display():
    if not Gtk.init_check(None)[0]:
        pytest.skip("no display")


def spin(times=40):
    ctx = GLib.MainContext.default()
    for _ in range(times):
        ctx.iteration(False)


def items(model):
    """[(label, action, target or None, icon name or None, accel or None,
    submenu model or None)] of a Gio.MenuModel, its sections flattened."""
    out = []
    for i in range(model.get_n_items()):
        section = model.get_item_link(i, Gio.MENU_LINK_SECTION)
        if section is not None:
            out.extend(items(section))
            continue

        def attr(name, kind):
            v = model.get_item_attribute_value(i, name, GLib.VariantType.new(kind))
            return v.unpack() if v is not None else None
        icon = model.get_item_attribute_value(i, "icon", None)
        icon_name = None
        if icon is not None:
            g = Gio.Icon.deserialize(icon)
            icon_name = g.get_names()[0] if isinstance(g, Gio.ThemedIcon) else None
        out.append((attr("label", "s"), attr("action", "s"), attr("target", "s"), icon_name,
                    attr("accel", "s"), model.get_item_link(i, Gio.MENU_LINK_SUBMENU)))
    return out


# ------------------------------------------------------------ pure rules --
@pytest.mark.parametrize("name, shown", [
    ("report.pdf", "report"), ("archive.tar.gz", "archive.tar"), (".bashrc", ".bashrc"),
    ("README", "README"), ("trailing.", "trailing."), ("..x", "..x"), (".config.old", ".config"),
])
def test_names_without_their_extension(name, shown):
    assert names.without_extension(name) == shown


def test_sort_by_date_created_keeps_folders_first():
    a = E(name="a", is_dir=False, size=1, mtime=5, ctime=30, type_name="t")
    b = E(name="b", is_dir=False, size=1, mtime=9, ctime=10, type_name="t")
    d = E(name="d", is_dir=True, size=0, mtime=1, ctime=99, type_name="Folder")
    old = E(name="c", is_dir=False, size=1, mtime=1, type_name="t")      # no ctime at all: oldest
    assert "created" in names.SORT_KEYS
    assert [e.name for e in names.sort_entries([a, b, d, old], "created")] == ["d", "c", "b", "a"]
    assert [e.name for e in names.sort_entries([a, b, d, old], "created", True)] == ["d", "a", "b", "c"]


def test_every_layout_and_sort_key_has_its_label_picture_and_key():
    from kitefiles import toolbar, view
    assert [k for k, _l in toolbar.VIEW_LABELS] == list(view.MODES)
    assert set(toolbar.VIEW_ICONS) == set(view.MODES) == set(toolbar.VIEW_KEYS)
    assert {k for k, _l in toolbar.SORT_LABELS} == set(names.SORT_KEYS) == set(toolbar.SORT_ICONS)
    # Windows' numbers: 1 Extra large, 2 Large, 3 Medium, 5 List, 6 Details, 7 Tiles
    assert toolbar.VIEW_KEYS == {"xlarge": "1", "large": "2", "icons": "3", "list": "5", "details": "6",
                                 "tiles": "7"}
    assert dict(toolbar.VIEW_LABELS)["icons"] == "Medium icons"
    assert view.mode_from_setting("icons") == "icons" and view.mode_from_setting("tiles") == "tiles"


def test_the_window_answers_every_layout_key():
    window = read(LIB, "apps", "kitefiles", "window.py")
    for key, mode in (("1", "xlarge"), ("2", "large"), ("3", "icons"), ("5", "list"), ("6", "details"),
                      ("7", "tiles")):
        assert 'K.KEY_%s: "%s"' % (key, mode) in window


def test_the_new_pictures_are_in_the_icon_theme():
    from kitefiles import toolbar
    wanted = [i for i in list(toolbar.VIEW_ICONS.values()) + list(toolbar.SORT_ICONS.values())
              if i.startswith("kite-files-")]
    wanted += ["kite-files-compact-symbolic", "kite-files-preview-pane-symbolic",
               "kite-files-navigation-pane-symbolic", "kite-files-check-boxes-symbolic",
               "kite-files-extensions-symbolic", "kite-files-menu-dot-symbolic"]
    folder = os.path.join(SHARE, "icons", "KiteOS", "symbolic", "actions")
    for name in wanted:
        assert os.path.exists(os.path.join(folder, name + ".svg")), name


def test_the_menu_sheet_beats_the_accounts_gtk_css_and_stays_in_files_menus():
    css = read(SHARE, "kite", "apps", "files-menus.css")
    rules = [r for r in css.split("}") if "{" in r]
    for rule in rules:
        selectors = rule.split("{")[0]
        selectors = selectors[selectors.rfind("*/") + 2:] if "*/" in selectors else selectors
        for sel in selectors.split(","):
            assert sel.strip().startswith("menu.kite-files-menu"), sel
    assert "kite-files-menu-dot-symbolic" in css and "object-select-symbolic" in css
    app = read(LIB, "apps", "kitefiles", "app.py")
    assert "Gtk.STYLE_PROVIDER_PRIORITY_USER + 5" in app      # above gtk-apps.css and the dark sheet


def test_the_right_click_menu_uses_the_same_menus():
    window = read(LIB, "apps", "kitefiles", "window.py")
    assert "return sort_menu()" in window and "return view_menu()" in window
    assert "menu_look(menu)" in window


def test_choices_are_saved_and_given_to_every_tab():
    window = read(LIB, "apps", "kitefiles", "window.py")
    for key in ('"navigation"', '"compact"', '"extensions"'):
        assert "self.settings[%s]" % key in window
    assert 'page.view.set_dense(self._state("compact-view").get_boolean())' in window
    assert 'page.view.set_show_extensions(self._state("extensions").get_boolean())' in window


# --------------------------------------------------------------- models --
def test_sort_menu_is_windows_order_with_pictures():
    from kitefiles import toolbar
    got = items(toolbar.sort_menu())
    assert [(lab, act, tgt) for lab, act, tgt, *_r in got] == [
        ("Name", "win.sort", "name"), ("Date modified", "win.sort", "date"),
        ("Date created", "win.sort", "created"), ("Type", "win.sort", "type"), ("Size", "win.sort", "size"),
        ("Ascending", "win.sort-order", "ascending"), ("Descending", "win.sort-order", "descending")]
    assert all(icon for _l, _a, _t, icon, _k, _s in got)


def test_view_menu_has_layouts_compact_view_and_show():
    from kitefiles import toolbar
    got = items(toolbar.view_menu())
    labels = [g[0] for g in got]
    assert labels == ["Extra large icons", "Large icons", "Medium icons", "List", "Details", "Tiles",
                      "Compact view", "Show"]
    keys = {g[0]: g[4] for g in got}
    assert keys["Extra large icons"] == "<Control><Shift>1" and keys["Tiles"] == "<Control><Shift>7"
    assert all(g[3] for g in got[:7])
    show = items(got[-1][5])
    assert [(g[0], g[1]) for g in show] == [
        ("Navigation pane", "win.navigation-pane"), ("Preview pane", "win.preview"),
        ("Item check boxes", "win.select-mode"), ("File name extensions", "win.extensions"),
        ("Hidden items", "win.show-hidden")]
    assert all(g[3] for g in show)


# --------------------------------------------------------- real widgets --
def _actions(widget):
    group = Gio.SimpleActionGroup()
    for name, kind, state in (("sort", "s", "name"), ("sort-order", "s", "ascending"), ("view", "s", "icons")):
        group.add_action(Gio.SimpleAction.new_stateful(name, GLib.VariantType.new(kind),
                                                       GLib.Variant.new_string(state)))
    for name in ("compact-view", "navigation-pane", "preview", "select-mode", "extensions", "show-hidden"):
        group.add_action(Gio.SimpleAction.new_stateful(name, None, GLib.Variant.new_boolean(False)))
    widget.insert_action_group("win", group)
    return group


def test_keys_read_ctrl_first_and_the_menus_carry_the_class():
    display()
    import kiteui  # noqa: F401
    from kitefiles import toolbar
    win = Gtk.OffscreenWindow()
    _actions(win)
    menu = Gtk.Menu.new_from_model(toolbar.view_menu())
    menu.attach_to_widget(win, None)
    toolbar.menu_look(menu)
    spin()
    texts, subs = [], []
    for child in menu.get_children():
        box = child.get_child()
        if isinstance(box, Gtk.Box):
            texts += [w.get_text() for w in box.get_children()
                      if isinstance(w, Gtk.Label) and w.get_style_context().has_class("kite-menu-key")]
        if child.get_submenu() is not None:
            subs.append(child.get_submenu())
    assert "Ctrl+Shift+1" in texts and "Ctrl+Shift+7" in texts
    assert not any(t.startswith("Shift+") for t in texts)
    assert menu.get_style_context().has_class("kite-files-menu")
    assert subs and all(s.get_style_context().has_class("kite-files-menu") for s in subs)


def test_tiles_extra_large_compact_and_extensions_in_the_view(tmp_path):
    display()
    import kiteui  # noqa: F401
    from kitefiles import view
    for n in ("b.txt", "a.tar.gz"):
        (tmp_path / n).write_text("x")
    (tmp_path / "Folder.d").mkdir()
    v = view.FolderView("icons")
    win = Gtk.OffscreenWindow()
    win.add(v)
    win.set_default_size(800, 500)
    win.show_all()
    v.load(str(tmp_path))
    for _ in range(200):
        spin(5)
        if not v.loading and len(v.store) == 3:
            break
    assert len(v.store) == 3
    v.set_mode("tiles")
    spin()
    assert v.widget is v.tiles and v.stack.get_visible_child_name() == "tiles"
    assert (v.grid_icon, v.grid_thumb) == (view.TILE_ICON, view.TILE_ICON)
    v.set_mode("xlarge")
    spin()
    assert v.widget is v.grid and v.grid.get_item_width() == view.GRID_SIZES["xlarge"][2]
    v.set_dense(True)
    assert v.grid.get_item_padding() == view.PADDING["grid"][1]
    v.set_dense(False)
    assert v.grid.get_item_padding() == view.PADDING["grid"][0]
    v.set_show_extensions(False)
    for _ in range(50):
        spin(5)
    shown = sorted(row[view.COL_SHORT] for row in v.store)
    assert shown == ["Folder.d", "a.tar", "b"]           # a folder keeps its whole name
    assert sorted(row[view.COL_NAME] for row in v.store) == ["Folder.d", "a.tar.gz", "b.txt"]
    win.destroy()


def test_keys_are_named_as_in_every_sentence():
    import kiteui
    from gi.repository import Gdk
    ctrl, shift, alt = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK, Gdk.ModifierType.MOD1_MASK
    assert kiteui.key_text(Gdk.KEY_Return) == "Enter" == kiteui.key_text(Gdk.KEY_KP_Enter)
    assert kiteui.key_text(Gdk.KEY_Return, ctrl) == "Ctrl+Enter" and kiteui.key_text(Gdk.KEY_Return, alt) == "Alt+Enter"
    assert kiteui.key_text(Gdk.KEY_n, ctrl | shift) == "Ctrl+Shift+N" and kiteui.key_text(Gdk.KEY_1, ctrl) == "Ctrl+1"
    assert [kiteui.key_text(k) for k in (Gdk.KEY_F2, Gdk.KEY_Delete, Gdk.KEY_Page_Up)] == ["F2", "Delete", "Page Up"]


def test_the_known_folders_have_one_name(monkeypatch):
    from kitefiles import names, tabs
    monkeypatch.setattr(names.gettext, "translation", lambda _d, languages, fallback: type("T", (), {
        "gettext": staticmethod(lambda t: {("de_DE", "Documents"): "Dokumente"}.get((languages[0], t), t))}))
    assert names.known_name("Documents", "Dokumente", "de_DE") == "Documents"
    assert names.known_name("Documents", "Work", "de_DE") == "Work"                 # the person's own choice
    assert names.known_name("Documents", "Dokumente", "") == "Dokumente"
    known = {"/home/x/Dokumente": "Documents"}
    assert names.crumbs("/home/x/Dokumente/a", "/home/x", known=known) == [
        ("Home", "/home/x"), ("Documents", "/home/x/Dokumente"), ("a", "/home/x/Dokumente/a")]
    assert tabs.title_for("/home/x/Dokumente", "/home/x", known) == "Documents"
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../packages/kite-shell/usr/share/kite/shell/xdg-config/autostart/xdg-user-dirs.desktop")) as f:
        assert "Exec=env LC_ALL=C xdg-user-dirs-update\n" in f.read()


def test_gtk_speaks_english_too():
    import subprocess
    ui = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../packages/kite-shell/usr/lib/kite/ui")
    out = subprocess.run([sys.executable, "-W", "ignore", "-c", "import sys, locale; sys.path.insert(0, %r); import kiteui; "
                          "print(locale.setlocale(locale.LC_MESSAGES))" % ui], capture_output=True, text=True,
                         env=dict(os.environ, LC_ALL="C.UTF-8")).stdout
    assert out.split()[-1:] == ["C"], out                               # else GTK's file dialog has the language of the formats
