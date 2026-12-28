"""Clean files saved while the tool was still called SQUID must load as if OUD had saved them."""
import json
import sqlite3

import openpyxl
import pandas as pd
import pytest

import oud

ITEMS = pd.DataFrame({"item_no": ["I1"], "description": ["Steel bolt"], "uom": ["PCS"], "category": ["Hardware"]})
NO_COUNTRY = pd.DataFrame({"customer_no": ["C1"], "customer_name": ["Acme"], "city": ["Lahore"]})


def as_squid(path):
    """Put the old names back into a file OUD has just saved."""
    if path.suffix == ".xlsx":
        book = openpyxl.load_workbook(path)
        for ws in book.worksheets:
            ws.title = ws.title.replace("OUD", "Squid")
            for cell in ws[1]:
                cell.value = str(cell.value).replace("_oud_", "_squid_")
        book.save(path)
    elif path.suffix == ".db":
        with sqlite3.connect(path) as con:
            for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                for col in [c[1] for c in con.execute(f'PRAGMA table_info("{table}")')]:
                    if col.startswith("_oud_"):
                        con.execute(f'ALTER TABLE "{table}" RENAME COLUMN "{col}" TO "{col.replace("_oud_", "_squid_")}"')
            con.execute("ALTER TABLE oud_manifest RENAME TO squid_manifest")
        con.close()
    elif path.suffix == ".json":
        path.rename(path.with_name("squid_manifest.json"))
    else:
        path.write_text(path.read_text(encoding="utf-8-sig").replace("_oud_", "_squid_"), encoding="utf-8-sig")


@pytest.mark.parametrize("fmt", ["xlsx", "db", "csv"])
def test_old_clean_file_keeps_its_held_back_tables_and_row_numbers(tmp_path, fmt):
    stage1 = oud.clean({"customers": NO_COUNTRY, "items": ITEMS})
    files = stage1.save(tmp_path / f"clean.{fmt}", fmt=fmt, only_passed=True)
    data = [f for f in files if f.stem in ("clean", "item")]     # not the audit CSVs or the manifest
    new = oud.load(data)
    for f in files:
        as_squid(f)
    old = oud.load(data)

    assert json.dumps(old.manifest) == json.dumps(new.manifest) and old.manifest
    assert set(old.tables) == set(new.tables)
    for name, df in new.tables.items():
        pd.testing.assert_frame_equal(old.tables[name], df)
        assert not [c for c in old.tables[name].columns if "squid" in c]
    conv = oud.finalize(oud.convert(data, "odoo"))
    assert conv.partly_migrated and len(conv.held_back) == 1
