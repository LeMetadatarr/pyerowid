# Dataset
<!-- agent-hint
covers: JSON Lines files and the command
source: pyerowid/dataset.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: api.md
-->

`pyerowid.dataset` writes JSON Lines files, one row on each line.

| Config | One row for | Read from |
| :--- | :--- | :--- |
| `experiences` | a report | the ids 1 to 111451 |
| `substances` | a vault page | the lists of the six vaults |

These calls send requests to Erowid. A call without `limit` reads all.

```py
from pyerowid import dataset

dataset.export_jsonl("experiences", "experiences.jsonl", limit=20)
dataset.export_jsonl("substances", "substances.jsonl", limit=5)
dataset.export_all("erowid_dataset")
```

`export_jsonl` takes `transport`, `delay` (2 seconds), `limit` and `verbose` by name, and returns the number of new rows. `export_all` writes `erowid-experiences.jsonl` and `erowid-substances.jsonl` in the folder, and returns the counts. `iter_experiences` and `iter_substances` give the rows without a file. Many ids have no report, and a complete crawl takes a long time.

## Command

```bash
python -m pyerowid.dataset experiences --out experiences.jsonl --limit 20
python -m pyerowid.dataset substances --out substances.jsonl --limit 5
python -m pyerowid.dataset all --out erowid_dataset
```

`pyerowid-dump` is the same command. It also takes `--delay`, `--transport` and `--quiet`. `all` does not use `--limit`.

## A second run

A run does not write a row again that the file holds. A report is known by `exp_id`, a substance page by `listing_url`. A cut last line is removed.

## Failures

An item that fails gets no row. The run goes on, and then raises `CrawlError`, with the items in `failed`. Run it again to read them. A block that stays with no archive copy, or 50 failed requests in a row, stops the run at once. A row from the archive has `archived_at`.

## Before you publish the data

The reports are the writing of their authors, and they can hold personal detail.

---
[← Prev](advanced.md) · [Home](index.md) · [Next →](reverse-engineering.md)
