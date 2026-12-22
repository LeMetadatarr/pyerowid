"""JSONL dataset builders: rows and resumability (no network)."""
import json
import os

import pytest

from pyerowid import dataset, reports
from pyerowid.parse import parse_experience, parse_page

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
URL = "https://erowid.org/pharms/acetaminophen/acetaminophen.shtml"


def _read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


def _rows(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


@pytest.fixture
def experiences(monkeypatch):
    """Ids 1..3 exist on the fake site except 2; returns the ids fetched."""
    fetched = []

    def fake_get(exp_id, transport=None):
        fetched.append(exp_id)
        if exp_id == 2:
            return None
        return parse_experience(_read("experience.html"), exp_id)

    monkeypatch.setattr(dataset, "MAX_EXPERIENCE_ID", 3)
    monkeypatch.setattr(dataset, "get_experience", fake_get)
    return fetched


def _substances(monkeypatch, listed_name):
    """One substance, listed as `listed_name` in one category; returns the pages fetched."""
    info = parse_page(_read("substance.html"), URL)
    fetched = []

    def fake_parse(url, transport=None):
        fetched.append(url)
        return info

    def fake_list(category, transport=None):
        return [dataset.SubstanceListing(name=listed_name, url=URL)] if category == "pharms" else []

    monkeypatch.setattr(dataset, "parse_substance_page", fake_parse)
    monkeypatch.setattr(reports, "_extract_list", fake_list)
    return fetched


def test_experience_row(experiences, tmp_path):
    out = str(tmp_path / "e.jsonl")
    assert dataset.export_jsonl("experiences", out, delay=0, limit=1, verbose=False) == 1
    row = _rows(out)[0]
    assert (row["exp_id"], row["name"], row["substance"], row["author"]) == (1, "An Unforgettable Ride!", "ecstasy", "by Johnny Blaze")
    assert (row["year"], row["date"], row["url"]) == ("2000", "may 30, 2000", "https://erowid.org/experiences/exp.php?ID=1")
    assert row["dosage"][0] == {"time": "t+ 0:00", "amount": "0.5 tablets", "method": "oral", "substance": "mdma", "form": "(pill / tablet)"}
    assert len(row["dosage"]) == 2
    assert row["text"].startswith("Finally friday arrives")


def test_substance_row(monkeypatch, tmp_path):
    _substances(monkeypatch, "acetaminophen (paracetamol)")
    out = str(tmp_path / "s.jsonl")
    assert dataset.export_jsonl("substances", out, delay=0, verbose=False) == 1
    row = _rows(out)[0]
    assert (row["name"], row["url"]) == ("acetaminophen (paracetamol)", "https://erowid.org/pharms/acetaminophen/")
    assert row["listing_url"] == URL
    assert row["chem_name"] == "N-(4-hydroxyphenyl)acetamide"
    assert row["other_names"][:3] == ["tylenol", "paracetamol", "apap"]
    assert row["description"].startswith("Acetaminophen is a non-salicylate analgesic")


def test_a_row_is_one_line_and_keeps_its_characters(monkeypatch, tmp_path):
    info = parse_page(_read("substance.html"), URL)
    info.description = 'a: "quoted"\nsecond line, ção'
    _substances(monkeypatch, info.name)
    monkeypatch.setattr(dataset, "parse_substance_page", lambda url, transport=None: info)
    out = str(tmp_path / "s.jsonl")
    dataset.export_jsonl("substances", out, delay=0, verbose=False)
    with open(out, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    assert len(lines) == 2 and lines[1] == ""
    assert "ção" in lines[0]
    assert json.loads(lines[0])["description"] == info.description


def test_experiences_resume(experiences, tmp_path):
    out = str(tmp_path / "e.jsonl")
    assert dataset.export_jsonl("experiences", out, delay=0, limit=1, verbose=False) == 1
    experiences.clear()
    assert dataset.export_jsonl("experiences", out, delay=0, verbose=False) == 1
    assert experiences == [2, 3]
    assert [r["exp_id"] for r in _rows(out)] == [1, 3]


def test_substances_resume(monkeypatch, tmp_path):
    fetched = _substances(monkeypatch, "acetaminophen (paracetamol)")
    out = str(tmp_path / "s.jsonl")
    assert dataset.export_jsonl("substances", out, delay=0, verbose=False) == 1
    assert dataset.export_jsonl("substances", out, delay=0, verbose=False) == 0
    assert len(fetched) == 1
    assert len(_rows(out)) == 1


def test_substances_resume_when_the_listing_names_it_differently(monkeypatch, tmp_path):
    fetched = _substances(monkeypatch, "Acetaminophen")
    out = str(tmp_path / "s.jsonl")
    dataset.export_jsonl("substances", out, delay=0, verbose=False)
    assert dataset.export_jsonl("substances", out, delay=0, verbose=False) == 0
    assert len(fetched) == 1


def test_substances_resume_on_a_file_without_listing_urls(monkeypatch, tmp_path):
    """Two listings share a directory; the old file has the row of one of them."""
    folder = "https://erowid.org/chemicals/meth/"
    pages = {folder + "meth.shtml": "methamphetamine", folder + "ice.shtml": "ice"}

    def fake_list(category, transport=None):
        if category != "chemicals":
            return []
        return [dataset.SubstanceListing(name="listed as " + n, url=u) for u, n in pages.items()]

    monkeypatch.setattr(reports, "_extract_list", fake_list)
    monkeypatch.setattr(dataset, "parse_substance_page",
                        lambda url, transport=None: dataset.SubstanceInfo(name=pages[url], url=folder))
    out = tmp_path / "s.jsonl"
    out.write_text(json.dumps({"name": "methamphetamine", "url": folder}) + "\n", encoding="utf-8")
    assert dataset.export_jsonl("substances", str(out), delay=0, verbose=False) == 1
    assert dataset.export_jsonl("substances", str(out), delay=0, verbose=False) == 0
    assert [r["name"] for r in _rows(out)] == ["methamphetamine", "ice"]


@pytest.mark.parametrize("other", [
    URL.replace("https", "http"), URL.replace("//", "//www."), URL + "#dose", URL + "/",
    "https://web.archive.org/web/20241229090007/http://www.erowid.org:80/pharms/acetaminophen/acetaminophen.shtml"])
def test_one_page_with_two_addresses_is_one_row(monkeypatch, tmp_path, other):
    fetched = _substances(monkeypatch, "acetaminophen (paracetamol)")
    listed = [dataset.SubstanceListing(name="a", url=URL)]
    monkeypatch.setattr(reports, "_extract_list",
                        lambda category, transport=None: listed if category == "pharms" else [])
    out = str(tmp_path / "s.jsonl")
    assert dataset.export_jsonl("substances", out, delay=0, verbose=False) == 1
    listed[:] = [dataset.SubstanceListing(name="a", url=other)]
    assert dataset.export_jsonl("substances", out, delay=0, verbose=False) == 0
    assert len(fetched) == 1

    fresh = str(tmp_path / "fresh.jsonl")
    listed.append(dataset.SubstanceListing(name="a", url=URL))
    assert dataset.export_jsonl("substances", fresh, delay=0, verbose=False) == 1
    assert _rows(fresh)[0]["listing_url"] == other


def test_resume_after_a_stop_at_any_byte_of_the_last_row(monkeypatch, tmp_path):
    urls = [f"https://erowid.org/pharms/{n}/{n}.shtml" for n in "abc"]
    monkeypatch.setattr(reports, "_extract_list", lambda category, transport=None: [
        dataset.SubstanceListing(name=u, url=u) for u in urls] if category == "pharms" else [])
    monkeypatch.setattr(dataset, "parse_substance_page", lambda url, transport=None: dataset.SubstanceInfo(
        name=url, url=url, description="ação \n fim"))
    out = tmp_path / "s.jsonl"
    dataset.export_jsonl("substances", str(out), delay=0, verbose=False)
    whole = out.read_bytes()
    lines = whole.splitlines(keepends=True)
    first, second = len(lines[0]), len(lines[0] + lines[1])
    assert second - first > 100
    for cut in range(first, second + 1):
        out.write_bytes(whole[:cut])
        dataset.export_jsonl("substances", str(out), delay=0, verbose=False)
        assert out.read_bytes() == whole, cut


def test_export_all_writes_both_configs(experiences, monkeypatch, tmp_path):
    _substances(monkeypatch, "acetaminophen (paracetamol)")
    assert dataset.export_all(str(tmp_path), delay=0, verbose=False) == {"experiences": 2, "substances": 1}
    assert sorted(os.listdir(tmp_path)) == ["erowid-experiences.jsonl", "erowid-substances.jsonl"]


def test_unknown_config(tmp_path):
    with pytest.raises(ValueError):
        dataset.export_jsonl("plants", str(tmp_path / "x.jsonl"))
