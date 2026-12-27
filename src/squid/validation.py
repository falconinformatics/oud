"""Master Data Validation and Attribute Completeness."""
from __future__ import annotations

import re
from typing import Dict, List

import pandas as pd

from . import reference as ref
from .schemas import EntitySchema
from .standardize import NAMIBIA_OR_BLANK, is_blank

ISSUE_COLUMNS = ["_squid_row", "key", "field", "severity", "rule", "message", "value"]
EMAIL_RE = re.compile(r"^[a-z0-9._%+\-']+@[a-z0-9.\-]+\.[a-z]{2,}$")
ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-_./]*$")
NON_NEGATIVE = {"credit_limit", "cost", "price", "weight"}


def _issue(row, key, field, severity, rule, message, value=None) -> dict:
    return {"_squid_row": row, "key": key, "field": field, "severity": severity,
            "rule": rule, "message": message, "value": value}


def validate(df: pd.DataFrame, schema: EntitySchema) -> pd.DataFrame:
    """Check every record against Squid's generic master data rules.

    Severity ``error`` means the record cannot be loaded (it is held back from
    the clean dataset); ``warning`` means it can be loaded but needs review.
    """
    issues: List[dict] = []
    key = schema.key
    keys = df[key] if key in df.columns else pd.Series([None] * len(df), index=df.index)

    for f in schema.fields:
        if f.name not in df.columns:
            continue
        sev_bad = "error" if f.mandatory else "warning"
        for row, k, v in zip(df["_squid_row"], keys, df[f.name]):
            if is_blank(v):
                if f.mandatory:
                    issues.append(_issue(row, k, f.name, "error", "mandatory",
                                         f"{f.name} is mandatory but blank"))
                continue
            kind = f.kind
            if kind == "id":
                s = str(v)
                if not ID_RE.match(s):
                    issues.append(_issue(row, k, f.name, "warning", "code_format",
                                         "code contains spaces or special characters", v))
                if len(s) > 40:
                    issues.append(_issue(row, k, f.name, "warning", "code_length",
                                         f"code is {len(s)} characters long", v))
            elif kind == "email" and not EMAIL_RE.match(str(v)):
                issues.append(_issue(row, k, f.name, sev_bad, "email_format", "invalid e-mail address", v))
            elif kind == "phone":
                digits = re.sub(r"\D", "", str(v))
                if not 7 <= len(digits) <= 15:
                    issues.append(_issue(row, k, f.name, sev_bad, "phone_format",
                                         "phone number must have 7-15 digits", v))
            elif kind == "country" and v not in ref.ISO_COUNTRIES:
                issues.append(_issue(row, k, f.name, sev_bad, "country_code",
                                     "'NA' may mean Namibia or 'not available'; write Namibia or leave it blank"
                                     if v == NAMIBIA_OR_BLANK else "not a recognised ISO 3166 country", v))
            elif kind == "currency" and v not in ref.ISO_CURRENCIES:
                issues.append(_issue(row, k, f.name, sev_bad, "currency_code",
                                     "not a recognised ISO 4217 currency (ambiguous values are not guessed)", v))
            elif kind == "uom" and v not in ref.UOM_CANONICAL:
                issues.append(_issue(row, k, f.name, sev_bad, "uom_code", "unit of measure not recognised", v))
            elif kind == "number":
                if not isinstance(v, (int, float)):
                    issues.append(_issue(row, k, f.name, "error", "number_format",
                                         f"{f.name} is not a readable number: {v}", v))
                elif f.name in NON_NEGATIVE and v < 0:
                    issues.append(_issue(row, k, f.name, "warning", "negative_value", "negative value", v))
            elif kind == "bool" and not isinstance(v, bool):
                issues.append(_issue(row, k, f.name, "warning", "flag_value", "unrecognised yes/no value", v))
            elif kind == "account_type" and v not in ref.ACCOUNT_TYPES:
                issues.append(_issue(row, k, f.name, sev_bad, "account_type",
                                     f"must be one of {', '.join(ref.ACCOUNT_TYPES)}", v))
            elif kind == "item_type" and v not in ref.ITEM_TYPES:
                issues.append(_issue(row, k, f.name, sev_bad, "item_type",
                                     f"must be one of {', '.join(ref.ITEM_TYPES)}", v))

    if key in df.columns:
        dup = df[key].notna() & df[key].duplicated(keep=False)
        for row, k in zip(df.loc[dup, "_squid_row"], df.loc[dup, key]):
            issues.append(_issue(row, k, key, "error", "unique_key",
                                 "code is shared by records that are not the same; give each its own code", k))

    if "posting_type" in df.columns:
        for row, k, v in zip(df["_squid_row"], keys, df["posting_type"]):
            if not is_blank(v) and v not in ref.POSTING_TYPES.values():
                issues.append(_issue(row, k, "posting_type", "error", "posting_type",
                                     f"must be one of {', '.join(ref.POSTING_TYPES.values())}", v))

    if schema.name == "coa" and "parent_account" in df.columns and key in df.columns:
        codes = set(df[key].dropna())
        for row, k, p in zip(df["_squid_row"], df[key], df["parent_account"]):
            if not is_blank(p) and p not in codes:
                issues.append(_issue(row, k, "parent_account", "warning", "parent_exists",
                                     "parent account not found in chart", p))
            elif not is_blank(p) and p == k:
                issues.append(_issue(row, k, "parent_account", "error", "parent_self",
                                     "account is its own parent", p))
        parents = {k: p for k, p in zip(df[key], df["parent_account"]) if not is_blank(k) and not is_blank(p)}
        for row, k in zip(df["_squid_row"], df[key]):
            seen, cur = [], parents.get(k)
            while cur in parents and cur not in seen and cur != k:
                seen.append(cur)
                cur = parents[cur]
            if seen and cur == k:
                issues.append(_issue(row, k, "parent_account", "error", "parent_loop",
                                     f"parent accounts form a loop: {' > '.join([k, *seen, k])}", parents[k]))

    if {"weight", "weight_uom"} <= set(df.columns):
        for row, k, w, u in zip(df["_squid_row"], keys, df["weight"], df["weight_uom"]):
            if not is_blank(w) and not is_blank(u) and u not in ref.KG_PER_UNIT:
                issues.append(_issue(row, k, "weight_uom", "error", "weight_unit",
                                     f"{u} is not a unit of weight", u))

    if schema.name == "item" and {"cost", "price"} <= set(df.columns):
        for row, k, c, p in zip(df["_squid_row"], df[key], df["cost"], df["price"]):
            if isinstance(c, float) and isinstance(p, float) and p > 0 and c > p:
                issues.append(_issue(row, k, "price", "warning", "margin", "cost is higher than price", p))

    return pd.DataFrame(issues, columns=ISSUE_COLUMNS)


def completeness(df: pd.DataFrame, schema: EntitySchema) -> Dict[str, object]:
    """Attribute Completeness: fill rate per mandatory/expected field and missing fields per record."""
    fields = schema.mandatory + schema.expected
    rates = {}
    for f in fields:
        if f in df.columns and len(df):
            rates[f] = float((~df[f].map(is_blank)).mean())
        else:
            rates[f] = 0.0
    missing_cols = [f for f in fields if f not in df.columns]
    per_record = []
    for _, r in df.iterrows():
        miss_m = [f for f in schema.mandatory if f not in df.columns or is_blank(r.get(f))]
        miss_e = [f for f in schema.expected if f not in df.columns or is_blank(r.get(f))]
        per_record.append({"_squid_row": r["_squid_row"], "missing_mandatory": miss_m, "missing_expected": miss_e})
    return {
        "field_fill_rate": rates,
        "missing_columns": missing_cols,
        "mandatory_rate": _avg([rates[f] for f in schema.mandatory]),
        "expected_rate": _avg([rates[f] for f in schema.expected]),
        "records": pd.DataFrame(per_record, columns=["_squid_row", "missing_mandatory", "missing_expected"]),
    }


def _avg(values) -> float:
    values = list(values)
    return float(sum(values) / len(values)) if values else 1.0
