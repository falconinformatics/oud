"""Wrong or lost data must never reach the ERP with every checkpoint green."""
import zipfile

import pandas as pd
import pytest

import squid
from squid import standardize as s
from squid.export import csv_names

CUSTOMER = {"customer_id": "C1", "name": "Acme Foods", "country": "PK", "currency": "PKR", "customer_group": "RETAIL"}
ITEM = {"item_id": "100", "description": "Chair", "uom": "EA", "item_type": "Stock", "category": "FURN"}


def clean(sheet, rows):
    return squid.clean({sheet: pd.DataFrame(rows)})


def customers(*changes):
    return clean("Customers", [{**CUSTOMER, **c} for c in changes])


def chart(*rows):
    cols = ["account_code", "account_name", "account_type", "opening_balance"]
    return clean("Chart of accounts", [dict(zip(cols, r)) for r in rows])


def check(cp, name):
    return next(c for c in cp.checks if c.name.startswith(name))


# ---------------------------------------------------------------- amounts
@pytest.mark.parametrize("raw,expected", [
    ("Rs. 500", 500.0), ("Rs.1,500", 1500.0), ("Rs. 1,500.50", 1500.5), ("Rs. 1,500/-", 1500.0), ("500/-", 500.0),
    ("PKR 1,500", 1500.0), ("1,500 PKR", 1500.0), ("US$ 99", 99.0), ("(Rs. 5,000)", -5000.0), ("Rs. (5,000)", -5000.0),
    ("-500", -500.0), ("500-", -500.0), ("0,125", 0.125), ("2,50", 2.5), ("1,50,000", 150000.0),
    ("1,50,000.75", 150000.75), ("1.500.000", 1500000.0), ("1.500.000,25", 1500000.25), ("1.5E+05", 150000.0),
    ("1 234 567,89", 1234567.89), ("1'234.50", 1234.5), ("12,345", 12345.0), ("0", 0.0), (".5", 0.5)])
def test_amounts_are_read_correctly(raw, expected):
    assert s.parse_number(raw) == pytest.approx(expected)


@pytest.mark.parametrize("raw", ["500 Cr", "2 lakh", "5 million", "1.5k", "500 g", "10%", "1,23,45", "1234,567",
                                 "1.2.3", "(-500)", "12/5", "1,234.50,00"])
def test_unclear_amounts_are_not_guessed(raw):
    assert s.parse_number(raw) == raw


@pytest.mark.parametrize("raw,expected", [
    ("500 Cr", -500.0), ("1,500.00 CR", -1500.0), ("500Cr.", -500.0), ("Cr 500", -500.0), ("Rs. 500/- Cr", -500.0),
    ("500 Dr", 500.0), ("Dr. 1,500", 1500.0), ("(500)", -500.0), ("0 Cr", 0.0), ("(500) Cr", "(500) Cr")])
def test_ledger_balances_keep_their_side(raw, expected):
    assert s.parse_balance(raw) == expected


def test_unreadable_amount_is_held_back_with_the_reason():
    t = customers({"credit_limit": "2 lakh"}, {"customer_id": "C2", "name": "Zed", "credit_limit": "100"})["customer"]
    assert t.clean["customer_id"].tolist() == ["C2"]
    assert "credit_limit is not a readable number: 2 lakh" in t.rejected["_squid_reasons"][0]
    assert "1 unreadable" in check(t.checkpoint1, "Source total accounted for: credit_limit").detail


def test_text_amount_in_an_edited_clean_file_fails_checkpoint2(tmp_path):
    p = tmp_path / "customer.csv"
    pd.DataFrame([{**CUSTOMER, "credit_limit": "2 lakh"}]).to_csv(p, index=False)
    conv = squid.convert(p, "odoo")
    assert not conv.passed
    assert "credit_limit" in check(conv["customer"].checkpoint2, "Codes and units").detail


# ---------------------------------------------------------------- opening balances and control totals
def test_accounts_sharing_a_code_keep_both_balances_and_block():
    res = chart(("1010", "Cash", "Asset", "1000"), ("1010", "Cash", "Asset", "500"),
                ("2010", "Payables", "Liability", "-1500"))
    t = res["coa"]
    assert len(t.rejected) == 2 and t.manifest["merged_rows"] == 0
    assert not res.passed                     # the source balanced, the clean data does not
    assert "out by -1,500.00" in check(t.checkpoint1, "Opening balances still balance").detail


def test_held_back_account_that_breaks_the_balance_blocks():
    res = chart(("1010", "Bank", "Asset", "700"), ("3010", "", "Equity", "-700"))
    assert not res.passed
    with pytest.raises(squid.CheckpointError):
        squid.convert(res, "odoo")


def test_unreadable_opening_balance_blocks():
    assert not chart(("1010", "Bank", "Asset", "2 lakh"), ("3010", "Capital", "Equity", "-700")).passed


def test_balanced_ledger_with_dr_and_cr_passes():
    res = chart(("1010", "Bank", "Asset", "700 Dr"), ("3010", "Capital", "Equity", "700 Cr"))
    out = squid.finalize(squid.convert(res, "odoo"))["coa"].output
    assert out["opening_debit"].tolist() == [700.0, 0.0] and out["opening_credit"].tolist() == [0.0, 700.0]


def test_a_ledger_that_never_balanced_is_reported():
    res = chart(("1010", "Bank", "Asset", "700"), ("3010", "Capital", "Equity", "-600"))
    assert res.passed
    assert check(res["coa"].checkpoint1, "Opening balances add to zero").status == "WARN"


def test_totals_tie_back_to_the_original_file():
    res = customers({"credit_limit": "100"}, {"credit_limit": "100"},                       # exact duplicate
                    {"customer_id": "C2", "name": "Zed", "credit_limit": "40"},
                    {"customer_id": "C2", "name": "ZED LTD", "credit_limit": "30"},          # merged
                    {"customer_id": "C3", "name": "", "credit_limit": "7"})                 # held back
    m = res["customer"].manifest
    assert (m["source_totals"]["credit_limit"], m["totals"]["credit_limit"]) == (277.0, 140.0)
    assert (m["rejected_totals"]["credit_limit"], m["duplicate_totals"]["credit_limit"]) == (7.0, 130.0)
    conv = squid.finalize(squid.convert(res, "odoo"))
    final = check(conv["customer"].checkpoint3, "Original file total: credit_limit")
    assert conv.migrated and "original 277.00 = output 140.00" in final.detail


# ---------------------------------------------------------------- records sharing a code
@pytest.mark.parametrize("a,b", [
    ({"name": "Acme Foods"}, {"name": "Globex Steel", "email": "ap@globex.com"}),
    ({"name": "Acme", "tax_id": "PK-1"}, {"name": "Acme", "tax_id": "PK-2"}),
    ({"name": "شركة النور"}, {"name": "شركة الأمل"}),
    ({"customer_id": "10 1", "name": "Acme"}, {"customer_id": "101", "name": "Globex"})])
def test_different_records_are_never_merged(a, b):
    t = customers(a, b)["customer"]
    assert len(t.clean) == 0 and len(t.rejected) == 2
    assert t.rejected["_squid_reasons"].str.contains("shared by records that are not the same").all()
    assert t.changes["step"].str.contains("not merged, different").any()


@pytest.mark.parametrize("a,b", [
    ({"name": "ACME FOODS LIMITED"}, {"name": "Acme Foods Ltd", "city": "Lahore"}),
    ({"name": "Acme", "tax_id": "PK-1234567"}, {"name": "Acme Foods Intl", "tax_id": "PK1234567"}),
    ({"name": "شركة النور"}, {"name": "شركة النور", "city": "Lahore"})])
def test_the_same_record_is_still_merged(a, b):
    t = customers(a, b)["customer"]
    assert len(t.clean) == 1 and t.manifest["merged_rows"] == 1


def test_items_that_differ_by_size_are_not_merged():
    t = clean("Items", [{**ITEM, "description": "Steel pipe 15mm"}, {**ITEM, "description": "Steel pipe 22mm"}])["item"]
    assert len(t.clean) == 0 and len(t.rejected) == 2


# ---------------------------------------------------------------- account types
@pytest.mark.parametrize("raw,expected", [
    ("Prepaid Expenses", "Asset"), ("Accrued Expenses", "Liability"), ("Deferred Income", "Liability"),
    ("Income Tax Payable", "Liability"), ("Sales Tax Payable", "Liability"), ("Bank Loan", "Liability"),
    ("Bank Overdraft", "Liability"), ("Accounts Receivable", "Asset"), ("Accumulated Depreciation", "Asset"),
    ("Non-Current Assets", "Asset"), ("Administrative Expenses", "Expense"), ("Interest Income", "Revenue"),
    ("Cost of Goods Sold", "Expense"), ("Bank", "Asset")])
def test_account_types(raw, expected):
    assert s.std_account_type(raw) == expected


@pytest.mark.parametrize("raw", ["E", "Provision for Expenses", "Deferred Tax Expense", "Sales Clearing", "Suspense"])
def test_unclear_account_types_are_not_guessed(raw):
    assert s.std_account_type(raw) == raw


# ---------------------------------------------------------------- files and number clashes
def two_customer_sheets(second_id):
    return squid.clean({"Customers PK": pd.DataFrame([CUSTOMER]),
                        "Customers UAE": pd.DataFrame([{**CUSTOMER, "customer_id": second_id, "name": "Gulf Steel"}])})


def test_two_sheets_of_one_entity_get_their_own_csv(tmp_path):
    conv = squid.finalize(squid.convert(two_customer_sheets("C2"), "odoo"))
    res = conv.export(tmp_path, archive="zip")
    assert len(set(res["csv"])) == 2
    names = [pd.read_csv(p)["name"].tolist() for p in res["csv"]]
    assert names == [["Acme Foods"], ["Gulf Steel"]]
    with zipfile.ZipFile(res["archive"]) as z:
        assert len(set(z.namelist())) == len(res["files"])
    assert list(csv_names(conv).values()) == [p.name for p in res["csv"]]


def test_same_customer_number_on_two_sheets_blocks():
    conv = squid.convert(two_customer_sheets("C1"), "odoo")
    assert not conv.passed
    assert "C1" in check(conv["customer"].checkpoint2, "Numbers unique across sheets").detail


@pytest.mark.parametrize("target,blocked", [("bc", True), ("infor", True), ("odoo", True), ("d365fo", False)])
def test_item_and_product_with_one_number(target, blocked):
    """F&O keeps products and released products apart; the other ERPs have a single table."""
    res = squid.clean({"Items": pd.DataFrame([ITEM]), "Products": pd.DataFrame([
        {"product_id": "100", "name": "Desk", "base_uom": "EA", "brand": "X", "product_type": "Stock"}])})
    assert squid.convert(res, target).passed is not blocked


def test_customer_and_vendor_may_share_a_number():
    vendor = {"vendor_id": "C1", "name": "Supplies Co", "country": "PK", "currency": "PKR", "vendor_group": "LOCAL"}
    res = squid.clean({"Customers": pd.DataFrame([CUSTOMER]), "Vendors": pd.DataFrame([vendor])})
    assert all(squid.convert(res, t).passed for t in ("bc", "odoo", "infor", "d365fo"))


def test_odoo_external_ids_never_clash():
    res = clean("Items", [{**ITEM, "item_id": i, "description": d} for i, d in
                          (("A-1", "Bolt"), ("A/1", "Washer"), ("A.1", "Gasket"), ("A_1", "Rivet"))])
    conv = squid.convert(res, "odoo")
    ids = conv["item"].output["id"]
    assert conv.passed and ids.is_unique
    assert ids[0] == "squid_item_a_1"         # ordinary codes keep the ID from earlier exports
