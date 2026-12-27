"""Duplicate Detection: repeated customers, vendors, items and products."""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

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
    """Normalise a name for comparison: lower-case, no accents or punctuation, no legal-form noise."""
    if is_blank(text):
        return ""
    text = "".join(c for c in unicodedata.normalize("NFKD", str(text).lower()) if not unicodedata.combining(c))
    words = re.sub(r"[\W_]", " ", text).split()
    return " ".join(w for w in words if w not in NAME_NOISE_WORDS)


def id_key(value) -> str:
    """Compare tax IDs and barcodes without spaces, dashes or dots."""
    return "" if is_blank(value) else re.sub(r"[\W_]", "", str(value).upper())


def _similarity(matcher: SequenceMatcher, threshold: float) -> float:
    """ratio(), skipped when a cheap upper bound already rules the pair out."""
    if matcher.real_quick_ratio() < threshold or matcher.quick_ratio() < threshold:
        return 0.0
    return matcher.ratio()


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
                groups[str(v).lower() if attr == "email" else id_key(v) or str(v)].append(r)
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
            for j in range(1, len(members)):
                b = members[j]
                matcher = SequenceMatcher(None, "", names[b])   # reuses its index of names[b]
                for i in range(j):
                    a = members[i]
                    if extra and extras[a] != extras[b] and not (is_blank(extras[a]) or is_blank(extras[b])):
                        continue
                    na, nb = names[a], names[b]
                    if abs(len(na) - len(nb)) > max(len(na), len(nb)) * 0.4:
                        continue
                    if na == nb:
                        score = 1.0
                    else:
                        matcher.set_seq1(na)
                        score = _similarity(matcher, threshold)
                    if score >= threshold:
                        add(rows[a], rows[b], "name", score, f"similar {name_field}")

    out = pd.DataFrame(list(pairs.values()), columns=DUP_COLUMNS)
    return out.sort_values(["row_a", "row_b"]).reset_index(drop=True) if len(out) else out


def merge_conflict(a, b, schema: EntitySchema, threshold: float = 0.88) -> Optional[str]:
    """Why two records with the same key must not be merged, or None if they are the same thing."""
    if schema.name == "coa":   # merging would drop one of the balances
        if all(isinstance(r.get("opening_balance"), float) and r.get("opening_balance") for r in (a, b)):
            return "both records carry an opening balance"
    same_identity = False
    for f in ("tax_id", "barcode"):
        if id_key(a.get(f)) and id_key(b.get(f)):
            if id_key(a[f]) != id_key(b[f]):
                return f"different {f}: {a[f]} / {b[f]}"
            same_identity = True
    na, nb = a.get(schema.name_field), b.get(schema.name_field)
    if same_identity or is_blank(na) or is_blank(nb):
        return None
    ka, kb = name_key(na), name_key(nb)
    if not ka or not kb:   # a name made only of words such as "Trading Company"
        ka, kb = str(na).casefold(), str(nb).casefold()
    if ka == kb:
        return None
    if re.findall(r"\d+", ka) == re.findall(r"\d+", kb) and SequenceMatcher(None, ka, kb).ratio() >= threshold:
        return None
    return f"different {schema.name_field}: {na} / {nb}"


def merge_key_duplicates(df: pd.DataFrame, schema: EntitySchema,
                         threshold: float = 0.88) -> Tuple[pd.DataFrame, List[dict]]:
    """Collapse records sharing the same key into one survivor.

    Only records that describe the same thing are merged. If they differ (see
    :func:`merge_conflict`) all of them are left in place, and validation holds
    them back because their key is not unique.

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
        conflict = next(filter(None, (merge_conflict(survivor, o, schema, threshold)
                                      for _, o in others.iterrows())), None)
        if conflict:
            log.extend({"_squid_row": r, "field": key, "before": k, "after": k,
                        "step": f"merge: not merged, {conflict}"} for r in grp["_squid_row"])
            keep_rows.extend(grp.index.tolist())
            continue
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
