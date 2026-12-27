"""A language being made ready, whatever becomes of Settings' window: Job in
Settings > Region and language."""
import os
import sys

import pytest

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path[:0] = [os.path.join(LIB, "shell"), os.path.join(LIB, "ui")]
gi = pytest.importorskip("gi")
region = pytest.importorskip("kitesettings.pages.region")


class App:
    def __init__(self):
        self.held, self.notes = 0, []

    def hold(self):
        self.held += 1

    def release(self):
        self.held -= 1

    def send_notification(self, _key, note):
        self.notes.append(note)


class Work:
    def __init__(self, result):
        self.result, self.stopped = result, False

    def run(self, _told):
        return self.result

    def stop(self):
        self.stopped = True


@pytest.fixture
def at_once(monkeypatch):
    """Threads' work done at once; what is written, noted down."""
    written = []

    def run_async(work, done=None, failed=None):
        try:
            result = work()
        except OSError as e:
            failed(e)
            return
        if done is not None:
            done(result)
    monkeypatch.setattr(region.kiteui, "run_async", run_async)
    monkeypatch.setattr(region, "take", lambda **choice: written.append(choice))
    monkeypatch.setattr(region, "tell_accounts", lambda _language: None)
    return written


def test_the_choice_is_written_and_told_without_a_page(at_once):
    app = App()
    region.Job(app, "Making", Work((True, "")), {"language": "hi_IN.UTF-8"}).start()
    assert at_once == [{"language": "hi_IN.UTF-8"}] and len(app.notes) == 1 and app.held == 0 and region.Job.running is None


def test_a_page_that_comes_back_sees_the_end(at_once):
    app, seen = App(), []
    job = region.Job(app, "Making", Work((True, "The letters could not be fetched")), {"language": "hi_IN.UTF-8"})
    job.watch = lambda: seen.append(job.outcome)
    job.start()
    assert "try again when the internet is there" in seen[-1][0] and seen[-1][1] == "warning" and not app.notes


def test_a_failure_writes_nothing_and_ends_its_sentence(at_once):
    job = region.Job(None, "Making", Work((False, "The disk is full")), {"language": "hi_IN.UTF-8"})
    job.start()
    assert job.outcome == ("Nothing was changed. The disk is full.", "error") and not at_once


def test_cancel(at_once):
    job = region.Job(App(), "Making", Work((False, "")), {"language": "hi_IN.UTF-8"})
    job.cancel()
    job.told("percent", "40")                   # one that was on its way says nothing any more
    assert job.work.stopped and job.stopping and job.words.startswith("Stopping")
    job.start()
    assert job.outcome == ("Nothing was changed.", None) and not at_once
