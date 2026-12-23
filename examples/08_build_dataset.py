"""Example 08 — build small JSONL datasets.

Writes one JSON object per line. A second run continues after the rows that are
already in the file, so it adds three more. Each page is fetched with a delay.
Erowid has 100k+ experience ids, so a full crawl is a homelab job (see
docs/dataset.md).

Run::

    python examples/08_build_dataset.py
    # the same with the command:
    #   python -m pyerowid.dataset experiences --out erowid-experiences.jsonl --limit 3
    #   python -m pyerowid.dataset substances --out erowid-substances.jsonl --limit 3
"""
from pyerowid import dataset


def main() -> None:
    for config in dataset.CONFIGS:
        path = f"erowid-{config}.jsonl"
        n = dataset.export_jsonl(config, path, limit=3, delay=2.0, verbose=False)
        print(f"{config}: wrote {n} new rows to {path}")


if __name__ == "__main__":
    main()
