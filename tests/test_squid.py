import sqlite3
import zipfile
from pathlib import Path

import pandas as pd
import pytest

import squid
from squid.classification import coa_parent
from squid.duplicates import find_duplicates, name_key
from squid.schemas import detect_entity, get_schema
from squid import standardize as s

SAMPLES = Path(__file__).resolve().parents[1] / "samples"
XLSX = SAMPLES / "legacy_master_data.xlsx"


@pytest.fixture(scope="module", autouse=True)
def samples():
    if not XLSX.exists():
        import runpy
        runpy.run_path(str(SAMPLES / "make_samples.py"), run_name="__main__")


@pytest.fixture(scope="module")
def cleaned():
    return squid.clean(XLSX, home_country="PK")


# ---------------------------------------------------------------- standardisation
@pytest.mark.parametrize("raw,expected", [
    ("Pakistan", "PK"), ("usa", "US"), ("U.S.A.", "US"), ("GBR", "GB"), ("de", "DE"), ("Narnia", "NARNIA")])
def test_country(raw, expected):
    assert s.std_country(raw) == expected


@pytest.mark.parametrize("raw,expected", [("us$", "USD"), ("€", "EUR"), ("pkr", "PKR"), ("Rs", "RS")])
def test_currency_never_guesses_ambiguous(raw, expected):
    assert s.std_currency(raw) == expected


@pytest.mark.parametrize("raw,expected", [("pcs", "EA"), ("Kgs", "KG"), ("ltr", "L"), ("hrs", "HR"), ("box", "BOX")])
def test_uom(raw, expected):
    assert s.std_uom(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("1,234.50", 1234.5), ("1.234,50", 1234.5), ("(5,000)", -5000.0), ("$ 99", 99.0), ("12-", -12.0),
    ("1,10", 1.1), ("abc", "abc")])
def test_numbers(raw, expected):
    assert s.parse_number(raw) == expected


def test_names_and_codes():
    assert s.std_name("ACME TRADING LIMITED") == "Acme Trading Ltd"
    assert s.std_name("Initech  Pvt. Ltd.") == "Initech Pvt Ltd"
    assert s.std_id(" c001 ") == "C001"
    assert s.std_id("123.0") == "123"          # Excel number artefact
    assert s.std_phone("+1 (217) 555-0100") == "+12175550100"
    assert s.std_email(" AP@Globex.com ") == "ap@globex.com"
    assert s.std_account_type("Current Asset") == "Asset"
    assert s.is_blank("N/A") and s.is_blank(None) and not s.is_blank("0")


# ---------------------------------------------------------------- detection, duplicates, classification
def test_detect_entity_from_foreign_headers():
    assert detect_entity(["LIFNR", "NAME1", "LAND1", "WAERS"])[0] == "vendor"
    assert detect_entity(["SKU", "Item Desc", "Unit"])[0] == "item"
    assert detect_entity(["GL Account", "Account Description"])[0] == "coa"
    assert detect_entity(["foo", "bar"])[0] is None


def test_fuzzy_and_attribute_duplicates():
    df = pd.DataFrame({"_squid_row": [2, 3, 4], "customer_id": ["A", "B", "C"],
                       "name": ["Globex Corp", "Glob ex Corporation", "Hooli"],
                       "tax_id": [None, None, None], "email": ["x@a.com", None, "x@a.com"]})
    d = find_duplicates(df, get_schema("customer"))
    assert {(r.row_a, r.row_b) for r in d.itertuples()} == {(2, 3), (2, 4)}
    assert name_key("The Globex Corporation Ltd") == "globex"


def test_coa_parent():
    codes = {"1000", "1100", "1110"}
    assert coa_parent("1110", codes) == "1100"
    assert coa_parent("1200", codes) == "1000"
    assert coa_parent("1000", codes) is None


# ---------------------------------------------------------------- Stage 1
def test_stage1_reconciles_and_holds_back(cleaned):
    assert cleaned.passed
    cust = cleaned["customer"]
    m = cust.manifest
    assert m["raw_rows"] == m["clean_rows"] + m["rejected_rows"] + m["merged_rows"] + m["exact_duplicates_removed"]
    assert set(cust.rejected["customer_id"]) == {"C005", "C007", "C010"}   # blank name, "Rs", Narnia
    assert not cust.clean["customer_id"].duplicated().any()
    assert cust.score_after["overall"] > cust.score_before["overall"]
    # merged survivor kept the most complete record
    acme = cust.clean.set_index("customer_id").loc["C001"]
    assert acme["credit_limit"] == 500000.0 and acme["_squid_merged_from"]


def test_classification_fills_blanks_only(cleaned):
    items = cleaned["item"].clean.set_index("item_id")
    assert items.loc["00123", "category"] == "ELEC"          # inferred
    assert items.loc["00124", "category"] == "STATIONERY"    # from source
    assert items.loc["00126", "item_type"] == "Service"
    coa = cleaned["coa"].clean.set_index("account_code")
    assert coa.loc["6100", "account_type"] == "Expense"
    assert coa.loc["1110", "parent_account"] == "1100"


def test_missing_required_columns_fail_checkpoint1():
    res = squid.clean(pd.DataFrame({"customer_name": ["A"], "city": ["X"], "customer_no": ["1"]}))
    t = res["customer"]
    assert not res.passed and not t.passed
    assert any("country" in c.detail for c in t.checkpoint1.failures)
    with pytest.raises(squid.CheckpointError):
        squid.convert(res, "odoo")


# ---------------------------------------------------------------- Stage 2
@pytest.mark.parametrize("target", ["bc", "odoo"])
def test_full_pipeline_passes(cleaned, target):
    conv = squid.finalize(squid.convert(cleaned, target))
    assert conv.passed and conv.migrated and conv.fingerprint
    for t in conv.tables.values():
        assert len(t.output) == len(t.source)


def test_checkpoint2_blocks_until_value_map(cleaned):
    conv = squid.convert(cleaned, "infor")
    assert not conv.passed
    squid.finalize(conv)
    assert "customer" in conv.held_back and not conv.migrated and conv["customer"].checkpoint3 is None
    maps = squid.load_value_maps(SAMPLES / "infor_value_map.csv")
    conv = squid.finalize(squid.convert(cleaned, "infor", value_maps=maps))
    assert conv.migrated
    assert set(conv["customer"].output["TEPY"]) <= {"030", "045", "060"}


def test_totals_reconcile_including_split_columns(cleaned):
    conv = squid.finalize(squid.convert(cleaned, "odoo"))
    out = conv["coa"].output
    src_total = sum(v for v in conv["coa"].source["opening_balance"] if isinstance(v, float))
    assert abs((out["opening_debit"].fillna(0) - out["opening_credit"].fillna(0)).sum() - src_total) < 0.01
    assert any(c.name.startswith("Totals match") and c.passed for c in conv["coa"].checkpoint3.checks)


def test_d365_converts_country_to_iso3(cleaned):
    maps = squid.load_value_maps(SAMPLES / "d365_value_map.csv")
    conv = squid.convert(cleaned, "d365fo", value_maps=maps)
    assert conv.passed
    assert set(conv["customer"].output["ADDRESSCOUNTRYREGIONID"]) <= {"PAK", "USA", "ARE", "DEU"}


@pytest.mark.parametrize("fmt", ["xlsx", "csv", "db"])
def test_stage1_file_roundtrip(cleaned, tmp_path, fmt):
    files = cleaned.save(tmp_path / "clean", fmt)
    src = files[0] if fmt != "csv" else tmp_path / "clean" / "customer.csv"
    conv = squid.finalize(squid.convert(src, "bc"))
    assert conv.migrated
    if fmt != "csv":   # the manifest travels with the file, so CP3 reconciles to the raw source
        assert "source 12" in conv["customer"].checkpoint3.checks[0].detail


def test_export_writes_everything(cleaned, tmp_path):
    conv = squid.finalize(squid.convert(cleaned, "odoo"))
    res = conv.export(tmp_path, archive="zip")
    assert res["pdf_report"].read_bytes()[:4] == b"%PDF"
    assert res["erp_excel"].exists() and len(res["csv"]) == 5
    with zipfile.ZipFile(res["archive"]) as z:
        assert len(z.namelist()) == len(res["files"])


def test_database_input(tmp_path):
    db = tmp_path / "legacy.db"
    with sqlite3.connect(str(db)) as con:
        pd.DataFrame({"cust_no": ["1", "2"], "customer_name": ["A Co", "B Co"], "country": ["PK", "US"],
                      "currency": ["PKR", "USD"]}).to_sql("customers", con, index=False)
    res = squid.clean(db)
    assert res.passed and res["customer"].manifest["clean_rows"] == 2


def test_cli_run(tmp_path):
    from squid.cli import main
    code = main(["run", str(XLSX), "-t", "bc", "-o", str(tmp_path), "--archive", "zip"])
    assert code == 0
    assert list(tmp_path.glob("*.zip")) and list(tmp_path.glob("validation_report_*.pdf"))
