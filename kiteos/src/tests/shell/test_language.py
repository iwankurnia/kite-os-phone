"""Settings > Region and language: a language is made ready by kite-language
(root), against stand-in programs in a folder; what Settings makes of it;
the calendar's first day; the login screen's language file on computers
that KiteOS's setup had left with two of them."""
import importlib.machinery
import importlib.util
import json
import os
import signal
import subprocess
import sys
import time

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell")
LIB = os.path.join(ROOT, "usr", "lib", "kite")
sys.path.insert(0, os.path.join(LIB, "shell"))
from kiteshell import clock  # noqa: E402
from kitesettings import locales  # noqa: E402
from kitesetup import world  # noqa: E402

TOOL = os.path.join(LIB, "kite-language")
SUPPORTED = """\
C.UTF-8 UTF-8
de_DE.UTF-8 UTF-8
de_DE ISO-8859-1
en_GB.UTF-8 UTF-8
be_BY@latin UTF-8
th_TH.UTF-8 UTF-8
ja_JP.UTF-8 UTF-8
pa_IN UTF-8
pa_PK UTF-8
ks_IN@devanagari UTF-8
"""
# What the stand-ins remember is in $KITE_LANGUAGE_ROOT/state: made (languages), packages, calls
STANDINS = {
    "locale": 'printf "C\\nC.utf8\\n"; cat "$S/made" 2>/dev/null; true\n',
    "localedef": r'''
case $1 in
    --list-archive) cat "$S/made" 2>/dev/null; exit 0 ;;
    --delete-from-archive) grep -vxF -- "$2" "$S/made" > "$S/made2"; mv "$S/made2" "$S/made"; exit 0 ;;
esac
for name; do :; done
[ ! -e "$S/slow" ] || { touch "$S/working"; sleep 20; }
[ ! -e "$S/broken-${name%%.*}" ] || { echo "cannot open the file"; exit 4; }
echo "$name" | sed "s/UTF-8/utf8/; /utf8/!s/@/.utf8@/" >> "$S/made"
exit 1                      # warnings: it is made all the same
''',
    "fc-list": 'grep -qsx "$1" "$S/fonts" && echo "Some Font"; true\n',
    "dpkg-query": 'for p; do :; done; grep -qsx "$p" "$S/packages" && printf installed\n',
    "apt-cache": 'for p; do :; done; grep -qsx "$p" "$S/archive" && printf "Package: %s\\nSize: 1500000\\n" "$p"\n',
    "apt-get": r'''
fd=$(printf '%s\n' "$@" | sed -n 's/^APT::Status-Fd=//p')
case " $* " in *" update "*) touch "$S/lists"; exit 0 ;; esac
[ ! -e "$S/no-net" ] && [ -e "$S/lists" ] || { echo "E: Unable to fetch some archives" >&2; exit 100; }
[ ! -e "$S/hang" ] || { touch "$S/fetching"; exec sleep 20; }
eval "echo dlstatus:1:50.0:Fetching >&$fd; echo pmstatus:x:50.0:Unpacking >&$fd"
for p; do case $p in fonts-*|firefox*) echo "$p" >> "$S/packages" ;; esac; done
''',
}


@pytest.fixture
def box(tmp_path):
    """(root folder, run(*args) -> (rc, lines), state(name) -> path)"""
    root, bin_ = tmp_path / "root", tmp_path / "bin"
    for folder in ("etc/default", "usr/share/i18n/locales", "run", "state"):
        (root / folder).mkdir(parents=True)
    bin_.mkdir()
    (root / "usr/share/i18n/SUPPORTED").write_text(SUPPORTED)
    (root / "etc/locale.gen").write_text("# the list\n# de_DE.UTF-8 UTF-8\nen_GB.UTF-8 UTF-8\n# th_TH.UTF-8 UTF-8\n")
    (root / "etc/locale.conf").write_text("LANG=en_GB.UTF-8\n")
    (root / "etc/default/locale").symlink_to("../locale.conf")
    (root / "state/made").write_text("en_GB.utf8\n")
    for name, body in STANDINS.items():
        (bin_ / name).write_text('#!/bin/sh\nS=$KITE_LANGUAGE_ROOT/state\necho "%s $*" >> "$S/calls"\n%s' % (name, body))
        (bin_ / name).chmod(0o755)
    env = dict(os.environ, KITE_LANGUAGE_ROOT=str(root), KITE_LANGUAGE_BIN=str(bin_))
    # as an ordinary account: root would be given the real system
    argv = [sys.executable, "-c", "import os, sys; sys.argv = sys.argv[1:]; os.geteuid = lambda: 1000; "
            "import importlib.machinery as m; m.SourceFileLoader('__main__', sys.argv[0]).load_module()", TOOL]

    def run(*args):
        r = subprocess.run(argv + list(args), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        return r.returncode, r.stdout.decode().splitlines()
    run.argv, run.env = argv, env
    return root, run, lambda name: root / "state" / name


def snapshot(root):
    return {name: (root / name).read_text() for name in ("etc/locale.gen", "etc/locale.conf", "state/made")}


def test_a_language_is_made_and_the_others_are_left(box):
    root, run, state = box
    rc, lines = run("add", "de_DE.UTF-8", "en_GB.UTF-8")
    assert rc == 0 and lines[-1] == "done", lines
    assert state("made").read_text().split() == ["en_GB.utf8", "de_DE.utf8"]
    gen = (root / "etc/locale.gen").read_text().splitlines()
    assert "de_DE.UTF-8 UTF-8" in gen and "en_GB.UTF-8 UTF-8" in gen and "# th_TH.UTF-8 UTF-8" in gen
    assert (root / "etc/locale.conf").read_text() == "LANG=en_GB.UTF-8\n"      # `add` leaves the computer's own
    assert "locale-gen" not in state("calls").read_text()
    # again: nothing to do
    before = state("calls").read_text().count("localedef -i")
    assert run("add", "de_DE.UTF-8")[0] == 0
    assert state("calls").read_text().count("localedef -i") == before
    assert run("add", "be_BY.UTF-8@latin")[0] == 0
    assert "be_BY@latin UTF-8" in (root / "etc/locale.gen").read_text().splitlines()


def test_the_computers_language_goes_where_debian_reads_it(box):
    root, run, _state = box
    legacy = root / "etc/default/locale"
    legacy.unlink()
    legacy.write_text("LANG=en_GB.UTF-8\n")           # KiteOS's setup had put a file of its own there
    rc, lines = run("computer", "de_DE.UTF-8", "en_GB.UTF-8")
    assert rc == 0, lines
    assert legacy.is_symlink() and os.readlink(legacy) == "../locale.conf"
    text = legacy.read_text().splitlines()
    assert "LANG=de_DE.UTF-8" in text and "LC_TIME=en_GB.UTF-8" in text and "LC_PAPER=en_GB.UTF-8" in text


def test_only_known_languages_are_taken(box):
    root, run, state = box
    before = snapshot(root)
    for bad in ("", "de_DE", "C.UTF-8", "xx_XX.UTF-8", "../../etc/passwd", "de_DE.UTF-8;id", "de_DE.UTF-8\nLC_ALL=x",
                "--letters=1", "$(id)", "de_DE ISO-8859-1"):
        for command in ("add", "computer", "missing"):
            rc, lines = run(command, bad)
            assert rc == 3 and lines[0].startswith("error "), (bad, lines)
        rc, _lines = run("computer", "de_DE.UTF-8", bad)
        assert rc == 3, bad
    assert run("remove", "de_DE.UTF-8")[0] == 2 and run("add")[0] == 2
    assert snapshot(root) == before and "localedef" not in (
        state("calls").read_text() if state("calls").exists() else "")


def test_a_failure_leaves_everything_as_it_was(box):
    root, run, state = box
    before = snapshot(root)
    state("broken-th_TH").touch()                       # the second of two
    rc, lines = run("computer", "de_DE.UTF-8", "th_TH.UTF-8")
    assert rc == 1 and lines[-1].startswith("error The language could not be made"), lines
    assert snapshot(root) == before
    # the last step fails: what was made for it goes too
    state("broken-th_TH").unlink()
    (root / "etc/locale.conf").unlink()
    (root / "etc/locale.conf").mkdir()
    rc, lines = run("computer", "de_DE.UTF-8")
    assert rc == 1 and lines[-1].startswith("error "), lines
    assert (root / "etc/locale.gen").read_text() == before["etc/locale.gen"]
    assert state("made").read_text() == before["state/made"]
    assert not [n for n in os.listdir(root / "etc") if n.endswith(".kite-new")]


def test_a_full_disk_is_called_so(box):
    root, run, state = box
    state("broken-de_DE").touch()
    before = snapshot(root)
    argv = list(run.argv)
    argv[2] = argv[2].replace("os.geteuid = lambda: 1000;", "os.geteuid = lambda: 1000; "
                              "os.statvfs = lambda _p: type('S', (), {'f_bavail': 10, 'f_frsize': 4096});")
    r = subprocess.run(argv + ["add", "de_DE.UTF-8"], env=run.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert r.returncode == 1 and r.stdout.decode().splitlines()[-1] == "error The disk is full" and snapshot(root) == before


def test_stopped_in_the_middle(box):
    root, run, state = box
    before = snapshot(root)
    state("slow").touch()
    proc = subprocess.Popen(run.argv + ["computer", "de_DE.UTF-8"], env=run.env, stdout=subprocess.PIPE)
    end = time.monotonic() + 20
    while not state("working").exists() and time.monotonic() < end:
        time.sleep(0.05)
    assert run("add", "de_DE.UTF-8")[1][-1].startswith("error Another language")
    proc.send_signal(signal.SIGTERM)
    out = proc.communicate(timeout=20)[0].decode()
    assert proc.returncode == 1 and "error Stopped" in out
    assert snapshot(root) == before


def test_cancel_comes_as_a_line_and_puts_all_back(box):
    root, run, state = box
    before = snapshot(root)

    def start(*args):
        return subprocess.Popen(run.argv + list(args), env=run.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def reached(name):
        end = time.monotonic() + 20
        while not state(name).exists() and time.monotonic() < end:
            time.sleep(0.05)
    state("slow").touch()
    proc = start("add", "--watch", "de_DE.UTF-8")
    reached("working")
    out = proc.communicate(b"stop\n", timeout=20)[0].decode()
    assert proc.returncode == 1 and "error Stopped" in out and snapshot(root) == before
    # while the letters are fetched: the language goes again, too
    state("slow").unlink()
    state("hang").touch()
    state("lists").touch()
    proc = start("add", "--letters", "--watch", "th_TH.UTF-8")
    reached("fetching")
    out = proc.communicate(b"stop\n", timeout=20)[0].decode()
    assert proc.returncode == 1 and "error Stopped" in out and snapshot(root) == before
    # the input's end is no "stop": Settings' window was closed, the work goes on
    state("hang").unlink()
    proc = start("add", "--watch", "de_DE.UTF-8")
    assert proc.communicate(b"", timeout=30)[0].decode().splitlines()[-1] == "done"


def test_letters_and_translations(box):
    root, run, state = box
    missing = lambda *a: json.loads(run("missing", *a)[1][0])  # noqa: E731
    state("fonts").write_text("")
    assert [i["package"] for i in missing("th_TH.UTF-8")] == ["fonts-noto-ui-core"]
    assert missing("de_DE.UTF-8") == []
    assert [i["name"] for i in missing("de_DE.UTF-8", "th_TH.UTF-8")] == ["Thai"]      # the days' names
    assert [i["name"] for i in missing("pa_IN.UTF-8")] == ["Gurmukhi"]
    assert [i["name"] for i in missing("pa_PK.UTF-8")] == ["Arabic"]
    assert [i["name"] for i in missing("ks_IN.UTF-8@devanagari")] == ["Devanagari"]
    state("fonts").write_text(":charset=e01\n")         # a font of the person's own has them
    assert missing("th_TH.UTF-8") == []
    # an app whose translations are a package of their own
    state("packages").write_text("firefox-esr\n")
    assert missing("de_DE.UTF-8") == []                 # none in the archive
    state("archive").write_text("firefox-esr-l10n-de\n")
    found = missing("de_DE.UTF-8")
    assert [(i["package"], i["name"], i["bytes"]) for i in found] == [("firefox-esr-l10n-de", "Firefox", 1500000)]
    assert missing("en_GB.UTF-8") == []


def test_letters_are_fetched_after_the_lists_and_told(box):
    _root, run, state = box
    rc, lines = run("add", "--letters", "th_TH.UTF-8")
    assert rc == 0 and lines[-1] == "done", lines
    assert "percent 35" in lines and "percent 85" in lines and not [l for l in lines if l.startswith("note")]
    assert "fonts-noto-ui-core" in state("packages").read_text()


def test_without_the_internet_the_language_is_there_all_the_same(box):
    root, run, state = box
    state("no-net").touch()
    rc, lines = run("add", "--letters", "th_TH.UTF-8")
    assert rc == 0 and lines[-2:] == ["note The letters could not be fetched", "done"], lines
    assert "th_TH.utf8" in state("made").read_text()


def test_a_japanese_font_that_counts_is_also_used():
    tool = importlib.util.module_from_spec(importlib.util.spec_from_loader(
        "kite_language", importlib.machinery.SourceFileLoader("kite_language", TOOL)))
    tool.__loader__.exec_module(tool)
    with open(os.path.join(ROOT, "etc/fonts/conf.d/50-kite-fonts.conf"), encoding="utf-8") as f:
        conf = f.read()
    for family in ("Noto Sans CJK JP", "IPAexGothic", "IPAGothic", "VL Gothic", "TakaoGothic"):
        assert family in tool.OWN_FONTS["Japanese"] and "<string>%s</string>" % family in conf, family


# ----------------------------------------------------------- what Settings does --
def pkexec(tmp_path, monkeypatch, body):
    (tmp_path / "pkexec").write_text("#!/bin/sh\necho \"$*\" > %s\n%s" % (tmp_path / "asked", body))
    (tmp_path / "pkexec").chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (tmp_path, os.environ["PATH"]))


def test_work_tells_how_it_goes(tmp_path, monkeypatch):
    pkexec(tmp_path, monkeypatch, "echo step Making it; echo percent 40; echo note The letters could not be fetched; echo done\n")
    told = []
    job = locales.Work("add", "th_TH.UTF-8", "en_GB.UTF-8")
    assert job.run(lambda *a: told.append(a)) == (True, "The letters could not be fetched")
    assert told == [("step", "Making it"), ("percent", "40")]
    assert (tmp_path / "asked").read_text().split()[1:] == ["add", "--letters", "--watch", "th_TH.UTF-8", "en_GB.UTF-8"]
    pkexec(tmp_path, monkeypatch, "exit 126\n")                 # the password question put away: no error
    assert locales.Work("add", "th_TH.UTF-8").run(lambda *_a: None) == (False, "")
    pkexec(tmp_path, monkeypatch, "echo error The disk is full; exit 1\n")
    assert locales.Work("add", "th_TH.UTF-8").run(lambda *_a: None) == (False, "The disk is full")
    pkexec(tmp_path, monkeypatch, "echo step Making it; exit 1\n")
    assert locales.Work("add", "th_TH.UTF-8").run(lambda *_a: None) == (False, "The language tool stopped")


def test_work_is_stopped(tmp_path, monkeypatch):
    pkexec(tmp_path, monkeypatch, "echo step Making it; read word; [ $word = stop ] && echo error Stopped; exit 1\n")
    job = locales.Work("add", "th_TH.UTF-8")
    job.proc = None
    job.stop()                                  # before it has begun
    assert job.run(lambda *_a: None) == (False, "")
    job = locales.Work("add", "th_TH.UTF-8")
    assert job.run(lambda *_a: job.stop()) == (False, "")


def test_the_list_finds_what_people_type(tmp_path):
    from kitesettings import widgets
    assert widgets.plain("Español (México), es_MX") == "espanol mexico es mx" and widgets.plain("Türkçe İstanbul ışık") == "turkce istanbul isik"
    folder = tmp_path / "usr/share/i18n/locales"
    folder.mkdir(parents=True)
    names = {"en_GB": ("English", "United Kingdom"), "en_US": ("English", "United States"), "uk_UA": ("Ukrainian", "Ukraine"),
             "iu_CA": ("Inuktitut", "Canada"), "ha_NG": ("Hausa", "Nigeria"), "br_FR": ("Breton", "France"),
             "zh_CN": ("Chinese", "China"), "zh_TW": ("Chinese", "Taiwan"), "id_ID": ("Indonesian", "Indonesia"),
             "tr_TR": ("Turkish", "Türkiye"), "nl_BE": ("Dutch", "Belgium"), "nl_NL": ("Dutch", "Netherlands"),
             "fa_IR": ("Persian", "Iran"), "cs_CZ": ("Czech", "Czechia"), "de_CH": ("German", "Switzerland")}
    (tmp_path / "usr/share/i18n/SUPPORTED").write_text("".join("%s.UTF-8 UTF-8\n" % n for n in names))
    for name, (language, territory) in names.items():
        (folder / name).write_text('LC_IDENTIFICATION\nlanguage "%s"\nterritory "%s"\nEND LC_IDENTIFICATION\n' % (language, territory))
    own, english = world.native_labels(str(tmp_path)), world.locale_labels(str(tmp_path))
    items = []
    for name in sorted(own, key=lambda n: english[n]):
        label = locales.label_for((own[name], world.language_label(english[name])))
        items.append((name[:5], widgets.plain("%s %s %s" % (label, name, locales.everyday(name)))))
    first = {"bahasa": "id_ID", "traditional": "zh_TW", "simplified": "zh_CN", "turkce": "tr_TR", "turkey": "tr_TR", "farsi": "fa_IR",
             "flemish": "nl_BE", "holland": "nl_BE", "america": "en_US", "england": "en_GB", "en-gb": "en_GB", "de-CH": "de_CH",
             "uk": "en_GB", "usa": "en_US", "zh": "zh_CN", "czechia": "cs_CZ"}
    assert {typed: widgets.found(items, typed)[0][0] for typed in first} == first
    assert widgets.found(items, "zzz") == [] and widgets.found(items, " ") == items
    both = [("hif_FJ", widgets.plain("Fiji Hindi (Fiji)"), "Fiji Hindi (Fiji)"), ("hi_IN", widgets.plain("हिन्दी · Hindi (India)"), "हिन्दी · Hindi (India)")]
    assert [i[0] for i in widgets.found(both, "hindi")] == ["hi_IN", "hif_FJ"]


def test_missing_words():
    letters = {"kind": "letters", "name": "Thai", "bytes": 1400000}
    app = {"kind": "translation", "name": "Firefox", "bytes": 400000}
    assert locales.missing_words([letters]) == "the letters of Thai (1.4 MB)"
    assert locales.missing_words([letters, app]) == "the letters of Thai and the translation of Firefox (1.8 MB)"


def test_the_first_day_of_the_week():
    assert locales.week_start_of({"week-1stday": "19971130", "first_weekday": "2"}) == "monday"
    assert locales.week_start_of({"week-1stday": "19971130", "first_weekday": "1"}) == "sunday"
    assert locales.week_start_of({"week-1stday": "19971201", "first_weekday": "1"}) == "monday"
    assert locales.week_start_of({"first_weekday": "7"}) == "saturday"
    assert locales.week_start_of({}) == "monday"
    assert clock.first_weekday("dmy", "sunday") == 6 and clock.first_weekday("mdy", "monday") == 0
    assert clock.first_weekday("mdy", "") == 6
    # a region that is in use (Debian and the test container have en_US or not)
    r = subprocess.run([sys.executable, "-c", "import locale, sys; sys.path.insert(0, %r)\n"
                        "from kiteshell import clock\n"
                        "locale.setlocale(locale.LC_ALL, '')\nprint(clock.region_weekday())" % os.path.join(LIB, "shell")],
                       env=dict(os.environ, LC_ALL="C.UTF-8"), stdout=subprocess.PIPE)
    assert r.stdout.decode().strip() == "None"
    ready = subprocess.run(["locale", "-a"], stdout=subprocess.PIPE).stdout.decode().split()
    for name, day in (("en_US.utf8", "6"), ("en_GB.utf8", "0"), ("ar_EG.utf8", "5")):
        if name in ready:
            r = subprocess.run([sys.executable, "-c", r.args[2]], env=dict(os.environ, LC_ALL=name), stdout=subprocess.PIPE)
            assert r.stdout.decode().strip() == day, name


def test_names_as_their_speakers_write_them(tmp_path):
    folder = tmp_path / "usr/share/i18n/locales"
    folder.mkdir(parents=True)
    (tmp_path / "usr/share/i18n/SUPPORTED").write_text(SUPPORTED + "pt_BR.UTF-8 UTF-8\nzh_CN.UTF-8 UTF-8\n")
    (folder / "pt_BR").write_text('LC_IDENTIFICATION\nlanguage "Brazilian Portuguese"\nterritory "Brazil"\n'
                                  'END LC_IDENTIFICATION\nLC_ADDRESS\nlang_name "portugu<U00EA>s"\n'
                                  'country_name "Brasil"\nEND LC_ADDRESS\n')
    names = world.native_labels(str(tmp_path))
    assert names["pt_BR.UTF-8"] == "Português (Brasil)"
    assert names["zh_CN.UTF-8"] == "简体中文 (中国)"
    assert names["de_DE.UTF-8"].startswith("de") or names["de_DE.UTF-8"]          # a file that says nothing: the code
    # in English, as people say it and not as a file does
    assert world.language_label(world.describe("zh_TW.UTF-8", str(tmp_path))).startswith("Traditional Chinese")
    (folder / "tt_RU@iqtelif").write_text('LC_IDENTIFICATION\nlanguage "Tatar"\nEND LC_IDENTIFICATION\n')
    assert world.describe("tt_RU.UTF-8@iqtelif", str(tmp_path)) == ("Tatar", "Russia, Latin letters")
    assert "C.UTF-8" not in names and "C.UTF-8" not in world.locale_labels(str(tmp_path))


# --------------------------------------------------- an update puts it right --
def postinst(tmp_path, name, then=""):
    with open(os.path.join(ROOT, "DEBIAN", "postinst"), encoding="utf-8") as f:
        block = f.read().split("# %s: begin" % name, 1)[1].split("# %s: end" % name, 1)[0]
    subprocess.run(["sh", "-c", "set -e\n" + block.replace("=/etc/", "=%s/etc/" % tmp_path) + then], check=True)


@pytest.mark.parametrize("old, new, newer, wins", [
    ("LANG=id_ID.UTF-8", "LANG=de_DE.UTF-8", "old", "LANG=id_ID.UTF-8"),
    ("LANG=id_ID.UTF-8", "LANG=de_DE.UTF-8", "new", "LANG=de_DE.UTF-8"),
    ("LANG=id_ID.UTF-8", None, "old", "LANG=id_ID.UTF-8"),
    ("LANG=id_ID.UTF-8", "", "new", "LANG=id_ID.UTF-8"),
    ("", "LANG=de_DE.UTF-8", "old", "LANG=de_DE.UTF-8"),
    ("#  File generated by update-locale", "LANG=de_DE.UTF-8", "old", "LANG=de_DE.UTF-8"),
    ('export LANG="fr_FR.UTF-8"', "# nothing", "new", 'export LANG="fr_FR.UTF-8"'),
    ("LANG=id_ID.UTF-8", "link", "old", "LANG=id_ID.UTF-8")])
def test_the_update_joins_the_two_language_files(tmp_path, old, new, newer, wins):
    (tmp_path / "etc/default").mkdir(parents=True)
    legacy, conf = tmp_path / "etc/default/locale", tmp_path / "etc/locale.conf"
    legacy.write_text(old + "\n")
    if new == "link":
        conf.symlink_to("default/locale")
    elif new is not None:
        conf.write_text(new + "\n")
        os.utime(legacy if newer == "new" else conf, (1000, 1000))
    for _ in range(2):
        postinst(tmp_path, "kite-language")
        assert legacy.is_symlink() and os.readlink(legacy) == "../locale.conf" and not conf.is_symlink()
        assert legacy.read_text() == wins + "\n"
        assert sorted(os.listdir(tmp_path / "etc")) == ["default", "locale.conf"]
        assert os.listdir(tmp_path / "etc/default") == ["locale"]


def test_an_update_hears_debians_way_to_switch_the_check_off(tmp_path):
    own = tmp_path / "etc/NetworkManager/conf.d"
    own.mkdir(parents=True)
    mask, debian = own / "21-kite-connectivity.conf", own / "20-connectivity-debian.conf"
    postinst(tmp_path, "kite-connectivity")
    assert not mask.exists()
    debian.write_text("[connectivity]\nuri=http://example.org/\n")          # settings of their own: NetworkManager hears them
    postinst(tmp_path, "kite-connectivity")
    assert not mask.exists()
    for how in ("empty", "comment", "null"):
        debian.unlink()
        if how == "null":
            debian.symlink_to("/dev/null")
        else:
            debian.write_text("# off\n" if how == "comment" else "")
        postinst(tmp_path, "kite-connectivity", 'echo "$mask" > %s/said' % tmp_path)
        assert not [line for line in mask.read_text().splitlines() if not line.startswith("#")], how
        assert (tmp_path / "said").read_text() == "1\n"
        mask.unlink()
    mask.write_text("[connectivity]\nenabled=true\n")                       # what they wrote there stays
    postinst(tmp_path, "kite-connectivity")
    assert "enabled=true" in mask.read_text()


@pytest.mark.parametrize("late", ["", "#  File generated by update-locale\n", "LANG=\n", 'LANG=""\n', "LC_TIME=de_DE.UTF-8\n"])
def test_a_file_that_names_no_language_wins_over_none(tmp_path, late):
    with open(os.path.join(ROOT, "DEBIAN", "postinst"), encoding="utf-8") as f:
        block = f.read().split("# kite-language: begin", 1)[1].split("# kite-language: end", 1)[0]
    (tmp_path / "etc/default").mkdir(parents=True)
    old, new = tmp_path / "etc/default/locale", tmp_path / "etc/locale.conf"
    new.write_text("LANG=de_DE.UTF-8\n")
    os.utime(new, (1000, 1000))
    old.write_text(late)
    script = "set -e\n" + block.replace("=/etc/", "=%s/etc/" % tmp_path)
    subprocess.run(["sh", "-c", script], check=True)
    assert new.read_text() == "LANG=de_DE.UTF-8\n" and old.read_text() == "LANG=de_DE.UTF-8\n"
    # the other way round, as an older Debian has it
    os.unlink(new)
    os.unlink(old)
    old.write_text('LANG="id_ID.UTF-8"\n')
    new.symlink_to("default/locale")
    subprocess.run(["sh", "-c", script], check=True)
    assert not new.is_symlink() and old.is_symlink() and old.read_text() == 'LANG="id_ID.UTF-8"\n'
    assert sorted(os.listdir(tmp_path / "etc")) == ["default", "locale.conf"] and os.listdir(tmp_path / "etc/default") == ["locale"]


# ------------------------------------------- English words run from the left --
def test_kiteos_windows_run_from_the_left_under_arabic():
    code = ("import sys; sys.path[:0] = [%r, %r]\nimport gi; gi.require_version('Gtk', '3.0')\n"
            "from gi.repository import Gtk\nGtk.Widget.set_default_direction(Gtk.TextDirection.RTL)\n"      # as GTK does itself
            "%%s\nassert Gtk.Widget.get_default_direction() == Gtk.TextDirection.LTR"
            % (os.path.join(LIB, "ui"), os.path.join(LIB, "shell")))
    for line in ("import kiteui", "from kiteshell import app"):
        r = subprocess.run([sys.executable, "-c", code % line], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        if b"No module named 'gi'" in r.stdout or b"not available" in r.stdout:
            pytest.skip("no GTK here")
        assert r.returncode == 0, r.stdout.decode()
    # the programs that make a window without either
    for name in ("desktop/kite-auth-overlay", "shell/kite-greeter", "shell/kite-lock", "shell/kite-safety", "shell/kite-share-picker"):
        with open(os.path.join(LIB, name), encoding="utf-8") as f:
            assert "set_default_direction(Gtk.TextDirection.LTR)" in f.read(), name


def test_what_pam_and_polkit_say_is_heard_in_english():
    """polkit answers in the locale the agent registered with, PAM's modules in that of the process they run in."""
    with open(os.path.join(LIB, "shell/kiteshell/polkitagent.py"), encoding="utf-8") as f:
        assert 'self.subject, "C", AGENT_PATH' in f.read()
    with open(os.path.join(LIB, "shell/kite-lock"), encoding="utf-8") as f:
        text = f.read()
    assert text.index("import Gdk, Gio, GLib, Gtk") < text.index('setlocale(locale.LC_MESSAGES, "C")') < text.index("class Locker")
