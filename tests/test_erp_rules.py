"""Rules that belong to one ERP or to one kind of master data."""
import pandas as pd
import pytest

import squid
from squid import reference as ref
from squid import standardize as s
from squid.cli import main
from squid.duplicates import find_duplicates
from squid.schemas import get_schema

CUSTOMER = {"customer_id": "C1", "name": "Acme Foods", "country": "PK", "currency": "PKR", "customer_group": "RETAIL"}
ITEM = {"item_id": "100", "description": "Chair", "uom": "EA", "item_type": "Stock", "category": "FURN"}
ACCOUNT = ("account_code", "account_name", "account_type", "parent_account", "opening_balance")


def clean(sheet, *rows):
    return squid.clean({sheet: pd.DataFrame(list(rows))})


def chart(*rows):
    return clean("Chart of accounts", *(dict(zip(ACCOUNT, r)) for r in rows))


def check(cp, name):
    return next((c for c in cp.checks if c.name.startswith(name)), None)


def output(res, target, entity, **options):
    conv = squid.convert(res, target, **options)
    assert conv.passed, conv.summary()
    return conv[entity].output


# ---------------------------------------------------------------- active and blocked
def test_active_and_blocked_customers_load_in_business_central():
    res = clean("Customers", {**CUSTOMER, "active": "Y"}, {**CUSTOMER, "customer_id": "C2", "name": "Zed", "active": "N"})
    assert output(res, "bc", "customer")["Blocked"].tolist() == ["", "All"]
    assert squid.finalize(squid.convert(res, "bc")).migrated


def test_blocked_column_is_read_the_right_way_round():
    rows = [{**CUSTOMER, "customer_id": f"C{i}", "name": n, "Blocked": b}
            for i, (n, b) in enumerate((("Alpha", "Yes"), ("Bravo", "No"), ("Delta", ""), ("Gamma", "X"), ("Omega", "Ship")))]
    t = clean("Customers", *rows)["customer"]
    assert t.clean["status"].tolist() == [False, True, True, False, "Ship"]
    assert (t.changes["step"].str.contains("opposite of active")).sum() == 5


# ---------------------------------------------------------------- currency
def test_own_currency_is_blank_in_business_central():
    res = clean("Customers", CUSTOMER, {**CUSTOMER, "customer_id": "C2", "name": "Zed", "currency": "USD"})
    assert output(res, "bc", "customer", company_currency="pkr")["Currency Code"].tolist() == ["", "USD"]
    assert check(squid.convert(res, "bc")["customer"].checkpoint2, "Company currency set").status == "WARN"
    assert output(res, "d365fo", "customer", company_currency="PKR")["SALESCURRENCYCODE"].tolist() == ["PKR", "USD"]
    with pytest.raises(ValueError, match="XXL"):
        squid.convert(res, "bc", company_currency="XXL")


@pytest.mark.parametrize("target", ["bc", "d365fo", "odoo"])
def test_foreign_credit_limits_are_reported(target):
    res = clean("Customers", {**CUSTOMER, "credit_limit": "500"},
                {**CUSTOMER, "customer_id": "C2", "name": "Zed", "currency": "USD", "credit_limit": "900"})
    cp = squid.convert(res, target, company_currency="PKR")["customer"].checkpoint2
    assert "1 belong to records in USD" in check(cp, "Credit limits in company currency").detail
    home = clean("Customers", {**CUSTOMER, "credit_limit": "500"})
    assert check(squid.convert(home, target, company_currency="PKR")["customer"].checkpoint2, "Credit limits") is None


@pytest.mark.parametrize("symbol", ["$", "¥", "Dollar", "Rs"])
def test_shared_currency_symbols_are_not_guessed(symbol):
    assert len(clean("Customers", {**CUSTOMER, "currency": symbol})["customer"].rejected) == 1


# ---------------------------------------------------------------- countries
@pytest.mark.parametrize("raw,expected", [
    ("Ghana", "GH"), ("Namibia", "NA"), ("NAM", "NA"), ("Côte d'Ivoire", "CI"), ("Trinidad and Tobago", "TT"),
    ("The Gambia", "GM"), ("Türkiye", "TR"), ("Macau", "MO"), ("PRC", "CN"), ("DR Congo", "CD"), ("Congo", "CONGO")])
def test_country_names(raw, expected):
    assert s.std_country(raw) == expected


def test_every_country_has_an_iso3_code_and_china_is_chn():
    assert len(ref.ISO_COUNTRIES) == len(set(ref.ISO2_TO_ISO3.values())) == 249
    out = output(clean("Customers", {**CUSTOMER, "country": "China"}), "d365fo", "customer")
    assert out["ADDRESSCOUNTRYREGIONID"][0] == "CHN"


def test_namibia_survives_and_na_is_questioned(tmp_path):
    res = clean("Customers", {**CUSTOMER, "country": "Namibia"}, {**CUSTOMER, "customer_id": "C2", "name": "Zed", "country": "NA"})
    t = res["customer"]
    assert t.clean["country"].tolist() == ["NA"]
    assert "may mean Namibia" in t.rejected["_squid_reasons"][0]
    res.save(tmp_path / "c.xlsx")
    assert output(tmp_path / "c.xlsx", "d365fo", "customer")["ADDRESSCOUNTRYREGIONID"].tolist() == ["NAM"]


# ---------------------------------------------------------------- weights
def test_weights_are_converted_to_kilograms():
    rows = [{**ITEM, "item_id": str(i), "description": d, "weight": w, "weight_uom": u} for i, (d, w, u) in
            enumerate((("Bolt", "500", "gm"), ("Chair", "2", "KG"), ("Beam", "1.5", "tonne"), ("Dumbbell", "10", "lbs")))]
    res = clean("Items", *rows)
    assert output(res, "odoo", "item")["weight"].tolist() == pytest.approx([0.5, 2, 1500, 4.5359237])
    assert squid.finalize(squid.convert(res, "odoo")).migrated


def test_unknown_weight_units_are_not_ignored(tmp_path):
    t = clean("Items", {**ITEM, "weight": "2", "weight_uom": "BOX"}, {**ITEM, "item_id": "2", "description": "Desk", "weight": "3"})["item"]
    assert "BOX is not a unit of weight" in t.rejected["_squid_reasons"][0]
    assert check(t.checkpoint1, "Weight units known").status == "WARN"
    pd.DataFrame([{**ITEM, "item_type": "Inventory", "weight": 500, "weight_uom": "G"}]).to_csv(tmp_path / "item.csv", index=False)
    assert not squid.convert(tmp_path / "item.csv", "bc").passed


# ---------------------------------------------------------------- chart of accounts
CHART = chart(("1000", "Assets", "Asset", "", "0"), ("1100", "Bank", "Asset", "1000", "700"),
              ("1110", "Bank Lahore", "Asset", "1100", "300"), ("3000", "Capital", "Equity", "", "-1000"))


def test_business_central_hierarchy():
    out = output(CHART, "bc", "coa")
    assert "Totaling" not in out.columns
    assert out["Indentation"].tolist() == [0, 1, 2, 0]
    assert out["Account Type"].tolist() == ["Heading", "Posting", "Posting", "Posting"]   # 1100 carries a balance


def test_heading_with_a_balance_is_blocked(tmp_path):
    df = CHART["coa"].output_frame()
    df.loc[df["account_code"] == "1000", "opening_balance"] = 5.0
    df.to_csv(tmp_path / "coa.csv", index=False)
    cp = squid.convert(tmp_path / "coa.csv", "bc")["coa"].checkpoint2
    assert not cp.passed and "1000" in check(cp, "Heading accounts have no balance").detail


def test_odoo_reports_heading_accounts():
    conv = squid.convert(CHART, "odoo")
    assert "group_id" not in conv["coa"].output.columns
    assert "1000" in check(conv["coa"].checkpoint2, "Heading accounts").detail


def test_account_loops_are_held_back():
    t = chart(("1000", "Assets", "Asset", "1200", "0"), ("1100", "Bank", "Asset", "1000", "0"),
              ("1200", "Stock", "Asset", "1100", "0"), ("1300", "Till", "Asset", "1200", "0"))["coa"]
    assert t.clean["account_code"].tolist() == ["1300"]        # hangs off the loop but is not part of it
    assert "1000 > 1200 > 1100 > 1000" in t.rejected["_squid_reasons"][0]
    assert "1300" in check(t.checkpoint1, "Parent accounts available").detail


def test_parent_codes_are_written_like_account_codes():
    t = chart(("10 00", "Assets", "Asset", "", "0"), ("1100", "Bank", "Asset", "10 00", "0"))["coa"]
    assert t.clean["parent_account"].tolist()[1] == "1000"


# ---------------------------------------------------------------- items
def test_odoo_product_type_fields():
    res = clean("Items", ITEM, {**ITEM, "item_id": "2", "description": "Repair", "item_type": "Service"},
                {**ITEM, "item_id": "3", "description": "Gloves", "item_type": "Consumable"})
    out = output(res, "odoo", "item")
    assert out["type"].tolist() == ["consu", "service", "consu"]
    assert out["is_storable"].tolist() == [True, False, False]
    assert not {"detailed_type", "uom_po_id"} & set(out.columns)


def test_d365_services_do_not_get_a_stocked_model_group():
    res = clean("Items", ITEM, {**ITEM, "item_id": "2", "description": "Repair", "item_type": "Service"})
    assert output(res, "d365fo", "item")["ITEMMODELGROUPID"].tolist() == ["FIFO", "SERVICE"]


def test_goods_named_after_a_service_stay_goods():
    names = ["Support bracket", "Delivery box", "Installation Service", "Office Cleaning"]
    rows = [{"item_id": str(i), "description": n, "uom": "HR" if i == 3 else "EA"} for i, n in enumerate(names)]
    t = clean("Items", *rows)["item"]
    assert t.clean["item_type"].tolist() == ["Inventory", "Inventory", "Service", "Service"]
    assert "SERVICE" not in t.clean["category"].tolist()[:2]
    assert check(t.checkpoint1, "Item types filled in").status == "WARN"


# ---------------------------------------------------------------- value maps, setup codes, lengths
def test_value_map_can_fix_countries_units_and_defaults():
    maps = {"customer": {"ADDRESSCOUNTRYREGIONID": {"PK": "PK-1"}, "PARTYTYPE": {"*": "Person"}},
            "item": {"INVENTORYUNITSYMBOL": {"ea": "nos"}, "ITEMMODELGROUPID": {"*": "WAVG"}}}
    res = squid.clean({"Customers": pd.DataFrame([CUSTOMER]), "Items": pd.DataFrame([ITEM])})
    conv = squid.convert(res, "d365fo", value_maps=maps)
    c, i = conv["customer"].output.iloc[0], conv["item"].output.iloc[0]
    assert conv.passed and (c["ADDRESSCOUNTRYREGIONID"], c["PARTYTYPE"]) == ("PK-1", "Person")
    assert (i["INVENTORYUNITSYMBOL"], i["PURCHASEUNITSYMBOL"], i["ITEMMODELGROUPID"]) == ("nos", "ea", "WAVG")


def test_business_central_posting_groups():
    res = clean("Items", ITEM, {**ITEM, "item_id": "2", "description": "Repair", "item_type": "Service"})
    warned = check(squid.convert(res, "bc")["item"].checkpoint2, "Setup codes supplied")
    assert warned.status == "WARN" and "Inventory Posting Group (1)" in warned.detail
    maps = {"item": {"Gen. Prod. Posting Group": {"FURN": "RETAIL"}, "VAT Prod. Posting Group": {"*": "STD"},
                     "Inventory Posting Group": {"*": "RESALE"}}}
    conv = squid.convert(res, "bc", value_maps=maps)
    out = conv["item"].output
    assert out["Gen. Prod. Posting Group"].tolist() == ["RETAIL", "RETAIL"]
    assert out["Inventory Posting Group"][0] == "RESALE" and s.is_blank(out["Inventory Posting Group"][1])
    assert check(conv["item"].checkpoint2, "Setup codes supplied") is None


@pytest.mark.parametrize("field,value,target", [
    ("email", "accounts.payable.department." + "x" * 60 + "@example.com", "bc"),
    ("tax_id", "PK-12345678901234567890", "bc"), ("state", "Khyber Pakhtunkhwa", "d365fo")])
def test_codes_and_emails_are_never_cut(field, value, target):
    conv = squid.convert(clean("Customers", {**CUSTOMER, field: value}), target)
    assert not conv.passed and "longer than" in check(conv["customer"].checkpoint2, "Field lengths").detail


# ---------------------------------------------------------------- duplicates
def pairs(entity, rows):
    df = pd.DataFrame(rows).assign(_squid_row=range(2, len(rows) + 2))
    return len(find_duplicates(df, get_schema(entity)))


def test_duplicates_ignore_tax_id_punctuation_and_read_any_script():
    assert pairs("customer", [{**CUSTOMER, "tax_id": "PK-123.4567"}, {**CUSTOMER, "customer_id": "C2", "name": "Zed", "tax_id": "PK 1234567"}]) == 1
    assert pairs("customer", [{**CUSTOMER, "name": "شركة النور"}, {**CUSTOMER, "customer_id": "C2", "name": "شركة النور"}]) == 1
    assert pairs("customer", [{**CUSTOMER, "name": "شركة النور"}, {**CUSTOMER, "customer_id": "C2", "name": "شركة الأمل"}]) == 0


def test_cli_company_currency(tmp_path):
    src = tmp_path / "customers.csv"
    pd.DataFrame([CUSTOMER]).to_csv(src, index=False)
    assert main(["run", str(src), "-t", "bc", "-o", str(tmp_path / "out"), "--company-currency", "PKR", "--archive", "none"]) == 0
    assert main(["run", str(src), "-t", "bc", "-o", str(tmp_path / "x"), "--company-currency", "ZZZ"]) == 1
