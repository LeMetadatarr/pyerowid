"""A failed or unreadable page is an error, never an empty result. No network."""
import json

import pytest
import unblock_requests

from pyerowid import _transport as t
from pyerowid import dataset, reports

BLOCK = "<html><title>The Vaults of Erowid : 403 - Blocked</title></html>"
CARD = "<div class='title-section'>MDMA</div>"


class Cgi:
    """``exp.cgi`` with *total* reports, ``Max`` capped at *cap*."""

    def __init__(self, total, cap=1000, default=100, ignore_start=False, banner=True):
        self.total, self.cap, self.default = total, cap, default
        self.ignore_start, self.banner, self.calls = ignore_start, banner, 0

    def get_html(self, path, **params):
        self.calls += 1
        assert self.calls < 100
        size = min(params.get("Max", self.default), self.cap)
        start = 0 if self.ignore_start else params.get("Start", 0)
        rows = "".join(f"<tr><td><a href='exp.php?ID={i}'>n{i}</a></td><td>a</td><td>s</td><td>d</td></tr>"
                       for i in range(start, min(start + size, self.total)))
        head = f"<table class='results-table'><tr><td>Page 1 of 9 / {self.total} reports returned</td></tr></table>"
        return (head if self.banner else "") + f"<table class='exp-list-table'>{rows}</table>"


@pytest.mark.parametrize("size", [25, 100, 200])
def test_every_report_comes_once(size):
    got = reports.search_all_reports("x", page_size=size, transport=Cgi(250))
    assert [r.exp_id for r in got] == list(range(250))


def test_a_server_that_caps_the_page_size_loses_nothing():
    got = reports.search_all_reports("x", page_size=200, transport=Cgi(250, cap=100))
    assert [r.exp_id for r in got] == list(range(250))


def test_page_size_counts_on_the_first_page():
    assert len(reports.search_reports("x", page_size=10, transport=Cgi(250))) == 10


def test_without_a_total_all_full_pages_are_read():
    assert len(reports.search_all_reports("x", page_size=25, transport=Cgi(60, banner=False))) == 60


@pytest.mark.parametrize("site", [Cgi(250, ignore_start=True), Cgi(250, cap=0)],
                         ids=["same page again", "no rows"])
def test_a_search_that_cannot_finish_raises(site):
    with pytest.raises(RuntimeError):
        reports.search_all_reports("x", transport=site)


class Pages:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def get_html(self, path, ID=None, **params):
        self.asked.append(ID or path)
        answer = self.answer(ID or path)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_a_failed_request_is_not_a_missing_report():
    with pytest.raises(OSError):
        reports.get_experience(1, transport=Pages(lambda _: OSError("HTTP 500")))
    assert reports.get_experience(1, transport=Pages(lambda _: "<div class='title'> </div>")) is None


@pytest.mark.parametrize("page", ["<html><title>Error</title></html>", "<div class='title-section'> </div>"])
def test_a_page_without_a_summary_card_raises(page):
    with pytest.raises(ValueError):
        reports.parse_substance_page("https://erowid.org/pharms/a/a.shtml", transport=Pages(lambda _: page))


def _listed(monkeypatch, names):
    listings = [dataset.SubstanceListing(name=n, url=f"https://erowid.org/pharms/{n}/{n}.shtml")
                for n in names]
    monkeypatch.setattr(reports, "_extract_list",
                        lambda c, transport=None: listings if c == "pharms" else [])


def test_an_unreadable_substance_page_is_fetched_again(monkeypatch, tmp_path):
    _listed(monkeypatch, ["a"])
    out = str(tmp_path / "s.jsonl")
    bad = Pages(lambda _: "<html></html>")
    with pytest.raises(dataset.CrawlError):
        dataset.export_jsonl("substances", out, transport=bad, delay=0, verbose=False)
    good = Pages(lambda _: CARD)
    assert dataset.export_jsonl("substances", out, transport=good, delay=0, verbose=False) == 1


def test_an_empty_row_of_an_old_file_is_fetched_again(monkeypatch, tmp_path):
    _listed(monkeypatch, ["a"])
    out = tmp_path / "s.jsonl"
    out.write_text(json.dumps({"name": "", "url": "u", "listing_url": "https://erowid.org/pharms/a/a.shtml"}) + "\n")
    good = Pages(lambda _: CARD)
    assert dataset.export_jsonl("substances", str(out), transport=good, delay=0, verbose=False) == 1


@pytest.mark.parametrize("blocked", [False, True], ids=["down", "blocked"])
def test_a_crawl_of_a_dead_or_blocking_site_stops(monkeypatch, blocked):
    error, asked = (t.BlockedError("blocked"), 1) if blocked else (OSError("down"), 5)
    monkeypatch.setattr(dataset, "_MAX_FAILURES", 5)
    monkeypatch.setattr(dataset, "MAX_EXPERIENCE_ID", 50)
    site = Pages(lambda _: error)
    with pytest.raises(type(error)):
        list(dataset.iter_experiences(transport=site, delay=0, verbose=False))
    assert len(site.asked) == asked
    _listed(monkeypatch, [str(i) for i in range(20)])
    site = Pages(lambda _: error)
    with pytest.raises(type(error)):
        list(dataset.iter_substances(transport=site, delay=0, verbose=False))
    assert len(site.asked) == asked


class Session:
    """What ``CloudflareSession`` does: it raises for a block page."""

    def __init__(self, blocked, error=None):
        self.blocked, self.error, self.calls = blocked, error, 0

    def get(self, url, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        if self.calls <= self.blocked:
            raise RuntimeError("bot challenge served")
        return type("R", (), {"text": "<p>live</p>", "raise_for_status": lambda self: None})()


def _transport(monkeypatch, session, snapshot="<p>old</p>", **kw):
    monkeypatch.delenv("PYEROWID_WAYBACK_FALLBACK", raising=False)
    monkeypatch.delenv("PYEROWID_TRANSPORT", raising=False)
    monkeypatch.setattr(t.time, "sleep", lambda *_: None)

    class Reply:
        url = "http://web.archive.org/web/20240102030405id_/x"

    monkeypatch.setattr(t.requests, "get", lambda *a, **k: Reply())

    def wayback(url, get, **kwargs):
        if snapshot is not None:
            get(url)
        return snapshot

    monkeypatch.setattr(unblock_requests, "wayback_html", wayback)
    tr = t.Transport(mode="curl_cffi", delay=0.0, **kw)
    tr._session = session
    return tr


def test_the_session_of_the_transport_leaves_the_archive_to_it():
    assert t.Transport(wayback_fallback=True).session().wayback_fallback is False


def test_a_blocked_page_is_retried(monkeypatch):
    session = Session(blocked=2)
    assert _transport(monkeypatch, session).get_html("/a") == "<p>live</p>"
    assert session.calls == 3


def test_a_lasting_block_reads_the_archive_and_says_so(monkeypatch, caplog):
    page = _transport(monkeypatch, Session(blocked=99)).get_html("/a")
    assert page == "<p>old</p>" and page.archived_at == "2024-01-02T03:04:05Z"
    assert "Internet Archive" in caplog.text


@pytest.mark.parametrize("snapshot", [None, BLOCK])
def test_a_lasting_block_without_a_copy_raises(monkeypatch, snapshot):
    with pytest.raises(t.BlockedError):
        _transport(monkeypatch, Session(blocked=99), snapshot).get_html("/a")


def test_another_failure_uses_the_archive_only_when_asked(monkeypatch):
    down = Session(0, error=OSError("down"))
    with pytest.raises(OSError):
        _transport(monkeypatch, down).get_html("/a")
    assert _transport(monkeypatch, down, wayback_fallback=True).get_html("/a") == "<p>old</p>"
    with pytest.raises(OSError):
        _transport(monkeypatch, down, None, wayback_fallback=True).get_html("/a")


def test_archived_rows_carry_the_date(monkeypatch):
    page = t.ArchivedHTML(CARD, "u", "2024-01-02T03:04:05Z")
    info = reports.parse_substance_page("https://erowid.org/pharms/a/a.shtml", transport=Pages(lambda _: page))
    assert dataset._substance_row(info, "l")["archived_at"] == "2024-01-02T03:04:05Z"
    live = reports.parse_substance_page("https://erowid.org/pharms/a/a.shtml", transport=Pages(lambda _: CARD))
    assert "archived_at" not in dataset._substance_row(live, "l") and "archived_at" not in live.to_dict()
    exp = reports.get_experience(1, transport=Pages(lambda _: t.ArchivedHTML("<div class='title'>T</div>", "u", "d")))
    assert dataset._exp_row(exp)["archived_at"] == "d" and exp.to_dict()["archived_at"] == "d"


def _half_down(exp_id):
    return OSError("HTTP 500") if exp_id % 2 == 0 else "<div class='title'>T</div>"


@pytest.mark.parametrize("limit", [None, 4])
def test_failed_experiences_raise_after_the_others(monkeypatch, tmp_path, limit):
    monkeypatch.setattr(dataset, "MAX_EXPERIENCE_ID", 10)
    out = tmp_path / "e.jsonl"
    with pytest.raises(dataset.CrawlError) as error:
        dataset.export_jsonl("experiences", str(out), transport=Pages(_half_down),
                             delay=0, limit=limit, verbose=False)
    ids = [json.loads(line)["exp_id"] for line in out.read_text().splitlines()]
    assert ids == ([1, 3, 5, 7, 9] if limit is None else [1, 3, 5, 7])
    assert error.value.failed == ([2, 4, 6, 8, 10] if limit is None else [2, 4, 6])
    assert f"{len(error.value.failed)} items failed" in str(error.value) and "2, 4" in str(error.value)
    again = Pages(lambda _: "<div class='title'>T</div>")
    dataset.export_jsonl("experiences", str(out), transport=again, delay=0, verbose=False)
    assert again.asked == [i for i in range(1, 11) if i not in ids]


@pytest.mark.parametrize("answer", [OSError("HTTP 500"), "<html><title>Error</title></html>"],
                         ids=["500", "error page"])
def test_a_failed_index_is_never_a_finished_crawl(tmp_path, answer):
    with pytest.raises(dataset.CrawlError) as error:
        dataset.export_jsonl("substances", str(tmp_path / "s.jsonl"), transport=Pages(lambda _: answer),
                             delay=0, verbose=False)
    assert error.value.failed == [f"{c} index" for c in sorted(reports._CATEGORY_BASES)]


def test_export_all_crawls_every_config_before_it_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(dataset, "MAX_EXPERIENCE_ID", 2)
    with pytest.raises(dataset.CrawlError) as error:
        dataset.export_all(str(tmp_path), transport=Pages(lambda _: OSError("500")), delay=0, verbose=False)
    assert len(error.value.failed) == 2 + len(reports._CATEGORY_BASES)


@pytest.mark.parametrize("page", ["<html></html>", "<html><title>500 Server Error</title></html>"])
def test_a_search_that_gets_an_error_page_raises(page):
    class Site:
        def get_html(self, path, **params):
            return page

    with pytest.raises(RuntimeError):
        reports.search_all_reports("x", transport=Site())


ERROR_PAGE = "<html><title>500 Server Error</title></html>"


def test_an_error_page_is_no_missing_report(monkeypatch, tmp_path):
    for read in (lambda s: reports.get_experience(1, transport=s),
                 lambda s: reports.get_categories(transport=s),
                 lambda s: reports.search_reports("x", transport=s)):
        class Site:
            def get_html(self, path, **params):
                return ERROR_PAGE

        with pytest.raises((ValueError, RuntimeError)):
            read(Site())
    monkeypatch.setattr(dataset, "MAX_EXPERIENCE_ID", 3)
    with pytest.raises(dataset.CrawlError):
        dataset.export_jsonl("experiences", str(tmp_path / "e.jsonl"),
                             transport=Pages(lambda _: ERROR_PAGE), delay=0, verbose=False)
