"""Start's file search (kiteshell/filesearch.py, owner 2026-12-20: "full
indexing like Windows"): the questions to the indexer and how the person's
text gets into them, ranking, the wait while typing and dropping old
answers. No screen, no indexer: the backend is a stand-in."""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import filesearch as fs  # noqa: E402

NOW = 1_800_000_000.0
DAY = 86400.0


# ------------------------------------------------------------- the words --
def test_fts_expression_keeps_only_letters_and_digits():
    assert fs.fts_expression("Budget  2024") == "budget 2024"
    assert fs.fts_expression('"pel') == "pel"
    assert fs.fts_expression("a OR b") == "a or b"            # operators lose their power in lower case
    assert fs.fts_expression("NEAR(x y)") == "near x y"
    assert fs.fts_expression("x* -y ^z") == "x y z"
    assert fs.fts_expression("Résumé") == "resume"
    assert fs.fts_expression('\\"); DROP') == "drop"
    assert fs.fts_expression("*") == "" and fs.fts_expression("  ") == ""


def test_fts_expression_and_name_words_take_at_most_six_words():
    many = "a b c d e f g h"
    assert fs.fts_expression(many) == "a b c d e f"
    assert fs.name_words(many) == ["a", "b", "c", "d", "e", "f"]


def test_name_words_split_on_spaces_only():
    assert fs.name_words("Q3-Budget  notes") == ["q3-budget", "notes"]
    assert fs.name_words("   ") == []


# ------------------------------------------------------------ questions --
NASTY = ['"); DELETE { ?s ?p ?o } WHERE { ?s ?p ?o } #', "\\", "'", '"', "}", "\\u0022", "~fts", "\n"]


def test_the_persons_text_never_enters_the_sparql():
    """The SPARQL depends only on how many words there are: whatever the
    words are (quotes, backslashes, braces, a whole SPARQL update), it is
    the same text, and the words travel only as bound values."""
    for text in NASTY:
        text = "x" + text
        words = len(fs.name_words(text))
        plain = {k: q for k, q, _b in fs.build_queries(" ".join(["word"] * words))}
        for kind, sparql, bindings in fs.build_queries(text):
            assert sparql == plain[kind], (text, kind)
            assert set(bindings) <= {"w%d" % i for i in range(words)} | {"fts"}
    long = fs.build_queries('report "q3" \\ } {')
    assert long[0][1] == fs.build_queries("a b c d e")[0][1]
    assert long[0][2] == {"w0": "report", "w1": '"q3"', "w2": "\\", "w3": "}", "w4": "{"}


def test_queries_use_parameters():
    queries = dict((k, (q, b)) for k, q, b in fs.build_queries("Kite budget"))
    names, nb = queries["names"]
    assert nb == {"w0": "kite", "w1": "budget"}
    assert "~w0" in names and "~w1" in names and "CONTAINS(LCASE(?name), ~w0)" in names
    contents, cb = queries["contents"]
    assert cb == {"fts": "kite budget"} and "fts:match ~fts" in contents
    assert "LIMIT %d" % fs.NAME_LIMIT in names and "LIMIT %d" % fs.CONTENT_LIMIT in contents


def test_no_word_no_question():
    assert fs.build_queries("   ") == []
    # only punctuation: a name may still hold it, the full-text index cannot
    assert [k for k, _q, _b in fs.build_queries("#")] == ["names"]


# -------------------------------------------------------------- ranking --
def r(path, name=None, age_days=100.0, type_="text/plain"):
    return {"url": "file://" + path.replace(" ", "%20"), "name": name or os.path.basename(path),
            "mtime": NOW - age_days * DAY, "type": type_}


def test_names_rank_start_then_word_then_anywhere():
    names = [r("/h/Documents/my report.txt"), r("/h/Documents/xreportx.txt"), r("/h/report.txt")]
    got = [x["name"] for x in fs.merge(names, [], "report", NOW)]
    assert got == ["report.txt", "my report.txt", "xreportx.txt"]


def test_several_words_rank_by_word_starts():
    names = [r("/h/xbudgetx notes.txt", age_days=1), r("/h/notes on the budget.txt", age_days=300),
             r("/h/budget notes.txt", age_days=300)]
    got = [x["name"] for x in fs.merge(names, [], "budget  notes", NOW)]
    assert got == ["budget notes.txt", "notes on the budget.txt", "xbudgetx notes.txt"]


def test_recent_files_come_first_within_a_tier():
    names = [r("/h/a/report-old.txt", age_days=400), r("/h/a/report-week.txt", age_days=2),
             r("/h/a/report-month.txt", age_days=20)]
    got = [x["name"] for x in fs.merge(names, [], "report", NOW)]
    assert got == ["report-week.txt", "report-month.txt", "report-old.txt"]


def test_content_matches_after_name_matches_and_never_twice():
    names = [r("/h/notes.txt")]
    contents = [r("/h/b.txt", age_days=1), r("/h/notes.txt"), r("/h/a.txt", age_days=300)]
    got = fs.merge(names, contents, "notes", NOW)
    assert [(x["name"], x["why"]) for x in got] == [("notes.txt", "name"), ("b.txt", "contents"),
                                                   ("a.txt", "contents")]


def test_content_order_is_the_index_order_with_recent_first():
    contents = [r("/h/best-old.txt", age_days=300), r("/h/second-new.txt", age_days=1)]
    assert [x["name"] for x in fs.merge([], contents, "q", NOW)] == ["second-new.txt", "best-old.txt"]


def test_merge_keeps_six_local_files_with_their_folder():
    names = [r("/h/Documents/file%d.txt" % i) for i in range(10)]
    names.insert(0, {"url": "https://example.com/file.txt", "name": "file.txt", "mtime": NOW, "type": ""})
    got = fs.merge(names, [], "file", NOW)
    assert len(got) == fs.MAX_SHOWN == 6
    assert all(x["path"].startswith("/h/Documents/") for x in got)
    assert got[0]["folder"] == "/h/Documents"
    spaced = fs.merge([r("/h/My Files/a b.txt")], [], "a", NOW)
    assert spaced[0]["path"] == "/h/My Files/a b.txt"


def test_parse_time_and_row():
    assert fs.parse_time("2026-12-20T11:42:31Z") == 1797766951.0
    assert fs.parse_time("2026-12-20T11:42:31") == 1797766951.0
    assert fs.parse_time("") is None and fs.parse_time("yesterday") is None
    assert fs.row("file:///x", "x", "2026-12-20T11:42:31Z", None) == {
        "url": "file:///x", "name": "x", "mtime": 1797766951.0, "type": ""}


def test_path_of():
    assert fs.path_of("file:///home/k/a%20b.txt") == "/home/k/a b.txt"
    assert fs.path_of("file://localhost/x") == "/x"
    assert fs.path_of("file://otherhost/x") is None
    assert fs.path_of("trash:///x") is None and fs.path_of(None) is None


def test_folder_label():
    assert fs.folder_label("/home/k", "/home/k") == "Home"
    assert fs.folder_label("/home/k/Documents/Projects", "/home/k") == "Documents \u203a Projects"
    assert fs.folder_label("/home/kate/x", "/home/k") == "/home/kate/x"
    assert fs.folder_label("/media/usb", "/home/k") == "/media/usb"


def test_web_search_url_is_brave_with_the_text_encoded():
    assert fs.web_search_url(" kite os ") == "https://search.brave.com/search?q=kite%20os"
    assert fs.web_search_url("a&b=c#d/é") == "https://search.brave.com/search?q=a%26b%3Dc%23d%2F%C3%A9"


# ----------------------------------------------- waiting and old answers --
class Loop:
    """Hand-run stand-ins for GLib's timeout, idle and a thread."""

    def __init__(self):
        self.timers, self.idles, self.threads, self.next_id = {}, [], [], 1

    def timeout_add(self, ms, fn, *args):
        self.next_id += 1
        self.timers[self.next_id] = (ms, fn, args)
        return self.next_id

    def source_remove(self, tid):
        del self.timers[tid]

    def idle_add(self, fn, *args):
        self.idles.append((fn, args))

    def start_thread(self, fn, *args):
        self.threads.append((fn, args))

    def fire_timers(self):
        timers, self.timers = self.timers, {}
        for _ms, fn, args in timers.values():
            fn(*args)

    def run_threads(self, order=None):
        threads, self.threads = self.threads, []
        for fn, args in (order(threads) if order else threads):
            fn(*args)

    def run_idles(self):
        idles, self.idles = self.idles, []
        for fn, args in idles:
            fn(*args)


def make(backend=None):
    loop, got, asked = Loop(), [], []

    def default(text, cancel):
        asked.append(text)
        return [{"name": text}]
    s = fs.Searcher(backend or default, lambda text, res: got.append((text, res)), delay=150,
                    timeout_add=loop.timeout_add, source_remove=loop.source_remove,
                    idle_add=loop.idle_add, start_thread=loop.start_thread)
    return s, loop, got, asked


def test_typing_waits_150_ms_and_asks_once_for_the_last_text():
    s, loop, got, asked = make()
    for text in ("r", "re", "rep"):
        s.request(text)
    assert len(loop.timers) == 1 and list(loop.timers.values())[0][0] == 150
    assert asked == [] and got == []
    loop.fire_timers()
    loop.run_threads()
    loop.run_idles()
    assert asked == ["rep"] and got == [("rep", [{"name": "rep"}])]


def test_an_answer_to_older_text_is_dropped():
    s, loop, got, asked = make()
    s.request("old")
    loop.fire_timers()                   # the question for "old" is on its way
    s.request("new")
    loop.fire_timers()
    loop.run_threads(order=lambda t: list(reversed(t)))   # "new" answers first, "old" late
    loop.run_idles()
    assert asked == ["new", "old"]
    assert got == [("new", [{"name": "new"}])]


def test_a_cancelled_question_hands_nothing_back():
    seen = {}

    def slow(text, cancel):
        seen["cancel"] = cancel
        return [text]
    s, loop, got, _asked = make(slow)
    s.request("x")
    loop.fire_timers()
    s.stop()                              # Start closed while the question ran
    loop.run_threads()
    loop.run_idles()
    assert seen["cancel"].is_set() and got == []


def test_empty_text_clears_at_once_and_a_failing_backend_means_no_files():
    s, loop, got, _asked = make()
    s.request("  ")
    assert got == [("  ", None)] and not loop.timers

    def broken(_text, _cancel):
        raise RuntimeError("indexer gone")
    s, loop, got, _asked = make(broken)
    s.request("x")
    loop.fire_timers()
    loop.run_threads()
    loop.run_idles()
    assert got == [("x", None)]


def test_real_glib_timer_and_thread():
    """The real thing once: GLib's timeout, a thread, the idle callback."""
    from gi.repository import GLib
    ctx = GLib.MainContext.default()
    got = []
    s = fs.Searcher(lambda text, cancel: [text.upper()], lambda text, res: got.append((text, res)))
    s.request("a")
    s.request("ab")
    end = time.monotonic() + 3
    while not got and time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.005)
    assert got == [("ab", ["AB"])]


def test_backend_without_indexer_answers_none(monkeypatch):
    backend = fs.TrackerBackend()
    monkeypatch.setattr(backend, "running", lambda: False)
    assert backend("report") is None and backend.count() is None


def test_backend_merges_what_the_index_answers(monkeypatch):
    backend = fs.TrackerBackend()
    monkeypatch.setattr(backend, "running", lambda: True)
    answers = {
        "names": [["file:///h/report.txt", "report.txt", "2026-12-20T11:42:31Z", "text/plain"]],
        "contents": [["file:///h/minutes.md", "minutes.md", None, None, "3.2"],
                     ["file:///h/report.txt", "report.txt", "2026-12-20T11:42:31Z", "text/plain", "1.0"]],
    }
    asked = []

    def ask(sparql, bindings, cancel):
        asked.append(bindings)
        return answers["contents" if "fts" in bindings else "names"]
    monkeypatch.setattr(backend, "ask", ask)
    got = backend("report")
    assert asked == [{"w0": "report"}, {"fts": "report"}]
    assert [(x["name"], x["why"]) for x in got] == [("report.txt", "name"), ("minutes.md", "contents")]


# ------------------------------------------- "Show more in Files" (Files) --
def test_files_takes_a_search_from_the_command_line(monkeypatch, tmp_path):
    """kite-files --search TEXT [FOLDER] (Start's "Show more in Files"):
    the app host's command line reaches FilesApp.search; no TEXT is an
    error. No window is opened here."""
    lib = os.path.join(SHELL, "..")
    for part in ("ui", "apps"):
        sys.path.insert(0, os.path.abspath(os.path.join(lib, part)))
    import gi
    gi.require_version("Gtk", "3.0")
    from kitefiles import app as files
    got = []
    monkeypatch.setattr(files.FilesApp, "search", lambda self, text, folder=None: got.append((text, folder)))
    a = files.FilesApp()
    assert a.host_command(["kite-files", "--search"], "/")[0] == 2
    assert a.host_command(["kite-files", "--search", "  "], "/")[0] == 2
    assert a.host_command(["kite-files", "--search", " budget "], str(tmp_path)) == (0, "")
    assert a.host_command(["kite-files", "--search", "q3", "Documents"], str(tmp_path)) == (0, "")
    assert got == [("budget", None), ("q3", str(tmp_path / "Documents"))]
    assert "--search TEXT" in files.USAGE


# ------------------------------------------ files of an older search --
def test_files_found_for_older_text_are_shown_but_never_opened_by_enter():
    """Review 2026-12-20: type "budget", wait, select all, type "tax", Enter
    within 150 ms: a budget file opened. The files on show belong to
    "budget" until the answer for "tax" comes: they stay (no flicker) but
    greyed, and Enter goes past them (to the web row)."""
    files = [{"path": "/h/budget.ods"}]
    assert fs.files_state(files, "budget", "budget") == "fresh"
    assert fs.files_state(files, "budget", "tax") == "stale"
    assert fs.files_state(files, "budget", " tax ") == "stale"
    assert fs.files_state([], "tax", "tax") == "fresh"
    assert fs.files_state(None, "tax", "tax") == "none"         # no indexer
    assert fs.files_state(files, "budget", "budget ") == "fresh"   # spaces round it do not count


def test_start_skips_stale_files_for_enter_and_arrows():
    """Start's own code asks files_state before marking or opening a file
    (no screen here: read the source)."""
    src = open(os.path.join(SHELL, "kiteshell", "start.py"), encoding="utf-8").read()
    body = src.split("def fill_files(self):", 1)[1].split("\n        def ", 1)[0]
    assert "filesearch.files_state(" in body and "set_sensitive(False)" in body
    for name in ("def mark_first(self):", "def open_first(self, *_):", "def sections(self):"):
        part = src.split(name, 1)[1].split("\n        def ", 1)[0]
        assert "get_sensitive()" in part, name
    # Enter before GTK's 150 ms "search-changed": the lists are drawn for the text first
    first = src.split("def open_first(self, *_):", 1)[1].split("\n        def ", 1)[0]
    assert "self.shown_text != self.entry.get_text()" in first.replace('getattr(self, "shown_text", None)',
                                                                      "self.shown_text")
    assert "self.refresh()" in first


# --------------------------------------- "Search inside files" switched off --
def test_no_contents_question_when_search_inside_files_is_off(monkeypatch):
    """Review 2026-12-20: with Search inside files off (max-bytes 0) old
    text read before still found files. The contents question is not asked."""
    assert [k for k, _q, _b in fs.build_queries("budget", contents=False)] == ["names"]
    backend = fs.TrackerBackend(follow_settings=False)
    backend.contents = False
    monkeypatch.setattr(backend, "running", lambda: True)
    asked = []
    monkeypatch.setattr(backend, "ask", lambda sparql, bindings, cancel: asked.append(bindings) or [])
    backend("budget")
    assert asked == [{"w0": "budget"}]


def test_files_search_text_is_never_taken_for_an_option(monkeypatch, capsys):
    """Review 2026-12-20: `kite-files --search -h` printed the help. What
    follows --search is the text (and the folder), whatever it looks like."""
    lib = os.path.join(SHELL, "..")
    for part in ("ui", "apps"):
        sys.path.insert(0, os.path.abspath(os.path.join(lib, part)))
    import gi
    gi.require_version("Gtk", "3.0")
    from kitefiles import app as files
    seen = []
    monkeypatch.setattr(files, "search_main", lambda args: seen.append(args) or 0)
    assert files.main(["kite-files", "--search", "-h"]) == 0
    assert files.main(["kite-files", "--search", "--new-window", "x"]) == 0
    assert seen == [["-h"], ["--new-window", "x"]] and "Usage" not in capsys.readouterr().out
    got = []
    monkeypatch.setattr(files.FilesApp, "search", lambda self, text, folder=None: got.append((text, folder)))
    a = files.FilesApp()
    assert a.host_command(["kite-files", "--search", "--new-window"], "/") == (0, "")
    assert a.host_command(["kite-files", "--search", "--help"], "/") == (0, "")
    assert got == [("--new-window", None), ("--help", None)]


def test_figures_that_are_no_numbers_do_not_stop_the_sorting():
    assert sorted(["b", "m²", "²", "a10", "a9"], key=fs._natural)[-1] and \
        sorted(["a10", "a9"], key=fs._natural) == ["a9", "a10"]
