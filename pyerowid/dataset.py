"""HF-publishable dataset builders for erowid.org.

Two configs, each a stream of flat JSON rows:

- **experiences** — first-person reports (exp_id, substance, dose, year, text, …).
- **substances**  — vault summary pages (name, other_names, chem_name, effects, …).

Rows are emitted lazily and written as JSONL (one JSON object per line). The
crawler is **resumable**: at startup it scans the destination file for IDs
already collected and skips them, so a crawl can be stopped and restarted
without re-fetching anything. A substance is known by the URL of its listing
(``listing_url``), because the name on its page can differ from the listed one.
In a file whose rows have no ``listing_url``, the pages are fetched again to
compare them, and no row is written twice. Erowid has 100k+ experience ids — a
full crawl is a homelab job; see ``docs/dataset.md``.

Run::

    python -m pyerowid.dataset experiences --out erowid-experiences.jsonl
    python -m pyerowid.dataset substances  --out erowid-substances.jsonl
    python -m pyerowid.dataset all         --out erowid_dataset/
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from typing import Dict, Iterator, List, Optional, Set, Tuple

from pyerowid._transport import BlockedError, Transport, default_transport
from pyerowid.parse import _ARCHIVE_PREFIX_RE
from pyerowid.reports import (
    _CATEGORY_BASES,
    MAX_EXPERIENCE_ID,
    get_experience,
    parse_substance_page,
)
from pyerowid.types import Experience, SubstanceInfo, SubstanceListing

CONFIGS = ("experiences", "substances")
# a crawl of a site that is down stops after this many failed requests in a row
_MAX_FAILURES = 50


class CrawlError(RuntimeError):
    """A crawl ended and some items failed. No row was written for them, so the
    next run asks for them again.

    Attributes:
        failed: the experience ids, listing URLs and category indexes.
    """

    def __init__(self, failed: list):
        super().__init__(f"{len(failed)} items failed and are not written; "
                         f"run again to retry them: {', '.join(map(str, failed))}")
        self.failed = failed


# ---------------------------------------------------------------------------
# Row serialisers
# ---------------------------------------------------------------------------

def _exp_row(exp: Experience) -> dict:
    archived = {"archived_at": exp.archived_at} if exp.archived_at else {}
    return {**archived,
        "exp_id": exp.exp_id,
        "url": exp.url,
        "name": exp.name,
        "author": exp.author,
        "substance": exp.substance,
        "text": exp.text,
        "year": exp.year,
        "gender": exp.gender,
        "age": exp.age,
        "date": exp.date,
        "dosage": [
            {
                "time": d.time,
                "amount": d.amount,
                "method": d.method,
                "substance": d.substance,
                "form": d.form,
            }
            for d in exp.dosage
        ],
    }


def _substance_row(info: SubstanceInfo, listing_url: str) -> dict:
    archived = {"archived_at": info.archived_at} if info.archived_at else {}
    return {**archived,
        "name": info.name,
        "url": info.url,
        "listing_url": listing_url,
        "picture": info.picture,
        "other_names": info.other_names,
        "description": info.description,
        "info": info.info,
        "chem_name": info.chem_name,
        "effects": info.effects,
        "uses": info.uses,
        "family": info.family,
        "genus": info.genus,
        "species": info.species,
    }


# ---------------------------------------------------------------------------
# Resumability helpers
# ---------------------------------------------------------------------------

def _mend_last_line(path) -> None:
    """Repair a last line that a stopped crawl left without its line break.

    A complete row gets the line break. A cut row is dropped, so the crawl
    fetches it again, and the next row is not glued to it.
    """
    if not os.path.exists(path):
        return
    with open(path, "rb+") as fh:
        start, last = 0, b""
        for line in fh:
            start += len(last)
            last = line
        if not last or last.endswith(b"\n"):
            return
        try:
            json.loads(last)
        except ValueError:
            fh.truncate(start)
        else:
            fh.seek(0, os.SEEK_END)
            fh.write(b"\n")


_SITE_RE = re.compile(r"^https?://(?:www\.)?erowid\.org(?::\d+)?/", re.I)


def _page_key(url: str) -> str:
    """The page that *url* names, the same for every way to write its address."""
    url = _ARCHIVE_PREFIX_RE.sub("", url).partition("#")[0]
    return _SITE_RE.sub("", url).rstrip("/")


def _read_done_exp_ids(path: str) -> Set[int]:
    """Return the set of exp_ids already written to *path* (empty if absent)."""
    done: Set[int] = set()
    if not os.path.exists(path):
        return done
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                done.add(json.loads(line)["exp_id"])
            except Exception:
                pass
    return done


def _read_done_substances(path: str) -> Tuple[Set[str], Set[Tuple[str, str]]]:
    """Return ``(listing urls, old pages)`` already written to *path*.

    A row without ``listing_url`` cannot be matched to a listing before its page
    is fetched. Such a row is an old page, known by its ``(url, name)``.
    """
    done: Set[str] = set()
    old_pages: Set[Tuple[str, str]] = set()
    if not os.path.exists(path):
        return done, old_pages
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                if row["name"] == "":
                    continue  # an unreadable page saved as a row: fetch it again
                if "listing_url" in row:
                    done.add(row["listing_url"])
                else:
                    old_pages.add((row["url"], row["name"]))
            except Exception:
                pass
    return done, old_pages


# ---------------------------------------------------------------------------
# Row iterators (lazy, resumable)
# ---------------------------------------------------------------------------

def iter_experiences(
    *,
    transport: Optional[Transport] = None,
    delay: float = 2.0,
    done: Optional[Set[int]] = None,
    failed: Optional[list] = None,
    verbose: bool = True,
) -> Iterator[dict]:
    """Yield experience rows for IDs 1..MAX_EXPERIENCE_ID, skipping *done* ids.

    Ids that fail are added to *failed*. After the last id they raise
    :class:`CrawlError`.
    """
    t = transport or default_transport()
    done = done or set()
    todo = [i for i in range(1, MAX_EXPERIENCE_ID + 1) if i not in done]
    if verbose:
        print(f"experiences: {len(todo)} ids to fetch (skipping {len(done)} already done)")
    failed = [] if failed is None else failed
    failures = 0
    for exp_id in todo:
        exp = None
        # a failed id is not written, so a later run tries it again
        try:
            exp = get_experience(exp_id, transport=t)
            failures = 0
        except ValueError as e:
            failed.append(exp_id)
            if verbose:
                print(f"  err {exp_id}: {e}")
        except BlockedError:
            raise
        except Exception as e:
            failures += 1
            if failures == _MAX_FAILURES:
                raise
            failed.append(exp_id)
            if verbose:
                print(f"  err {exp_id}: {e}")
        time.sleep(delay)
        if exp is None:
            continue
        yield _exp_row(exp)
    if failed:
        raise CrawlError(failed)


def iter_substances(
    *,
    transport: Optional[Transport] = None,
    delay: float = 2.0,
    done: Optional[Set[str]] = None,
    old_pages: Optional[Set[Tuple[str, str]]] = None,
    failed: Optional[list] = None,
    verbose: bool = True,
) -> Iterator[dict]:
    """Yield substance rows for all vault categories, skipping *done* listing URLs.

    A page whose ``(url, name)`` is in *old_pages* is fetched but not yielded.
    Indexes and pages that fail are added to *failed*. After the last category
    they raise :class:`CrawlError`.
    """
    from pyerowid.reports import _extract_list

    t = transport or default_transport()
    seen = {_page_key(url) for url in done or ()}
    old_pages = {(_page_key(url), name) for url, name in old_pages or ()}
    if verbose and old_pages:
        print(f"substances: {len(old_pages)} rows have no listing_url; "
              "their pages are fetched again to compare")
    failed = [] if failed is None else failed
    failures = 0
    for category in sorted(_CATEGORY_BASES):
        if verbose:
            print(f"substances: fetching category '{category}'")
        try:
            listings: List[SubstanceListing] = _extract_list(category, transport=t)
        except BlockedError:
            raise
        except Exception as e:
            failed.append(f"{category} index")
            if verbose:
                print(f"  category '{category}' index failed: {e}")
            continue
        for listing in listings:
            if _page_key(listing.url) in seen:
                if verbose:
                    print(f"  skip {listing.name} (already done)")
                continue
            try:
                info: SubstanceInfo = parse_substance_page(listing.url, transport=t)
                failures = 0
            except BlockedError:
                raise
            except Exception as e:
                failures = 0 if isinstance(e, ValueError) else failures + 1
                if failures == _MAX_FAILURES:
                    raise
                failed.append(listing.url)
                if verbose:
                    print(f"  err {listing.name}: {e}")
                continue
            time.sleep(delay)
            seen.add(_page_key(listing.url))
            if (_page_key(info.url), info.name) in old_pages:
                continue
            yield _substance_row(info, listing.url)
    if failed:
        raise CrawlError(failed)


# ---------------------------------------------------------------------------
# Export helpers
# ---------------------------------------------------------------------------

def export_jsonl(
    config: str,
    path: str,
    *,
    transport: Optional[Transport] = None,
    delay: float = 2.0,
    limit: Optional[int] = None,
    verbose: bool = True,
) -> int:
    """Crawl *config* and append rows to the JSONL file at *path*.

    Resumable: reads already-collected rows from *path* before crawling.
    Returns the number of **new** rows written this run.

    Raises :class:`CrawlError` when some items failed, also with *verbose* off
    and when *limit* stopped the crawl. The rows written before stay in *path*.
    """
    if config not in CONFIGS:
        raise ValueError(f"unknown config {config!r}; expected one of {CONFIGS}")

    _mend_last_line(path)
    failed: list = []
    if config == "experiences":
        done_ids = _read_done_exp_ids(path)
        rows = iter_experiences(transport=transport, delay=delay,
                                done=done_ids, failed=failed, verbose=verbose)
    else:
        done_urls, old_pages = _read_done_substances(path)
        rows = iter_substances(transport=transport, delay=delay,
                               done=done_urls, old_pages=old_pages,
                               failed=failed, verbose=verbose)

    written = 0
    with open(path, "a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            written += 1
            if verbose and written % 100 == 0:
                print(f"  {config}: {written} new rows written")
            if limit is not None and written >= limit:
                break

    if verbose:
        print(f"wrote {written} new {config} rows -> {path}")
    if failed:
        raise CrawlError(failed)
    return written


def export_all(out_dir: str, *, transport: Optional[Transport] = None,
               delay: float = 2.0, verbose: bool = True) -> Dict[str, int]:
    """Export every config into ``{out_dir}/<config>.jsonl``. Returns counts.

    Every config is crawled. Then the failed items of all raise one
    :class:`CrawlError`."""
    os.makedirs(out_dir, exist_ok=True)
    counts: Dict[str, int] = {}
    failed: list = []
    for config in CONFIGS:
        path = os.path.join(out_dir, f"erowid-{config}.jsonl")
        try:
            counts[config] = export_jsonl(config, path, transport=transport,
                                          delay=delay, verbose=verbose)
        except CrawlError as e:
            failed += e.failed
    if failed:
        raise CrawlError(failed)
    return counts


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build Erowid HF datasets (experiences / substances).")
    parser.add_argument("config", choices=(*CONFIGS, "all"),
                        help="dataset config to export")
    parser.add_argument("--out", help="output .jsonl file (or dir for 'all')")
    parser.add_argument("--limit", type=int, default=None,
                        help="cap on rows (validation / partial run)")
    parser.add_argument("--delay", type=float, default=2.0,
                        help="seconds between live fetches (default: 2.0)")
    parser.add_argument("--transport",
                        choices=["requests", "curl_cffi", "wayback", "flaresolverr"],
                        help="override the HTTP transport mode")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    transport = (
        Transport(mode=args.transport) if args.transport else default_transport()
    )
    verbose = not args.quiet

    if args.config == "all":
        out = args.out or "erowid_dataset"
        counts = export_all(out, transport=transport, delay=args.delay,
                            verbose=verbose)
        if verbose:
            print("done:", counts)
        return 0

    out = args.out or f"erowid-{args.config}.jsonl"
    export_jsonl(args.config, out, transport=transport, delay=args.delay,
                 limit=args.limit, verbose=verbose)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
