"""Each example runs to its end against saved pages, with no network."""
import json
import runpy
import time
from pathlib import Path

import pytest

from pyerowid import Transport, dataset

EXAMPLES = Path(__file__).parent.parent / "examples"
FIXTURES = Path(__file__).parent / "fixtures"

# What each example prints when it got the data it asks for. Each text needs the data.
EXPECTED = {
    "01_get_experience.py": ["An Unforgettable Ride! — ecstasy — 2000"],
    "02_search_reports.py": [" | "],
    "03_browse_vaults.py": ["'LSD'", "acetaminophen — paracetamol, tylenol"],
    "04_substance_page.py": ["N-(4-hydroxyphenyl)acetamide"],
    "05_random_experience.py": ["An Unforgettable Ride!"],
    "06_to_dict_json.py": ['"exp_id": 1'],
    "07_transport.py": ["transport: wayback"],
    "08_build_dataset.py": ["experiences: wrote 3 new rows", "substances: wrote 3 new rows"],
}


def _get_html(self, path, **params):
    if path.endswith("exp.php"):
        name = "experience.html"
    elif path.endswith("exp.cgi"):
        name = "search.html"
    elif path.endswith("exp_list.shtml"):
        return "<!-- Start LSD --><!-- End LSD -->"
    elif path.endswith(".shtml"):
        name = "substance.html"
    else:
        name = "pharms_list.html"
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(Transport, "get_html", _get_html)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_every_example_is_checked():
    assert sorted(p.name for p in EXAMPLES.glob("*.py")) == sorted(EXPECTED)


@pytest.mark.parametrize("name", EXPECTED)
def test_example_runs(offline, capsys, name):
    runpy.run_path(str(EXAMPLES / name), run_name="__main__")
    out = capsys.readouterr().out
    assert [text for text in EXPECTED[name] if text not in out] == []


@pytest.mark.parametrize("name", sorted(set(EXPECTED) - {"07_transport.py"}))  # 07 asks for no data
def test_the_check_of_each_example_notices_empty_data(offline, monkeypatch, capsys, name):
    monkeypatch.setattr(Transport, "get_html", lambda self, path, **params: "<html></html>")
    monkeypatch.setattr(dataset, "MAX_EXPERIENCE_ID", 10)
    raising = {"03_browse_vaults.py": ValueError, "04_substance_page.py": ValueError,
               "08_build_dataset.py": dataset.CrawlError}
    if name in raising:  # an unreadable page is an error, not an empty result
        with pytest.raises(raising[name]):
            runpy.run_path(str(EXAMPLES / name), run_name="__main__")
    else:
        runpy.run_path(str(EXAMPLES / name), run_name="__main__")
    out = capsys.readouterr().out
    assert [text for text in EXPECTED[name] if text in out] == []


def test_dataset_example_continues_on_a_second_run(offline):
    for run in (1, 2):
        runpy.run_path(str(EXAMPLES / "08_build_dataset.py"), run_name="__main__")
        rows = (offline / "erowid-experiences.jsonl").read_text(encoding="utf-8").splitlines()
        assert [json.loads(row)["exp_id"] for row in rows] == list(range(1, 3 * run + 1))
