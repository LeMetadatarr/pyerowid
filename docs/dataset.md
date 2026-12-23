# Datasets and the ML roadmap

`pyerowid.dataset` writes JSON Lines files, one row on each line. It has two
configs:

| Config | One row per | Read from |
|---|---|---|
| `experiences` | experience report | the ids 1 to `pyerowid.reports.MAX_EXPERIENCE_ID` |
| `substances` | vault page | the indexes of all vault categories |

It is **resumable**: a run reads the file and does not write a row that the file
holds. It waits `delay` seconds between fetches, 2.0 by default.

### Library

These calls reach erowid.org. A call without `limit` is a complete crawl.

```py
from pyerowid import dataset

dataset.export_jsonl("experiences", "experiences.jsonl", limit=20)
dataset.export_jsonl("substances", "substances.jsonl", limit=5)
dataset.export_all("erowid_dataset")   # a complete crawl of both configs
```

`export_jsonl` returns the number of new rows. `export_all` writes
`erowid-experiences.jsonl` and `erowid-substances.jsonl` into the folder and
returns the counts. `iter_experiences` and `iter_substances` yield the rows
without a file. No call takes a list of ids or a search term.

### CLI

```bash
python -m pyerowid.dataset experiences --out experiences.jsonl --limit 20
python -m pyerowid.dataset substances --out substances.jsonl --limit 5
python -m pyerowid.dataset all --out erowid_dataset   # ignores --limit
```

The same command is installed as `pyerowid-dump`. It also takes `--delay`,
`--transport` and `--quiet`.

> **A complete crawl is a homelab job.** The experience ids go past 100 000.
> Try a small `--limit` first. Never set a shorter delay against the live site.

## Failed items in a JSONL crawl

`export_jsonl` and `export_all` write no row for an item that fails. They go on,
then raise `CrawlError` with the failed ids and pages. Run the crawl again to
retry them. A block, or 50 failed requests in a row, stops the crawl at once. A
row from the Internet Archive has an `archived_at` date.

## What datasets this client can produce

| Dataset | Source | Shape | Headline fields |
|---|---|---|---|
| **Experience reports** | `exp.php` | one row per report | `text` (long free-text), `substance`, `year`, `dosage`, demographics |
| **Substance vault** | `/pharms/` and other vault pages | one row per page | `name`, `listing_url`, `other_names`, `chem_name`, `effects`/`uses`, `description` |
| **Dose records** | dose charts inside reports | tabular rows | `substance`, `amount`, `method`, `time`, `form` |

The experience corpus is the flagship dataset: tens of thousands of long,
structured, first-person narratives, each tagged with substance, dose, and
year.

## ML tasks these serve

- **Substance NER**: the vault `name`/`other_names` fields (including slang
  and brand names) form a ready gazetteer for training and evaluating a
  substance, dose, and route entity tagger over free text.
- **Experience classification**: substance, route of administration, year,
  and (where present) demographic fields are labels for multi-label
  classification of report text.
- **Dose extraction**: the dose charts give aligned text-to-structured-dose
  pairs for an amount, route, and timing extractor.
- **Retrieval and RAG**: the report text and the substance facts can be cut
  and embedded. They are the substrate for a harm-reduction assistant that answers
  from real reports and substance facts rather than model priors.
- **Summarization**: turning long reports into short, safety-oriented
  summaries (onset, peak, comedown, adverse effects).

## Publishing on Hugging Face: legality and framing

Erowid content is sensitive. The experience reports are user-contributed
under Erowid's terms. Treat publication conservatively.

- **Do not** mirror the raw experience-report corpus to a public HF dataset.
  The reports are Erowid's curated, contributor-submitted material.
  Redistributing them in bulk is a content-licensing and terms-of-service
  question, and the narratives can carry personal detail. Keep that corpus
  **private and internal**. It feeds an internal RAG assistant, not a
  redistribution product.
- **Publishable, with care**: derived, non-substitutive artifacts, such as a
  substance-name and slang gazetteer (mostly factual lists), or aggregate
  dose statistics (counts and distributions, no report text). Even these
  should ship with clear provenance, attribution to Erowid, and a link back.
- **Framing is mandatory**: any release is harm-reduction framed, not
  how-to. Include a prominent disclaimer, attribution to Erowid, the
  non-medical-advice caveat, and a contact for takedown. When in doubt, ask
  Erowid directly. They are reachable and reasonable about research use.

The default posture is to keep the report corpus internal, publish only
clearly-derived factual aggregates, and always use harm-reduction framing
and attribution.

---
[← Advanced](advanced.md) · [Home](../README.md) · [Reverse engineering →](reverse-engineering.md)
