"""CSV/JSON export. Text cells are neutralised against spreadsheet formula injection."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Sequence
from typing import Any

# A cell starting with one of these is run as a formula by Excel / Sheets / LibreOffice.
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
TEXT_FIELDS = frozenset({"region", "product", "customer_email"})


def safe_cell(value: str) -> str:
    return "'" + value if value.startswith(FORMULA_TRIGGERS) else value


def to_csv(rows: Sequence[dict[str, Any]], fields: Sequence[str]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(fields)
    for row in rows:
        writer.writerow([safe_cell(str(row[f])) if f in TEXT_FIELDS else row[f] for f in fields])
    return buf.getvalue()


def to_json(rows: Sequence[dict[str, Any]], fields: Sequence[str]) -> str:
    return json.dumps({"fields": list(fields), "rows": list(rows)}, ensure_ascii=False)
