# Transport
<!-- agent-hint
covers: modes, pause, blocks, parsers
source: pyerowid/_transport.py, pyerowid/parse.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: api.md
-->

Requests go through a `CloudflareSession` of [unblock_requests](https://github.com/TigreGotico/unblock_requests).

## Modes

| Mode | Effect |
| :--- | :--- |
| `curl_cffi` | the default. It needs the extra `stealth`, and uses `requests` without it |
| `requests` | plain `requests` |
| `flaresolverr` | through a FlareSolverr server |
| `wayback` | no request to Erowid. The page comes from the Internet Archive |

A server address alone selects `flaresolverr`.

```py
import pyerowid

client = pyerowid.Erowid(flaresolverr_url="http://localhost:8191")
archive = pyerowid.Erowid(wayback=True)
both = pyerowid.Erowid(wayback_fallback=True)   # the archive after a failure

transport = pyerowid.Transport(mode="requests", delay=5.0)
pyerowid.get_experience(1, transport=transport)
```

`Transport` takes `mode`, `flaresolverr_url`, `flaresolverr_timeout_ms`, `wayback_fallback` and `delay`, all by name. An argument wins over its own variable. A mode in `PYEROWID_TRANSPORT` wins over a server address.

| Variable | Value |
| :--- | :--- |
| `PYEROWID_TRANSPORT` | a mode |
| `PYEROWID_FLARESOLVERR_URL` | the server address |
| `PYEROWID_FLARESOLVERR_TIMEOUT` | time for one solve in ms, 60000 |
| `PYEROWID_WAYBACK_FALLBACK` | `1` reads the archive after a failure |
| `PYEROWID_DELAY` | seconds between requests, 2 |
| `PYEROWID_BLOCK_RETRIES` | retries after a block page, 3 |
| `PYEROWID_BLOCK_BACKOFF` | first sleep before a retry in seconds, 5 |

## Blocks

Erowid can block an address with a page that has status 200. The transport knows this page by its text. It then doubles the pause, up to 30 seconds, and tries again. The sleep before each retry doubles too. When the block stays, it reads the latest archive copy, also without `PYEROWID_WAYBACK_FALLBACK`, and writes a warning to the log. An archive copy can be old. `archived_at` of a report or a summary page holds its date.

## Parse a page that you have

The functions of `pyerowid.parse` take HTML text and send nothing: `parse_experience(html, exp_id)`, `parse_search(html)`, `parse_search_total(html)`, `parse_substance_list(html, base_url)`, `parse_page(html, url)` and `parse_categories(html)`.

---
[← Prev](api.md) · [Home](index.md) · [Next →](dataset.md)
