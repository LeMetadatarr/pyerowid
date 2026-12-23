# pyerowid

<!-- agent-hint
covers: layout, rules, tests
source: pyerowid/__init__.py, pyproject.toml
generated: no
verify: python ../.github/scripts/check_examples.py
see: docs/index.md
-->

A reader of erowid.org pages: reports, search, vault lists, substance pages, and a JSON Lines export.

## Layout

| Path | Role |
| :--- | :--- |
| `pyerowid/_transport.py` | modes, pause, block page, archive |
| `pyerowid/reports.py` | calls and the `Erowid` client |
| `pyerowid/parse.py` | parsers, no network |
| `pyerowid/types.py` | models |
| `pyerowid/dataset.py` | export and command |
| `tests/` | tests on saved pages |

## Rules

- All requests go through `Transport.get_html`.
- A parser raises `ValueError` for a reply that is not the expected page.
- A dose must not move to another substance. A chart that cannot be read row by row raises.
- A report or a substance page from the archive carries `archived_at`. Search and list rows do not.

## Test

```bash
uv pip install --prerelease=allow -e ".[test]"
pytest -m "not live"
```
