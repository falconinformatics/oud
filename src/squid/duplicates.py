"""Duplicate Detection: repeated customers, vendors, items and products."""
from __future__ import annotations

import re
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Dict, List, Tuple

import pandas as pd

from .reference import NAME_NOISE_WORDS
from .schemas import EntitySchema
from .standardize import is_blank

DUP_COLUMNS = ["row_a", "row_b", "key_a", "key_b", "match", "score", "detail"]

# Attributes that identify a real-world party/item on their own.
STRONG_ATTRIBUTES = {
    "customer": ["tax_id", "email"],
    "vendor": ["tax_id", "email"],
    "item": ["barcode"],
    "product": [],
    "coa": [],
}


def name_key(text) -> str:
    """Normalise a name for comparison: lower-case, no punctuation, no legal-form noise."""
    if is_blank(text):
        return ""
    words = re.sub(r"[^a-z0-9 ]", " ", str(text).lower()).split()
    return " ".join(w for w in words if w not in NAME_NOISE_WORDS)


def find_duplicates(df: pd.DataFrame, schema: EntitySchema, threshold: float = 0.88) -> pd.DataFrame:
    """Find duplicate pairs by key, by strong attribute and by fuzzy name match."""
    pairs: Dict[Tuple[int, int], dict] = {}
    rows = df["_squid_row"].tolist()
    key = schema.key
    keys = df[key].tolist() if key in df.columns else [None] * len(df)
    pos_key = dict(zip(rows, keys))

    def add(a, b, match, score, detail):
        a, b = sorted((a, b))
        if (a, b) not in pairs or pairs[(a, b)]["score"] < score:
            pairs[(a, b)] = {"row_a": a, "row_b": b, "key_a": pos_key[a], "key_b": pos_key[b],
                             "match": match, "score": round(score, 3), "detail": detail}

    # 1) same key
    groups = defaultdict(list)
    for r, k in zip(rows, keys):
        if not is_blank(k):
            groups[k].append(r)
    for k, members in groups.items():
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                add(members[i], members[j], "key", 1.0, f"same {key} {k}")

    # 2) same strong attribute (tax id, e-mail, barcode) under different keys
    for attr in STRONG_ATTRIBUTES.get(schema.name, []):
        if attr not in df.columns:
            continue
        groups = defaultdict(list)
        for r, v in zip(rows, df[attr]):
            if not is_blank(v):
                groups[str(v).lower()].append(r)
        for v, members in groups.items():
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    add(members[i], members[j], "attribute", 0.97, f"same {attr} {v}")

    # 3) fuzzy names, blocked on first letter of the normalised name
    name_field = schema.name_field
    if name_field in df.columns:
        extra = "uom" if "uom" in df.columns else ("base_uom" if "base_uom" in df.columns else None)
        names = [name_key(v) for v in df[name_field]]
        extras = df[extra].tolist() if extra else [None] * len(df)
        blocks = defaultdict(list)
        for idx, n in enumerate(names):
            if n:
                blocks[n[0]].append(idx)
        for members in blocks.values():
            for i in range(len(members)):
                a = members[i]
                for j in range(i + 1, len(members)):
                    b = members[j]
                    if extra and extras[a] != extras[b] and not (is_blank(extras[a]) or is_blank(extras[b])):
                        continue
                    na, nb = names[a], names[b]
                    if abs(len(na) - len(nb)) > max(len(na), len(nb)) * 0.4:
                        continue
                    score = 1.0 if na == nb else SequenceMatcher(None, na, nb).ratio()
                    if score >= threshold:
                        add(rows[a], rows[b], "name", score, f"similar {name_field}")

    out = pd.DataFrame(list(pairs.values()), columns=DUP_COLUMNS)
    return out.sort_values(["row_a", "row_b"]).reset_index(drop=True) if len(out) else out


def merge_key_duplicates(df: pd.DataFrame, schema: EntitySchema) -> Tuple[pd.DataFrame, List[dict]]:
    """Collapse records sharing the same key into one survivor.

    The survivor is the most complete record; its blank fields are filled from
    the other records. Conflicting non-blank values are kept from the survivor
    and written to the audit log so nothing is lost silently.
    """
    key = schema.key
    if key not in df.columns:
        return df, []
    log: List[dict] = []
    df = df.copy()
    if "_squid_merged_from" not in df.columns:
        df["_squid_merged_from"] = None
    fields = [c for c in schema.field_names if c in df.columns]
    keep_rows = []
    for k, grp in df.groupby(key, sort=False, dropna=False):
        if len(grp) == 1 or is_blank(k):
            keep_rows.extend(grp.index.tolist())
            continue
        filled = grp[fields].apply(lambda r: sum(not is_blank(v) for v in r), axis=1)
        survivor_idx = filled.idxmax()
        survivor = df.loc[survivor_idx].copy()
        others = grp.drop(index=survivor_idx)
        for oidx, other in others.iterrows():
            for f in fields:
                sv, ov = survivor[f], other[f]
                if is_blank(sv) and not is_blank(ov):
                    survivor[f] = ov
                    log.append({"_squid_row": survivor["_squid_row"], "field": f, "before": None,
                                "after": ov, "step": f"merge: filled from row {other['_squid_row']}"})
                elif not is_blank(ov) and not is_blank(sv) and str(sv) != str(ov):
                    log.append({"_squid_row": survivor["_squid_row"], "field": f, "before": ov,
                                "after": sv, "step": f"merge: conflict, kept survivor over row {other['_squid_row']}"})
            log.append({"_squid_row": other["_squid_row"], "field": key, "before": k, "after": None,
                        "step": f"merge: merged into row {survivor['_squid_row']}"})
        merged_from = [int(r) for r in grp["_squid_row"] if r != survivor["_squid_row"]]
        survivor["_squid_merged_from"] = ",".join(str(r) for r in merged_from)
        df.loc[survivor_idx] = survivor
        keep_rows.append(survivor_idx)
    out = df.loc[sorted(keep_rows)].copy()
    return out, log
