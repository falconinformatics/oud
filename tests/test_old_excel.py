"""Old binary .xls workbooks open on a normal install."""
import pytest

import squid

xlwt = pytest.importorskip("xlwt")


def write_xls(path, *rows):
    book = xlwt.Workbook()
    sheet = book.add_sheet("Sheet1")
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            sheet.write(r, c, value)
    book.save(str(path))
    return path


def test_old_excel_file_is_cleaned(tmp_path):
    path = write_xls(tmp_path / "customers.xls", ("customer_id", "name", "country", "currency", "customer_group"),
                     ("00123", "Acme", "PK", "PKR", "RETAIL"), (1001, "Zed", "PK", "PKR", "RETAIL"))
    res = squid.clean(path)
    assert res.passed and set(res["customer"].clean["customer_id"]) == {"00123", "1001"}


def test_old_excel_value_map(tmp_path):
    path = write_xls(tmp_path / "map.xls", ("entity", "target_field", "source_value", "target_value"),
                     ("customer", "TEPY", "NET30", "030"))
    assert squid.load_value_maps(path) == {"customer": {"TEPY": {"NET30": "030"}}}
