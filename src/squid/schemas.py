"""Canonical master data schemas and source-column aliases.

Every source system (legacy ERPs, Oracle, Odoo, Infor, SAP, POS exports...) is
mapped onto one canonical schema per master data entity. Cleaning, validation
and scoring all run on the canonical schema; ERP targets map *from* it.

Aliases are matched after normalisation (lower-case, non-alphanumerics removed),
so ``"Cust. No"``, ``"CUST_NO"`` and ``"cust no"`` all match ``cust_no``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .reference import POSTING_TYPES

# Field kinds drive standardisation and validation.
KINDS = (
    "id",            # primary key code: upper-cased, trimmed, must be unique
    "code",          # secondary code (group, terms, category): upper-cased
    "name",          # organisation / item name: whitespace + case + legal suffix
    "text",          # free text: whitespace only
    "email",
    "phone",
    "country",       # ISO 3166-1 alpha-2
    "currency",      # ISO 4217
    "uom",           # Squid canonical unit of measure
    "number",
    "bool",
    "account_type",  # Asset / Liability / Equity / Revenue / Expense
    "item_type",     # Inventory / Service / NonInventory
)


# Columns where "yes" means the record is not active; they fill ``status`` the other way round.
BLOCKED_HEADERS = {"blocked", "isblocked", "inactive", "isinactive", "onhold", "hold", "discontinued", "obsolete",
                   "deprecated", "issuspended", "suspended", "sperr", "loevm", "lvorm"}


def norm_header(text: str) -> str:
    """Normalise a column header for alias matching."""
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: str = "text"
    mandatory: bool = False
    expected: bool = False
    aliases: Tuple[str, ...] = ()
    label: str = ""

    @property
    def match_keys(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(norm_header(a) for a in (self.name,) + self.aliases))


@dataclass(frozen=True)
class EntitySchema:
    name: str
    label: str
    key: str
    name_field: str
    fields: Tuple[FieldSpec, ...]
    sheet_hints: Tuple[str, ...] = ()

    def field(self, name: str) -> FieldSpec:
        for f in self.fields:
            if f.name == name:
                return f
        raise KeyError(name)

    @property
    def field_names(self) -> List[str]:
        return [f.name for f in self.fields]

    @property
    def mandatory(self) -> List[str]:
        return [f.name for f in self.fields if f.mandatory]

    @property
    def expected(self) -> List[str]:
        return [f.name for f in self.fields if f.expected and not f.mandatory]

    @property
    def numeric(self) -> List[str]:
        return [f.name for f in self.fields if f.kind == "number"]

    def map_columns(self, columns, overrides: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        """Return {source_column: canonical_field} for the columns this schema recognises.

        Exact canonical-name matches win over aliases, and each canonical field
        is mapped at most once (first matching column wins).
        """
        overrides = dict(overrides or {})
        mapping: Dict[str, str] = {}
        used = set()
        for src, dst in overrides.items():
            if src in columns and dst in self.field_names:
                mapping[src] = dst
                used.add(dst)
        normed = {c: norm_header(c) for c in columns if c not in mapping}
        # pass 1: canonical names; pass 2: aliases in declared order
        for f in self.fields:
            if f.name in used:
                continue
            for c, n in normed.items():
                if c not in mapping and n == norm_header(f.name):
                    mapping[c] = f.name
                    used.add(f.name)
                    break
        for f in self.fields:
            if f.name in used:
                continue
            keys = f.match_keys
            for c, n in normed.items():
                if c not in mapping and n in keys:
                    mapping[c] = f.name
                    used.add(f.name)
                    break
        if "status" in self.field_names and "status" not in used:
            blocked = next((c for c, n in normed.items() if c not in mapping and n in BLOCKED_HEADERS), None)
            if blocked is not None:
                mapping[blocked] = "status"
        return mapping


# --------------------------------------------------------------------------
# Shared field groups
# --------------------------------------------------------------------------

def _address_fields() -> Tuple[FieldSpec, ...]:
    return (
        FieldSpec("tax_id", "code", expected=True, aliases=(
            "vat", "vat_no", "vat_number", "vat_registration_no", "vatregistrationno", "ntn",
            "gst", "gstin", "gst_no", "tax_number", "tax_no", "tax_registration", "trn",
            "tax_reference", "stcd1", "taxexemptnumber", "tax_exempt_number")),
        FieldSpec("address", "text", expected=True, aliases=(
            "address_line1", "address_line_1", "address1", "addr1", "address_line", "street",
            "street1", "street_address", "cua1", "adr", "stras", "addressstreet")),
        FieldSpec("city", "text", expected=True, aliases=("town", "city_name", "ort01", "addresscity")),
        FieldSpec("state", "text", aliases=("region", "province", "state_id", "county", "regio", "addressstate")),
        FieldSpec("postal_code", "code", aliases=(
            "zip", "zipcode", "zip_code", "post_code", "postcode", "pono", "pstlz", "addresszipcode")),
        FieldSpec("country", "country", mandatory=True, aliases=(
            "country_code", "country_id", "countryregion", "country_region", "country_region_code",
            "land1", "cscd", "ccty", "addresscountryregionid", "nation")),
        FieldSpec("phone", "phone", expected=True, aliases=(
            "telephone", "tel", "phone_no", "phone_number", "telephone_no", "mobile", "telf1",
            "phno", "primarycontactphone", "contact_phone")),
        FieldSpec("email", "email", expected=True, aliases=(
            "e_mail", "email_address", "mail", "smtp_addr", "primarycontactemail", "contact_email")),
        FieldSpec("currency", "currency", mandatory=True, aliases=(
            "currency_code", "curr", "cur", "cucd", "waers", "ccur", "currency_id", "currencycode")),
        FieldSpec("payment_terms", "code", expected=True, aliases=(
            "terms", "payment_term", "pay_terms", "terms_code", "tepy", "zterm",
            "property_payment_term_id", "payment_terms_code", "paymentterms")),
    )


def _party_schema(name: str, label: str, key_aliases, name_aliases, group_aliases, hints) -> EntitySchema:
    key = f"{name}_id"
    fields = (
        FieldSpec(key, "id", mandatory=True, aliases=tuple(key_aliases)),
        FieldSpec("name", "name", mandatory=True, aliases=tuple(name_aliases)),
    ) + _address_fields() + (
        FieldSpec("credit_limit", "number", aliases=(
            "creditlimit", "credit", "crlm", "klimk", "credit_limit_lcy", "creditmax")),
        FieldSpec(f"{name}_group", "code", expected=True, aliases=tuple(group_aliases)),
        FieldSpec("status", "bool", aliases=("active", "is_active", "isactive", "enabled")),
    )
    return EntitySchema(name, label, key, "name", fields, hints)


CUSTOMER = _party_schema(
    "customer", "Customer",
    key_aliases=("customer_no", "customer_number", "customer_code", "customer", "cust_id", "cust_no",
                 "cust_code", "cust_num", "custnmbr", "customer_account", "customeraccount",
                 "account_number", "account_no", "kunnr", "cuno", "bpid", "partner_ref", "ref", "no"),
    name_aliases=("customer_name", "cust_name", "company_name", "company", "party_name",
                  "organization_name", "organizationname", "name1", "cunm", "display_name", "nama"),
    group_aliases=("cust_group", "customer_class", "customer_type", "customer_category",
                   "customer_posting_group", "customergroupid", "ktokd", "group", "class", "segment"),
    hints=("cust", "client", "debtor", "partner"),
)

VENDOR = _party_schema(
    "vendor", "Vendor",
    key_aliases=("vendor_no", "vendor_number", "vendor_code", "vendor", "vend_id", "vendid",
                 "supplier_id", "supplier_no", "supplier_number", "supplier_code", "supplier",
                 "vendor_account", "vendoraccountnumber", "lifnr", "suno", "bpid", "partner_ref",
                 "ref", "no", "creditor_no"),
    name_aliases=("vendor_name", "supplier_name", "company_name", "company", "party_name",
                  "organization_name", "vendororganizationname", "name1", "sunm", "display_name", "nama"),
    group_aliases=("vend_group", "supplier_group", "vendor_class", "vendor_type", "supplier_type",
                   "vendor_posting_group", "vendorgroupid", "ktokk", "group", "class", "segment"),
    hints=("vend", "supp", "creditor"),
)

ITEM = EntitySchema(
    "item", "Item", "item_id", "description",
    (
        FieldSpec("item_id", "id", mandatory=True, aliases=(
            "item_no", "item_number", "item_code", "itemcode", "item", "sku", "part_no",
            "part_number", "partnum", "matnr", "itno", "default_code", "itemnumber",
            "article_no", "article_number", "material", "material_number", "stock_code", "no")),
        FieldSpec("description", "name", mandatory=True, aliases=(
            "item_description", "item_name", "item_desc", "desc", "name", "itds", "maktx",
            "short_description", "productname", "description1")),
        FieldSpec("uom", "uom", mandatory=True, aliases=(
            "unit", "unit_of_measure", "unitofmeasure", "base_uom", "base_unit", "base_unit_of_measure",
            "meins", "unms", "uom_id", "stock_unit", "inventoryunitsymbol", "um")),
        FieldSpec("item_type", "item_type", expected=True, aliases=(
            "type", "product_type", "itty", "mtart", "detailed_type", "producttype")),
        FieldSpec("category", "code", expected=True, aliases=(
            "item_category", "product_category", "categ_id", "itcl", "item_group", "product_group",
            "matkl", "item_class", "group", "class", "productgroupid", "item_category_code")),
        FieldSpec("cost", "number", expected=True, aliases=(
            "unit_cost", "standard_cost", "std_cost", "standard_price", "purchase_price", "ucos",
            "cost_price", "avg_cost", "average_cost")),
        FieldSpec("price", "number", expected=True, aliases=(
            "unit_price", "sales_price", "sale_price", "list_price", "selling_price", "sapr",
            "retail_price", "mrp")),
        FieldSpec("barcode", "code", aliases=("ean", "upc", "gtin", "ean11", "bar_code")),
        FieldSpec("weight", "number", aliases=("net_weight", "ntgew", "netproductweight")),
        FieldSpec("weight_uom", "uom", aliases=("weight_unit", "gewei")),
        FieldSpec("status", "bool", aliases=("active", "is_active", "isactive", "enabled")),
    ),
    ("item", "sku", "material", "stock", "inventory", "part"),
)

PRODUCT = EntitySchema(
    "product", "Product master", "product_id", "name",
    (
        FieldSpec("product_id", "id", mandatory=True, aliases=(
            "product_no", "product_number", "product_code", "product", "productnumber",
            "product_template", "style", "style_no", "model", "model_no", "default_code", "item_no")),
        FieldSpec("name", "name", mandatory=True, aliases=(
            "product_name", "productname", "title", "product_title", "name1")),
        FieldSpec("description", "text", aliases=(
            "product_description", "long_description", "desc", "details", "description_sale", "sales_description")),
        FieldSpec("brand", "text", expected=True, aliases=("manufacturer", "make", "brand_name", "mfr", "x_brand", "brand_id")),
        FieldSpec("category", "code", expected=True, aliases=(
            "product_category", "categ_id", "product_group", "category_name", "group", "class",
            "productgroupid", "department")),
        FieldSpec("base_uom", "uom", mandatory=True, aliases=(
            "uom", "unit", "unit_of_measure", "base_unit", "base_unit_of_measure", "uom_id", "meins")),
        FieldSpec("product_type", "item_type", expected=True, aliases=(
            "type", "item_type", "detailed_type", "producttype", "mtart")),
        FieldSpec("weight", "number", aliases=("net_weight", "netproductweight")),
        FieldSpec("weight_uom", "uom", aliases=("weight_unit",)),
        FieldSpec("status", "bool", aliases=("active", "is_active", "isactive", "enabled")),
    ),
    ("product", "style", "model", "catalog"),
)

COA = EntitySchema(
    "coa", "Chart of accounts", "account_code", "account_name",
    (
        FieldSpec("account_code", "id", mandatory=True, aliases=(
            "account", "account_no", "account_number", "acct", "acct_no", "acct_code", "gl_account",
            "gl_code", "gl_account_no", "gl_no", "main_account", "mainaccountid", "saknr", "aitm",
            "account_id", "ledger_code", "ledger_account", "segment_value", "code", "no")),
        FieldSpec("account_name", "name", mandatory=True, aliases=(
            "account_description", "acct_name", "acct_desc", "gl_name", "gl_description", "description",
            "name", "txt50", "tx40", "ledger_name")),
        FieldSpec("account_type", "account_type", mandatory=True, aliases=(
            "type", "acct_type", "gl_type", "category", "classification", "account_category",
            "main_account_type", "mainaccounttype", "ktoks", "account_class", "nature")),
        FieldSpec("posting_type", "text"),   # Posting / Heading / Total..., see posting_type_columns
        FieldSpec("parent_account", "code", expected=True, aliases=(
            "parent", "parent_code", "parent_account_code", "group_account", "summary_account",
            "rollup", "header_account")),
        FieldSpec("currency", "currency", aliases=("currency_code", "curr", "currency_id")),
        FieldSpec("opening_balance", "number", expected=True, aliases=(
            "balance", "opening", "ob", "beginning_balance", "open_balance", "amount", "balance_lcy")),
        FieldSpec("status", "bool", aliases=("active", "is_active", "isactive", "enabled")),
    ),
    ("coa", "chart", "account", "gl", "ledger"),
)


def posting_type_columns(df) -> Dict[str, str]:
    """Find a Business Central 'Account Type' column, which holds Posting, Heading or a kind of total.

    Its name also fits ``account_type``, so only the values can tell the two apart.
    """
    keys = COA.field("account_type").match_keys
    for c in df.columns:
        if norm_header(c) in keys:
            values = {norm_header(v) for v in df[c].dropna()} - {""}
            if values and values <= set(POSTING_TYPES):
                return {c: "posting_type"}
    return {}


SCHEMAS: Dict[str, EntitySchema] = {s.name: s for s in (PRODUCT, ITEM, COA, CUSTOMER, VENDOR)}


def get_schema(entity: str) -> EntitySchema:
    try:
        return SCHEMAS[entity.lower()]
    except KeyError:
        raise ValueError(f"Unknown entity {entity!r}; choose one of {sorted(SCHEMAS)}") from None


def detect_entity(columns, sheet_name: str = "") -> Tuple[Optional[str], Dict[str, float]]:
    """Guess which master data entity a table holds.

    Score = mapped columns, +3 if the key column was found, +1 for the name
    column, +4 if the sheet/file name hints at the entity.
    """
    scores: Dict[str, float] = {}
    sheet = norm_header(sheet_name)
    for s in SCHEMAS.values():
        mapping = s.map_columns(list(columns))
        mapped = set(mapping.values())
        score = float(len(mapped))
        if s.key in mapped:
            # a key matched on its own canonical name or entity-specific alias is strong evidence
            src = next(c for c, f in mapping.items() if f == s.key)
            generic = norm_header(src) in {"no", "code", "ref", "bpid", "partnerref"}
            score += 1 if generic else 3
        if s.name_field in mapped:
            score += 1
        if sheet and any(h in sheet for h in s.sheet_hints):
            score += 4
        scores[s.name] = score
    best = max(scores, key=scores.get) if scores else None
    if best is None or scores[best] < 3:
        return None, scores
    return best, scores
