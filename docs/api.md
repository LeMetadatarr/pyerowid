# Reference
<!-- agent-hint
covers: functions, models, errors
source: pyerowid/reports.py, pyerowid/types.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: advanced.md
-->

## Functions

All take `transport=` by name.

| Call | Result |
| :--- | :--- |
| `get_experience(exp_id)` | `Experience` or `None` |
| `search_reports(term, order="substance", *, start=0, page_size=100)` | one page of `Report` |
| `search_all_reports(term, order="substance", *, page_size=100, max_pages=None)` | all pages |
| `random_experience(*, max_id=111451, attempts=25)` | a report of a random id, or `None` |
| `get_categories()` | list of names |
| `get_pharms()` and the other five | list of `SubstanceListing` |
| `parse_substance_page(url)` | `SubstanceInfo` |

`order` is `substance`, `date` or `recent`, `old`, `older` or `oldest`, `rating`, or a raw `OldSort` value of the site.

## The `Erowid` client

`Erowid(transport=None, *, flaresolverr_url, flaresolverr_timeout_ms, wayback, wayback_fallback)` holds one [transport](advanced.md). Its `transport` is a mode name or a `Transport`.

It has the functions above as methods. `parse_substance_page` is the method `parse_page`. The search methods take no `start` and no `page_size`. The method `random_experience()` takes no `max_id` and no `attempts`.

## Models

| Model | Fields |
| :--- | :--- |
| `Experience` | `exp_id`, `url`, `name`, `author`, `substance`, `text`, `year`, `gender`, `age`, `date`, `dosage`, `archived_at` |
| `DosageEntry` | `time`, `amount`, `method`, `substance`, `form` |
| `Report` | `exp_id`, `url`, `name`, `author`, `substance`, `date` |
| `SubstanceListing` | `name`, `url`, `other_names`, `effects` |
| `SubstanceInfo` | `name`, `url`, `picture`, `other_names`, `description`, `info`, `chem_name`, `effects`, `uses`, `family`, `genus`, `species`, `archived_at` |

`Experience` and `Report` have `site_id`, the id as text. `SubstanceInfo.url` is the folder of the page. `info` maps the names of the linked sub-pages to their addresses.

## Errors

| Case | Result |
| :--- | :--- |
| An id without a report | `get_experience` gives `None` |
| A reply that is not a report page or a category list | `ValueError` |
| A search reply that is not a search page | `RuntimeError` |
| A vault list or a summary page without its table or card | `ValueError` |
| A dose chart that cannot be read row by row | `ValueError` |
| A mode name that is not known, or `page_size` below 1 in `search_all_reports` | `ValueError` |
| The block page stays, and the archive has no copy | `pyerowid.BlockedError` |
| Mode `wayback`, and the archive has no copy | `RuntimeError` |
| An HTTP error status, or no connection | the error of the request |
| `search_all_reports` gets fewer rows than the site counts, or the same page again | `RuntimeError` |

---
[← Prev](quickstart.md) · [Home](index.md) · [Next →](advanced.md)
