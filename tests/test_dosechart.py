"""The dose chart is read row by row, so no amount moves to another substance."""
import pytest

from pyerowid import dataset, reports
from pyerowid.parse import parse_experience, parse_page, parse_search, parse_substance_list

KINDS = ("time", "amount", "method", "substance", "form")
ROWS = [
    ("t+ 0:00", "1 hit", "smoked", "cannabis", "(plant material)"),
    ("t+ 0:30", "100 mg", "oral", "mdma", "(crystals)"),
    ("t+ 1:00", "2 mg", "insufflated", "2c-b", "(powder)"),
]


def _cell(kind, text, extra=""):
    align = " align='right'" if kind == "time" else ""
    return f"<td class='dosechart-{kind}'{align}{extra}>{text}</td>"


def _row(values, skip=None, extra=None):
    return "<tr>" + "".join(_cell(k, v, (extra or {}).get(k, ""))
                            for k, v in zip(KINDS, values) if k != skip) + "</tr>"


def _page(rows):
    return f"<div class='title'>T</div><table class='dosechart'><tbody>{''.join(rows)}</tbody></table>"


def _read(rows):
    return [(d.time, d.amount, d.method, d.substance, d.form)
            for d in parse_experience(_page(rows), 1).dosage]


@pytest.mark.parametrize("at", [0, 1, 2], ids=["first", "middle", "last"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_missing_cell_leaves_the_other_cells_in_their_row(kind, at):
    rows = [_row(v, skip=kind if i == at else None) for i, v in enumerate(ROWS)]
    wanted = [tuple("" if (i == at and k == kind) else v for k, v in zip(KINDS, values))
              for i, values in enumerate(ROWS)]
    assert _read(rows) == wanted


def test_a_cell_without_its_class_is_not_the_amount_of_another_row():
    bare = "<tr><td align='right'>T+ 0:00</td><td>a bit</td><td class='dosechart-substance'>Cannabis</td></tr>"
    assert [(d[1], d[3]) for d in _read([bare, _row(ROWS[1])])] == [("", "cannabis"), ("100 mg", "mdma")]


def test_a_blank_row_is_no_dose():
    assert _read([_row(ROWS[0]), "<tr><td>&nbsp;</td></tr>", _row(ROWS[1])]) == [ROWS[0], ROWS[1]]


@pytest.mark.parametrize("at", [0, 1, 2], ids=["first", "middle", "last"])
@pytest.mark.parametrize("span", [" rowspan='2'", " colspan='2'", " rowspan='0'", " colspan='x'"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_spanned_cell_raises(kind, span, at):
    rows = [_row(v, extra={kind: span} if i == at else None) for i, v in enumerate(ROWS)]
    with pytest.raises(ValueError):
        _read(rows)


def test_a_span_of_one_is_read():
    assert _read([_row(ROWS[0], extra={"amount": " rowspan='1' colspan='1'"})]) == [ROWS[0]]


@pytest.mark.parametrize("rows", [
    [_row(ROWS[0])[:-5], _row(ROWS[1])],
    [_row(ROWS[0]).replace("</td><td", "<td", 1), _row(ROWS[1])],
    ["<tr>" + _row(ROWS[0])[4:-5] + _row(ROWS[1])[4:]],
    [_row(ROWS[0])[4:-5], _row(ROWS[1])],
    [_row(ROWS[0]), "<tr><td>100 mg</td></tr>"],
    [_row(ROWS[0]), "<td class='dosechart-amount'>9 mg</td>"],
], ids=["row not closed", "cell not closed", "two doses in a row", "cells outside a row",
        "text in a row without a class", "cell after a row"])
def test_a_chart_that_cannot_be_read_row_by_row_raises(rows):
    with pytest.raises(ValueError):
        _read(rows)


class _Site:
    def __init__(self, pages):
        self.pages = pages

    def get_html(self, path, ID=None, **params):
        return self.pages[ID]


def test_an_unreadable_chart_is_not_a_missing_report_and_does_not_stop_a_crawl(monkeypatch, capsys):
    site = _Site({1: _page([_row(ROWS[0], extra={"amount": " rowspan='2'"})]), 2: _page([_row(ROWS[1])])})
    with pytest.raises(ValueError):
        reports.get_experience(1, transport=site)
    monkeypatch.setattr(dataset, "MAX_EXPERIENCE_ID", 2)
    got = []
    with pytest.raises(dataset.CrawlError, match="1 items failed"):
        for row in dataset.iter_experiences(transport=site, delay=0):
            got.append(row["exp_id"])
    assert got == [2]
    assert "err 1:" in capsys.readouterr().out


@pytest.mark.parametrize("cell", ["1<br/>5 mg", "1<br>5 mg", "<div>1</div><div>5 mg</div>", "<p>1</p>5 mg"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_line_break_in_a_cell_joins_nothing(kind, cell):
    values = tuple(cell if k == kind else v for k, v in zip(KINDS, ROWS[0]))
    assert _read([_row(values)])[0][KINDS.index(kind)] == "1 5 mg"


def test_a_line_break_joins_nothing_in_the_header():
    page = ("<div class='title'>A<br/>trip</div><div class='author'>by<br/>ann</div>"
            "<div class='substance'>MDMA<br/>Cannabis</div>"
            "<table class='footdata'><tr><td>Exp Year: 2000</td><td>ExpID: 1</td></tr>"
            "<tr><td>Gender: Male</td></tr><tr><td>Age at time of experience: 20</td></tr>"
            "<tr><td>Published: May 30, 2000</td><td>Views: 7</td></tr></table>")
    exp = parse_experience(page, 1)
    assert (exp.name, exp.author, exp.substance) == ("A trip", "by ann", "mdma cannabis")
    assert (exp.year, exp.gender, exp.age, exp.date) == ("2000", "male", "20", "may 30, 2000")


def test_a_line_break_joins_nothing_in_lists_and_vault_pages():
    found = parse_search("<table class='exp-list-table'><tr><td><a href='exp.php?ID=1'>A<br/>trip</a></td>"
                         "<td><b>Ann</b> <i>B</i></td><td>MDMA<br/>LSD</td><td>Jan 1</td></tr></table>")[0]
    assert (found.name, found.author, found.substance) == ("A trip", "Ann B", "MDMA LSD")
    listed = parse_substance_list(
        "<table class='topic-chart-surround'><tr class='topic-surround'></tr><tr class='topic-surround'>"
        "<td class='topic-name'><a href='a.shtml'>A<br/>B</a></td><td class='topic-common'>c<br/>d</td>"
        "<td class='topic-desc'>e<br/>f</td></tr></table>", "https://erowid.org/pharms/")[0]
    assert (listed.name, listed.other_names, listed.effects) == ("a b", "c d", "e f")
    info = parse_page("<div class='title-section'>A<br/>B</div><div class='sum-common-name'>C<br/>D; E</div>"
                      "<div class='sum-description'>one<br/>two</div>", "https://erowid.org/pharms/a/a.shtml")
    assert (info.name, info.other_names, info.description) == ("a b", ["c d", "e"], "one\ntwo")
