"""The dose chart is read row by row, so no amount moves to another substance."""
import pytest

from pyerowid import dataset, reports
from pyerowid.parse import parse_experience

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
    assert [r["exp_id"] for r in dataset.iter_experiences(transport=site, delay=0)] == [2]
    assert "err 1:" in capsys.readouterr().out
