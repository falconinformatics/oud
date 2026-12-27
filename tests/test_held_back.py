"""One table that fails a checkpoint must not stop the others, and must never reach the ERP files."""
import openpyxl
import pandas as pd
import pytest

import squid
from squid.cli import main
from squid.reports import checkpoints_frame, readiness_frame, summary_frame, _header

VENDORS = pd.DataFrame([{"vendor_id": "V1", "name": "Supplies Co", "country": "PK", "currency": "PKR",
                         "vendor_group": "LOCAL"}])
ITEMS = pd.DataFrame([{"item_id": "007", "description": "Chair", "uom": "EA", "item_type": "Stock",
                       "category": "FURN"}])
NO_COUNTRY = pd.DataFrame([{"customer_id": "C1", "name": "Acme", "currency": "PKR"}])      # fails checkpoint 1
LONG_CODE = pd.DataFrame([{"customer_id": "C" * 30, "name": "Acme", "country": "PK", "currency": "PKR",
                           "customer_group": "RETAIL"}])                                     # fails checkpoint 2 (BC)


@pytest.fixture
def stage1():
    return squid.clean({"customers": NO_COUNTRY, "vendors": VENDORS, "items": ITEMS})


@pytest.fixture
def stage2():
    return squid.finalize(squid.convert(squid.clean({"customers": LONG_CODE, "vendors": VENDORS}), "bc"))


def test_a_table_failing_checkpoint1_is_left_behind(stage1):
    assert not stage1.passed and stage1.usable and set(stage1.held_back) == {"customer"}
    conv = squid.finalize(squid.convert(stage1, "odoo"))
    assert set(conv.ready) == {"vendor", "item"} and conv.held_back["customer"].number == 1
    assert conv.partly_migrated and not conv.migrated and not conv.passed
    assert "HELD BACK: Customer (checkpoint 1)" in conv.summary()


def test_a_table_failing_checkpoint2_is_left_behind(stage2):
    assert set(stage2.ready) == {"vendor"} and stage2.held_back["customer"].number == 2
    assert stage2["customer"].checkpoint3 is None and stage2["vendor"].checkpoint3.passed
    assert stage2.partly_migrated and not stage2.migrated


def test_a_table_failing_checkpoint3_is_left_behind():
    conv = squid.convert(squid.clean({"vendors": VENDORS, "items": ITEMS}), "odoo")
    conv["item"].manifest["raw_rows"] = 99
    squid.finalize(conv)
    assert set(conv.ready) == {"vendor"} and conv.held_back["item"].number == 3 and conv.partly_migrated


def test_held_back_records_are_in_no_data_file(stage2, tmp_path):
    res = stage2.export(tmp_path, archive="none")
    assert [p.name for p in res["csv"]] == [next(p.name for p in tmp_path.glob("*.csv"))] and len(res["csv"]) == 1
    for book in [res["erp_excel"], *tmp_path.glob("clean_dataset*.xlsx")]:
        cells = [c for ws in openpyxl.load_workbook(book) for row in ws.iter_rows(values_only=True) for c in row]
        assert "Supplies Co" in cells and "Acme" not in cells


@pytest.mark.parametrize("from_file", [False, True])
def test_reports_name_the_held_back_table(stage1, tmp_path, from_file):
    if from_file:
        stage1.save(tmp_path / "c.xlsx", only_passed=True)
    conv = squid.finalize(squid.convert(tmp_path / "c.xlsx" if from_file else stage1, "odoo"))
    cleaned = conv.clean_result
    head = _header(cleaned, conv).set_index("item")["value"]
    assert head["Migration status"] == "PARTLY MIGRATED"
    assert "(checkpoint 1)" in head["Tables held back, not in the ERP files"]
    summary = summary_frame(cleaned, conv).set_index("entity")["in ERP files"]
    assert sorted(summary) == ["NO", "YES", "YES"]
    assert "NO" in set(readiness_frame(cleaned, conv)["ready"])
    checks = checkpoints_frame(cleaned, conv)
    failed = checks[(checks["status"] == "FAIL")]
    assert len(failed) and not failed.duplicated(["entity", "check"]).any()
    assert conv.export(tmp_path / "out", archive="none")["pdf_report"].exists()


@pytest.mark.parametrize("fmt", ["xlsx", "csv", "db"])
@pytest.mark.parametrize("only_passed", [True, False])
def test_a_saved_file_still_says_what_failed(stage1, tmp_path, fmt, only_passed):
    files = stage1.save(tmp_path / "clean", fmt, only_passed=only_passed)
    data = [f for f in files if f.suffix == ".csv" and f.stem in ("customer", "vendor", "item")] or files[0]
    assert fmt != "csv" or len(data) == (2 if only_passed else 3)
    conv = squid.finalize(squid.convert(data, "odoo"))
    assert set(conv.ready) == {"vendor", "item"} and len(conv.held_back) == 1
    cp = next(iter(conv.held_back.values()))
    assert cp.number == 1 and any("country" in c.detail for c in cp.failures)


def test_nothing_is_exported_when_every_table_failed(tmp_path):
    with pytest.raises(squid.CheckpointError):
        squid.convert(squid.clean({"customers": NO_COUNTRY}), "odoo")
    conv = squid.convert(squid.clean({"customers": LONG_CODE}), "bc")
    with pytest.raises(squid.CheckpointError):
        squid.finalize(conv)
    with pytest.raises(squid.CheckpointError):
        conv.export(tmp_path / "out", archive="none")
    assert not list((tmp_path / "out").glob("*"))


def test_two_tables_sharing_a_number_are_both_held_back():
    first = LONG_CODE.assign(customer_id="X1")
    second = first.assign(name="Zed")
    conv = squid.finalize(squid.convert(squid.clean({"a customers": first, "b customers": second, "i": ITEMS}), "odoo"))
    assert set(conv.ready) == {"item"} and len(conv.held_back) == 2


def test_command_line_finishes_the_rest_and_says_so(tmp_path, capsys):
    bad, good = tmp_path / "customers.csv", tmp_path / "vendors.csv"
    NO_COUNTRY.to_csv(bad, index=False)
    VENDORS.to_csv(good, index=False)
    out = tmp_path / "out"
    assert main(["run", str(bad), str(good), "-t", "odoo", "-o", str(out), "--archive", "none"]) == 4
    assert "HELD BACK, not in the files: Customer (checkpoint 1)" in capsys.readouterr().out
    assert main(["clean", str(bad), str(good), "-o", str(tmp_path / "c.xlsx")]) == 4
    assert main(["convert", str(tmp_path / "c.xlsx"), "-t", "odoo", "-o", str(out), "--archive", "none"]) == 4
    assert main(["run", str(bad), "-t", "odoo", "-o", str(tmp_path / "none"), "--archive", "none"]) == 2
    assert not (tmp_path / "none").exists()
