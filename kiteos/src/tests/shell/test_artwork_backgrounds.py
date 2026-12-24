"""The wallpapers and login backgrounds: every picture artwork/backdrops.py draws
is shipped and nothing else, every login choice (Settings, kite-login-theme) has
its picture, and many come as light and dark pairs of one picture."""
import ast
import importlib.util
import os
import re
import xml.etree.ElementTree as ET

REPO = os.path.join(os.path.dirname(__file__), "..", "..")
ART = os.path.join(REPO, "artwork")
BG = os.path.join(REPO, "packages", "kite-shell", "usr", "share", "backgrounds", "kite")
USERS = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell", "kitesettings", "pages", "users.py")
LOGIN_THEME = os.path.join(REPO, "packages", "kite-shell", "usr", "bin", "kite-login-theme")
PAIRS = ("bloom", "flower", "ripple", "pebbles", "peaks", "glass", "orbit", "folds", "kites", "contour",
         "login-haze", "login-tide", "login-ember", "login-prism")
MAX_BYTES = 200 * 1024          # keep the ISO light: about the size of the existing ones


def backdrops():
    spec = importlib.util.spec_from_file_location("backdrops", os.path.join(ART, "backdrops.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def render_names():
    return list(backdrops().PICTURES)


def test_every_picture_is_rendered_and_shipped():
    assert sorted(n + ".jpg" for n in render_names()) == sorted(os.listdir(BG))
    for n in render_names():
        assert os.path.getsize(os.path.join(BG, n + ".jpg")) > 10000, n


def test_pictures_are_drawn_the_same_every_time_and_far_enough():
    """Well-formed, the same on every run, and with the margin the renderer cuts off."""
    m = backdrops()
    for name in ("bloom", "ripple-dark", "mirror", "aurora", "login-frosted"):
        svg = m.PICTURES[name]().svg()
        assert svg == m.PICTURES[name]().svg(), name
        root = ET.fromstring(svg)
        assert (int(root.get("width")), int(root.get("height"))) == (m.W + 2 * m.MARGIN, m.H + 2 * m.MARGIN)


def test_a_pair_is_one_picture_at_two_times_of_day():
    """NAME and NAME-dark have the same shapes: only light and colour differ (clouds, stars and glows may)."""
    m = backdrops()

    def shapes(name):
        return re.findall(r' d="([^"]+)"', m.PICTURES[name]().svg())
    for name in ("bloom", "flower", "ripple", "folds", "contour", "kites", "login-tide", "login-ember"):
        light, dark = shapes(name), shapes(name + "-dark")
        assert light == dark, name


def test_new_pictures_come_in_light_and_dark_pairs_and_stay_small():
    names = render_names()
    for n in PAIRS:
        for v in (n, n + "-dark"):
            assert v in names, v
            assert os.path.getsize(os.path.join(BG, v + ".jpg")) < MAX_BYTES, v


def test_every_login_choice_has_its_picture_and_is_accepted():
    tree = ast.parse(open(USERS).read())
    choices = next(ast.literal_eval(n.value) for n in tree.body
                   if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "CHOICES")
    keys = [k for k, _ in choices]
    shipped = sorted(f[len("login-"):-4] for f in os.listdir(BG) if f.startswith("login-") and f.endswith(".jpg"))
    assert sorted(keys) == shipped
    script = open(LOGIN_THEME).read()
    case = re.search(r"^    (frosted\|[a-z|-]+)\)$", script, re.M).group(1).split("|")
    assert sorted(case) == shipped
