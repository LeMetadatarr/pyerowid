# Quickstart
<!-- agent-hint
covers: first calls
source: pyerowid/reports.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: api.md
-->

All calls on this page send requests to Erowid.

```py
import pyerowid

report = pyerowid.get_experience(1)        # None when the id has no report
if report:
    for dose in report.dosage:
        print(dose.time, dose.amount, dose.method, dose.substance)
    print(report.text[:300])

pyerowid.search_reports("LSD")             # one page of up to 100 rows
pyerowid.search_all_reports("LSD", max_pages=3)
pyerowid.random_experience()

pyerowid.get_categories()                  # categories of reports
for row in pyerowid.get_pharms()[:5]:
    print(row.name, row.effects)

info = pyerowid.parse_substance_page(
    "https://erowid.org/pharms/acetaminophen/acetaminophen.shtml")
print(info.name, info.other_names, info.chem_name)
```

The vault lists are `get_pharms`, `get_chemicals`, `get_plants`, `get_herbs`, `get_smarts` and `get_animals`. Each model has `to_dict()`.

---
[← Prev](index.md) · [Home](index.md) · [Next →](api.md)
