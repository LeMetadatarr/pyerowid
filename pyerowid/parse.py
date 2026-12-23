"""Pure HTML → model parsers for erowid.org.

These functions take raw HTML strings and return typed models, with no network
access — so they can be unit-tested against saved fixtures. The fetching layer
(:mod:`pyerowid.reports`) wires them to HTTP.

Verified against the live markup:

- **Experience** (``experiences/exp.php?ID=``): a ``div.title`` / ``div.author``
  / ``div.substance`` header, a ``table.footdata`` carrying year / gender / age /
  publication date, a ``table.dosechart`` of dose rows, and the report body
  between ``<!-- Start Body -->`` / ``<!-- End Body -->`` comments.
- **Category index** (``/pharms/`` etc.): a ``table.topic-chart-surround`` of
  ``tr.topic-surround`` rows — (name+link, common names, effects).
- **Search** (``experiences/exp.cgi``): a ``table.exp-list-table`` of
  ``tr.exp-list-row`` rows linking to ``exp.php?ID=``.
- **Substance vault** (``*.shtml`` topic card): ``div.title-section`` name plus
  ``div.sum-*`` summary blocks.
"""
from __future__ import annotations

import re
from itertools import islice
from typing import List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Comment

from pyerowid.types import (
    DosageEntry,
    Experience,
    Report,
    SubstanceInfo,
    SubstanceListing,
)

_EXP_BASE = "https://erowid.org/experiences/exp.php"
_ID_RE = re.compile(r"ID=(\d+)", re.I)
_FRACTION_RE = re.compile(r"\d+\s*[/\u2044]\s*\d+")
_POWER_RE = re.compile(r"[+\-\u2212]?\d+")
# An archived page prefixes its absolute links with the time of the snapshot.
_ARCHIVE_PREFIX_RE = re.compile(r"^(?:https?://web\.archive\.org)?/web/\d+[a-z_]*/")


def _soup(html: str) -> BeautifulSoup:
    """Parse *html* with a line break where a browser breaks the line, so that
    ``get_text`` never joins two words or two numbers. A fraction in small type
    keeps apart from the number before it, "1 1/2", and a raised number is a
    power, "10^6"."""
    soup = BeautifulSoup(html, "html.parser")
    for comment in soup(string=lambda node: isinstance(node, Comment)):
        comment.extract()
    soup.smooth()
    for tag in soup(["sup", "sub", "small"]):
        text = tag.get_text().strip()
        after = tag.next_sibling
        gap = after if isinstance(after, str) and not after.strip() else None
        low = gap.next_sibling if gap is not None else after
        # "<sup>1</sup><sub>2</sub>" is a half written without its slash
        if (tag.name == "sup" and text.isdigit() and getattr(low, "name", None) == "sub"
                and low.get_text().strip().isdigit()):
            if gap is not None:
                gap.extract()
            tag.insert_after("/")
            after = tag.next_sibling
        before = tag.find_previous(string=True)
        if not (before and before.rstrip()[-1:].isdigit()):
            continue
        slash = isinstance(after, str) and after.lstrip()[:1] in ("/", "\u2044")
        # the rest of the fraction can sit in other tags: "1/" "2", or "1" "/" "2"
        rest = (string.strip() for string in tag.find_all_next(string=True)
                if string.strip() and all(parent is not tag for parent in string.parents))
        rest = "".join(islice(rest, 2))
        split = ((text.endswith(("/", "\u2044")) or rest.startswith(("/", "\u2044")))
                 and _FRACTION_RE.match(text + rest))
        if _FRACTION_RE.fullmatch(text) or (slash and text.isdigit()) or split:
            tag.insert_before(" ")
        elif tag.name == "sup" and _POWER_RE.fullmatch(text):
            tag.insert_before("^")
    for tag in soup(["blockquote", "br", "center", "dd", "div", "dt", "h1", "h2", "h3",
                     "h4", "h5", "h6", "hr", "li", "p", "td", "tr"]):
        tag.insert_before("\n")
        if tag.name not in ("br", "hr"):
            tag.append("\n")
    return soup


def _line(element) -> str:
    """The text of *element* on one line."""
    return " ".join(element.get_text().split())


def extract_experience_text(html: str) -> str:
    """Return the report body between the ``Start Body`` / ``End Body`` comments."""
    begin_delimiter = "<!-- Start Body -->"
    try:
        begin = html.index(begin_delimiter) + len(begin_delimiter)
        end = html.index("<!-- End Body -->")
    except ValueError:
        return ""
    body = html[begin:end].strip()
    return (body.replace("<BR>", "\n").replace("<br>", "\n")
            .replace("<br/>", "\n").replace("\n\n", " ").strip())


def parse_experience(html: str, exp_id: int) -> Optional[Experience]:
    """Parse an ``exp.php?ID=`` page into an :class:`Experience`.

    Returns ``None`` when ``div.title`` is empty (deleted / out-of-range id).
    A page without ``div.title`` is no report page and raises
    :class:`ValueError`.
    """
    url = f"{_EXP_BASE}?ID={exp_id}"
    soup = _soup(html)
    title = soup.find("div", {"class": "title"})
    if not title:
        raise ValueError(f"not a report page: {url}")
    if not title.get_text().strip():
        return None

    exp = Experience(exp_id=int(exp_id), url=url)
    exp.name = _line(title)
    exp.text = extract_experience_text(html)

    author = soup.find("div", {"class": "author"})
    if author:
        exp.author = _line(author)
    substance = soup.find("div", {"class": "substance"})
    if substance:
        exp.substance = _line(substance).lower().replace("/", ", ")

    footdata = soup.find("table", {"class": "footdata"})
    if footdata:
        for cell in footdata.find_all("td"):
            text = _line(cell).lower()
            for field, label in _FOOTDATA.items():
                if text.startswith(label):
                    value = text[len(label):].split("expid:")[0].split("views:")[0]
                    setattr(exp, field, value.strip())

    dosage_table = soup.find("table", {"class": "dosechart"})
    if dosage_table:
        exp.dosage = _parse_dose_chart(dosage_table)
    return exp


_FOOTDATA = {"year": "exp year:", "gender": "gender:",
             "age": "age at time of experience:", "date": "published:"}

_DOSE_CELLS = ("time", "amount", "method", "substance", "form")


def _parse_dose_chart(table) -> List[DosageEntry]:
    """One entry per row, from the cells of that row only; a cell that the row
    lacks is empty. A chart whose rows cannot be told apart, or with a cell that
    covers more than one row or column, raises :class:`ValueError`: a dose must
    never move to another substance."""
    for cell in table.find_all("td"):
        if cell.parent.name != "tr":
            raise ValueError("dose chart: a cell is outside a row or inside another cell")
        if cell.get("rowspan", "1") != "1" or cell.get("colspan", "1") != "1":
            raise ValueError("dose chart: a cell spans several rows or columns")
    entries = []
    for row in table.find_all("tr"):
        if row.find("tr"):
            raise ValueError("dose chart: a row is inside another row")
        cells = {}
        for cell in row.find_all("td"):
            kinds = [k for k in _DOSE_CELLS if f"dosechart-{k}" in cell.get("class", [])]
            if not kinds and cell.get("align") == "right":
                kinds = ["time"]
            for kind in kinds:
                if kind in cells:
                    raise ValueError(f"dose chart: two {kind} cells in one row")
                cells[kind] = _line(cell).lower()
        if not cells:
            if row.get_text().strip():
                raise ValueError(f"dose chart: unknown row {_line(row)[:80]!r}")
            continue
        cells["time"] = cells.get("time", "").replace("dose:", "").strip()
        entries.append(DosageEntry(**{k: cells.get(k, "") for k in _DOSE_CELLS}))
    return entries


def parse_categories(html: str) -> List[str]:
    """Parse the experience category names from the ``exp_list`` page.

    Raises :class:`ValueError` for a page without them."""
    categories = []
    for sub in html.split("<!-- Start ")[1:]:
        categories.append(sub[:sub.find(" -->")])
    if not categories:
        raise ValueError("no categories in the page")
    return categories


def parse_substance_list(html: str, base_url: str) -> List[SubstanceListing]:
    """Parse a category index (``/pharms/`` etc.) into :class:`SubstanceListing`.

    Raises :class:`ValueError` for a page without the topic chart."""
    soup = _soup(html)
    table = soup.find("table", {"class": "topic-chart-surround"})
    if not table:
        raise ValueError(f"no topic chart at {base_url}")
    rows = table.find_all("tr", {"class": "topic-surround"})[1:]
    listings: List[SubstanceListing] = []
    for cat in rows:
        name = cat.find("td", {"class": "topic-name"})
        if not name:
            continue
        link = name.find("a")
        href = _ARCHIVE_PREFIX_RE.sub("", link.get("href") or "") if link else ""
        common = cat.find("td", {"class": "topic-common"})
        desc = cat.find("td", {"class": "topic-desc"})
        listings.append(SubstanceListing(
            name=_line(name).lower(),
            url=urljoin(base_url, href),
            other_names=_line(common).lower() if common else "",
            effects=_line(desc).lower() if desc else "",
        ))
    return listings


def parse_search(html: str) -> List[Report]:
    """Parse a search-results page (``exp.cgi``) into :class:`Report` stubs.

    Handles both classed (``tr.exp-list-row``) and unclassed ``<tr>`` rows —
    the live site emits rows with no class; the selector falls back to any row
    inside ``table.exp-list-table`` that carries an ``ID=`` link.
    """
    base_url = "https://erowid.org/experiences/"
    soup = _soup(html)
    table = soup.find("table", {"class": "exp-list-table"})
    if not table:
        return []
    reports: List[Report] = []
    # Prefer explicit class; fall back to any row with an ID link.
    candidate_rows = table.find_all("tr", {"class": "exp-list-row"})
    if not candidate_rows:
        candidate_rows = [r for r in table.find_all("tr") if r.find("a", href=_ID_RE)]
    for r in candidate_rows:
        link = r.find("a", href=_ID_RE)
        if not link:
            continue
        m = _ID_RE.search(link.get("href", ""))
        if not m:
            continue
        # the meaningful cells are name, author, substance, date (last four)
        cells = [_line(td) for td in r.find_all("td")]
        tail = cells[-4:] if len(cells) >= 4 else cells
        name, author, substance, date = (tail + ["", "", "", ""])[:4]
        reports.append(Report(
            exp_id=int(m.group(1)),
            url=base_url + link["href"],
            name=name,
            author=author,
            substance=substance,
            date=date,
        ))
    return reports


def parse_search_page_count(html: str) -> int:
    """Return the total number of paginated pages from a search results page.

    Reads the ``table.results-table`` banner (e.g. *"Page 1 of 3 / 232 reports
    returned"*) and returns the page count; returns ``1`` when the banner is
    absent (single-page result or unknown).
    """
    soup = _soup(html)
    tbl = soup.find("table", {"class": "results-table"})
    if not tbl:
        return 1
    m = re.search(r"page\s+\d+\s+of\s+(\d+)", tbl.get_text(), re.I)
    return int(m.group(1)) if m else 1


def parse_search_total(html: str) -> Optional[int]:
    """The number of reports of a search, from the banner; ``None`` if absent."""
    banner = _soup(html).find("table", {"class": "results-table"})
    m = banner and re.search(r"(\d+)\s+reports\s+returned", banner.get_text(), re.I)
    return int(m.group(1)) if m else None


def parse_page(html: str, url: str) -> SubstanceInfo:
    """Parse a substance vault summary page into a :class:`SubstanceInfo`."""
    base_url = url
    if ".shtml" in base_url:
        base_url = "/".join(base_url.split("/")[:-1]) + "/"
    soup = _soup(html)

    title = soup.find("div", {"class": "title-section"})
    if not (title and title.get_text().strip()):
        raise ValueError(f"no summary card at {url}")
    info = SubstanceInfo(
        name=_line(title).lower(),
        url=base_url,
    )

    image = soup.find("div", {"class": "summary-card-topic-image"})
    picture = image.find("img") if image else None
    info.picture = base_url + picture["src"] if picture and picture.get("src") else ""

    common = soup.find("div", {"class": "sum-common-name"})
    if common:
        info.other_names = [n.strip().lower() for n in _line(common).split(";")]
    desc = soup.find("div", {"class": "sum-description"})
    if desc:
        info.description = desc.get_text().strip()

    icons = soup.find("div", {"class": "summary-card-icon-surround"})
    if icons:
        for a in icons.find_all("a"):
            img = a.find("img")
            if a.get("href") and img and img.get("alt"):
                info.info[img["alt"].strip().lower()] = base_url + a["href"]

    def _txt(cls: str) -> Optional[str]:
        el = soup.find("div", {"class": cls})
        return el.get_text().strip() if el else None

    if "/chem" in url or "/pharms" in url or "/smarts" in url:
        info.chem_name = _txt("sum-chem-name")
        info.effects = _txt("sum-effects")
    elif "/animals" in url or "/plants" in url or "/herbs" in url:
        rows = soup.find_all("div", {"class": "fgs-row"})
        if len(rows) > 0 and rows[0].find("div", {"class": "family"}):
            info.family = _line(rows[0].find("div", {"class": "family"}))
        if len(rows) > 1 and rows[1].find("div", {"class": "genus"}):
            info.genus = _line(rows[1].find("div", {"class": "genus"}))
        if len(rows) > 2 and rows[2].find("div", {"class": "species"}):
            info.species = _line(rows[2].find("div", {"class": "species"}))
        if "/herbs" in url:
            info.uses = _txt("sum-uses")
        else:
            info.effects = _txt("sum-effects")

    return info
