import csv
import io
import json

import pytest

from tenant_reports.export import safe_cell, to_csv, to_json


@pytest.mark.parametrize("payload", ["=1+1", "+SUM(A1)", "-2+3", "@cmd", "\t=1", "\r=1"])
def test_formula_cells_are_neutralised(payload):
    assert safe_cell(payload) == "'" + payload


@pytest.mark.parametrize("value", ["Croissant", "a=b", "", "1-2"])
def test_ordinary_text_is_unchanged(value):
    assert safe_cell(value) == value


def test_csv_escapes_text_but_not_numbers():
    rows = [{"product": '=HYPERLINK("http://example.com")', "margin": "-3.00"}]
    parsed = list(csv.reader(io.StringIO(to_csv(rows, ["product", "margin"]))))
    assert parsed[0] == ["product", "margin"]
    assert parsed[1] == ['\'=HYPERLINK("http://example.com")', "-3.00"]


def test_csv_handles_commas_quotes_and_unicode():
    rows = [{"product": 'Pain "au" chocolat, x2 — café', "region": "Nord"}]
    parsed = list(csv.reader(io.StringIO(to_csv(rows, ["product", "region"]))))
    assert parsed[1] == ['Pain "au" chocolat, x2 — café', "Nord"]


def test_json_keeps_field_order():
    out = json.loads(to_json([{"b": 1, "a": 2}], ["b", "a"]))
    assert out == {"fields": ["b", "a"], "rows": [{"b": 1, "a": 2}]}
