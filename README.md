# pyerowid
<!-- agent-hint
covers: what the package does, install, one example, links
source: pyerowid/__init__.py, pyerowid/reports.py, pyproject.toml
generated: no
verify: python ../.github/scripts/check_examples.py
see: docs/index.md
-->

pyerowid reads [Erowid](https://erowid.org), a reference site on psychoactive substances. It gives experience reports, the search of the reports, the vault lists and the summary pages of substances. It can write reports and substance pages to JSON Lines files.

Erowid is a small non-profit. Use this client for harm reduction and research, and keep the pause between requests.

## Install

Python 3.11 or later. The package is not on PyPI.

```bash
git clone https://github.com/LeMetadatarr/pyerowid
cd pyerowid
uv venv
source .venv/bin/activate
uv pip install --prerelease=allow ".[stealth]"
```

The extra `stealth` adds `curl_cffi`.

## Use

This code sends requests to Erowid.

```py
import pyerowid

report = pyerowid.get_experience(1)
if report:
    print(report.name, report.substance, report.year)

for row in pyerowid.search_reports("LSD", order="recent")[:5]:
    print(row.exp_id, row.substance, row.name)
```

When the site answers with its block page and the retries end, the library reads a copy from the Internet Archive. A report or a substance page then has the date in `archived_at`. Rows of a search or a list have no date: the log has a warning.

## Without the network

A transport of your own gives the page. This page is made up.

```python
import pyerowid

PAGE = ('<div class="title">A Made-Up Report</div>'
        '<div class="substance">Caffeine</div>'
        '<table class="footdata"><tr><td>Exp Year: 2001</td></tr></table>'
        '<!-- Start Body -->One cup.<br>Nothing more.<!-- End Body -->')


class MadeUp:
    def get_html(self, path, **params):
        return PAGE


report = pyerowid.get_experience(1, transport=MadeUp())
print(report.name, "/", report.substance, "/", report.year)
print(report.text)
```

```text
A Made-Up Report / caffeine / 2001
One cup.
Nothing more.
```

## Documentation

| Page | Content |
| :--- | :--- |
| [Index](docs/index.md) | The reading order |
| [Quickstart](docs/quickstart.md) | First calls |
| [Reference](docs/api.md) | Functions, models, errors |
| [Transport](docs/advanced.md) | Modes, pause, blocks, parsers |
| [Dataset](docs/dataset.md) | JSON Lines files and the command |
| [Site interface](docs/reverse-engineering.md) | Addresses and page fields |

[`examples/`](examples/) has numbered scripts.

## Terms

You are responsible for the terms of Erowid.

## Licence

Apache-2.0.
