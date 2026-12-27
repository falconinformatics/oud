"""Several source files cleaned as one dataset."""
from pathlib import Path

import pandas as pd
import pytest

import squid
from squid.cli import main
from squid.io import table_key


def customer(key, name):
    return {"customer_id": key, "name": name, "country": "PK", "currency": "PKR", "customer_group": "RETAIL"}


VENDOR = {"vendor_id": "V1", "name": "Supplies Co", "country": "PK", "currency": "PKR", "vendor_group": "LOCAL"}
ITEM = {"item_id": "007", "description": "Chair", "uom": "EA", "item_type": "Stock", "category": "FURN"}


def write(path, *rows):
    path.parent.mkdir(exist_ok=True)
    pd.DataFrame(list(rows)).to_csv(path, index=False)
    return path


def names(res, entity="customer"):
    return sorted(n for t in res.tables.values() if t.entity == entity for n in t.clean["name"])


def test_different_files_become_one_dataset(tmp_path):
    book = tmp_path / "stock.xlsx"
    with pd.ExcelWriter(book) as xw:
        pd.DataFrame([ITEM]).to_excel(xw, sheet_name="Items", index=False)
    res = squid.clean([write(tmp_path / "customers.csv", customer("C1", "Acme")),
                       write(tmp_path / "vendors.csv", VENDOR), book])
    assert res.passed and set(res.tables) == {"customer", "vendor", "item"}
    assert res["item"].source_name == "stock - Items"
    assert res["item"].clean["item_id"].tolist() == ["007"]
    assert squid.finalize(squid.convert(res, "odoo")).migrated


def test_one_file_in_a_list_is_the_same_as_the_file(tmp_path):
    p = write(tmp_path / "customers.csv", customer("C1", "Acme"))
    assert squid.clean([p])["customer"].source_name == squid.clean(p)["customer"].source_name == "customers"


def test_files_with_one_name_and_one_entity_are_all_kept(tmp_path):
    res = squid.clean([write(tmp_path / d / "customers.csv", customer(k, n))
                       for d, k, n in (("north", "C1", "Acme"), ("south", "C2", "Zed"), ("east", "C3", "Mora"))])
    assert names(res) == ["Acme", "Mora", "Zed"]
    assert {t.checkpoint1.entity for t in res.tables.values()} == {
        "Customer (customers)", "Customer (customers (2))", "Customer (customers (3))"}


def test_the_same_file_twice_counts_once(tmp_path):
    p = write(tmp_path / "customers.csv", customer("C1", "Acme"))
    assert names(squid.clean([p, p])) == ["Acme"]


def test_an_unreadable_file_stops_the_run_and_is_named(tmp_path):
    good, bad = write(tmp_path / "customers.csv", customer("C1", "Acme")), tmp_path / "broken.xlsx"
    bad.write_text("not a workbook")
    with pytest.raises(squid.SourceError, match="broken.xlsx"):
        squid.clean([good, bad])


def test_the_file_name_does_not_change_what_a_sheet_holds(tmp_path):
    book = tmp_path / "customer vendor export.xlsx"
    with pd.ExcelWriter(book) as xw:
        pd.DataFrame([VENDOR]).rename(columns={"vendor_id": "No."}).drop(columns="vendor_group").to_excel(xw, sheet_name="Vendor", index=False)
    other = write(tmp_path / "items.csv", ITEM)
    assert set(squid.clean([book, other]).tables) == {"vendor", "item"}


def test_a_number_used_in_two_files_is_caught(tmp_path):
    res = squid.clean([write(tmp_path / "a customers.csv", customer("C1", "Acme")),
                       write(tmp_path / "b customers.csv", customer("C1", "Zed"))])
    conv = squid.convert(res, "odoo")
    detail = next(c.detail for c in conv["customer"].checkpoint2.checks if c.name == "Numbers unique across sheets")
    assert not conv.passed and "C1" in detail and "Customer (b customers)" in detail


@pytest.mark.parametrize("suffix", [".xlsx", ".db"])
def test_long_alike_names_survive_saving_and_loading(tmp_path, suffix):
    stem = "customers exported from the old system [final] "
    res = squid.clean([write(tmp_path / f"{stem}{i}.csv", *[customer(f"C{i}{j}", f"Name {i}{j}") for j in range(i)])
                       for i in (1, 2, 3)])
    res.save(tmp_path / f"clean{suffix}")
    conv = squid.finalize(squid.convert(tmp_path / f"clean{suffix}", "odoo"))
    assert conv.migrated, conv.summary()
    assert sorted(len(t.output) for t in conv.tables.values()) == [1, 2, 3]
    assert all("raw_rows" in t.manifest for t in conv.tables.values())       # each found its own Stage 1 record


def test_clean_csv_files_load_together(tmp_path):
    files = squid.clean([write(tmp_path / "customers.csv", customer("C1", "Acme")),
                         write(tmp_path / "vendors.csv", VENDOR)]).save(tmp_path / "clean", "csv")
    conv = squid.finalize(squid.convert([f for f in files if Path(f).suffix == ".csv"], "bc"))
    assert conv.migrated and set(conv.tables) == {"customer", "vendor"}
    assert all("raw_rows" in t.manifest for t in conv.tables.values())


def test_table_keys_are_distinct_after_shortening():
    used = []
    for _ in range(12):
        used.append(table_key("customer", "x" * 40, used))
    assert len({k.lower() for k in used}) == 12 and max(map(len, used)) <= 31


def test_command_line_takes_several_files(tmp_path, capsys):
    a = write(tmp_path / "customers.csv", customer("C1", "Acme"))
    b = write(tmp_path / "vendors.csv", VENDOR)
    out = tmp_path / "out"
    assert main(["run", str(a), str(b), "-t", "odoo", "-o", str(out), "--archive", "none"]) == 0
    assert main(["clean", str(a), str(b)]) == 1 and "-o" in capsys.readouterr().err
    assert main(["clean", str(a), str(b), "-o", str(tmp_path / "c.xlsx")]) == 0
