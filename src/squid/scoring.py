"""Data Quality Assessment and Quality Scoring."""
from __future__ import annotations

import re
from collections import Counter
from typing import Dict

import pandas as pd

from .schemas import EntitySchema
from .standardize import is_blank
from .validation import completeness

WEIGHTS = {"completeness": 0.30, "validity": 0.30, "uniqueness": 0.20, "consistency": 0.20}


def grade(score: float) -> str:
    for limit, letter in ((90, "A"), (80, "B"), (70, "C"), (60, "D")):
        if score >= limit:
            return letter
    return "F"


def _pattern(value) -> str:
    s = str(value)
    s = re.sub(r"[A-Za-z]", "A", s)
    s = re.sub(r"\d", "9", s)
    return s[:20]


def profile(df: pd.DataFrame) -> pd.DataFrame:
    """Column profile: fill rate, distinct values, dominant pattern, lengths, top values."""
    rows = []
    for col in df.columns:
        if col.startswith("_squid"):
            continue
        s = df[col]
        filled = s[~s.map(is_blank)]
        patterns = Counter(_pattern(v) for v in filled)
        lengths = filled.map(lambda v: len(str(v)))
        top = Counter(str(v) for v in filled).most_common(3)
        rows.append({
            "column": col,
            "rows": len(s),
            "filled": len(filled),
            "fill_rate": round(len(filled) / len(s), 4) if len(s) else 0.0,
            "distinct": int(filled.astype(str).nunique()),
            "patterns": len(patterns),
            "top_pattern": patterns.most_common(1)[0][0] if patterns else "",
            "min_len": int(lengths.min()) if len(lengths) else 0,
            "max_len": int(lengths.max()) if len(lengths) else 0,
            "top_values": "; ".join(f"{v} ({n})" for v, n in top),
        })
    return pd.DataFrame(rows)


def record_scores(df: pd.DataFrame, schema: EntitySchema, issues: pd.DataFrame) -> pd.Series:
    """Score each record 0-100: mandatory completeness 40, expected completeness 20, validity 40."""
    comp = completeness(df, schema)["records"].set_index("_squid_row")
    errors, warns = {}, {}
    for row, sev in zip(issues["_squid_row"], issues["severity"]):
        target = errors if sev == "error" else warns
        target[int(row)] = target.get(int(row), 0) + 1
    n_m, n_e = max(len(schema.mandatory), 1), max(len(schema.expected), 1)
    scores = {}
    for row in df["_squid_row"]:
        row = int(row)
        mm = len(comp.at[row, "missing_mandatory"]) if row in comp.index else n_m
        me = len(comp.at[row, "missing_expected"]) if row in comp.index else n_e
        s = 40 * (1 - mm / n_m) + 20 * (1 - me / n_e)
        validity = 40.0
        if errors.get(row, 0):
            validity = 0.0
        else:
            validity -= min(40.0, 8.0 * warns.get(row, 0))
        scores[row] = round(s + validity, 1)
    return pd.Series(scores, name="quality_score")


def dataset_score(df: pd.DataFrame, schema: EntitySchema, issues: pd.DataFrame,
                  duplicate_rows: int = 0, changed_cells: int = 0) -> Dict[str, float]:
    """Dataset-level score across four dimensions, each 0-100."""
    n = len(df)
    if n == 0:
        return {"completeness": 0.0, "validity": 0.0, "uniqueness": 0.0, "consistency": 0.0,
                "overall": 0.0, "grade": "F", "records": 0}
    comp = completeness(df, schema)
    rates = list(comp["field_fill_rate"].values())
    completeness_pct = 100 * sum(rates) / len(rates) if rates else 100.0
    bad_rows = set(issues["_squid_row"]) if len(issues) else set()
    validity_pct = 100 * (1 - len(bad_rows & set(df["_squid_row"])) / n)
    uniqueness_pct = 100 * (1 - min(duplicate_rows, n) / n)
    cols = [c for c in schema.field_names if c in df.columns]
    filled_cells = int(sum((~df[c].map(is_blank)).sum() for c in cols)) or 1
    consistency_pct = 100 * (1 - min(changed_cells, filled_cells) / filled_cells)
    dims = {"completeness": completeness_pct, "validity": validity_pct,
            "uniqueness": uniqueness_pct, "consistency": consistency_pct}
    overall = sum(dims[k] * w for k, w in WEIGHTS.items())
    out = {k: round(v, 1) for k, v in dims.items()}
    out.update({"overall": round(overall, 1), "grade": grade(overall), "records": n})
    return out
