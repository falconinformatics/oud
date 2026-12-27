"""Built-in ERP targets: Dynamics 365 F&O, Business Central, Infor M3 and Odoo.

Field names follow each ERP's standard import route (D365 F&O data entities,
Business Central configuration packages, Infor M3 MI programs, Odoo CSV import).
Constants such as posting groups or model groups are configuration defaults:
check them against the receiving company before loading.
"""
from __future__ import annotations

import hashlib
import re

import pandas as pd

from ..reference import ACCOUNT_DETAILS, ISO2_TO_ISO3, POSTING_TYPES, UOM_CANONICAL
from ..standardize import is_blank
from .base import ERPTarget, TargetEntity, TargetField as F, register_target

BAL = {"Asset": "Balance Sheet", "Liability": "Balance Sheet", "Equity": "Balance Sheet",
       "Revenue": "Income Statement", "Expense": "Income Statement"}


def _ext_id(prefix: str, key: str):
    """Stable external ID per key. Odoo updates the record that has the same ID, so IDs must never clash."""
    def one(k) -> str:
        text = str(k).lower()
        slug = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", text):   # A/1 and A.1 would both read a_1
            slug = f"{slug}_{hashlib.sha256(text.encode('utf-8')).hexdigest()[:8]}".lstrip("_")
        return f"squid_{prefix}_{slug}"

    def fn(df: pd.DataFrame) -> pd.Series:
        return df[key].map(one)
    return fn


def _indentation(df: pd.DataFrame) -> pd.Series:
    """Depth of each account below its top parent."""
    parents = {k: p for k, p in zip(df["account_code"], df["parent_account"]) if not is_blank(p)}
    known = set(df["account_code"])

    def depth(code) -> int:
        seen = set()
        while parents.get(code) in known and code not in seen:
            seen.add(code)
            code = parents[code]
        return len(seen)
    return df["account_code"].map(depth)


def _iso3(v):
    return ISO2_TO_ISO3.get(v)


# --------------------------------------------------------------------------
# Microsoft Dynamics 365 Finance & Operations (Data management entities)
# --------------------------------------------------------------------------

def _d365_party(entity: str, target_name: str, key_col: str, name_col: str, group_col: str,
                cur_col: str, phone_col: str, email_col: str, terms_col: str) -> TargetEntity:
    return TargetEntity(entity, target_name, key_col, [
        F(key_col, f"{entity}_id", "key", True, 20),
        F(name_col, "name", "text", True, 100),
        F("PARTYTYPE" if entity == "customer" else "VENDORPARTYTYPE", kind="const", default="Organization"),
        F(group_col, f"{entity}_group", "code", True, 10),
        F(cur_col, "currency", "code", True, 3),
        F("ADDRESSCOUNTRYREGIONID", "country", "code", True, 10, transform=_iso3,
          note="ISO-3 country/region ID"),
        F("ADDRESSSTREET", "address", "text", max_length=250),
        F("ADDRESSCITY", "city", "text", max_length=60),
        F("ADDRESSSTATEID", "state", "code", max_length=10, note="state/province ID, not its name"),
        F("ADDRESSZIPCODE", "postal_code", "code", max_length=10),
        F(phone_col, "phone", "code", max_length=255),
        F(email_col, "email", "code", max_length=255),
        F(terms_col, "payment_terms", "code", max_length=10),
        F("CREDITLIMIT", "credit_limit", "number", company_currency="amount"),
        F("TAXEXEMPTNUMBER", "tax_id", "code", max_length=20),
        F("ONHOLDSTATUS", "status", "enum", values={True: "No", False: "All"}),
    ], file_stem=target_name.replace(" ", ""))


D365_UOM = {u: u.lower() for u in UOM_CANONICAL}
D365_UOM.update({"PACK": "pck", "CTN": "ctn", "HR": "h", "DAY": "d"})

D365 = register_target(ERPTarget(
    "d365fo", "Microsoft Dynamics 365 F&O",
    {
        "customer": _d365_party("customer", "Customers V3", "CUSTOMERACCOUNT", "ORGANIZATIONNAME",
                                "CUSTOMERGROUPID", "SALESCURRENCYCODE", "PRIMARYCONTACTPHONE",
                                "PRIMARYCONTACTEMAIL", "PAYMENTTERMS"),
        "vendor": _d365_party("vendor", "Vendors V2", "VENDORACCOUNTNUMBER", "VENDORORGANIZATIONNAME",
                              "VENDORGROUPID", "CURRENCYCODE", "PRIMARYPHONENUMBER",
                              "PRIMARYEMAILADDRESS", "PAYMENTTERMSNAME"),
        "item": TargetEntity("item", "Released products V2", "ITEMNUMBER", [
            F("ITEMNUMBER", "item_id", "key", True, 20),
            F("PRODUCTNUMBER", "item_id", "key", True, 20),
            F("PRODUCTNAME", "description", "text", True, 60),
            F("SEARCHNAME", "description", "text", max_length=20),
            F("PRODUCTTYPE", "item_type", "enum", True,
              values={"Inventory": "Item", "Service": "Service", "NonInventory": "Item"}),
            F("PRODUCTSUBTYPE", kind="const", default="Product"),
            F("INVENTORYUNITSYMBOL", "uom", "uom", True, 10),
            F("PURCHASEUNITSYMBOL", "uom", "uom", True, 10),
            F("SALESUNITSYMBOL", "uom", "uom", True, 10),
            F("ITEMGROUPID", "category", "code", max_length=10),
            F("ITEMMODELGROUPID", "item_type", "enum",
              values={"Inventory": "FIFO", "Service": "SERVICE", "NonInventory": "NON-STOCK"},
              note="use your own item model groups; services and non-stock items need one that is not stocked"),
            F("STORAGEDIMENSIONGROUPNAME", kind="const", default="SiteWH"),
            F("TRACKINGDIMENSIONGROUPNAME", kind="const", default="None"),
            F("PURCHASEPRICE", "cost", "number"),
            F("SALESPRICE", "price", "number"),
            F("NETPRODUCTWEIGHT", "weight", "number", consumes=("weight_uom",), note="kilograms"),
        ], file_stem="ReleasedProductsV2"),
        "product": TargetEntity("product", "Products V2", "PRODUCTNUMBER", [
            F("PRODUCTNUMBER", "product_id", "key", True, 20),
            F("PRODUCTNAME", "name", "text", True, 60),
            F("PRODUCTSEARCHNAME", "name", "text", max_length=20),
            F("PRODUCTDESCRIPTION", "description", "text", max_length=1000),
            F("PRODUCTTYPE", "product_type", "enum", True,
              values={"Inventory": "Item", "Service": "Service", "NonInventory": "Item"}),
            F("PRODUCTSUBTYPE", kind="const", default="Product"),
            F("RETAILPRODUCTCATEGORYNAME", "category", "code", max_length=30),
            F("INVENTORYUNITSYMBOL", "base_uom", "uom", True, 10),
            F("NETPRODUCTWEIGHT", "weight", "number", consumes=("weight_uom",), note="kilograms"),
        ], file_stem="ProductsV2"),
        "coa": TargetEntity("coa", "Main accounts", "MAINACCOUNTID", [
            F("MAINACCOUNTID", "account_code", "key", True, 20),
            F("NAME", "account_name", "text", True, 60),
            F("MAINACCOUNTTYPE", "account_type", "enum", True,
              values={"Asset": "Asset", "Liability": "Liability", "Equity": "Equity",
                      "Revenue": "Revenue", "Expense": "Expense"}),
            F("CHARTOFACCOUNTS", kind="const", default="Shared"),
            F("PARENTMAINACCOUNTID", "parent_account", "code", max_length=20),
            F("CURRENCYCODE", "currency", "code", max_length=3),
            F("OPENINGBALANCE", "opening_balance", "number",
              note="load as an opening journal; kept here for reconciliation"),
            F("ISSUSPENDED", "status", "enum", values={True: "No", False: "Yes"}),
        ], file_stem="MainAccounts",
            headings="They are written with their basic type: set Main account type to Total or Reporting in F&O"),
    },
    D365_UOM,
    note="Import through Data management (DMF) using the entity named on each sheet.",
))


# --------------------------------------------------------------------------
# Microsoft Dynamics 365 Business Central (configuration packages)
# --------------------------------------------------------------------------

def _bc_party(entity: str, table: str, group_label: str) -> TargetEntity:
    return TargetEntity(entity, table, "No.", [
        F("No.", f"{entity}_id", "key", True, 20),
        F("Name", "name", "text", True, 100),
        F("Address", "address", "text", max_length=100),
        F("City", "city", "text", max_length=30),
        F("County", "state", "text", max_length=30),
        F("Post Code", "postal_code", "code", max_length=20),
        F("Country/Region Code", "country", "code", True, 10),
        F("Phone No.", "phone", "code", max_length=30),
        F("E-Mail", "email", "code", max_length=80),
        F("Currency Code", "currency", "code", max_length=10, company_currency="blank",
          note="blank means the company's own currency (LCY)"),
        F("Payment Terms Code", "payment_terms", "code", max_length=10),
        F("Credit Limit (LCY)", "credit_limit", "number", company_currency="amount"),
        F(group_label, f"{entity}_group", "code", True, 20),
        F("Gen. Bus. Posting Group", f"{entity}_group", "setup", max_length=20),
        F("VAT Bus. Posting Group", f"{entity}_group", "setup", max_length=20),
        F("VAT Registration No.", "tax_id", "code", max_length=20),
        F("Blocked", "status", "enum", values={True: "", False: "All"}),
    ], file_stem=table.replace(" ", ""))


BC_UOM = dict((u, u) for u in UOM_CANONICAL)
BC_UOM.update({"EA": "PCS", "HR": "HOUR"})
BC_TYPES = {"Inventory": "Inventory", "Service": "Service", "NonInventory": "Non-Inventory"}

BC = register_target(ERPTarget(
    "bc", "Microsoft Dynamics 365 Business Central",
    {
        "customer": _bc_party("customer", "Customer", "Customer Posting Group"),
        "vendor": _bc_party("vendor", "Vendor", "Vendor Posting Group"),
        "item": TargetEntity("item", "Item", "No.", [
            F("No.", "item_id", "key", True, 20),
            F("Description", "description", "text", True, 100),
            F("Type", "item_type", "enum", True, values=BC_TYPES),
            F("Base Unit of Measure", "uom", "uom", True, 10),
            F("Item Category Code", "category", "code", max_length=20),
            F("Gen. Prod. Posting Group", "category", "setup", max_length=20),
            F("VAT Prod. Posting Group", "category", "setup", max_length=20),
            F("Inventory Posting Group", "item_type", "setup", max_length=20, only_for=("Inventory",)),
            F("Unit Cost", "cost", "number"),
            F("Unit Price", "price", "number"),
            F("GTIN", "barcode", "code", max_length=14),
            F("Net Weight", "weight", "number", consumes=("weight_uom",), note="kilograms"),
            F("Blocked", "status", "enum", values={True: "No", False: "Yes"}),
        ], file_stem="Item"),
        "product": TargetEntity("product", "Item", "No.", [
            F("No.", "product_id", "key", True, 20),
            F("Description", "name", "text", True, 100),
            F("Description 2", "description", "text", max_length=50),
            F("Type", "product_type", "enum", True, values=BC_TYPES),
            F("Base Unit of Measure", "base_uom", "uom", True, 10),
            F("Item Category Code", "category", "code", max_length=20),
            F("Gen. Prod. Posting Group", "category", "setup", max_length=20),
            F("VAT Prod. Posting Group", "category", "setup", max_length=20),
            F("Inventory Posting Group", "product_type", "setup", max_length=20, only_for=("Inventory",)),
            F("Net Weight", "weight", "number", consumes=("weight_uom",), note="kilograms"),
            F("Blocked", "status", "enum", values={True: "No", False: "Yes"}),
        ], file_stem="Item_Products", note="Business Central has no separate product master; products load as items."),
        "coa": TargetEntity("coa", "G-L Account", "No.", [
            F("No.", "account_code", "key", True, 20),
            F("Name", "account_name", "text", True, 100),
            F("Account Type", "posting", "enum", True, values={v: v for v in POSTING_TYPES.values()},
              consumes=("posting_type",)),
            F("Income/Balance", "account_type", "enum", True, values=BAL),
            F("Account Category", "account_type", "enum", True, detail="account_subtype",
              values={"expense_direct_cost": "Cost of Goods Sold", "Asset": "Assets", "Liability": "Liabilities", "Equity": "Equity",
                      "Revenue": "Income", "Expense": "Expense"}),
            F("Indentation", kind="computed", fn=_indentation, consumes=("account_code", "parent_account"),
              note="shows the hierarchy; Business Central has no parent account field"),
            F("Opening Balance", "opening_balance", "number", note="post through a general journal"),
            F("Blocked", "status", "enum", values={True: "No", False: "Yes"}),
        ], file_stem="GLAccount",
            totals="Run Indent Chart of Accounts after loading to fill Totaling for End-Total accounts, "
                   "and enter it by hand for Total accounts"),
    },
    BC_UOM,
    note="Import through Configuration Packages (or Edit in Excel) using the table named on each sheet.",
))


# --------------------------------------------------------------------------
# Infor M3 (MI programs CRS610 / CRS620 / MMS001 / CRS630)
# --------------------------------------------------------------------------

INFOR_UOM = dict((u, u[:3]) for u in UOM_CANONICAL)
INFOR_UOM.update({"PACK": "PK", "ROLL": "RL", "PAIR": "PR", "EA": "EA"})
INFOR_TYPES = {"Inventory": "STK", "Service": "SRV", "NonInventory": "NST"}


def _infor_party(entity: str, prog: str, key: str, name: str, group: str) -> TargetEntity:
    return TargetEntity(entity, prog, key, [
        F(key, f"{entity}_id", "key", True, 10),
        F(name, "name", "text", True, 36),
        F("CUA1", "address", "text", max_length=36),
        F("TOWN", "city", "text", max_length=20),
        F("ECAR", "state", "code", max_length=10),
        F("PONO", "postal_code", "code", max_length=10),
        F("CSCD", "country", "code", True, 3),
        F("PHNO", "phone", "code", max_length=16),
        F("MAIL", "email", "code", max_length=60),
        F("CUCD", "currency", "code", True, 3),
        F("TEPY", "payment_terms", "code", max_length=3),
        F("CRL1", "credit_limit", "number", note="check which currency your M3 company holds credit limits in"),
        F(group, f"{entity}_group", "code", max_length=10),
        F("VRNO", "tax_id", "code", max_length=16),
        F("STAT", "status", "enum", values={True: "20", False: "90"}),
    ], file_stem=prog.split(" ")[0])


INFOR = register_target(ERPTarget(
    "infor", "Infor M3",
    {
        "customer": _infor_party("customer", "CRS610 Customer", "CUNO", "CUNM", "CUCL"),
        "vendor": _infor_party("vendor", "CRS620 Supplier", "SUNO", "SUNM", "SUCL"),
        "item": TargetEntity("item", "MMS001 Item", "ITNO", [
            F("ITNO", "item_id", "key", True, 15),
            F("ITDS", "description", "text", True, 30),
            F("FUDS", "description", "text", max_length=60),
            F("UNMS", "uom", "uom", True, 3),
            F("ITTY", "item_type", "enum", True, values=INFOR_TYPES),
            F("ITCL", "category", "code", max_length=10),
            F("UCOS", "cost", "number"),
            F("SAPR", "price", "number"),
            F("EANC", "barcode", "code", max_length=20),
            F("NEWE", "weight", "number", consumes=("weight_uom",), note="kilograms"),
            F("STAT", "status", "enum", values={True: "20", False: "90"}),
        ], file_stem="MMS001", table="MMS001"),
        "product": TargetEntity("product", "MMS001 Product", "ITNO", [
            F("ITNO", "product_id", "key", True, 15),
            F("ITDS", "name", "text", True, 30),
            F("FUDS", "description", "text", max_length=60),
            F("UNMS", "base_uom", "uom", True, 3),
            F("ITTY", "product_type", "enum", True, values=INFOR_TYPES),
            F("ITCL", "category", "code", max_length=10),
            F("BUAR", "brand", "code", max_length=10),
            F("NEWE", "weight", "number", consumes=("weight_uom",), note="kilograms"),
            F("STAT", "status", "enum", values={True: "20", False: "90"}),
        ], file_stem="MMS001_Products", table="MMS001"),
        "coa": TargetEntity("coa", "CRS630 Accounting identity", "AITM", [
            F("AITM", "account_code", "key", True, 8),
            F("TX40", "account_name", "text", True, 40),
            F("TX15", "account_name", "text", max_length=15),
            F("AITP", "account_type", "enum", True,
              values={"Asset": "1", "Liability": "2", "Equity": "3", "Revenue": "4", "Expense": "5"}),
            F("PARENT", "parent_account", "code", max_length=8),
            F("CUCD", "currency", "code", max_length=3),
            F("OPBAL", "opening_balance", "number"),
            F("STAT", "status", "enum", values={True: "20", False: "90"}),
        ], file_stem="CRS630",
            headings="They are written as ordinary accounts: check them before loading"),
    },
    INFOR_UOM,
    note="Load with M3 MI programs or Data Lake ingestion; check field lengths against your M3 version.",
))


# --------------------------------------------------------------------------
# Odoo (standard CSV/XLSX import)
# --------------------------------------------------------------------------

ODOO_UOM = {"EA": "Units", "DZ": "Dozens", "KG": "kg", "G": "g", "T": "t", "LB": "lb", "OZ": "oz",
            "L": "L", "ML": "ml", "GAL": "gal (US)", "M": "m", "CM": "cm", "MM": "mm", "KM": "km",
            "IN": "in", "FT": "ft", "YD": "yd", "M2": "m²", "M3": "m³", "HR": "Hours", "DAY": "Days"}
ODOO_CUSTOM = ("BOX", "PACK", "SET", "PAIR", "ROLL", "CTN", "BAG", "BTL", "CAN", "MG")
ODOO_UOM.update({u: UOM_CANONICAL[u] for u in ODOO_CUSTOM})
ODOO_TYPES = {"Inventory": "consu", "Service": "service", "NonInventory": "consu"}
ODOO_STORABLE = {"Inventory": True, "Service": False, "NonInventory": False}


def _odoo_party(entity: str) -> TargetEntity:
    rank = "customer_rank" if entity == "customer" else "supplier_rank"
    return TargetEntity(entity, "res.partner", "ref", [
        F("id", kind="computed", fn=_ext_id(entity, f"{entity}_id"), consumes=(f"{entity}_id",),
          unique=True, note="external ID, lets you re-import safely"),
        F("ref", f"{entity}_id", "key", True, 64),
        F("name", "name", "text", True, 256),
        F("is_company", kind="const", default=True),
        F(rank, kind="const", default=1),
        F("street", "address", "text", max_length=256),
        F("city", "city", "text", max_length=128),
        F("state_id", "state", "text", max_length=128),
        F("zip", "postal_code", "code", max_length=24),
        F("country_id", "country", "code", True, 2),
        F("phone", "phone", "code", max_length=64),
        F("email", "email", "code", max_length=240),
        F("vat", "tax_id", "code", max_length=32),
        F("property_payment_term_id", "payment_terms", "code", max_length=64),
        F("credit_limit", "credit_limit", "number", company_currency="amount"),
        F("category_id", f"{entity}_group", "code", max_length=64, note="partner tag"),
        F("x_squid_currency", "currency", "code", True, 3,
          note="Odoo partners carry no currency; use to assign pricelists / payable accounts"),
        F("active", "status", "enum", values={True: True, False: False}),
    ], file_stem=f"res_partner_{entity}s", table=f"res.partner {entity}")   # a customer and a vendor may share a ref


def _opening(sign: int):
    def fn(df: pd.DataFrame) -> pd.Series:
        def one(v):
            if not isinstance(v, (int, float)) or pd.isna(v):
                return None
            return max(v * sign, 0.0)
        return df["opening_balance"].map(one) if "opening_balance" in df.columns else pd.Series([None] * len(df))
    return fn


ODOO = register_target(ERPTarget(
    "odoo", "Odoo",
    {
        "customer": _odoo_party("customer"),
        "vendor": _odoo_party("vendor"),
        "item": TargetEntity("item", "product.template", "default_code", [
            F("id", kind="computed", fn=_ext_id("item", "item_id"), consumes=("item_id",), unique=True),
            F("default_code", "item_id", "key", True, 64),
            F("name", "description", "text", True, 256),
            F("type", "item_type", "enum", True, values=ODOO_TYPES),
            F("is_storable", "item_type", "enum", True, values=ODOO_STORABLE, note="needs the Inventory app"),
            F("uom_id", "uom", "uom", True, note="also becomes the purchase unit"),
            F("categ_id", "category", "text", transform=lambda c: f"All / {c}", note="product category path"),
            F("standard_price", "cost", "number"),
            F("list_price", "price", "number"),
            F("barcode", "barcode", "code", max_length=64),
            F("weight", "weight", "number", consumes=("weight_uom",), note="kilograms"),
            F("active", "status", "enum", values={True: True, False: False}),
        ], file_stem="product_template_items"),
        "product": TargetEntity("product", "product.template", "default_code", [
            F("id", kind="computed", fn=_ext_id("product", "product_id"), consumes=("product_id",), unique=True),
            F("default_code", "product_id", "key", True, 64),
            F("name", "name", "text", True, 256),
            F("description_sale", "description", "text"),
            F("type", "product_type", "enum", True, values=ODOO_TYPES),
            F("is_storable", "product_type", "enum", True, values=ODOO_STORABLE, note="needs the Inventory app"),
            F("uom_id", "base_uom", "uom", True, note="also becomes the purchase unit"),
            F("categ_id", "category", "text", transform=lambda c: f"All / {c}"),
            F("x_brand", "brand", "text", note="custom field; create it or use product attributes"),
            F("weight", "weight", "number", consumes=("weight_uom",), note="kilograms"),
            F("active", "status", "enum", values={True: True, False: False}),
        ], file_stem="product_template_products"),
        "coa": TargetEntity("coa", "account.account", "code", [
            F("code", "account_code", "key", True, 64),
            F("name", "account_name", "text", True, 256),
            F("account_type", "account_type", "enum", True, detail="account_subtype",
              values={**{d: d for d in ACCOUNT_DETAILS}, "Asset": "asset_current", "Liability": "liability_current", "Equity": "equity",
                      "Revenue": "income", "Expense": "expense"},
              note="kept where the source names a finer type; refine the rest (asset_receivable, "
                   "liability_payable...) after import"),
            F("currency_id", "currency", "code", max_length=3),
            F("opening_debit", kind="computed", fn=_opening(1), consumes=("opening_balance",),
              reconcile=("opening_balance", 1)),
            F("opening_credit", kind="computed", fn=_opening(-1), consumes=("opening_balance",),
              reconcile=("opening_balance", -1)),
            F("active", "status", "enum", values={True: True, False: False}, note="Odoo 19 and later"),
            F("deprecated", "status", "enum", values={True: False, False: True},
              note="Odoo 18; ignore this column in later versions"),
        ], file_stem="account_account",
            headings="Odoo has no heading accounts: delete these rows and create account groups by code prefix"),
    },
    ODOO_UOM,
    custom_uoms=ODOO_CUSTOM,
    note="For Odoo 18 and later. Import from each model's list view (Favorites > Import records).",
))
