"""A fraction in sup and sub tags is never read as another number."""
import pytest

from pyerowid.parse import parse_experience


def amount(cell):
    page = ("<div class='title'>T</div><table class='dosechart'><tr>"
            f"<td class='dosechart-amount'>{cell}</td></tr></table>")
    return parse_experience(page, 1).dosage[0].amount


@pytest.mark.parametrize("cell, text", [
    ("1<sup>1</sup>/<sub>2</sub> tab", "1 1/2 tab"),
    ("1<sup>1</sup>\u2044<sub>2</sub> tab", "1 1\u20442 tab"),
    ("<sup>1</sup>/<sub>4</sub> tab", "1/4 tab"),
    ("10<sup>6</sup> units", "10^6 units"),
    ("10<sup>-6</sup> g", "10^-6 g"),
    ("10<sup>\u22126</sup> g", "10^\u22126 g"),
    ("1<sup>1/2</sup> tab", "1 1/2 tab"),
    ("<sup>1/2</sup> tab", "1/2 tab"),
    ("<sup>1</sup><sub>2</sub> tab", "1/2 tab"),
    ("1<sup>1</sup><sub>2</sub> tab", "1 1/2 tab"),
    ("1<sup>1</sup> <sub>2</sub> tab", "1 1/2 tab"),
    ("1<!-- x --><sup>1</sup>/<sub>2</sub> tab", "1 1/2 tab"),
    ("1<sup>1</sup><!-- x -->/<sub>2</sub> tab", "1 1/2 tab"),
    ("1<sup>1/</sup><sub>2</sub> tab", "1 1/2 tab"),
    ("1<sub>1/2</sub> tab", "1 1/2 tab"),
    ("1<small>1/2</small> tab", "1 1/2 tab"),
    ("1<sup>1</sup><b>/</b><sub>2</sub> tab", "1 1/2 tab"),
    ("<small>1/2</small> tab", "1/2 tab"),
    ("H<sub>2</sub>O", "h2o"),
    ("1<sup>2</sup> 1/2 tab", "1^2 1/2 tab"),
    ("1<sup>1</sup><b>/2</b> tab", "1 1/2 tab"),
    ("1<small>0</small> mg", "10 mg"),
    ("the 1<sup>st</sup> dose", "the 1st dose"),
    ("1<hr>2 tab", "1 2 tab"),
    ("<center>1</center>2<h3>3</h3><dd>4</dd><blockquote>5</blockquote>", "1 2 3 4 5"),
])
def test_the_amount_of_a_dose(cell, text):
    assert amount(cell) == text
