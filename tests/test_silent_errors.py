"""Errors that once passed every checkpoint; found with the ERPs' own demo data."""
import pandas as pd
import pytest

import squid
from squid import standardize as s
from squid.reference import ACCOUNT_DETAILS


def clean(sheet, **columns):
    return squid.clean({sheet: pd.DataFrame(columns, dtype=object)})


def output(res, target, entity):
    conv = squid.convert(res, target)
    assert conv.passed, conv.summary()
    assert squid.finalize(conv).migrated
    return conv[entity].output


def check(cp, name):
    return next((c for c in cp.checks if c.name == name), None)


# ---------------------------------------------------------------- cost is not income
@pytest.mark.parametrize("raw", ["Cost of Revenue", "Cost of Revenues", "COST OF REVENUE", "Cost of Sales", "Direct Costs"])
def test_costs_are_expenses(raw):
    assert s.std_account_type(raw) == "Expense"


def test_unknown_costs_are_not_read_as_income():
    assert s.std_account_type("Cost of Deferred Revenue") == "Cost of Deferred Revenue"


# ---------------------------------------------------------------- net and gross weight
@pytest.mark.parametrize("order", [("Gross Weight", "Net Weight"), ("Net Weight", "Gross Weight")])
def test_net_weight_is_used_whatever_the_column_order(order):
    weights = {"Gross Weight": [39.79], "Net Weight": [34.6]}
    res = clean("Item", **{"No.": ["1896-S"], "Description": ["ATHENS Desk"], "Base Unit of Measure": ["PCS"],
                           "Type": ["Inventory"]}, **{c: weights[c] for c in order})
    assert output(res, "bc", "item")["Net Weight"].tolist() == [34.6]
    assert "Gross Weight" in res["item"].unmapped_columns


def test_gross_weight_alone_is_not_loaded_as_net_weight():
    res = clean("Item", **{"No.": ["1"], "Description": ["Desk"], "Unit": ["PCS"], "Gross Weight": [39.79]})
    assert output(res, "bc", "item")["Net Weight"].isna().all()
    assert "Gross Weight" in check(res["item"].checkpoint1, "Unmapped source columns").detail


# ---------------------------------------------------------------- Business Central account types
def bc_chart(**extra):
    return clean("G_L Account", **{
        "No.": ["2100", "2110", "2111", "2120", "2199", "2500"],
        "Name": ["Inventory", "Resale Items", "Resale Items (Interim)", "Finished Goods", "Inventory, Total", "Check"],
        "Account Type": ["Begin-Total", "Posting", "Posting", "Posting", "End-Total", "Total"], **extra})


def test_business_central_account_types_are_kept():
    res = bc_chart(**{"Account Category": ["Assets"] * 6})
    out = output(res, "bc", "coa")
    assert out["Account Type"].tolist() == ["Begin-Total", "Posting", "Posting", "Posting", "End-Total", "Total"]
    assert out["Account Category"].tolist() == ["Assets"] * 6
    assert out["Indentation"].tolist() == [0, 1, 1, 1, 1, 0]       # 2110 is posted to, so 2111 is not below it
    assert "2199, 2500" in check(squid.convert(res, "bc")["coa"].checkpoint2, "Total accounts").detail
    assert "3 heading" in check(squid.convert(res, "d365fo")["coa"].checkpoint2, "Heading accounts").detail


def test_account_types_survive_a_saved_clean_file(tmp_path):
    bc_chart(**{"Account Category": ["Assets"] * 6}).save(tmp_path / "clean.xlsx")
    assert output(tmp_path / "clean.xlsx", "bc", "coa")["Account Type"].tolist()[0] == "Begin-Total"


def test_posting_types_do_not_stand_in_for_a_missing_category():
    res = bc_chart()["coa"]
    assert not res.passed and "account_type" in check(res.checkpoint1, "Required columns present").detail


def test_blank_category_is_held_back_not_guessed():
    res = bc_chart(**{"Account Category": ["Assets"] * 5 + [None]})["coa"]
    assert res.rejected["account_code"].tolist() == ["2500"]


def test_cost_of_goods_sold_category_is_kept():
    res = bc_chart(**{"Account Category": ["Cost of Goods Sold"] * 5 + ["Expense"]})
    assert output(res, "bc", "coa")["Account Category"].tolist() == ["Cost of Goods Sold"] * 5 + ["Expense"]


# ---------------------------------------------------------------- Odoo account types
LABELS = ["Receivable", "Bank and Cash", "Current Assets", "Non-current Assets", "Prepayments", "Fixed Assets", "Payable",
          "Credit Card", "Current Liabilities", "Non-current Liabilities", "Equity", "Current Year Earnings", "Income",
          "Other Income", "Expenses", "Depreciation", "Cost of Revenue"]


@pytest.mark.parametrize("types", [LABELS, list(ACCOUNT_DETAILS)])
def test_odoo_account_types_come_back_unchanged(types, tmp_path):
    res = clean("Chart of accounts", Code=[str(1000 + i) for i in range(17)],
                **{"Account Name": [f"{chr(65 + i) * 4} ledger" for i in range(17)]}, Type=types)
    assert output(res, "odoo", "coa")["account_type"].tolist() == list(ACCOUNT_DETAILS)
    res.save(tmp_path / "clean.xlsx")
    assert output(tmp_path / "clean.xlsx", "odoo", "coa")["account_type"].tolist() == list(ACCOUNT_DETAILS)


def test_basic_account_types_and_value_maps_still_work(tmp_path):
    res = clean("Chart of accounts", Code=["1000", "2000"], **{"Account Name": ["Till", "Tax"]}, Type=["Receivable", "Sales Tax Payable"])
    assert output(res, "odoo", "coa")["account_type"].tolist() == ["asset_receivable", "liability_current"]
    for key in ("Asset", "asset_receivable"):
        conv = squid.convert(res, "odoo", value_maps={"coa": {"account_type": {key: "asset_cash"}}})
        assert conv["coa"].output["account_type"][0] == "asset_cash"
    df = res["coa"].output_frame()
    df.loc[0, "account_type"] = "Expense"       # corrected by hand in the clean file
    df.to_csv(tmp_path / "coa.csv", index=False)
    assert output(tmp_path / "coa.csv", "odoo", "coa")["account_type"][0] == "expense"
