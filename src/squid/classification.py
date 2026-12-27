"""Classification & Categorization: assign records to categories and hierarchies."""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

import pandas as pd

from . import reference as ref
from .schemas import EntitySchema
from .standardize import is_blank


def _log(row, field, before, after, why) -> dict:
    return {"_squid_row": row, "field": field, "before": before, "after": after, "step": f"classify: {why}"}


def classify(df: pd.DataFrame, schema: EntitySchema, home_country: Optional[str] = None,
             category_rules: Optional[Dict[str, List[str]]] = None,
             coa_digit_rules: Optional[Dict[str, str]] = None) -> Tuple[pd.DataFrame, List[dict]]:
    """Fill blank classification fields from rules; never overwrite a source value."""
    df = df.copy()
    log: List[dict] = []
    if schema.name in ("item", "product"):
        _classify_items(df, schema, category_rules or ref.DEFAULT_CATEGORY_RULES, log)
    elif schema.name == "coa":
        _classify_coa(df, coa_digit_rules or ref.DEFAULT_COA_DIGIT_RULES, log)
    elif schema.name in ("customer", "vendor"):
        _classify_party(df, schema, home_country, log)
    return df, log


def _classify_items(df, schema, rules, log):
    text_field = schema.name_field
    uom_field = "uom" if schema.name == "item" else "base_uom"
    type_field = "item_type" if schema.name == "item" else "product_type"
    for col in ("category", type_field):
        if col not in df.columns:
            df[col] = None
    compiled = {cat: re.compile(r"\b(" + "|".join(map(re.escape, words)) + r")s?\b", re.I)
                for cat, words in rules.items()}
    for idx, r in df.iterrows():
        text = " ".join(str(r.get(c) or "") for c in (text_field, "description", "brand") if c in df.columns)
        uom = r.get(uom_field)
        # 'Installation Service' is a service; 'Support bracket' and 'Delivery box' are goods
        rx = compiled.get("SERVICE")
        goods = not is_blank(r.get("barcode")) or not is_blank(r.get("weight"))
        named = bool(rx and re.search(rx.pattern + r"\W*$", str(r.get(text_field) or ""), re.I))
        service = (r[type_field] == "Service" or uom in ("HR", "DAY")
                   or (is_blank(r[type_field]) and not goods
                       and (named or str(r["category"] or "").upper() in ("SERVICE", "SERVICES"))))
        if is_blank(r["category"]):
            for cat, rx in compiled.items():
                if rx.search(text) and (cat != "SERVICE" or service):
                    df.at[idx, "category"] = cat
                    log.append(_log(r["_squid_row"], "category", None, cat, "keyword rule"))
                    break
        if is_blank(r[type_field]):
            new = "Service" if service else "Inventory"
            df.at[idx, type_field] = new
            log.append(_log(r["_squid_row"], type_field, None, new, "unit/category rule"))


def coa_parent(code: str, codes: set) -> Optional[str]:
    """Nearest existing ancestor by zero-padding: 1110 -> 1100 -> 1000."""
    if not code or not code.isdigit():
        return None
    stripped = code.rstrip("0")
    for k in range(len(stripped) - 1, 0, -1):
        cand = stripped[:k].ljust(len(code), "0")
        if cand != code and cand in codes:
            return cand
    return None


def _classify_coa(df, digit_rules, log):
    for col in ("account_type", "parent_account"):
        if col not in df.columns:
            df[col] = None
    codes = set(df["account_code"].dropna().astype(str))
    stated = df["posting_type"] if "posting_type" in df.columns else None
    if stated is not None:      # the source says which accounts are headings: only those can be parents
        digit_rules = {}
        codes = set(df.loc[stated.isin(["Heading", "Begin-Total"]), "account_code"].dropna().astype(str))
    for idx, r in df.iterrows():
        code = str(r["account_code"] or "")
        if is_blank(r["account_type"]) and code[:1] in digit_rules:
            new = digit_rules[code[:1]]
            df.at[idx, "account_type"] = new
            log.append(_log(r["_squid_row"], "account_type", None, new, "account code range"))
        if is_blank(r["parent_account"]):
            parent = coa_parent(code, codes)
            if parent:
                df.at[idx, "parent_account"] = parent
                log.append(_log(r["_squid_row"], "parent_account", None, parent, "code hierarchy"))
    # derived hierarchy attributes
    parents = dict(zip(df["account_code"], df["parent_account"]))
    levels = []
    for code in df["account_code"]:
        level, seen, cur = 1, set(), parents.get(code)
        while not is_blank(cur) and cur in parents and cur not in seen:
            seen.add(cur)
            level += 1
            cur = parents.get(cur)
        levels.append(level)
    df["level"] = levels
    df["statement"] = df["account_type"].map(
        lambda t: "Balance Sheet" if t in ("Asset", "Liability", "Equity")
        else ("Income Statement" if t in ("Revenue", "Expense") else None))
    children = set(p for p in df["parent_account"] if not is_blank(p))
    # an account that carries a balance is posted to, even when others sit below it
    balances = df["opening_balance"] if "opening_balance" in df.columns else [None] * len(df)
    df["posting"] = ["Heading" if c in children and (is_blank(b) or b == 0) else "Posting"
                     for c, b in zip(df["account_code"], balances)]
    if stated is not None:
        df["posting"] = [guess if is_blank(s) else s for s, guess in zip(stated, df["posting"])]


def _classify_party(df, schema, home_country, log):
    col = f"{schema.name}_group"
    if col not in df.columns:
        df[col] = None
    for idx, r in df.iterrows():
        if not is_blank(r[col]):
            continue
        if home_country and not is_blank(r.get("country")):
            new = "DOMESTIC" if r.get("country") == home_country.upper() else "FOREIGN"
            why = f"country vs home country {home_country.upper()}"
        else:
            new, why = "GENERAL", "default group"
        df.at[idx, col] = new
        log.append(_log(r["_squid_row"], col, None, new, why))
